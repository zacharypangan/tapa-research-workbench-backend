"""Derive a FanSan presentation preview from an immutable Workbench GIS feed.

This client does not publish evidence or call either system's write APIs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.fetch_turmeric_gis import LAYERS, _manifest, _origin, _verify_layer, fetch_feed

SEMANTIC_FIELDS = ("label", "record_type", "original_form", "language_variety",
                   "sense_class", "english_gloss", "etymological_set", "verification_status")


def _bounds(start, end):
    if any(value is not None and type(value) is not int for value in (start, end)):
        raise ValueError("Year bounds must be signed integers or null")
    if start is not None and end is not None and start > end:
        raise ValueError("Year bounds are reversed")
    return start, end


def time_match(row, start_year, end_year):
    """Return intersects, outside, possible, or undated for an inclusive year window."""
    if type(start_year) is not int or type(end_year) is not int:
        raise ValueError("The map's year window needs both bounds")
    _bounds(start_year, end_year)
    lo, hi = _bounds(row.get("start_year"), row.get("end_year"))
    if lo is None and hi is None:
        return "undated"
    if (hi is not None and hi < start_year) or (lo is not None and lo > end_year):
        return "outside"
    if lo is None or hi is None:
        # The missing bound is unknown, not evidence of persistence to infinity.
        return "possible"
    return "intersects"


def build_preview(source: Path, source_manifest_url: str, *, allow_synthetic=False):
    """Read a verified snapshot and return two sidecars over exactly its map records."""
    origin = _origin(source_manifest_url)
    raw = (source / "manifest.json").read_bytes()
    original_manifest, entries = _manifest(raw, origin)
    if original_manifest["synthetic"] and not allow_synthetic:
        raise ValueError("Only the test preview may read synthetic data")

    edition = original_manifest["edition_id"]
    common = {
        "bridge_version": 1, "edition_id": edition, "graph_sha256": original_manifest["graph_sha256"],
        "source_manifest_sha256": hashlib.sha256(raw).hexdigest(), "synthetic": original_manifest["synthetic"],
    }
    layers, semantics, chronology = [], {}, {}
    for layer in LAYERS:
        url, count, sha = entries[layer]
        file = (source / (layer + ".geojson")).read_bytes()
        _verify_layer(file, count, sha, layer)
        layers.append({"id": layer, "url": url, "preview_file": layer + ".geojson", "count": count, "sha256": sha})
        for feature in json.loads(file)["features"]:
            key = feature["id"]  # Scoped by the manifest and edition above.
            if key in semantics:
                raise ValueError("Feature ID is reused across geographic layers")
            p = feature["properties"]
            label = {name: p[name] for name in SEMANTIC_FIELDS if name in p}
            # The GIS serializer already sanitizes this locator. Never read the full edition.
            semantics[key] = {"record_id": key, "layer_id": layer, **label, "citation": p.get("citation")}
            lo, hi = _bounds(p.get("start_year"), p.get("end_year"))
            date_status = ("undated" if lo is None and hi is None else
                           "partial" if lo is None or hi is None else "bounded")
            chronology[key] = {"record_id": key, "start_year": lo, "end_year": hi, "date_status": date_status}
    return {
        "manifest": {**common, "geometry": layers, "semantic": "semantic.json", "temporal": "temporal.json"},
        "semantic": {**common, "records": semantics},
        "temporal": {**common, "year_numbering": "as supplied by Workbench", "records": chronology},
    }


def save_preview(manifest_url: str, output: Path, *, allow_synthetic=False):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a fresh preview directory")
    with TemporaryDirectory() as tmp:
        source = Path(tmp) / "gis"
        fetch_feed(manifest_url, source)
        bundle = build_preview(source, manifest_url, allow_synthetic=allow_synthetic)
        output.mkdir(mode=0o700)
        try:
            for layer in LAYERS:
                filename = layer + ".geojson"
                shutil.copyfile(source / filename, output / filename)
            for key, item in bundle.items():
                (output / (key + ".json")).write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError:
            shutil.rmtree(output)
            raise
    return bundle


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest_url")
    p.add_argument("output", type=Path)
    p.add_argument("--allow-synthetic", action="store_true", help="Use only for a clearly labeled test fixture")
    args = p.parse_args()
    saved = save_preview(args.manifest_url, args.output, allow_synthetic=args.allow_synthetic)
    print(f"{saved['manifest']['edition_id']}: {len(saved['semantic']['records'])} map records")
