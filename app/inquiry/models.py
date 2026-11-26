"""Entities of contract research-inquiry/1. Pydantic models validate API input and stored records."""
from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

InquiryType = Literal["replicate", "question", "explore"]
Visibility = Literal["private", "link", "public"]
ReviewStatus = Literal["draft", "owner_reviewed", "author_confirmed", "rejected"]
LinkRole = Literal["data", "key_example", "premise", "caveat", "counterpoint", "figure", "check", "route", "shift", "location"]
Method = Literal["as_printed", "text_layer_match", "read_from_image", "model_proposal", "source_checked", "manual", "imported"]
VerificationStatus = Literal["matched", "mismatch", "not_checked", "read_by_eye"]

# Allowed review transitions; "rejected" is reachable from any status (with a note).
TRANSITIONS: dict[str, set[str]] = {
    "draft": {"owner_reviewed", "rejected"},
    "owner_reviewed": {"author_confirmed", "draft", "rejected"},
    "author_confirmed": {"owner_reviewed", "rejected"},
    "rejected": {"draft"},
}
# The pilot's register used this status string; the explorer still shows it.
LEGACY_STATUS = {"draft": "draft_awaiting_review", "owner_reviewed": "owner_reviewed",
                 "author_confirmed": "author_confirmed", "rejected": "rejected"}

PREFIXES = ("inq", "clm", "req", "rec", "lnk", "src", "chk", "prp", "rel")
ID_PATTERN = re.compile(r"^(%s)_[0-9a-f]{12}$" % "|".join(PREFIXES))
LABEL_PATTERN = re.compile(r"^[^\s/\\][^/\\]{0,119}$")


def new_id(prefix: str) -> str:
    if prefix not in PREFIXES:
        raise ValueError(f"unknown id prefix {prefix}")
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Review(Strict):
    status: ReviewStatus = "draft"
    by: str | None = None
    at: str | None = None
    note: str = ""


def check_transition(current: str, target: str, note: str) -> None:
    if target == current:
        return
    if target not in TRANSITIONS.get(current, set()):
        raise ValueError(f"review status cannot go from {current} to {target}")
    if target == "rejected" and not note.strip():
        raise ValueError("rejecting needs a note")


class Anchor(Strict):
    material_id: str | None = None
    document_label: str = ""
    page: str = ""
    locator: str = ""


class Verification(Strict):
    status: VerificationStatus = "not_checked"
    detail: str = ""


class Provenance(Strict):
    anchor: Anchor | None = None
    cited_source: str | None = None
    method: Method = "manual"
    verification: Verification = Field(default_factory=Verification)


class InquiryCreate(Strict):
    label: str
    title: str = Field(min_length=1, max_length=300)
    type: InquiryType = "replicate"
    question: str = ""
    scope: str = ""
    anchors: list[dict[str, Any]] = Field(default_factory=list)
    pack: str = "linguistics/1"
    reviewers: list[str] = Field(default_factory=lambda: ["owner"])
    visibility: Visibility = "private"
    presentation: dict[str, Any] = Field(default_factory=dict)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,63}", v):
            raise ValueError("inquiry label: 2-64 lowercase letters, digits or hyphens")
        if ID_PATTERN.match(v):
            raise ValueError("inquiry label must not look like an id")
        return v


class InquiryPatch(Strict):
    title: str | None = None
    question: str | None = None
    scope: str | None = None
    anchors: list[dict[str, Any]] | None = None
    reviewers: list[str] | None = None
    visibility: Visibility | None = None
    status: Literal["active", "archived"] | None = None
    presentation: dict[str, Any] | None = None


class ClaimIn(Strict):
    label: str
    statement: str = Field(min_length=1)
    section: str = ""
    origin: dict[str, Any] = Field(default_factory=lambda: {"kind": "paper"})
    reasoning: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)
    competes_with: list[str] = Field(default_factory=list)
    evidence_summary: str = ""
    cited_sources: str = ""
    figure_to_rebuild: str = ""

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not LABEL_PATTERN.match(v):
            raise ValueError("bad label")
        return v


class ClaimPatch(Strict):
    statement: str | None = None
    section: str | None = None
    reasoning: list[str] | None = None
    depends_on: list[str] | None = None
    competes_with: list[str] | None = None
    evidence_summary: str | None = None
    cited_sources: str | None = None
    figure_to_rebuild: str | None = None


class RecordIn(Strict):
    label: str
    type: str
    fields: dict[str, Any]
    provenance: Provenance = Field(default_factory=Provenance)

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not LABEL_PATTERN.match(v):
            raise ValueError("bad label")
        return v


class RecordPatch(Strict):
    fields: dict[str, Any] | None = None
    provenance: Provenance | None = None


class LinkIn(Strict):
    claim: str                     # claim id or label
    target_kind: Literal["record", "check_run", "requirement"] = "record"
    target: str                    # id or label (records: "<type>:<label>" or id)
    role: LinkRole = "data"
    note: str = ""


class RequirementIn(Strict):
    claim: str
    description: str = Field(min_length=1)
    record_types: list[str] = Field(default_factory=list)
    status: Literal["missing", "proposed", "gathered", "verified", "reviewed"] = "missing"
    notes: str = ""


class RequirementPatch(Strict):
    description: str | None = None
    record_types: list[str] | None = None
    status: Literal["missing", "proposed", "gathered", "verified", "reviewed"] | None = None
    notes: str | None = None


class ReviewItem(Strict):
    collection: Literal["claims", "records", "links", "check_runs", "requirements", "source_checks"]
    target: str
    status: ReviewStatus
    note: str = ""


class ReviewBatch(Strict):
    items: list[ReviewItem] = Field(min_length=1, max_length=500)


SourceKind = Literal["cited_reference", "database", "web"]
Verdict = Literal["supports", "differs", "not_found", "not_checked"]


class SourceRef(Strict):
    kind: SourceKind = "cited_reference"
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(default="", max_length=1000)
    accessed_at: str | None = None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("url must start with http:// or https://")
        return v


class SourceCheckIn(Strict):
    """Save a source check. With `adapter`, the server repeats the (cached) lookup and takes the URL, date and
    found value from it; `candidate_id` empty means the database had nothing. Without `adapter` it is a
    manual check and needs `source` and `verdict`."""
    record: str
    adapter: str | None = None
    candidate_id: str | None = None
    query: dict[str, str] = Field(default_factory=dict)
    source: SourceRef | None = None
    found_value: str = Field(default="", max_length=500)
    verdict: Verdict | None = None
    detail: str = Field(default="", max_length=1000)
    snippet: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=1000)


class LookupIn(Strict):
    record: str
    adapter: str = "acd"
    query: dict[str, str] = Field(default_factory=dict)


class ScanIn(Strict):
    record_type: str = "form"
    doc_a: str
    doc_b: str
    key_fields: list[str] = Field(default_factory=lambda: ["language"], min_length=1, max_length=4)
    compare_fields: list[str] = Field(default_factory=lambda: ["form"], min_length=1, max_length=6)
