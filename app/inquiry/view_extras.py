"""Exploration fields for a release view, added beside the findings bundle v2 that `release.build_view` makes.

An exploratory inquiry poses sub-questions, rival hypotheses and evidence needs. The v2 bundle keeps only the
paper-replication shape, so a release would lose what the explorer's synthesis needs to tell them apart:

- `kind`: the claim's origin kind, when it is not a paper or method claim (e.g. `sub_question`, `hypothesis`);
- `competes_with`: labels of rival claims;
- `baseline`: labels of the paper findings a question was drawn from;
- `needs`: the claim's evidence needs (requirements), with their status.

Fields are added only where a claim has them, so a replication release is unchanged. Visibility follows the
release's own rule: rejected items never appear, drafts only when the release includes drafts.
"""
from __future__ import annotations

from typing import Any

from .release import _visible
from .store import InquiryStore

PLAIN_KINDS = ("paper", "method")


def add_exploration_fields(view: dict[str, Any], store: InquiryStore, ref: str, include_drafts: bool) -> dict[str, Any]:
    claims = store.items(ref, "claims")
    requirements = store.items(ref, "requirements")
    # build_view read one revision; refuse to mix it with a later one (the owner can simply try again).
    if int(store.get(ref).get("revision", 0)) != int((view.get("inquiry") or {}).get("revision") or 0):
        raise ValueError("The inquiry changed while the release was being made. Make the release again.")

    label_of = {cid: c["label"] for cid, c in claims.items() if _visible(c, include_drafts)}
    by_label = {c["label"]: c for cid, c in claims.items() if cid in label_of}
    needs: dict[str, list[dict]] = {}
    for req in sorted(requirements.values(), key=lambda r: (r.get("created_at", ""), r["id"])):
        if _visible(req, include_drafts):
            needs.setdefault(req["claim_id"], []).append({
                "id": req["id"], "description": req.get("description", ""), "notes": req.get("notes", ""),
                "status": req.get("status", "missing"), "record_types": list(req.get("record_types", [])),
                "review": req.get("review")})

    for finding in view.get("findings", []):
        claim = by_label.get(finding["id"])
        if claim is None:
            continue
        origin = claim.get("origin") or {}
        if origin.get("kind") and origin["kind"] not in PLAIN_KINDS:
            finding["kind"] = origin["kind"]
        rivals = [label_of[c] for c in claim.get("competes_with", []) if c in label_of]
        if rivals:
            finding["competes_with"] = rivals
        baseline = (origin.get("source_lineage") or {}).get("baseline_findings") or []
        if baseline:
            finding["baseline"] = list(baseline)
        if needs.get(claim["id"]):
            finding["needs"] = needs[claim["id"]]
    return view
