"""Download and verify one FanSan-compatible Workbench edition over HTTP."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import build_opener

from scripts.fetch_turmeric_gis import (
    DOWNLOAD_BUDGET_SECONDS,
    LAYERS,
    MAX_LAYER_BYTES,
    MAX_MANIFEST_BYTES,
    _NoRedirects,
    _download,
    _json,
    _layer_url,
    _manifest as _gis_manifest,
    _origin,
    _sha,
    _string,
    _verify_layer,
)

_ID = r"[A-Za-z0-9][A-Za-z0-9._~:-]*"
_MANIFEST_PATH = re.compile(
    rf"(/api/v1/research-runs/({_ID})/turmeric/v1/editions/({_ID}))/interop/manifest\.json"
)
_SIDECARS = ("semantic", "temporal")
_IDENTITY = ("dataset_id", "run_id", "edition_id", "graph_sha256", "synthetic")
_JSON = "application/json"
_GEOJSON = "application/geo+json"


def _edition_identity(document: dict) -> tuple:
    if (type(document.get("format_version")) is not int or document["format_version"] != 1
            or not all(_string(document.get(k)) for k in ("dataset_id", "run_id", "edition_id"))
            or not _sha(document.get("graph_sha256")) or type(document.get("synthetic")) is not bool):
        raise ValueError("Invalid interoperability edition identity")
    return tuple(document[k] for k in _IDENTITY)


def _asset(document: dict, key: str, origin, expected_path: str):
    asset = document.get(key)
    if not isinstance(asset, dict) or asset.get("url") != expected_path or not _sha(asset.get("sha256")):
        raise ValueError(f"Invalid {key} URL or digest for this edition")
    count = asset.get("count")
    if key in _SIDECARS and (type(count) is not int or count < 0):
        raise ValueError(f"Invalid {key} record count")
    return _layer_url(origin, asset["url"]), asset["sha256"], count


def _verify_hash(raw: bytes, expected: str, name: str):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {name}")


def fetch_interop(manifest_url: str, output_dir: Path, *, allow_synthetic: bool = False) -> dict:
    """Save exact verified layer bytes atomically under a new output directory."""
    origin = _origin(manifest_url)
    route = _MANIFEST_PATH.fullmatch(origin.path)
    if not route or "?" in manifest_url:
        raise ValueError("Use the edition's interoperability manifest URL without a query")
    prefix, run_id, edition_id = route.groups()
    target = Path(output_dir).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("The output directory must not already exist")
    if not target.parent.is_dir():
        raise ValueError("The output directory's parent must exist")

    opener = build_opener(_NoRedirects)
    deadline = time.monotonic() + DOWNLOAD_BUDGET_SECONDS
    raw_manifest = _download(opener, manifest_url, _JSON, MAX_MANIFEST_BYTES, deadline)
    manifest = _json(raw_manifest)
    edition_identity = _edition_identity(manifest)
    if manifest["run_id"] != run_id or manifest["edition_id"] != edition_id or "baseline" not in manifest:
        raise ValueError("Interoperability manifest does not identify the requested edition")
    if manifest["synthetic"] and not allow_synthetic:
        raise ValueError("Synthetic editions require explicit opt-in")

    gis_path = prefix + "/gis/manifest.json"
    gis_url, gis_hash, _ = _asset(manifest, "geographic", origin, gis_path)
    sidecars = {name: _asset(manifest, name, origin, f"{prefix}/interop/{name}.json") for name in _SIDECARS}
    raw_gis = _download(opener, gis_url, _JSON, MAX_MANIFEST_BYTES, deadline)
    _verify_hash(raw_gis, gis_hash, "geographic manifest")
    gis, layers = _gis_manifest(raw_gis, origin)
    if (gis["manifest_url"] != gis_path
            or any(gis[k] != manifest[k] for k in ("edition_id", "graph_sha256", "synthetic", "baseline"))):
        raise ValueError("Geographic manifest identifies a different edition")
    for layer in LAYERS:
        if layers[layer][0] != _layer_url(origin, f"{prefix}/gis/{layer}.geojson"):
            raise ValueError(f"Invalid {layer} URL for this edition")

    staging = Path(tempfile.mkdtemp(prefix=".fansan-interop-", dir=target.parent))
    try:
        (staging / "gis").mkdir()
        feature_ids = set()
        for name in LAYERS:
            url, count, digest = layers[name]
            body = _download(opener, url, _GEOJSON, MAX_LAYER_BYTES, deadline)
            _verify_layer(body, count, digest, name)
            ids = {f["id"] for f in _json(body)["features"]}
            if feature_ids.intersection(ids):
                raise ValueError("Duplicate feature ID across geographic layers")
            feature_ids.update(ids)
            (staging / "gis" / f"{name}.geojson").write_bytes(body)

        for name, (url, digest, count) in sidecars.items():
            body = _download(opener, url, _JSON, MAX_LAYER_BYTES, deadline)
            _verify_hash(body, digest, name)
            payload = _json(body)
            if _edition_identity(payload) != edition_identity:
                raise ValueError(f"{name} identifies a different edition")
            records = payload.get("records")
            if not isinstance(records, dict) or len(records) != count or set(records) != feature_ids:
                raise ValueError(f"{name} record IDs do not match geographic features")
            if any(not isinstance(row, dict) or row.get("record_id", key) != key for key, row in records.items()):
                raise ValueError(f"Invalid {name} record")
            (staging / f"{name}.json").write_bytes(body)

        (staging / "gis" / "manifest.json").write_bytes(raw_gis)
        (staging / "manifest.json").write_bytes(raw_manifest)
        if target.exists() or target.is_symlink():
            raise ValueError("The output directory appeared during the download")
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest_url", help="Absolute HTTP(S) URL for an edition's interoperability manifest")
    parser.add_argument("output_dir", type=Path, help="New directory for the verified bundle")
    parser.add_argument("--allow-synthetic", action="store_true", help="Allow a test fixture; never enable for production")
    args = parser.parse_args(argv)
    try:
        manifest = fetch_interop(args.manifest_url, args.output_dir, allow_synthetic=args.allow_synthetic)
    except (OSError, URLError, ValueError, RecursionError) as exc:
        parser.exit(1, f"Interop download failed: {exc}\n")
    print(f"Verified {manifest['semantic']['count']} map records for edition {manifest['edition_id']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
