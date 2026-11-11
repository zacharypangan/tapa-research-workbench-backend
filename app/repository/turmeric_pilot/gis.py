"""Project reviewed records into a deliberately small RFC 7946 interchange."""

from collections import Counter
from hashlib import sha256
import json
import re

LAYERS = ("attestations", "cultivation", "trade", "archaeology")
_LOCATOR_FIELDS = {
    "kind", "page", "page_ref", "pdf_page", "page_index", "table_locator", "table_index",
    "row", "cell", "cells", "json_pointer", "xpath", "xml_part", "css_selector", "block_id",
    "char_start", "char_end", "start_char", "end_char", "segment_id", "unit_id",
}
_REGISTERED_FILE = re.compile(r"^workbench:material/[^/]+/file/[^/]+$")


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def _position(value):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(n) not in (int, float) for n in value)
            or not -180 <= value[0] <= 180 or not -90 <= value[1] <= 90):
        raise ValueError("Geometry positions must be finite [longitude, latitude] pairs in WGS 84")
    return value


def _line(value, *, ring=False):
    if not isinstance(value, list) or not (4 if ring else 2) <= len(value) <= 2000:
        raise ValueError("Invalid coordinate sequence")
    points = [_position(point) for point in value]
    if ring and (points[0] != points[-1] or len(set(map(tuple, points))) < 3):
        raise ValueError("Polygon rings must be closed and have three distinct vertices")
    if any(abs(a[0] - b[0]) > 180 for a, b in zip(points, points[1:])):
        raise ValueError("Split geometries at the antimeridian before importing them")
    return points


def _polygon(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 20:
        raise ValueError("A polygon requires an exterior ring")
    rings = [_line(ring, ring=True) for ring in value]
    for index, ring in enumerate(rings):
        area = sum(x * b - a * y for (x, y), (a, b) in zip(ring, ring[1:]))
        if not area:
            raise ValueError("Polygon ring must enclose an area")
        if (area > 0) != (index == 0):
            rings[index] = list(reversed(ring))
    return rings


def validated_geometry(geometry, *, layer, route_documented=False):
    if set(geometry) != {"type", "coordinates"} or not isinstance(geometry["type"], str):
        raise ValueError("Supply a GeoJSON geometry with type and coordinates")
    kind, coordinates = geometry["type"], geometry["coordinates"]
    if kind in {"LineString", "MultiLineString"} and (layer != "trade" or not route_documented):
        raise ValueError("Lines require a documented trade route")
    if kind == "Point":
        coordinates = _position(coordinates)
    elif kind == "LineString":
        coordinates = _line(coordinates)
    elif kind == "Polygon":
        coordinates = _polygon(coordinates)
    elif kind in {"MultiLineString", "MultiPolygon"}:
        if not isinstance(coordinates, list) or not 1 <= len(coordinates) <= 20:
            raise ValueError("Invalid multi-geometry coordinates")
        validate = _line if kind == "MultiLineString" else _polygon
        coordinates = [validate(item) for item in coordinates]
    else:
        raise ValueError("Unsupported pilot geometry type")
    return {"type": kind, "coordinates": coordinates}


def citation_locator(locator, depth=0):
    """Retain source coordinates while omitting absolute storage locations."""
    if depth >= 8:
        return None
    if isinstance(locator, str):
        return locator if re.fullmatch(r"(?:page|paragraph|chunk|line):[0-9.:-]+", locator) else None
    if not isinstance(locator, dict):
        return None
    result = {key: locator[key] for key in _LOCATOR_FIELDS
              if key in locator and type(locator[key]) in (str, int)}
    for key in ("parent_locator", "source_locator"):
        nested = citation_locator(locator.get(key), depth + 1)
        if nested:
            result[key] = nested
    if isinstance(locator.get("table_path"), list):
        result["table_path"] = [part for item in locator["table_path"]
                                if (part := citation_locator(item, depth + 1))]
    return result or None


def build_layers(attestations, contexts, *, root_url, edition_id, graph_sha256, baseline, synthetic, places=None):
    layers = {name: [] for name in LAYERS}
    excluded = {name: Counter() for name in LAYERS}
    declared = {place["key"]: place for place in places or []}
    for record in [*attestations, *contexts]:
        layer = record.get("kind", "attestations")
        place_ids = record.get("place_ids") or ([record["place_id"]] if record.get("place_id") else [])
        # A record's own reviewed geometry wins; otherwise its single declared place may supply one.
        place = declared.get(place_ids[0]) if len(set(place_ids)) == 1 else None
        location, basis = record.get("location"), "record"
        if not location and place and place.get("location"):
            location, basis = place["location"], "place"
        if not place_ids:
            excluded[layer]["unresolved_place"] += 1
            continue
        if not location:
            excluded[layer]["no_reviewed_geometry"] += 1
            continue
        if basis == "place" and place.get("match_status") != "reviewed":
            excluded[layer]["place_not_reviewed"] += 1
            continue
        if not record["gis_cleared"]:
            excluded[layer]["not_cleared_for_gis"] += 1
            continue
        evidence = record["evidence"]
        citation = {key: evidence[key] for key in ("id", "run_id", "title", "source_version_id")}
        citation["locator"] = citation_locator(evidence["locator"])
        if _REGISTERED_FILE.fullmatch(evidence.get("source_locator") or ""):
            citation["source_locator"] = evidence["source_locator"]
        elif evidence.get("source_url"):
            citation["source_url"] = evidence["source_url"]
        bounds = record.get("date") or {}
        properties = {
            "record_type": "attestation" if layer == "attestations" else layer,
            "label": record.get("label", record.get("original_form")),
            "place": record.get("reported_place") or record.get("place_label") or ", ".join(place_ids),
            "place_ids": place_ids, "geometry_precision": location["precision"],
            "geometry_source": location["source"],
            "start_year": bounds.get("start_year"), "end_year": bounds.get("end_year"),
            "citation": citation, "geometry_basis": basis,
            "verification_status": (record.get("verification") or {}).get("status", "not_checked"),
            "cited_references": record.get("cited_references") or [],
        }
        if place:
            properties.update({"island_type": place["island_type"], "place_kind": place["kind"]})
        if layer == "attestations":
            properties.update({key: record[key] for key in ("original_form", "language_variety", "sense_class")})
            properties["english_gloss"] = record.get("english_gloss")
            properties["etymological_set"] = record.get("etymological_set")
        elif layer == "trade":
            properties["origin_place_ids"] = record.get("origin_place_ids") or []
            properties["destination_place_ids"] = record.get("destination_place_ids") or []
            properties["route_documented"] = bool(record.get("route_documented"))
        layers[layer].append({"type": "Feature", "id": record["id"], "geometry": location["geometry"],
                              "properties": properties})
    files = {}
    entries = []
    for name, features in layers.items():
        filename = name + ".geojson"
        files[filename] = encoded({"type": "FeatureCollection", "features": sorted(features, key=lambda row: row["id"])})
        entries.append({"id": name, "url": root_url + filename, "count": len(features),
                        "sha256": sha256(files[filename]).hexdigest(), "excluded": dict(excluded[name])})
    manifest = {"format_version": 1, "edition_id": edition_id, "graph_sha256": graph_sha256,
                "baseline": baseline, "synthetic": synthetic,
                "manifest_url": root_url + "manifest.json", "layers": entries}
    files["manifest.json"] = encoded(manifest)
    return manifest, files
