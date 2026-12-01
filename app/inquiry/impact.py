"""Read-only scientific reconsideration over recorded dependency baselines."""
from __future__ import annotations

from .store import Transaction, digest


def record_digest(record: dict) -> str:
    return digest({"fields": record.get("fields", {}), "provenance": record.get("provenance", {})})


def claim_digest(claim: dict) -> str:
    analysis = claim.get("analysis") or {}
    content = {key: value for key, value in analysis.items()
               if key not in {"reviews", "input_digests", "dependency_basis", "updated_by", "updated_at", "revision_note"}}
    return digest({"statement": claim.get("statement"), "origin": claim.get("origin"),
                   "depends_on": claim.get("depends_on", []), "competes_with": claim.get("competes_with", []),
                   "analysis": content})


def _claim_id(reference: str, claims: dict) -> str | None:
    if reference in claims:
        return reference
    return next((key for key, claim in claims.items() if claim.get("label") == reference), None)


def _record_links(tx: Transaction, claim_id: str | None) -> list[dict]:
    return sorted(({key: link.get(key, "") for key in ("target_id", "role", "note")}
                   for link in tx.items("links").values()
                   if link.get("claim_id") == claim_id and link.get("target_kind") == "record"),
                  key=lambda item: (item["target_id"], item["role"], item["note"]))


def _source_checks(tx: Transaction, record_ids: set[str]) -> dict:
    keys = ("record_id", "source", "found_value", "verdict", "detail", "snippet", "note", "review")
    return {key: digest({field: check.get(field) for field in keys})
            for key, check in tx.items("source_checks").items() if check.get("record_id") in record_ids}


def place_basis(tx: Transaction, record_ids: set[str], place_names: set[str] | None = None) -> dict:
    """Fingerprint only registry entries actually addressed by selected evidence.

    An unresolved name has no registry dependency until a matching entry appears;
    it must not make every unrelated place a premise of the argument.
    """
    records = tx.items("records")
    places = {rid: record for rid, record in records.items() if record.get("type") == "language_ref"}
    requested = set(place_names or ())
    selected = record_ids & places.keys()
    for rid in record_ids:
        fields = records.get(rid, {}).get("fields", {})
        comparison = fields.get("comparison") or {}
        requested.update(str(value) for value in (comparison.get("locality"), fields.get("place"), fields.get("locality"), fields.get("language")) if value)
        requested.update(str(fields.get(key)) for key in ("from", "to") if fields.get(key))
    for name in requested:
        selected.update(rid for rid, place in places.items()
                        if name in {place.get("label"), str(place.get("fields", {}).get("name", ""))})
    return {rid: record_digest(places[rid]) for rid in sorted(selected)}


def evidence_closure(tx: Transaction, depends_on: list[str]) -> set[str]:
    """Evidence supporting the full premise chain, including legacy source claims."""
    claims = tx.items("claims")
    seen, records = set(), set()
    pending = [_claim_id(reference, claims) for reference in depends_on]
    while pending:
        cid = pending.pop()
        if cid is None or cid in seen:
            continue
        seen.add(cid)
        claim = claims[cid]
        records.update(item["record_id"] for item in (claim.get("analysis") or {}).get("observations", []))
        records.update(link["target_id"] for link in _record_links(tx, cid))
        pending.extend(_claim_id(reference, claims) for reference in claim.get("depends_on", []))
    return records


def _premise_digest(tx: Transaction, claim_id: str) -> str:
    claims, records = tx.items("claims"), tx.items("records")
    premises = {}
    pending = [claim_id]
    while pending:
        current_id = pending.pop()
        if current_id in premises:
            continue
        claim = claims[current_id]
        links = _record_links(tx, current_id)
        observations = (claim.get("analysis") or {}).get("observations", [])
        record_ids = {link["target_id"] for link in links} | {item["record_id"] for item in observations}
        dependencies = [{"reference": reference, "claim_id": _claim_id(reference, claims)}
                        for reference in claim.get("depends_on", [])]
        premises[current_id] = {"claim": claim_digest(claim), "links": links, "dependencies": dependencies,
                                "records": {rid: record_digest(records[rid]) if rid in records else None
                                            for rid in sorted(record_ids)},
                                "places": place_basis(tx, record_ids), "source_checks": _source_checks(tx, record_ids)}
        pending.extend(dependency["claim_id"] for dependency in dependencies if dependency["claim_id"] is not None)
    return digest(premises)


