"""Specialist review input. Evidence and record IDs are resolved by the server."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
LocalKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.:-]{0,127}$")]
RESERVED_SET_KEY = "unassigned"  # the analysis groups records without a set under this name


def _not_reserved(value: str) -> str:
    if value == RESERVED_SET_KEY:
        raise ValueError(f"'{RESERVED_SET_KEY}' is reserved for records without an etymological set")
    return value


SetKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$"), AfterValidator(_not_reserved)]
Year = Annotated[int, Field(strict=True, ge=-10000, le=9999)]
SenseClass = Literal["plant", "processed_product", "other_referent", "unclear"]
ContextKind = Literal["cultivation", "trade", "archaeology"]
VerificationStatus = Literal["not_checked", "confirmed", "differs", "not_found"]
PlaceRole = Literal["cultivation", "trade_origin", "trade_destination", "trade_unspecified", "archaeology"]
# Matches the ingest row limit so a fully transcribed table fits one edition.
MAX_EDITION_RECORDS = 500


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
    # language_point: a language's representative point; never presented as an island.
    precision: Literal["site", "locality", "island", "region", "documented_route", "language_point"]
    source: Text
    reviewed_by: Identifier


class Verification(Contract):
    """A check of a second-hand citation against the source it cites."""

    status: VerificationStatus = "not_checked"
    reference: LocalKey | None = None
    checked_by: Identifier | None = None
    locator: Text | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def documented(self):
        if self.status != "not_checked" and not (self.checked_by and self.reference):
            raise ValueError("A verification result requires checked_by and the reference checked")
        if self.status == "differs" and not self.note:
            raise ValueError("A verification that differs requires a note")
        return self


class SourcedRecord(Contract):
    evidence_id: Identifier
    assertion_ids: list[Identifier] = Field(min_length=1, max_length=20)
    row_slot: int = Field(default=0, strict=True, ge=0, le=999)
    source_family: LocalKey
    cited_references: list[LocalKey] = Field(default_factory=list, max_length=10)


class ReviewedRecord(SourcedRecord):
    date: DateBounds | None = None
    location: ReviewedGeometry | None = None
    gis_cleared: bool = Field(default=False, strict=True)
    verification: Verification | None = None

    @model_validator(mode="after")
    def verified_reference(self):
        if self.verification and self.verification.reference and self.verification.reference not in self.cited_references:
            raise ValueError("A verification reference must be one of the record's cited_references")
        return self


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
    etymological_set: SetKey | None = None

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
    # Trade only: which listed places the source documents as origin or
    # destination. Places in neither list keep an unspecified trade role.
    origin_place_ids: list[LocalKey] = Field(default_factory=list, max_length=20)
    destination_place_ids: list[LocalKey] = Field(default_factory=list, max_length=20)
    route_documented: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def trade_roles(self):
        origins, destinations = set(self.origin_place_ids), set(self.destination_place_ids)
        if self.kind != "trade" and (origins or destinations):
            raise ValueError("Origin and destination places apply only to trade records")
        if not (origins | destinations) <= set(self.place_ids):
            raise ValueError("Trade origins and destinations must also be listed in place_ids")
        if origins & destinations:
            raise ValueError("A place cannot be both the documented origin and destination of one trade record")
        if self.route_documented and not (origins and destinations):
            raise ValueError("A documented route requires at least one origin and one destination place")
        return self


class ReconstructionInput(SourcedRecord):
    """A scholar's proposed proto-form; bound like an attestation but never dated, placed or mapped."""

    original_form: Identifier
    proto_language: Text
    gloss: Text
    etymological_set: SetKey | None = None


class SetInput(Contract):
    key: SetKey
    label: Text
    assigned_by: Text
    note: Text | None = None


class ReferenceInput(Contract):
    key: LocalKey
    citation: Text
    fieldwork: DateBounds | None = None  # observation period, never the publication year
    note: Text | None = None


class PlaceInput(Contract):
    key: LocalKey
    name: Text
    kind: Literal["island", "island_group", "settlement", "language_area", "region"]
    island_type: Literal["high_island", "atoll", "raised_coral", "mixed", "unknown"] = "unknown"
    island_type_source: Text | None = None
    location: ReviewedGeometry | None = None
    glottocode: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]{4}[0-9]{4}$")] | None = None
    geonames_id: int | None = Field(default=None, strict=True, ge=1)
    match_status: Literal["proposed", "reviewed"] = "proposed"
    reviewed_by: Identifier | None = None

    @model_validator(mode="after")
    def sourced(self):
        if self.island_type != "unknown" and not self.island_type_source:
            raise ValueError("A declared island type requires island_type_source")
        if self.match_status == "reviewed" and not self.reviewed_by:
            raise ValueError("A reviewed place match requires reviewed_by")
        if self.location and (self.location.precision == "documented_route"
                              or self.location.geometry.get("type") in {"LineString", "MultiLineString"}):
            raise ValueError("A place location cannot be a line or a documented route")
        return self


