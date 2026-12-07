"""Build the explorer view (findings bundle v2) of an inquiry.

v2 is the static `findings_bundle.json` v1 that the Findings page read, plus `review` on every claim and
evidence item, the inquiry metadata and the release metadata. Records keep exactly the fields that were
transcribed, so an imported package round-trips to the same content (see test_inquiry_import_parity).
"""
from __future__ import annotations

from typing import Any

from .models import LEGACY_STATUS
from .store import InquiryStore, now

# Record type -> explorer bucket. Check runs go to "checks".
BUCKETS = {"form": "forms", "reconstruction": "protoforms", "correspondence": "correspondences", "fact": "facts",
           "route": "routes", "meaning_change": "shifts", "figure": "figures", "discrepancy": "discrepancies",
           "map_label": "map_labels", "cognate_set": "sets", "quotation": "quotations"}


def _visible(item: dict, include_drafts: bool) -> bool:
    status = item.get("review", {}).get("status", "draft")
    if status == "rejected":
        return False
    return include_drafts or status in ("owner_reviewed", "author_confirmed")


def build_view(store: InquiryStore, ref: str, include_drafts: bool = True) -> dict[str, Any]:
    meta = store.get(ref)
    claims = store.items(ref, "claims")
    records = store.items(ref, "records")
    links = store.items(ref, "links")
    runs = store.items(ref, "check_runs")
    label_of = {cid: c["label"] for cid, c in claims.items()}

    by_claim: dict[str, list[dict]] = {}
    for link in links.values():
        if _visible(link, include_drafts):
            by_claim.setdefault(link["claim_id"], []).append(link)

    findings = []
    n_items = 0
    for cid, c in sorted(claims.items(), key=lambda kv: (kv[1].get("order", 0), kv[1]["label"])):
        if not _visible(c, include_drafts):
            continue
        evidence: dict[str, list[dict]] = {}
        claim_links = sorted(by_claim.get(cid, []), key=lambda lk: lk.get("order", 0))
        for lk in claim_links:
            if lk["target_kind"] == "check_run":
                run = runs.get(lk["target_id"])
                if not run or not _visible(run, include_drafts):
                    continue
                caveats = list(run.get("caveats", []))
                if run.get("stale"):
                    caveats.append("Out of date: an input record changed after this check ran. Re-run it.")
                item = {"check_id": run["label"], "question": run["question"], "reading": run["reading"],
                        "caveats": caveats}
                bucket = "checks"
                review = run.get("review")
            elif lk["target_kind"] == "record":
                rec = records.get(lk["target_id"])
                if not rec or not _visible(rec, include_drafts):
                    continue
                item = {**rec["fields"], "provenance": rec.get("provenance")}
                bucket = BUCKETS.get(rec["type"], rec["type"])
                review = rec.get("review")
            else:
                continue
            evidence.setdefault(bucket, []).append({**item, "role": lk["role"], "link_note": lk.get("note", ""),
                                                    "review": review})
            n_items += 1
        review = c.get("review", {"status": "draft"})
        findings.append({
            "id": c["label"], "section": c.get("section", ""),
            "document": c.get("origin", {}).get("anchor", {}).get("document_label", ""),
            "pages": c.get("origin", {}).get("anchor", {}).get("page", ""),
            "claim": c["statement"], "reasoning": "; ".join(c.get("reasoning", [])),
            "evidence_summary": c.get("evidence_summary", ""), "cited_sources": c.get("cited_sources", ""),
            "figure_to_rebuild": c.get("figure_to_rebuild", ""),
            "depends_on": [label_of.get(d, d) for d in c.get("depends_on", [])],
            "status": LEGACY_STATUS.get(review.get("status", "draft"), "draft_awaiting_review"),
            "review": review, "evidence": evidence, "linked": bool(claim_links),
            **({"audit": c["audit"]} if c.get("audit") else {})})

    places = {r["label"]: dict(r["fields"]) for r in records.values() if r["type"] == "language_ref"}
    presentation = meta.get("presentation", {})
    shown = {f["id"] for f in findings}
    paper = presentation.get("paper")
    if paper:  # boxes only for the items this view shows
        paper = {**paper, "items": {k: v for k, v in paper.get("items", {}).items() if k in shown}}
    ai = presentation.get("ai_inference")
    if ai:  # a separate, labelled layer: each shown finding carries its own attempt, never as evidence
        for f in findings:
            if f["id"] in ai.get("items", {}):
                f["ai_inference"] = ai["items"][f["id"]]
        ai = {k: v for k, v in ai.items() if k != "items"} | {"items": sorted(k for k in ai.get("items", {}) if k in shown)}
    reading = presentation.get("reading")
    if reading:  # the reader's menu data, for the figures and tables this view shows
        reading = {**reading, "trees": {k: v for k, v in reading.get("trees", {}).items() if k in shown},
                   "tables": {k: v for k, v in reading.get("tables", {}).items() if k in shown}}
    return {
        "bundle_version": 2,
        "generated_at": now(),
        "status": "draft_awaiting_review" if include_drafts else "reviewed_only",
        "notice": presentation.get("notice", ""),
        "documents": presentation.get("documents", {}),
        "sections": presentation.get("sections", []),
        **({"paper": paper} if paper else {}),
        **({"ai_inference": ai} if ai else {}),
        **({"reading": reading} if reading else {}),
        "findings": findings,
        "places": places,
        "inquiry": {k: meta.get(k) for k in ("inquiry_id", "label", "title", "type", "question", "scope", "pack",
                                              "visibility", "revision")},
        "counts": {"claims": len(findings), "linked_claims": sum(f["linked"] for f in findings),
                   "evidence_items": n_items, "places": len(places)},
    }
