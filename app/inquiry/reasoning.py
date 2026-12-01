"""Explicit, researcher-authored explanations over source-linked inquiry evidence.

This module records conditional arguments and human assessments. It does not infer
cognacy, regularity, borrowing, botanical identity, or historical chronology.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .models import Review, Strict
from .impact import capture_basis, impact_report
from .store import Transaction, digest, now

Mechanism = Literal["inheritance", "borrowing", "semantic_change", "chance_resemblance",
                    "plant_movement", "product_exchange", "contact", "human_migration", "lexical_replacement", "other"]
EvidenceRole = Literal["observation", "support", "counterevidence", "premise", "caveat"]
LINK_ROLES = {"observation": "data", "support": "key_example", "counterevidence": "counterpoint",
              "premise": "premise", "caveat": "caveat"}
HISTORY_LIMIT = 20


class Observation(Strict):
    record_id: str = Field(min_length=1, max_length=200)
    role: EvidenceRole = "observation"
    note: str = Field(default="", max_length=4000)


class Assumption(Strict):
    id: str = Field(min_length=1, max_length=100)
    title: str = Field(default="", max_length=500)
    kind: Literal["language_tree", "correspondence_rules", "chronology", "semantics", "contact", "ecology", "other"] = "other"
    statement: str = Field(default="", max_length=8000)
    source: str = Field(default="", max_length=2000)
    version: str = Field(default="", max_length=500)
    status: Literal["assumed", "contested", "unresolved"] = "unresolved"

    @field_validator("id")
    @classmethod
    def nonblank_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("assumption id must not be blank")
        return value


class Correspondence(Strict):
    id: str = Field(min_length=1, max_length=100)
    record_id: str = Field(min_length=1, max_length=200)
    proto_form: str = Field(default="", max_length=2000)
    rule: str = Field(default="", max_length=4000)
    environment: str = Field(default="", max_length=2000)
    expected: list[str] = Field(default_factory=list, max_length=200)
    observed: list[str] = Field(default_factory=list, max_length=200)
    comparative_examples: str = Field(default="", max_length=8000)
    source: str = Field(default="", max_length=2000)
    judgment: Literal["unchecked", "fits_stated_rule", "exception", "ambiguous"] = "unchecked"
    note: str = Field(default="", max_length=4000)

    @field_validator("id")
    @classmethod
    def nonblank_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("correspondence id must not be blank")
        return value

    @field_validator("expected", "observed")
    @classmethod
    def tokens(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 100 for value in values):
            raise ValueError("aligned segments must contain 1–100 characters")
        return values  # Preserve the researcher's Unicode and segmentation exactly.

    @model_validator(mode="after")
    def aligned_columns(self):
        if self.expected and self.observed and len(self.expected) != len(self.observed):
            raise ValueError("expected and observed alignments need equal column counts; use an explicit gap token")
        return self


class AnalysisInput(Strict):
    question: str = Field(default="", max_length=4000)
    mechanisms: list[Mechanism] = Field(default_factory=list, max_length=10)
    observations: list[Observation] = Field(default_factory=list, max_length=500)
    assumptions: list[Assumption] = Field(default_factory=list, max_length=100)
    correspondences: list[Correspondence] = Field(default_factory=list, max_length=500)
    conditional_conclusion: str = Field(default="", max_length=12000)
    assessment: Literal["unresolved", "tentatively_preferred", "withheld"] = "unresolved"
    unresolved_questions: list[str] = Field(default_factory=list, max_length=100)
    discriminating_evidence: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("unresolved_questions", "discriminating_evidence")
    @classmethod
    def bounded_lines(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 4000 for value in values):
            raise ValueError("question/evidence entries must contain 1–4000 characters")
        return values

    @model_validator(mode="after")
    def unique_ids(self):
        for name in ("assumptions", "correspondences"):
            ids = [item.id for item in getattr(self, name)]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{name} ids must be unique")
        if len(self.mechanisms) != len(set(self.mechanisms)):
            raise ValueError("mechanisms must be unique")
        return self


class ReasoningIn(Strict):
    statement: str = Field(min_length=1, max_length=20000)
    analysis: AnalysisInput
    competes_with: list[str] = Field(default_factory=list, max_length=100)
    depends_on: list[str] = Field(default_factory=list, max_length=100)
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("statement", "note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("statement and revision note must not be blank")
        return value

    @field_validator("competes_with", "depends_on")
    @classmethod
    def references(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 200 for value in values):
            raise ValueError("claim references must contain 1–200 characters")
        if len(values) != len(set(values)):
            raise ValueError("claim references must be unique")
        return values


class ReasoningReviewIn(Strict):
    dimension: Literal["grouping", "interpretation"]
    status: Literal["reviewed", "needs_revision"]
    note: str = Field(min_length=1, max_length=4000)
    by: str = Field(default="", max_length=200)

    @field_validator("note")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("review needs a nonblank note")
        return value


def _record_digest(record: dict) -> str:
    return digest({"fields": record.get("fields", {}), "provenance": record.get("provenance", {})})


def changed_inputs(claim: dict, records: dict[str, dict]) -> list[str]:
    analysis = claim.get("analysis") or {}
    if not analysis:
        return []
    expected = analysis.get("input_digests") or {}
    ids = list(dict.fromkeys(item["record_id"] for item in analysis.get("observations", [])))
    return [record_id for record_id in ids if record_id not in records
            or expected.get(record_id) != _record_digest(records[record_id])]


input_changes = changed_inputs


def _claim_view(claim: dict, records: dict[str, dict]) -> dict:
    return {**deepcopy(claim), "analysis_inputs_changed": changed_inputs(claim, records)}


def reasoning_view(tx: Transaction) -> dict:
    records = tx.items("records")
    claims = sorted(tx.items("claims").values(), key=lambda c: (c.get("order", 0), c["label"]))
    impacts = {item["claim_id"]: item for item in impact_report(tx)["items"]}
    return {"revision": tx.meta["revision"], "claims": [{**_claim_view(claim, records), "analysis_impact": impacts[claim["id"]]} for claim in claims],
            "records": list(records.values()), "links": list(tx.items("links").values()),
            "source_checks": list(tx.items("source_checks").values())}


def _references(tx: Transaction, references: list[str], current: str | None) -> list[str]:
    ids = [tx.resolve("claims", reference) for reference in references]
    if current in ids:
        raise ValueError("an explanation cannot refer to itself as a rival or premise")
    if len(ids) != len(set(ids)):
        raise ValueError("claim references must resolve to distinct claims")
    return ids


def _analysis(tx: Transaction, supplied: AnalysisInput) -> dict:
    analysis = supplied.model_dump()
    selected: set[str] = set()
    seen: set[tuple[str, str]] = set()
    for observation in analysis["observations"]:
        record_id = tx.resolve("records", observation["record_id"])
        key = (record_id, observation["role"])
        if key in seen:
            raise ValueError("each observation/role pair must be distinct")
        seen.add(key)
        observation["record_id"] = record_id
        selected.add(record_id)
    records = tx.items("records")
    for row in analysis["correspondences"]:
        record_id = tx.resolve("records", row["record_id"])
        if record_id not in selected or records[record_id]["type"] != "form":
            raise ValueError("a correspondence must reference a form selected among the observations")
        row["record_id"] = record_id
    analysis["input_digests"] = {record_id: _record_digest(records[record_id]) for record_id in sorted(selected)}
    return analysis


def _empty_review() -> dict:
    return {"status": "unreviewed", "by": None, "at": None, "note": ""}


def _next_reviews(previous: dict) -> dict:
    result = {}
    for dimension in ("grouping", "interpretation"):
        review = deepcopy((previous.get("reviews") or {}).get(dimension) or _empty_review())
        if review["status"] == "reviewed":
            review = {"status": "needs_revision", "by": None, "at": now(),
                      "note": "Automatically reopened after explanation or input changes. The previous review is preserved in the analysis history."}
        result[dimension] = review
    return result


def _sync_links(tx: Transaction, claim_id: str, observations: list[dict]) -> None:
    links = tx.items("links")
    wanted = {(row["record_id"], LINK_ROLES[row["role"]]): row["note"] for row in observations}
    existing = [link for link in links.values() if link["claim_id"] == claim_id and link["target_kind"] == "record"]
    unowned = {(link["target_id"], link["role"]) for link in existing if not link.get("reasoning_managed")}
    managed = {(link["target_id"], link["role"]): link for link in existing if link.get("reasoning_managed")}
    membership_changed = False
    for pair, link in managed.items():
        if pair not in wanted or pair in unowned:
            tx.delete("links", link["id"], note="Removed explanation-managed association")
            membership_changed = True
    order = 1 + max((link.get("order", 0) for link in links.values() if link["claim_id"] == claim_id), default=-1)
    for pair, note in wanted.items():
        if pair in unowned:
            continue  # An existing research link is not ours to rewrite or remove.
        link = managed.get(pair)
        if link:
            if link.get("note", "") != note:
                tx.update("links", link["id"], {"note": note, "review": Review().model_dump()}, note="Revised explanation evidence note")
            continue
        tx.add("links", {"claim_id": claim_id, "target_kind": "record", "target_id": pair[0], "role": pair[1],
                         "note": note, "order": order, "reasoning_managed": True}, note="Linked explanation observation")
        membership_changed = True
        order += 1
    if membership_changed:
        for run in list(tx.items("check_runs").values()):
            if run.get("claim_id") == claim_id and not run.get("stale"):
                tx.update("check_runs", run["id"], {"stale": True}, note="Explanation evidence membership or role changed")


def _check_dependency_cycle(tx: Transaction, current_id: str | None, dependencies: list[str]) -> None:
    if current_id is None:
        return
    claims = tx.items("claims")
    visited: set[str] = set()

    def visit(claim_id: str) -> None:
        if claim_id == current_id:
            raise ValueError("explanation dependencies must not form a cycle")
        if claim_id in visited:
            return
        visited.add(claim_id)
        for reference in claims.get(claim_id, {}).get("depends_on", []):
            # Existing imported packages may keep labels instead of IDs.
            child = reference if reference in claims else next((key for key, claim in claims.items() if claim["label"] == reference), None)
            if child:
                visit(child)

    for dependency in dependencies:
        visit(dependency)


def save_reasoning(tx: Transaction, body: ReasoningIn, reference: str | None = None) -> dict:
    current_id = tx.resolve("claims", reference) if reference is not None else None
    previous_claim = tx.items("claims")[current_id] if current_id else None
    rivals = _references(tx, body.competes_with, current_id)
    dependencies = _references(tx, body.depends_on, current_id)
    _check_dependency_cycle(tx, current_id, dependencies)
    analysis = _analysis(tx, body.analysis)
    analysis["dependency_basis"] = capture_basis(tx, analysis["observations"], dependencies, current_id)
    previous = (previous_claim or {}).get("analysis") or {}
    # Comparisons exclude server-owned review/version fields; data changes also
    # matter, so explicitly saving after a revised reading acknowledges new inputs.
    old_content = {key: previous.get(key) for key in analysis}
    if (previous_claim and old_content == analysis and previous_claim["statement"] == body.statement
            and previous_claim.get("competes_with", []) == rivals and previous_claim.get("depends_on", []) == dependencies):
        return _claim_view(previous_claim, tx.items("records"))
    analysis["version"] = int(previous.get("version", 0)) + 1
    analysis["reviews"] = _next_reviews(previous)
    analysis["updated_by"] = body.by or tx.actor
    analysis["updated_at"] = now()
    analysis["revision_note"] = body.note
    history = deepcopy((previous_claim or {}).get("analysis_history") or [])
    if previous_claim:
        history.append({"at": now(), "by": body.by or tx.actor, "note": body.note,
                        "statement": previous_claim["statement"], "competes_with": previous_claim.get("competes_with", []),
                        "depends_on": previous_claim.get("depends_on", []), "review": deepcopy(previous_claim.get("review")),
                        "analysis": deepcopy(previous)})
    if current_id:
        updates = {"statement": body.statement, "analysis": analysis, "analysis_history": history[-HISTORY_LIMIT:],
                   "competes_with": rivals, "depends_on": dependencies,
                   "review": Review(note="Explanation revised; prior review does not cover these changes.").model_dump()}
        claim = tx.update("claims", current_id, updates, note=body.note)
    else:
        labels = {claim["label"] for claim in tx.items("claims").values()}
        number = 1
        while f"Explanation {number}" in labels:
            number += 1
        order = 1 + max((claim.get("order", 0) for claim in tx.items("claims").values()), default=-1)
        current_id = tx.add("claims", {"label": f"Explanation {number}", "statement": body.statement,
                                       "origin": {"kind": "hypothesis"}, "reasoning": ["hypothesis"],
                                       "section": "", "depends_on": dependencies, "competes_with": rivals,
                                       "analysis": analysis, "analysis_history": [], "order": order}, note=body.note)
        claim = tx.items("claims")[current_id]
    _sync_links(tx, current_id, analysis["observations"])
    final_basis = capture_basis(tx, analysis["observations"], dependencies, current_id)
    if analysis["dependency_basis"] != final_basis:
        analysis["dependency_basis"] = final_basis
        claim = tx.update("claims", current_id, {"analysis": analysis}, note="Captured synchronized dependency baseline")
    return _claim_view(claim, tx.items("records"))


def review_reasoning(tx: Transaction, reference: str, body: ReasoningReviewIn) -> dict:
    claim_id = tx.resolve("claims", reference)
    claim = tx.items("claims")[claim_id]
    if not claim.get("analysis"):
        raise ValueError("save an explicit explanation before reviewing its reasoning")
    if changed_inputs(claim, tx.items("records")):
        raise ValueError("source readings changed; reconsider and save the explanation before reviewing it")
    impact = next(item for item in impact_report(tx)["items"] if item["claim_id"] == claim_id)
    if impact["status"] != "current":
        raise ValueError("explanation dependencies need reconsideration; save a reasoned version before reviewing it")
    analysis = deepcopy(claim["analysis"])
    reviews = deepcopy(analysis.get("reviews") or {"grouping": _empty_review(), "interpretation": _empty_review()})
    reviews[body.dimension] = {"status": body.status, "by": body.by or tx.actor, "at": now(), "note": body.note}
    analysis["reviews"] = reviews
    updated = tx.update("claims", claim_id, {"analysis": analysis}, note=f"{body.dimension} review: {body.note}")
    return _claim_view(updated, tx.items("records"))
