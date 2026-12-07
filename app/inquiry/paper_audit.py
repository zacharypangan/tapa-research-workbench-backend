"""Build a draft claim-by-claim audit inquiry for one paper from a package folder.

The package (e.g. docs/turmeric/k2010-audit) holds the sentence inventory (claims.csv), the
verdicts, source extracts, references, figures, tables, discrepancies, the trace and computed
checks. This module only copies that package into a new inquiry through the store and the
reasoning code: it reads no paper text, makes no network request, accepts nothing and makes no
release. Every item starts as a draft; an existing label is refused before anything is written.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from .models import InquiryCreate, Provenance
from .packs import validate_record
from .reasoning import AnalysisInput, Assumption, Observation, ReasoningIn, save_reasoning
from .store import InquiryStore

VERDICTS = {
    "supported_held": "Supported by a held source",
    "supported_external": "Supported by an open database or publication",
    "supported_paper_data": "Supported by the paper's own data (computed check)",
    "partly_supported": "Partly supported",
    "follows_if": "Follows on a stated condition",
    "leap": "Goes beyond the evidence (leap)",
    "differs": "A source or the paper itself says otherwise",
    "not_checkable": "Not checkable with what we hold",
    "author_speculation": "Marked as speculation by the author",
    "framing": "Framing; nothing to check",
}
DIRECT = {"supported_held", "supported_external", "supported_paper_data"}
# Trace roles -> reasoning observation roles (which reasoning maps to link roles).
OBSERVATION_ROLE = {"support": "support", "counter": "counterevidence", "caveat": "caveat",
                    "data": "observation", "not_found": "caveat"}
FILES = ("paper.json", "claims.csv", "verdicts.csv", "source_extracts.csv", "references.csv", "figures.csv",
         "tables.csv", "discrepancies.csv", "trace.csv", "checks.json")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _split(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split(";") if part.strip()]


def load_package(package: Path) -> dict[str, Any]:
    """Read and validate the package; raise ValueError before any inquiry exists."""
    package = Path(package)
    missing = [name for name in FILES if not (package / name).exists()]
    if missing:
        raise ValueError("audit package is missing " + ", ".join(missing))
    data: dict[str, Any] = {name.split(".")[0]: _rows(package / name) for name in FILES if name.endswith(".csv")}
    data["paper"] = json.loads((package / "paper.json").read_text(encoding="utf-8"))
    data["checks"] = json.loads((package / "checks.json").read_text(encoding="utf-8"))["checks"]
    data["findings_dir"] = (package / data["paper"].get("findings_package", "../findings")).resolve()
    data["sha256"] = hashlib.sha256(b"".join((package / name).read_bytes() for name in FILES)).hexdigest()

    claim_ids = [c["id"] for c in data["claims"]]
    verdicts = {v["item_id"]: v for v in data["verdicts"]}
    if len(set(claim_ids)) != len(claim_ids):
        raise ValueError("claims.csv has duplicate ids")
    if set(verdicts) != set(claim_ids):
        raise ValueError("verdicts.csv must cover exactly the items of claims.csv")
    for row in data["verdicts"] + data["figures"] + data["tables"]:
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"unknown verdict {row['verdict']} for {row['item_id']}")
    for row in data["source_extracts"]:
        if len(row["excerpt"]) > 300:
            raise ValueError(f"excerpt {row['extract_id']} is longer than 300 characters")
    return data


def _package_records(findings: Path) -> dict[str, dict[str, Any]]:
    """Existing findings-package records that the audit cites by id (DX, CF, FC, K10-T*, K10-P-*)."""
    out: dict[str, dict[str, Any]] = {}
    for row in _rows(findings / "k2010" / "discrepancies.csv"):
        out[row["disc_id"]] = {"type": "discrepancy", "fields": {**row, "item": row["item"]},
                               "where": "findings/k2010/discrepancies.csv"}
    for row in _rows(findings / "context_facts.csv"):
        out[row["fact_id"]] = {"type": "fact", "fields": {**row, "text": row["statement"]},
                               "where": "findings/context_facts.csv"}
    for row in _rows(findings / "figure_checks" / "differences.csv"):
        out[row["diff_id"]] = {"type": "discrepancy", "fields": {**row, "item": row["item"]},
                               "where": "findings/figure_checks/differences.csv"}
    for row in _rows(findings / "k2010" / "forms.csv"):
        out[row["ID"]] = {"type": "form", "fields": {**row, "language": row["Language_Printed"], "form": row["Form"]},
                          "where": "findings/k2010/forms.csv"}
    for row in _rows(findings / "k2010" / "protoforms.csv"):
        out[row["ID"]] = {"type": "reconstruction", "fields": {**row, "form": row["Form"]},
                          "where": "findings/k2010/protoforms.csv"}
    return out


def _extract_record(row: dict[str, str]) -> dict[str, Any]:
    summary = row["excerpt"].startswith("[summary]")
    fields = {"text": row["excerpt"], "gloss": row["gloss"], "source": row["source"], "page": row["page"],
              "how_read": row["how_read"], "kind": "source_summary" if summary else "source_extract",
              "default_relation": row["default_relation"], "url": row["url"], "retrieved": row["retrieved"]}
    if row["how_read"] == "page_image":
        method, status, detail = "read_from_image", "read_by_eye", "Read from the rendered page image."
    elif row["how_read"] == "web":
        method, status = "source_checked", "matched" if not summary else "not_checked"
        detail = f"Open database or publication read on {row['retrieved']}; only a short snippet is kept."
    else:
        method, status = "source_checked", "not_checked" if summary else "matched"
        detail = ("Our summary of the passage." if summary
                  else "Excerpt copied from the Library text layer (OCR normalised where marked).")
    provenance = Provenance(
        anchor={"material_id": row["hosted_material_id"] or None, "document_label": row["source"],
                "page": row["page"], "locator": row["extract_id"]},
        cited_source=row["url"] or row["source"], method=method,
        verification={"status": status, "detail": detail}).model_dump()
    return {"label": row["extract_id"], "type": "fact" if summary else "quotation", "fields": fields,
            "provenance": provenance}


def _premises_first(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order items so each premise's analysis is saved before the claims that rest on it.

    A dependent's analysis records a baseline of its premises; saving a premise afterwards would
    mark the dependent as needing reconsideration although nothing was revised.
    """
    by_id = {item["id"]: item for item in items}
    done: set[str] = set()
    active: set[str] = set()
    ordered: list[dict[str, Any]] = []

    def visit(item_id: str) -> None:
        if item_id in done:
            return
        if item_id in active:
            raise ValueError(f"premises form a cycle at {item_id}")
        active.add(item_id)
        for dep in by_id[item_id]["rests_on"]:
            visit(dep)
        active.discard(item_id)
        done.add(item_id)
        ordered.append(by_id[item_id])

    for item in items:
        visit(item["id"])
    return ordered


