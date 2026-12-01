"""Researcher-controlled lexical comparison over existing inquiry records.

Printed fields and source snapshots stay distinct from provisional annotations. These
helpers make no cognacy, botanical, absence, or historical judgement themselves.
"""
from __future__ import annotations

from copy import deepcopy
import math
import uuid
from typing import Any, Literal

from pydantic import Field, field_validator

from .models import Review, Strict
from .packs import validate_record
from .store import NotFound, Transaction, now

Coverage = Literal["attested", "not_elicited", "no_equivalent_elicited", "not_searched",
                   "source_unavailable", "documented_absence", "unclear"]
HISTORY_LIMIT = 50


class GroupRationale(Strict):
    note: str = Field(default="", max_length=4000)
    by: str = Field(default="", max_length=200)
    at: str = Field(default="", max_length=200)


class ComparisonAnnotation(Strict):
    normalized_form: str = Field(default="", max_length=2000)
    lect: str = Field(default="", max_length=500)
    locality: str = Field(default="", max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    location_note: str = Field(default="", max_length=4000)
    senses: list[str] = Field(default_factory=list, max_length=20)
    botanical_identification: str = Field(default="", max_length=1000)
    botanical_note: str = Field(default="", max_length=4000)
    coverage: Coverage = "attested"
    coverage_note: str = Field(default="", max_length=4000)
    primary_group: str = Field(default="", max_length=200)
    alternative_groups: list[str] = Field(default_factory=list, max_length=20)
    group_note: str = Field(default="", max_length=4000)
    group_rationales: dict[str, GroupRationale] = Field(default_factory=dict, max_length=100)
    legacy_group_note: str = Field(default="", max_length=4000)
    decision_by: str = Field(default="", max_length=200)

    @field_validator("group_rationales")
    @classmethod
    def group_keys(cls, values: dict) -> dict:
        if any(not key.strip() or len(key) > 200 for key in values):
            raise ValueError("group rationale names must contain 1–200 characters")
        return values

    @field_validator("senses", "alternative_groups")
    @classmethod
    def clean_list(cls, values: list[str], info) -> list[str]:
        limit = 200 if info.field_name == "alternative_groups" else 1000
        result = []
        for value in values:
            value = value.strip()
            if not value or len(value) > limit:
                raise ValueError(f"{info.field_name} entries must contain 1–{limit} characters")
            if value not in result:
                result.append(value)
        return result


class ComparisonPatch(Strict):
    language: str | None = Field(default=None, min_length=1, max_length=500)
    form: str | None = Field(default=None, min_length=1, max_length=2000)
    gloss: str | None = Field(default=None, max_length=4000)
    comparison: ComparisonAnnotation | None = None
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("note", "language", "form")
    @classmethod
    def nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("a nonblank value is required")
        return value


class ComparisonGroupIn(Strict):
    records: list[str] = Field(min_length=1, max_length=500)
    group: str = Field(min_length=1, max_length=200)
    alternative: bool = False
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("records")
    @classmethod
    def unique_records(cls, values: list[str]) -> list[str]:
        if any(not v.strip() or len(v) > 200 for v in values):
            raise ValueError("record references must contain 1–200 characters")
        if len(values) != len(set(values)):
            raise ValueError("record references must be unique")
        return values

    @field_validator("group", "note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a nonblank value is required")
        return value.strip()


class ComparisonCaptureIn(Strict):
    material_id: str = Field(min_length=1, max_length=200)
    observation_id: str = Field(min_length=1, max_length=200)
    language: str = Field(min_length=1, max_length=500)
    form: str = Field(min_length=1, max_length=2000)
    gloss: str = Field(default="", max_length=4000)
    place: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=4000)

    @field_validator("material_id", "observation_id", "language", "form")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a nonblank value is required")
        return value


def _form(tx: Transaction, reference: str) -> dict:
    record = tx.items("records")[tx.resolve("records", reference)]
    if record["type"] != "form":
        raise ValueError("Only attested form records can be compared")
    return record


