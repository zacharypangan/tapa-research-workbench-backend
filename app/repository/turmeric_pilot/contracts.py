"""Specialist review input. Evidence and record IDs are resolved by the server."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
LocalKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.:-]{0,127}$")]
Year = Annotated[int, Field(strict=True, ge=-10000, le=9999)]
SenseClass = Literal["plant", "processed_product", "other_referent", "unclear"]
ContextKind = Literal["cultivation", "trade", "archaeology"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EditionRef(Contract):
    run_id: Identifier
    edition_id: Identifier


class DateBounds(Contract):
    start_year: Year | None = None
    end_year: Year | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.start_year is not None and self.end_year is not None and self.start_year > self.end_year:
            raise ValueError("Attestation date bounds are reversed")
        return self


class ReviewedGeometry(Contract):
    geometry: dict
    precision: Literal["site", "locality", "island", "region", "documented_route"]
    source: Text
    reviewed_by: Identifier


class ReviewedRecord(Contract):
    evidence_id: Identifier
    assertion_ids: list[Identifier] = Field(min_length=1, max_length=20)
    row_slot: int = Field(default=0, strict=True, ge=0, le=999)
    source_family: LocalKey
    date: DateBounds | None = None
    location: ReviewedGeometry | None = None
    gis_cleared: bool = Field(default=False, strict=True)


class AttestationInput(ReviewedRecord):
    original_form: Identifier
    language_variety: Text | None = None
    sense_class: SenseClass
    sense_description: Text
    use: Text | None = None
    english_gloss: Text | None = None
    referent: Text | None = None
    reported_place: Text | None = None
    place_id: LocalKey | None = None

    @model_validator(mode="after")
    def localizable(self):
        if self.place_id and not self.reported_place:
            raise ValueError("A reconciled island requires its reported place label")
        return self


class ContextInput(ReviewedRecord):
    kind: ContextKind
    label: Text
    place_ids: list[LocalKey] = Field(default_factory=list, max_length=20)
    place_label: Text | None = None
    route_documented: bool = Field(default=False, strict=True)


class EditionInput(Contract):
    reviewed_by: Identifier
    baseline: EditionRef | None = None
    attestations: list[AttestationInput] = Field(max_length=100)
    contexts: list[ContextInput] = Field(max_length=100)
    embedding_allowed: bool = Field(default=False, strict=True)
    synthetic: bool = Field(default=False, strict=True)


class MatchReview(Contract):
    left_id: Identifier
    right_id: Identifier
    label: Literal["same_sense", "related_use", "unclear", "unrelated"]
    reviewed_by: Identifier
    rationale: Text


class Assessment(Contract):
    decision: Literal["supports", "challenges", "unresolved"]
    reviewed_by: Identifier
    rationale: Text
    premise_ids: list[Identifier] = Field(default_factory=list, max_length=100)