def _summary(verdict: dict[str, str]) -> str:
    text = f"Verdict: {VERDICTS[verdict['verdict']]}. {verdict['reason']}"
    if verdict.get("missing_step"):
        text += f" Missing: {verdict['missing_step']}"
    if verdict.get("would_settle"):
        text += f" Would settle it: {verdict['would_settle']}"
    return text


def build_paper_audit(store: InquiryStore, package: Path, *, label: str | None = None,
                      actor: str = "cli-audit-paper") -> dict[str, Any]:
    data = load_package(Path(package))
    paper = data["paper"]
    label = label or paper["inquiry_label"]
    meta = InquiryCreate(label=label, title=paper["inquiry_title"], type="replicate", question=paper["question"],
                         scope=paper["scope"], visibility="private").model_dump()
    package_records = _package_records(data["findings_dir"])
    record_specs: dict[str, dict[str, Any]] = {}
    for row in data["source_extracts"]:
        record_specs[row["extract_id"]] = _extract_record(row)
    for check in data["checks"]:
        record_specs["check:" + check["id"]] = {
            "label": "check-" + check["id"], "type": "fact",
            "fields": {"text": check["what"], "kind": "computed_check", "result": check["result"],
                       "note": check.get("note", ""), "bears_on": check["bears_on"]},
            "provenance": Provenance(method="manual", anchor={"document_label": "checks.json", "locator": check["id"]},
                                     verification={"status": "not_checked",
                                                   "detail": "Computed by checks.py from the findings package."}).model_dump()}
    for row in data["discrepancies"]:
        record_specs[row["disc_id"]] = {
            "label": row["disc_id"], "type": "discrepancy",
            "fields": {**row, "item": row["what"]},
            "provenance": Provenance(method="manual", anchor={"document_label": paper["short"], "locator": row["item_id"]}).model_dump()}
    for row in data["references"]:
        record_specs["ref:" + row["ref_id"]] = {
            "label": "ref-" + row["ref_id"], "type": "fact",
            "fields": {"text": row["citation"], "kind": "reference", "holding": row["holding"],
                       "in_reference_list": row["in_reference_list"], "note": row["note"]},
            "provenance": Provenance(method="manual", cited_source=row["citation"],
                                     anchor={"material_id": row["hosted_material_id"] or None,
                                             "document_label": row["citation"]}).model_dump()}

    items: list[dict[str, Any]] = []   # claims, figures and tables in presentation order
    verdicts = {v["item_id"]: v for v in data["verdicts"]}
    for row in data["claims"]:
        items.append({"id": row["id"], "statement": row["statement"], "section": row["section"], "page": row["page"],
                      "kind": row["kind"], "locator": row["starts_with"], "rests_on": _split(row["rests_on"]),
                      "cited": row["cited_sources"], "note": row["note"], "verdict": verdicts[row["id"]]})
    for collection, section in (("figures", "Figures"), ("tables", "Tables")):
        for row in data[collection]:
            shows = row.get("shows") or f"{row.get('rows', '?')} rows"
            items.append({"id": row["item_id"], "statement": f"{row['caption']} ({shows})", "section": section,
                          "page": row["page"], "kind": collection[:-1], "locator": row["caption"], "rests_on": [],
                          "cited": row["source_given"], "note": "",
                          "verdict": {"verdict": row["verdict"], "reason": row["reason"], "evidence": row["evidence"],
                                      "missing_step": "", "would_settle": ""}})
    item_ids = {item["id"] for item in items}
    cited_by: dict[str, list[str]] = {}
    for row in data["references"]:
        for item in _split(row["cited_by"]):
            cited_by.setdefault(item, []).append("ref:" + row["ref_id"])
    for item in items:
        evidence = []
        for entry in _split(item["verdict"]["evidence"]):
            target, role = entry.rsplit(":", 1)
            if target not in item_ids and target not in record_specs and target not in package_records:
                raise ValueError(f"{item['id']}: evidence {target} does not resolve")
            evidence.append((target, role))
        item["evidence"] = evidence
        for dep in item["rests_on"]:
            if dep not in item_ids:
                raise ValueError(f"{item['id']}: rests on unknown item {dep}")

    sections, seen = [], set()
    for item in items:
        if item["section"] not in seen:
            seen.add(item["section"])
            sections.append({"id": item["section"], "title": item["section"], "document": paper["short"]})

    created = store.create({**meta, "presentation": {"notice": paper["notice"], "documents": {paper["short"]: paper["citation"]},
                                                     "sections": sections},
                            "source_package": {"path": str(package), "sha256": data["sha256"]},
                            "audit": {"version": 1, "paper": paper["short"], "verdict_scale": VERDICTS,
                                      "review_policy": "all draft; verdicts are proposals for the owner"}}, actor=actor)
    ref = created["inquiry_id"]
    counts = {"claims": 0, "records": 0, "links": 0, "analyses": 0}
    with store.transaction(ref, actor) as tx:
        record_ids: dict[str, str] = {}

        def record(key: str) -> str:
            if key not in record_ids:
                spec = record_specs.get(key)
                if spec is None:
                    pkg = package_records[key]
                    spec = {"label": key, "type": pkg["type"], "fields": pkg["fields"],
                            "provenance": Provenance(method="imported", anchor={"document_label": pkg["where"], "locator": key}).model_dump()}
                validate_record(meta["pack"], spec["type"], spec["fields"])
                record_ids[key] = tx.add("records", spec)
                counts["records"] += 1
            return record_ids[key]

        claim_ids: dict[str, str] = {}
        for order, item in enumerate(items):
            v = item["verdict"]
            claim_ids[item["id"]] = tx.add("claims", {
                "label": item["id"], "statement": item["statement"], "section": item["section"], "order": order,
                "origin": {"kind": "paper", "anchor": {"document_label": paper["short"], "page": str(item["page"]),
                                                       "locator": item["locator"]}},
                "reasoning": [item["kind"]], "depends_on": [], "competes_with": [],
                "evidence_summary": _summary(v), "cited_sources": item["cited"], "figure_to_rebuild": "",
                "audit": {"verdict": v["verdict"], "verdict_label": VERDICTS[v["verdict"]], "reason": v["reason"],
                          "missing_step": v.get("missing_step", ""), "would_settle": v.get("would_settle", ""),
                          "kind": item["kind"], "note": item["note"],
                          "related_items": [{"item": t, "role": r} for t, r in item["evidence"] if t in item_ids]}})
            counts["claims"] += 1
        for item in _premises_first(items):
            cid = claim_ids[item["id"]]
            depends = list(dict.fromkeys(item["rests_on"]))
            tx.update("claims", cid, {"depends_on": [claim_ids[d] for d in depends]})
            order = 0
            for key in cited_by.get(item["id"], []):
                tx.add("links", {"claim_id": cid, "target_kind": "record", "target_id": record(key), "role": "data",
                                 "order": order, "note": "Cited by the paper for this item."})
                order += 1
                counts["links"] += 1
            v = item["verdict"]
            observations = []
            for target, role in item["evidence"]:
                if target in item_ids:
                    continue
                observations.append(Observation(record_id=record(target), role=OBSERVATION_ROLE[role],
                                                note=("Searched; not found. " if role == "not_found" else "")
                                                + f"Audit evidence ({role}) for {item['id']}."))
            if v["verdict"] == "framing" and not observations:
                continue
            assumptions = []
            if v["verdict"] == "follows_if":
                assumptions.append(Assumption(id="condition", title="Condition stated in the verdict", kind="other",
                                              statement=v["reason"], status="unresolved"))
            analysis = AnalysisInput(
                question=f"Does the evidence support {item['id']} as the paper states it?",
                observations=observations, assumptions=assumptions,
                conditional_conclusion=f"{VERDICTS[v['verdict']]}. {v['reason']}",
                assessment="tentatively_preferred" if v["verdict"] in DIRECT else "unresolved",
                unresolved_questions=[v["missing_step"]] if v.get("missing_step") else [],
                discriminating_evidence=[v["would_settle"]] if v.get("would_settle") else [])
            before = len(tx.items("links"))
            save_reasoning(tx, ReasoningIn(statement=item["statement"], analysis=analysis,
                                           depends_on=[claim_ids[d] for d in depends],
                                           note=f"Audit verdict {v['verdict']} from the package", by=actor), item["id"])
            counts["links"] += len(tx.items("links")) - before
            counts["analyses"] += 1
        # save_reasoning re-sets each claim's review to a fresh draft; keep the audit block it does not touch.
    return {"inquiry": store.get(ref), "counts": counts, "release_created": False}


