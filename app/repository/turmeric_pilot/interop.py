"""Read-only FanSan projections of the exact geographic records in a reviewed edition."""

from hashlib import sha256
import json
from typing import Annotated, Literal

from pydantic import Field

from . import editions
from .contracts import Contract, EditionRef, SenseClass, VerificationStatus, Year
from .gis import LAYERS, encoded

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Layer = Literal["attestations", "cultivation", "trade", "archaeology"]


class Identity(Contract):
    format_version: Literal[1] = 1
    dataset_id: str
    run_id: str
    edition_id: str
    graph_sha256: Digest
    synthetic: bool


class Asset(Contract):
    url: str
    sha256: Digest


class CountedAsset(Asset):
    count: Annotated[int, Field(ge=0)]


class Manifest(Identity):
    baseline: EditionRef | None
    geographic: Asset
    semantic: CountedAsset
    temporal: CountedAsset


class Citation(Contract):
    id: str
    run_id: str
    title: str
    source_version_id: str
    locator: dict | str | None
    source_locator: str | None = None
    source_url: str | None = None


class SemanticRecord(Contract):
    record_id: str
    layer_id: Layer
    record_type: Literal["attestation", "cultivation", "trade", "archaeology"]
    label: str
    original_form: str | None = None
    language_variety: str | None = None
    sense_class: SenseClass | None = None
    english_gloss: str | None = None
    etymological_set: str | None = None
    verification_status: VerificationStatus
    citation: Citation


class SemanticView(Identity):
    records: dict[str, SemanticRecord]


class TemporalRecord(Contract):
    record_id: str
    start_year: Year | None
    end_year: Year | None
    date_status: Literal["bounded", "partial", "undated"]
    date_basis: Literal["record", "reference_fieldwork"] | None


class TemporalView(Identity):
    records: dict[str, TemporalRecord]


_SEMANTIC_FIELDS = (
    "record_type", "label", "original_form", "language_variety", "sense_class",
    "english_gloss", "etymological_set", "verification_status", "citation",
)


def _read_json_bytes(store, run_id, edition_id, filename):
    raw, digest = editions.gis_file(store, run_id, edition_id, filename)
    return json.loads(raw), digest


def files(store, run_id, edition_id):
    """Derive stable bytes without writing to the sealed edition or its review journal."""
    edition = editions.get_edition(store, run_id, edition_id, include_reviews=False)
    baseline = edition["baseline"]
    dataset_run = baseline["run_id"] if baseline else run_id
    identity = Identity(dataset_id=f"urn:workbench:turmeric:{dataset_run}",
                        run_id=run_id, edition_id=edition_id, graph_sha256=edition["graph_sha256"],
                        synthetic=edition["synthetic"]).model_dump()
    base = f"/api/v1/research-runs/{run_id}/turmeric/v1/editions/{edition_id}/"
    geographic, geo_hash = _read_json_bytes(store, run_id, edition_id, "manifest.json")
    geo_url = base + "gis/manifest.json"
    if (geographic["manifest_url"] != geo_url or geographic["baseline"] != baseline
            or any(geographic[key] != identity[key] for key in ("edition_id", "graph_sha256", "synthetic"))):
        raise ValueError("GIS manifest does not match the interop edition")

    declared = {layer["id"]: layer for layer in geographic["layers"]}
    if set(declared) != set(LAYERS) or len(geographic["layers"]) != len(LAYERS):
        raise ValueError("Unexpected interop geographic layer set")
    edition_rows = {row["id"]: row for row in edition["attestations"] + edition["contexts"]}
    semantics, time = {}, {}
    for name in LAYERS:
        collection, digest = _read_json_bytes(store, run_id, edition_id, name + ".geojson")
        layer = declared[name]
        if (digest != layer["sha256"] or layer["url"] != base + "gis/" + name + ".geojson"
                or collection["type"] != "FeatureCollection" or len(collection["features"]) != layer["count"]):
            raise ValueError("GIS layer does not match the interop manifest")
        for feature in collection["features"]:
            key = feature["id"]
            row = edition_rows.get(key)
            if key in semantics or not row or not row["gis_cleared"]:
                raise ValueError("GIS feature does not match a unique cleared edition record")
            props = feature["properties"]
            semantic = {field: props[field] for field in _SEMANTIC_FIELDS if field in props}
            semantics[key] = SemanticRecord(record_id=key, layer_id=name, **semantic)
            start, end = props["start_year"], props["end_year"]
            status = "undated" if start is None and end is None else "partial" if None in (start, end) else "bounded"
            time[key] = TemporalRecord(record_id=key, start_year=start, end_year=end, date_status=status,
                                       date_basis=row.get("date_basis"))

    output = {
        "semantic.json": encoded(SemanticView(**identity, records=semantics).model_dump()),
        "temporal.json": encoded(TemporalView(**identity, records=time).model_dump()),
    }
    manifest = Manifest(
        **identity, baseline=baseline, geographic=Asset(url=geo_url, sha256=geo_hash),
        **{key: CountedAsset(url=base + "interop/" + key + ".json",
                            sha256=sha256(output[key + ".json"]).hexdigest(), count=len(semantics))
           for key in ("semantic", "temporal")},
    )
    output["manifest.json"] = encoded(manifest.model_dump())
    return output