def comparison_view(tx: Transaction) -> dict:
    records = tx.items("records")
    # Same registry as build_view; an inquiry need not have a published release.
    places = {}
    for record in records.values():
        if record["type"] != "language_ref":
            continue
        fields = record["fields"]
        coordinates = {}
        for key in ("lat", "lon"):
            value = fields.get(key)
            try:
                number = float(value)
                bound = 90 if key == "lat" else 180
                coordinates[key] = value if math.isfinite(number) and -bound <= number <= bound else None
            except (TypeError, ValueError):
                coordinates[key] = None
        places[record["label"]] = {"name": fields.get("name", record["label"]), **coordinates,
                                   "note": fields.get("note", ""), "environment": deepcopy(fields.get("environment") or {})}
    return {"revision": tx.meta["revision"],
            "records": [record for record in records.values() if record["type"] == "form"], "places": places}


def _update(tx: Transaction, record: dict, fields: dict, note: str, by: str) -> dict:
    original = record["fields"]
    if fields == original:
        return record
    # The store's general event log keeps digests, so preserve readable changes here.
    # Keep the first state even when the bounded recent-change list rolls over.
    fields.setdefault("comparison_original", deepcopy(original.get("comparison_original", {
        key: original.get(key) for key in ("language", "form", "gloss", "group", "comparison")
    })))
    changed = [key for key in set(original) | set(fields)
               if key not in {"comparison_history", "comparison_original"} and original.get(key) != fields.get(key)]
    history = list(original.get("comparison_history") or [])
    history.append({"at": now(), "by": by or tx.actor, "note": note,
                    "before": {key: deepcopy(original.get(key)) for key in changed},
                    "after": {key: deepcopy(fields.get(key)) for key in changed}})
    fields["comparison_history"] = history[-HISTORY_LIMIT:]
    validate_record(tx.meta.get("pack", "linguistics/1"), "form", fields)
    changes: dict[str, Any] = {"fields": fields}
    if record.get("review", {}).get("status", "draft") != "draft":
        changes["review"] = Review(by=by or tx.actor, at=now(), note=f"Revised comparison: {note}").model_dump()
    return tx.update("records", record["id"], changes, note=note)


def _migrate_group_rationales(annotation: dict) -> dict:
    """Retain old notes without inventing which of several groups they judged."""
    if annotation["group_note"] and not annotation["group_rationales"]:
        active = list(dict.fromkeys([value for value in [annotation["primary_group"], *annotation["alternative_groups"]] if value]))
        if len(active) == 1:
            annotation["group_rationales"][active[0]] = {"note":annotation["group_note"], "by":annotation["decision_by"], "at":""}
        else:
            annotation["legacy_group_note"] = annotation["legacy_group_note"] or annotation["group_note"]
            annotation["group_note"] = ""
    return annotation


def _record_group_rationale(annotation: dict, group: str, note: str, by: str) -> None:
    previous = annotation["group_rationales"].get(group, {})
    if previous.get("note") != note or previous.get("by") != by:
        annotation["group_rationales"][group] = {"note":note, "by":by, "at":now()}


def _primary_group_note(annotation: dict) -> None:
    # Compatibility field now consistently means the primary group's rationale.
    annotation["group_note"] = annotation["group_rationales"].get(annotation["primary_group"], {}).get("note", "")


def patch_comparison(tx: Transaction, reference: str, patch: ComparisonPatch) -> dict:
    record = _form(tx, reference)
    fields = deepcopy(record["fields"])
    for key in ("language", "form", "gloss"):
        value = getattr(patch, key)
        if value is not None:
            fields[key] = value
    if patch.comparison is not None:
        annotation = _migrate_group_rationales(ComparisonAnnotation.model_validate(fields.get("comparison", {})).model_dump())
        changed = patch.comparison.model_dump(exclude_unset=True)
        annotation.update(changed)
        if patch.by:
            annotation["decision_by"] = patch.by
        if "group_note" in changed and annotation["primary_group"]:
            _record_group_rationale(annotation, annotation["primary_group"], annotation["group_note"], patch.by or tx.actor)
        _primary_group_note(annotation)
        fields["comparison"] = ComparisonAnnotation.model_validate(annotation).model_dump()
    return _update(tx, record, fields, patch.note, patch.by)