def lineage_digest(meta: dict, record_ids: set[str]) -> str:
    """The source component reachable from the evidence, without edit bookkeeping.

    Relationships are traversed in both directions: a proposed common origin and
    a newly recorded derivation can change the selected sources' dependence.
    Assignments of evidence outside this argument do not become its premises.
    """
    lineage = meta.get("source_lineage") or {}
    assignments = [item for item in lineage.get("assignments", []) if item.get("record_id") in record_ids]
    selected = {item["node_id"] for item in assignments}
    edges = lineage.get("edges", [])
    pending = list(selected)
    adjacency = {}
    for edge in edges:
        adjacency.setdefault(edge["from_node"], []).append(edge["to_node"])
        adjacency.setdefault(edge["to_node"], []).append(edge["from_node"])
    while pending:
        node = pending.pop()
        for neighbour in adjacency.get(node, []):
            if neighbour not in selected:
                selected.add(neighbour); pending.append(neighbour)
    relevant_edges = []
    for edge in edges:
        if edge["from_node"] in selected and edge["to_node"] in selected:
            review = edge.get("review") or {}
            relevant_edges.append({**{key: value for key, value in edge.items() if key != "review"},
                                   "review": {key:review.get(key) for key in ("status", "note", "by")}})
    return digest({"nodes": sorted((node for node in lineage.get("nodes", []) if node["id"] in selected), key=lambda node:node["id"]),
                   "edges": sorted(relevant_edges, key=lambda edge:edge["id"]),
                   "assignments": sorted(assignments, key=lambda item:(item["record_id"], item["node_id"]))})


def capture_basis(tx: Transaction, observations: list[dict], depends_on: list[str], claim_id: str | None) -> dict:
    claims = tx.items("claims")
    ids = {item["record_id"] for item in observations}
    links = _record_links(tx, claim_id)
    linked = {link["target_id"] for link in links}
    records = tx.items("records")
    premises = [_claim_id(reference, claims) for reference in depends_on]
    return {"contract": "reasoning-dependencies/1",
            "premises": {cid: _premise_digest(tx, cid) for cid in premises if cid is not None},
            "links": digest(links), "linked_records": {rid: record_digest(records[rid]) if rid in records else None for rid in sorted(linked)},
            "source_checks": _source_checks(tx, ids | linked),
            "places": place_basis(tx, ids | linked),
            "lineage": lineage_digest(tx.meta, ids | linked | evidence_closure(tx, depends_on))}


def impact_report(tx: Transaction) -> dict:
    claims, records = tx.items("claims"), tx.items("records")
    items = {}
    dependencies = {}
    for cid, claim in claims.items():
        analysis = claim.get("analysis") or {}
        observations = analysis.get("observations", [])
        expected = analysis.get("input_digests", {})
        changed = [rid for rid in dict.fromkeys(item["record_id"] for item in observations)
                   if rid not in records or expected.get(rid) != record_digest(records[rid])]
        reasons = ["Selected observation readings or their provenance changed."] if changed else []
        basis = analysis.get("dependency_basis")
        dependencies[cid] = [found for ref in claim.get("depends_on", []) if (found := _claim_id(ref, claims))]
        affected_by = []
        if basis:
            current = capture_basis(tx, observations, claim.get("depends_on", []), cid)
            labels = {"links": "Evidence associations or their roles/notes changed.",
                      "linked_records": "Evidence linked to this claim changed.",
                      "source_checks": "A source comparison or its review changed.",
                      "places": "A relevant place registry changed; spatial checks need reconsideration.",
                      "lineage": "Source-lineage context changed; independence assumptions need reconsideration."}
            for key, message in labels.items():
                if basis.get(key) != current[key]:
                    reasons.append(message)
            previous_records = basis.get("linked_records", {})
            changed.extend(rid for rid in sorted(set(previous_records) | set(current["linked_records"]))
                           if previous_records.get(rid) != current["linked_records"].get(rid) and rid not in changed)
            for premise in set(basis.get("premises", {})) | set(current["premises"]):
                if basis.get("premises", {}).get(premise) != current["premises"].get(premise):
                    affected_by.append(premise)
            if affected_by:
                reasons.append("A premise statement, its analysis or its supporting evidence changed.")
        status = "needs_reconsideration" if reasons else "current" if basis else "baseline_missing"
        if not basis and analysis:
            reasons.append("This explanation predates the broader dependency baseline; save a reasoned version to establish it.")
        elif not analysis:
            reasons.append("No dependency baseline is recorded for this source statement; this does not invalidate its quotation.")
        items[cid] = {"claim_id": cid, "label": claim.get("label", cid), "status": status,
                      "reasons": reasons, "changed_records": changed, "affected_by": sorted(affected_by), "checks": []}
    # Only known changes propagate. A source quotation's missing baseline alone
    # does not require inventing a new linguistic analysis of that quotation.
    for _ in range(len(claims)):
        progressed = False
        for cid, premises in dependencies.items():
            impacted = [premise for premise in premises if items[premise]["status"] == "needs_reconsideration"]
            if impacted:
                item = items[cid]
                known = set(item["affected_by"])
                if item["status"] != "needs_reconsideration" or not set(impacted) <= known:
                    item["status"] = "needs_reconsideration"
                    item["affected_by"] = sorted(known | set(impacted))
                    message = "A premise needs reconsideration; dependent conclusions must be inspected."
                    if message not in item["reasons"]:
                        item["reasons"].append(message)
                    progressed = True
        if not progressed:
            break
    for cid, item in items.items():
        if item["status"] == "needs_reconsideration":
            item["checks"] = [run["id"] for run in tx.items("check_runs").values() if run.get("claim_id") == cid]
    return {"revision": tx.meta["revision"], "items": list(items.values())}
