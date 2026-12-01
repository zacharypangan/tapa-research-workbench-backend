"""Exploration fields for a release view, added beside the findings bundle v2 that `release.build_view` makes.

An exploratory inquiry poses sub-questions, rival hypotheses and evidence needs. The v2 bundle keeps only the
paper-replication shape, so a release would lose what the explorer's synthesis needs to tell them apart:

- `kind`: the claim's origin kind, when it is not a paper or method claim (e.g. `sub_question`, `hypothesis`);
- `competes_with`: labels of rival claims;
- `baseline`: labels of the paper findings a question was drawn from;
- `needs`: the claim's evidence needs (requirements), with their status.

Fields are added only where a claim has them, so a replication release is unchanged. Visibility follows the
release's own rule: rejected items never appear, drafts only when the release includes drafts.

An integrated inquiry (`meta.integration`, made by integration.py) also gets its provenance in the release:
`integration` (the input inquiries and their revisions), `provenance` on each finding with attested forms or
reconstructions (the sources they cite, the documents they were transcribed from, and the source checks made on them),
and `source_checks` on each evidence row that has been read against its source.
"""
from __future__ import annotations

from typing import Any
from copy import deepcopy

import re
from collections import Counter

from .release import BUCKETS, _visible
from .store import InquiryStore
from .reasoning import input_changes
from .composition import frozen_pages
from .impact import impact_report

PLAIN_KINDS = ("paper", "method")
AGENDA_KINDS = ("sub_question", "hypothesis")
DATA_TYPES = ("form", "reconstruction")  # sourced data; sets and correspondences are the documents' own analysis
DATA_ROLES = ("data", "key_example", "premise")


def source_key(name: str) -> str:
    """One key for spellings of the same reference: 'Biggs & Clark 1996' and 'Biggs and Clark 1996'."""
    return " ".join(name.lower().replace("&", " and ").replace(",", " ").split())


def cited_sources(value: object) -> list[str]:
    """'Barrau 1961; Whistler 1991:58' -> ['Barrau 1961', 'Whistler 1991']. Page references are dropped, a bare
    year takes the author before it ('Conklin 1967; 1956' -> Conklin 1967, Conklin 1956), and spellings of
    the same reference count once (the first spelling is kept)."""
    names, keys, author = [], set(), ""
    for part in str(value or "").split(";"):
        name = re.sub(r"\s*[:,]\s*(pp?\.\s*)?[\divxlc]+([-–][\divxlc]+)?\s*$", "", part.strip(), flags=re.I).strip()
        if re.fullmatch(r"\d{4}[a-z]?|n\.d\.", name) and author:
            name = f"{author} {name}"
        if not name:
            continue
        author = re.sub(r"\s*(\d{4}[a-z]?|n\.d\.)\s*$", "", name).strip() or author
        if source_key(name) not in keys:
            keys.add(source_key(name))
            names.append(name)
    return names


def _check_summary(check: dict) -> dict:
    return {"label": check["label"], "verdict": check.get("verdict") or "not_checked",
            "source": (check.get("source") or {}).get("name", ""), "reading": check.get("source_reading_label", ""),
            "detail": check.get("detail", "")}