class CoverageInput(Contract):
    reference: LocalKey
    place_id: LocalKey
    sense_class: Literal["plant", "processed_product"]
    status: Literal["form_recorded", "asked_none_recorded", "not_covered", "unknown"]
    checked_by: Identifier
    locator: Text | None = None
    note: Text | None = None


class TensionRule(Contract):
    """A pattern the study lead agrees would challenge the stated hypothesis."""

    sense_class: SenseClass
    place_role: PlaceRole
    note: Text
    etymological_set: SetKey | None = None  # when set, applies only to attestations in that set


class SetClaim(Contract):
    etymological_set: SetKey
    expected_sense: SenseClass
    note: Text


class ExtentClaim(Contract):
    """The narrow set occurs at fewer places than the wide set and inside its extent."""

    narrow_set: SetKey
    wide_set: SetKey
    note: Text

    @model_validator(mode="after")
    def distinct(self):
        if self.narrow_set == self.wide_set:
            raise ValueError("An extent claim compares two different sets")
        return self


class Hypothesis(Contract):
    """The study's predictions, recorded explicitly and sealed with the edition."""

    statement: Text
    agreed_by: Identifier
    tension_rules: list[TensionRule] = Field(default_factory=list, max_length=20)
    set_claims: list[SetClaim] = Field(default_factory=list, max_length=20)
    extent_claims: list[ExtentClaim] = Field(default_factory=list, max_length=20)


def check_references(*, attestations, contexts, reconstructions, hypothesis, sets, references, places, coverage):
    """Reject undeclared registry keys. Records and registries are plain dicts."""
    set_keys = {row["key"] for row in sets}
    reference_keys = {row["key"] for row in references}
    place_keys = {row["key"] for row in places}
    used_sets = {row.get("etymological_set") for row in [*attestations, *reconstructions]}
    if hypothesis:
        used_sets |= {rule.get("etymological_set") for rule in hypothesis.get("tension_rules") or []}
        used_sets |= {claim["etymological_set"] for claim in hypothesis.get("set_claims") or []}
        used_sets |= {key for claim in hypothesis.get("extent_claims") or [] for key in (claim["narrow_set"], claim["wide_set"])}
    used_references = {row["reference"] for row in coverage}
    used_places = {row["place_id"] for row in coverage}
    for row in [*attestations, *contexts, *reconstructions]:
        used_references.update(row.get("cited_references") or [])
        used_references.add((row.get("verification") or {}).get("reference"))
        used_places.add(row.get("place_id"))
        for key in ("place_ids", "origin_place_ids", "destination_place_ids"):
            used_places.update(row.get(key) or [])
    if missing := sorted(used_sets - {None} - set_keys):
        raise ValueError(f"Etymological sets must be declared in sets: {', '.join(missing)}")
    if missing := sorted(used_references - {None} - reference_keys):
        raise ValueError(f"Cited references must be declared in references: {', '.join(missing)}")
    if place_keys and (missing := sorted(used_places - {None} - place_keys)):
        raise ValueError(f"Place keys must be declared in places: {', '.join(missing)}")


class EditionInput(Contract):
    reviewed_by: Identifier
    baseline: EditionRef | None = None
    attestations: list[AttestationInput] = Field(max_length=MAX_EDITION_RECORDS)
    contexts: list[ContextInput] = Field(max_length=MAX_EDITION_RECORDS)
    reconstructions: list[ReconstructionInput] = Field(default_factory=list, max_length=200)
    hypothesis: Hypothesis | None = None
    sets: list[SetInput] = Field(default_factory=list, max_length=50)
    references: list[ReferenceInput] = Field(default_factory=list, max_length=200)
    places: list[PlaceInput] = Field(default_factory=list, max_length=500)
    coverage: list[CoverageInput] = Field(default_factory=list, max_length=2000)
    embedding_allowed: bool = Field(default=False, strict=True)
    synthetic: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def registries(self):
        for name in ("sets", "references", "places"):
            keys = [row.key for row in getattr(self, name)]
            if len(set(keys)) != len(keys):
                raise ValueError(f"Keys in {name} must be unique")
        entries = [(row.reference, row.place_id, row.sense_class) for row in self.coverage]
        if len(set(entries)) != len(entries):
            raise ValueError("Coverage entries must be unique per reference, place_id and sense_class")
        dump = self.model_dump(include={"attestations", "contexts", "reconstructions", "hypothesis",
                                        "sets", "references", "places", "coverage"})
        check_references(**dump)
        return self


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