def assign_group(tx: Transaction, body: ComparisonGroupIn) -> dict:
    # Resolve all members first, so an invalid member cannot partially update a set.
    records = [_form(tx, reference) for reference in body.records]
    if len({record["id"] for record in records}) != len(records):
        raise ValueError("record references must resolve to unique records")
    updated = []
    for record in records:
        fields = deepcopy(record["fields"])
        annotation = _migrate_group_rationales(ComparisonAnnotation.model_validate(fields.get("comparison", {})).model_dump())
        if body.alternative:
            annotation["alternative_groups"] = list(dict.fromkeys([*annotation["alternative_groups"], body.group]))
        else:
            annotation["primary_group"] = body.group
        _record_group_rationale(annotation, body.group, body.note, body.by or tx.actor)
        _primary_group_note(annotation)
        if not body.alternative:
            annotation["decision_by"] = body.by or tx.actor
        fields["comparison"] = ComparisonAnnotation.model_validate(annotation).model_dump()
        updated.append(_update(tx, record, fields, body.note, body.by))
    return {"updated": updated, "revision": tx.meta["revision"] + bool(tx._dirty)}


def load_source_observation(material_id: str, observation_id: str) -> tuple[dict, dict]:
    # Import lazily: source capture reuses the existing repository connection;
    # comparison reads and edits need no repository database initialization.
    from app.api.repository import ensure_material, get_connection
    with get_connection() as connection:
        material = dict(ensure_material(connection, material_id))
        row = connection.execute("SELECT * FROM observations WHERE id = ? AND material_id = ?",
                                 (observation_id, material_id)).fetchone()
        if row is None:
            raise NotFound("Saved observation not found for this source")
        return material, dict(row)


def capture_observation(tx: Transaction, body: ComparisonCaptureIn) -> dict:
    material, observation = load_source_observation(body.material_id, body.observation_id)
    reading = {key: getattr(body, key) for key in ("language", "form", "gloss", "place")}
    for record in tx.items("records").values():
        fields = record.get("fields", {})
        source = fields.get("source_observation", {})
        # A source observation may contain several words or senses. Only an exact
        # repeat of its initial lexical reading is idempotent, even after editing.
        initial = fields.get("capture_reading")
        if initial is None:
            original = fields.get("comparison_original", {})
            initial = {key: original.get(key, fields.get(key, "")) for key in reading}
        if (record["type"] == "form" and source.get("material_id") == body.material_id
                and source.get("observation_id") == body.observation_id and initial == reading):
            return record  # Reopening a capture never overwrites a later interpretation.
    source = {"observation_id": str(observation["id"]), "material_id": str(observation["material_id"]),
              "segment_id": observation.get("source_segment_id"), "image_id": observation.get("source_image_id"),
              "page_ref": observation.get("source_page_ref"), "source_locator": observation.get("source_locator"),
              "observed_text": observation.get("observed_text", ""), "context_quote": observation.get("context_quote"),
              "updated_at": observation.get("updated_at")}
    fields = {**reading, "capture_reading": reading,
              "source_observation": source, "comparison": ComparisonAnnotation().model_dump()}
    if body.note:
        fields["comparison"]["group_note"] = body.note
    item = {"label": f"Observation {uuid.uuid4().hex[:12]}", "type": "form", "fields": fields,
            "provenance": {"anchor": {"material_id": body.material_id, "document_label": material.get("title", ""),
                                        "page": observation.get("source_page_ref") or "",
                                        "locator": observation.get("source_locator") or ""},
                           "cited_source": None, "method": "manual",
                           "verification": {"status": "not_checked", "detail": "Captured from a saved source observation; transcription and interpretation remain provisional."}}}
    validate_record(tx.meta.get("pack", "linguistics/1"), "form", fields)
    key = tx.add("records", item, note=body.note or "Captured saved source observation")
    return tx.items("records")[key]