def add_provenance(view: dict, store: InquiryStore, ref: str, include_drafts: bool) -> dict:
    meta = store.get(ref)
    if not meta.get("integration"):
        return view
    if int(meta.get("revision", 0)) != int((view.get("inquiry") or {}).get("revision") or 0):
        raise ValueError("The inquiry changed while the release was being made. Make the release again.")
    claims, records = store.items(ref, "claims"), store.items(ref, "records")
    links, checks = store.items(ref, "links"), store.items(ref, "source_checks")
    by_record: dict[str, list[dict]] = {}
    for sc in sorted(checks.values(), key=lambda c: (c.get("created_at", ""), c["label"])):
        if _visible(sc, include_drafts) and sc.get("record_id") in records:
            by_record.setdefault(sc["record_id"], []).append(_check_summary(sc))
    view["integration"] = {k: meta["integration"].get(k) for k in ("version", "inputs", "policy", "counts")}
    for inp in view["integration"].get("inputs") or []:
        inp.pop("digests", None)

    # Evidence rows carry the record's fields, not its id: match them by bucket and transcribed id.
    by_row = {(BUCKETS.get(r["type"], r["type"]), r["fields"].get("id") or r["label"]): rid for rid, r in records.items()}
    claim_of = {c["label"]: cid for cid, c in claims.items()}
    for finding in view.get("findings", []):
        for bucket, rows in finding.get("evidence", {}).items():
            for row in rows:
                rid = by_row.get((bucket, row.get("id")))
                if rid and by_record.get(rid):
                    row["source_checks"] = by_record[rid]
        cid = claim_of.get(finding["id"])
        if cid is None or (claims[cid].get("origin") or {}).get("kind") in AGENDA_KINDS:
            continue  # an agenda item's links are comparisons, not the data it rests on
        data = [records[lk["target_id"]] for lk in links.values()
                if lk["claim_id"] == cid and lk["target_kind"] == "record" and lk.get("role") in DATA_ROLES
                and _visible(lk, include_drafts) and lk["target_id"] in records
                and records[lk["target_id"]]["type"] in DATA_TYPES and _visible(records[lk["target_id"]], include_drafts)]
        if not data:
            continue
        seen, unique = set(), []
        for rec in data:
            if rec["id"] not in seen:
                seen.add(rec["id"]); unique.append(rec)
        sources, spelling, documents, methods, uncited = Counter(), {}, Counter(), Counter(), 0
        checked, verdicts, notes = 0, Counter(), []
        for rec in unique:
            names = cited_sources(rec["fields"].get("source") or rec["fields"].get("sources")
                                  or (rec.get("provenance") or {}).get("cited_source"))
            for name in names:
                sources[spelling.setdefault(source_key(name), name)] += 1
            uncited += not names
            prov = rec.get("provenance") or {}
            documents[(prov.get("anchor") or {}).get("document_label") or rec["fields"].get("dataset") or ""] += 1
            methods[prov.get("method") or "manual"] += 1
            if by_record.get(rec["id"]):
                checked += 1
                for c in by_record[rec["id"]]:
                    verdicts[c["verdict"]] += 1
                    notes.append({"record": rec["label"], **c})
        finding["provenance"] = {
            "data_points": len(unique), "uncited": uncited,
            "cited_sources": [[k, n] for k, n in sorted(sources.items(), key=lambda kv: (-kv[1], kv[0]))],
            "documents": [[k, n] for k, n in sorted(documents.items(), key=lambda kv: (-kv[1], kv[0])) if k],
            "methods": dict(sorted(methods.items())), "read_against_source": checked,
            "verdicts": dict(sorted(verdicts.items())), "checks": notes,
            "independence": "not_established"}
    return view


def add_exploration_fields(view: dict[str, Any], store: InquiryStore, ref: str, include_drafts: bool) -> dict[str, Any]:
    claims = store.items(ref, "claims")
    requirements = store.items(ref, "requirements")
    records = store.items(ref, "records")
    source_checks = store.items(ref, "source_checks")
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
        if claim.get("analysis"):
            # Freeze the researcher's stated argument and its selected input
            # versions. Do not fetch today's working records when reading it.
            analysis = deepcopy(claim["analysis"])
            selected = list(dict.fromkeys(item["record_id"] for item in analysis.get("observations", [])))
            visible = {rid for rid in selected if rid in records and _visible(records[rid], include_drafts)}
            finding["analysis"] = analysis
            finding["analysis_records"] = [deepcopy(records[rid]) for rid in selected if rid in visible]
            finding["analysis_source_checks"] = [deepcopy(check) for check in source_checks.values()
                                                  if check.get("record_id") in visible and _visible(check, include_drafts)]
            finding["analysis_omitted_records"] = len(selected) - len(visible)
            finding["analysis_inputs_changed"] = input_changes(claim, records)
    view = add_provenance(view, store, ref, include_drafts)
    with store.transaction(ref, 'reader') as tx:
        if int(tx.meta.get('revision', 0)) != int((view.get('inquiry') or {}).get('revision') or 0):
            raise ValueError('The inquiry changed while the release was being made. Make the release again.')
        if tx.meta.get('composition'):
            pages, omitted = frozen_pages(tx, include_drafts)
            view['authored_pages'] = pages
            view['authored_pages_omitted'] = omitted
        if tx.meta.get('source_lineage'):
            view['source_lineage'] = deepcopy(tx.meta['source_lineage'])
        if any(claim.get('analysis') for claim in tx.items('claims').values()):
            report = impact_report(tx)
            by_label = {item['label']:item for item in report['items']}
            view['revision_impact'] = report
            for finding in view.get('findings', []):
                if finding.get('analysis') and finding['id'] in by_label:
                    finding['analysis_impact'] = deepcopy(by_label[finding['id']])
    return view