KINDS = ("statement", "figure", "table")


def paper_layer(anchors: dict[str, Any], labels: set[str], *, material_id: str, file_id: str,
                pdf_sha256: str | None = None) -> dict[str, Any]:
    """Check the highlight boxes written by anchor_paper.py and shape them as presentation.paper.

    The boxes hold page coordinates (fractions of that page, origin top left), each item's kind and
    verdict, and nothing of the paper's text. The PDF stays in the Library; the reader fetches it by
    material and file id. Every boxed item must be an item of the inquiry, and when the stored PDF's
    hash is given it must be the file the boxes were measured on.
    """
    if pdf_sha256 is not None and pdf_sha256 != anchors["pdf_sha256"]:
        raise ValueError("the boxes were measured on a different PDF than the one in the Library")
    pages = int(anchors["page_count"])
    sizes = [[float(w), float(h)] for w, h in anchors["page_sizes"]]
    if len(sizes) != pages:
        raise ValueError("page_sizes must give one size per page")
    items: dict[str, Any] = {}
    for label, item in anchors["items"].items():
        if label not in labels:
            raise ValueError(f"box for {label}, which is not an item of this inquiry")
        if item.get("kind") not in KINDS or item.get("verdict") not in VERDICTS:
            raise ValueError(f"{label}: unknown kind or verdict")
        rects = []
        for rect in item.get("rects") or []:
            page, x0, y0, x1, y1 = rect
            if not (isinstance(page, int) and 1 <= page <= pages and 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError(f"{label}: box {rect} is not on a page")
            rects.append([page, round(float(x0), 4), round(float(y0), 4), round(float(x1), 4), round(float(y1), 4)])
        if not rects:
            raise ValueError(f"{label}: no box")
        items[label] = {"kind": item["kind"], "verdict": item["verdict"], "rects": rects}
    return {"document": anchors.get("document", ""), "material_id": material_id, "file_id": file_id,
            "sha256": anchors["pdf_sha256"], "page_count": pages, "page_sizes": sizes,
            "coordinates": "fractions of page width and height, origin top left",
            "items": items, "unplaced": sorted(labels - set(items))}


def attach_paper(store: InquiryStore, ref: str, anchors: dict[str, Any], *, material_id: str, file_id: str,
                 pdf_sha256: str | None = None, actor: str = "cli-attach-paper") -> dict[str, Any]:
    """Put the paper and its highlight boxes into the inquiry's presentation; touches nothing else.

    A later edition then carries them as view["paper"]; editions already saved are unchanged.
    """
    meta = store.get(ref)
    labels = {c["label"] for c in store.items(ref, "claims").values()}
    paper = paper_layer(anchors, labels, material_id=material_id, file_id=file_id, pdf_sha256=pdf_sha256)
    with store.transaction(ref, actor, meta.get("revision")) as tx:
        presentation = dict(tx.meta.get("presentation", {}))
        presentation["paper"] = paper
        tx.set_meta({"presentation": presentation})
    return {"inquiry": store.get(ref), "placed": len(paper["items"]), "unplaced": paper["unplaced"]}
