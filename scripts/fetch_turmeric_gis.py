"""Fetch and verify one reviewed turmeric GIS edition over HTTP."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LAYERS = ("attestations", "cultivation", "trade", "archaeology")
MAX_MANIFEST_BYTES = 128 * 1024
MAX_LAYER_BYTES = 16 * 1024 * 1024
SOCKET_TIMEOUT = 10
DOWNLOAD_BUDGET_SECONDS = 45


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never follow redirects to another host, login page, or local endpoint.
        return None


def _parts(value: str):
    if (not isinstance(value, str) or not value or len(value) > 4096
            or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value)):
        raise ValueError("Invalid feed URL")
    return urlsplit(value)


def _origin(manifest_url: str):
    parts = _parts(manifest_url)
    if (parts.scheme not in {"https", "http"} or not parts.hostname
            or parts.username is not None or parts.password is not None or "#" in manifest_url):
        raise ValueError("Use an absolute HTTP(S) manifest URL without credentials or a fragment")
    return parts


def _layer_url(origin, href: str) -> str:
    parts = _parts(href)
    if (parts.scheme or parts.netloc or not href.startswith("/") or href.startswith("//")
            or "#" in href or "?" in href):
        raise ValueError("The manifest must use same-origin absolute paths")
    return urlunsplit((origin.scheme, origin.netloc, parts.path, "", ""))


def _download(opener, url: str, content_type: str, limit: int, deadline: float) -> bytes:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("GIS download time budget exceeded")
    request = Request(url, headers={"Accept": content_type, "Accept-Encoding": "identity"})
    with opener.open(request, timeout=min(remaining, SOCKET_TIMEOUT)) as response:
        if response.status != 200 or response.headers.get_content_type() != content_type:
            raise ValueError(f"Expected an HTTP 200 response with {content_type}")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Expected uncompressed bytes for SHA-256 verification")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > limit):
            raise ValueError("GIS response exceeds its size limit or declares an invalid size")
        body = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("GIS download time budget exceeded")
            chunk = response.read1(min(65536, limit + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > limit:
                raise ValueError("GIS response exceeds its size limit")
        if length is not None and len(body) != int(length):
            raise ValueError("GIS response length differs from the declared size")
        return bytes(body)


def _json(raw: bytes) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate key in GIS response")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid_constant)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def _sha(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _string(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _manifest(raw: bytes, origin) -> tuple[dict, dict]:
    manifest = _json(raw)
    if (type(manifest.get("format_version")) is not int or manifest["format_version"] != 1
            or not _string(manifest.get("edition_id")) or not _sha(manifest.get("graph_sha256"))
            or type(manifest.get("synthetic")) is not bool or "baseline" not in manifest):
        raise ValueError("Invalid turmeric GIS manifest identity")
    baseline = manifest["baseline"]
    if baseline is not None and (not isinstance(baseline, dict)
                                 or not all(_string(baseline.get(key)) for key in ("run_id", "edition_id"))):
        raise ValueError("Invalid baseline edition reference")
    _layer_url(origin, manifest.get("manifest_url"))
    entries = manifest.get("layers")
    if not isinstance(entries, list) or len(entries) != len(LAYERS):
        raise ValueError("The manifest must declare all four pilot layers")
    by_layer = {}
    seen_urls = set()
    for row in entries:
        if not isinstance(row, dict):
            raise ValueError("Invalid layer entry")
        identifier, count, excluded = row.get("id"), row.get("count"), row.get("excluded")
        if (not isinstance(identifier, str) or identifier not in LAYERS or identifier in by_layer
                or type(count) is not int or count < 0 or not _sha(row.get("sha256"))
                or not isinstance(excluded, dict)
                or any(type(n) is not int or n < 0 for n in excluded.values())):
            raise ValueError("Invalid or duplicate pilot layer")
        url = _layer_url(origin, row.get("url"))
        if url in seen_urls:
            raise ValueError("The manifest reuses a layer URL")
        seen_urls.add(url)
        by_layer[identifier] = (url, count, row["sha256"])
    return manifest, by_layer


def _verify_layer(raw: bytes, count: int, expected_hash: str, name: str):
    if hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError(f"SHA-256 mismatch for {name}")
    data = _json(raw)
    features = data.get("features")
    if data.get("type") != "FeatureCollection" or not isinstance(features, list) or len(features) != count:
        raise ValueError(f"Feature count or GeoJSON collection type mismatch for {name}")
    seen = set()
    for feature in features:
        if (not isinstance(feature, dict) or feature.get("type") != "Feature" or not _string(feature.get("id"))
                or not isinstance(feature.get("geometry"), dict) or not isinstance(feature.get("properties"), dict)
                or feature["id"] in seen):
            raise ValueError(f"Invalid or duplicate feature in {name}")
        seen.add(feature["id"])


def fetch_feed(manifest_url: str, output_dir: Path) -> dict:
    """Write the original manifest and verified layers to a fresh directory."""
    origin = _origin(manifest_url)
    target = Path(output_dir).absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("The output directory must not already exist")
    if not target.parent.is_dir():
        raise ValueError("The output directory's parent must exist")
    opener = build_opener(_NoRedirects)
    deadline = time.monotonic() + DOWNLOAD_BUDGET_SECONDS
    raw = _download(opener, manifest_url, "application/json", MAX_MANIFEST_BYTES, deadline)
    manifest, by_layer = _manifest(raw, origin)
    staging = Path(tempfile.mkdtemp(prefix=".turmeric-gis-", dir=target.parent))
    try:
        for name in LAYERS:
            url, count, digest = by_layer[name]
            data = _download(opener, url, "application/geo+json", MAX_LAYER_BYTES, deadline)
            _verify_layer(data, count, digest, name)
            (staging / f"{name}.geojson").write_bytes(data)
        (staging / "manifest.json").write_bytes(raw)
        if target.exists() or target.is_symlink():
            raise ValueError("The output directory appeared during the download")
        staging.rename(target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest_url", help="Absolute HTTP(S) URL for the GIS edition manifest")
    parser.add_argument("output_dir", type=Path, help="New local directory for the verified files")
    args = parser.parse_args(argv)
    try:
        manifest = fetch_feed(args.manifest_url, args.output_dir)
    except (OSError, URLError, ValueError, RecursionError) as exc:
        parser.exit(1, f"GIS feed download failed: {exc}\n")
    count = sum(layer["count"] for layer in manifest["layers"])
    print(f"Verified {count} features in {len(LAYERS)} layers for edition {manifest['edition_id']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
