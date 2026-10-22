"""Bounded, read-only navigation of evidence-bearing network assertions."""
from collections import defaultdict, deque
import re
import unicodedata

_REJECTED = {"reject", "rejected", "exclude", "excluded"}


def _normal(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", value)
    return " ".join(value.split())


def _active(row, decisions):
    return (str(row.get("origin_review_decision", "")).lower() not in _REJECTED
            and str(row.get("review_status", "")).lower() not in _REJECTED
            and str(decisions.get(row.get("assertion_id"), "")).lower() not in _REJECTED)


def _indexes(graph):
    if not isinstance(graph, dict) or any(not isinstance(graph.get(key), list)
                                          for key in ("sources", "entities", "evidence", "assertions")):
        raise ValueError("Expected a source-preserving Workbench network graph")
    entities = {row["entity_id"]: row for row in graph.get("entities", [])
                if str(row.get("origin_review_decision", "")).lower() not in _REJECTED
                and str(row.get("review_status", "")).lower() not in _REJECTED}
    sources = {row["source_id"]: row for row in graph.get("sources", [])}
    evidence = {row["evidence_id"]: row for row in graph.get("evidence", [])}
    decisions = {row.get("candidate_id"): row.get("decision") for row in graph.get("origin_decisions", [])}
    assertions = [row for row in graph.get("assertions", []) if _active(row, decisions)]
    return entities, sources, evidence, assertions


def search_entities(graph, query, limit=10):
    """Find source-specific entities; never silently merge equal names."""
    if not isinstance(query, str) or not query.strip() or not 1 <= limit <= 50:
        raise ValueError("Supply a query and limit from 1 to 50")
    entities, sources, evidence, _ = _indexes(graph)
    needle = _normal(query)
    tokens = re.findall(r"\w+", needle)
    found = []
    for entity in entities.values():
        if str(entity.get("origin_review_decision", "")).lower() in _REJECTED:
            continue
        aliases = entity.get("aliases")
        labels = [entity.get("label_original"), entity.get("label_en"),
                  *(aliases if isinstance(aliases, list) else [])]
        values = [_normal(value) for value in labels if isinstance(value, str)]
        score = max((3 if value == needle else 2 if needle in value else
                     sum(token in value for token in tokens) / max(1, len(tokens)) for value in values), default=0)
        if not score:
            continue
        source = sources.get(entity.get("source_id"), {})
        quotes = [evidence[key] for key in entity.get("evidence_ids", []) if key in evidence]
        if not quotes:
            continue
        found.append({"entity_id": entity["entity_id"], "label_original": entity.get("label_original"),
                      "label_en": entity.get("label_en"), "entity_type": entity.get("entity_type"),
                      "source_id": entity.get("source_id"), "source_title": source.get("title"),
                      "source_locator": source.get("source_locator"), "evidence": quotes[:2],
                      "source_version_id": source.get("source_version_id"),
                      "source_origin": source.get("origin"),
                      "review_status": entity.get("review_status", "needs_specialist_review"),
                      "score": score})
    found.sort(key=lambda row: (-row["score"], row["label_original"] or "", row["entity_id"]))
    return {"items": found[:limit], "total_matches": len(found), "ambiguous": len(found) > 1,
            "interpretation": "Separate source-specific candidates; matching labels are not merged identities."}


def explain_path(graph, source_id, target_id, max_depth=3, max_visited=2000):
    """Shortest navigational path with every parallel source claim per hop."""
    entities, sources, evidence, assertions = _indexes(graph)
    if source_id not in entities or target_id not in entities:
        raise ValueError("Select exact entity IDs from this network")
    if not 1 <= max_depth <= 4 or not 1 <= max_visited <= 5000:
        raise ValueError("Path bounds are invalid")
    adjacency = defaultdict(set)
    pairs = defaultdict(list)
    for row in assertions:
        a, b = row.get("subject_id"), row.get("object_id")
        if a not in entities or b not in entities or not row.get("evidence_ids"):
            continue
        adjacency[a].add(b)
        adjacency[b].add(a)
        pairs[frozenset((a, b))].append(row)
    queue = deque([(source_id, 0)])
    parent = {source_id: None}
    truncated = False
    while queue and target_id not in parent:
        current, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for neighbor in sorted(adjacency[current]):
            if neighbor in parent:
                continue
            if len(parent) >= max_visited:
                truncated = True
                break
            parent[neighbor] = current
            queue.append((neighbor, depth + 1))
        if truncated:
            break
    if target_id not in parent:
        return {"found": False, "truncated": truncated, "hops": [],
                "interpretation": "No bounded assertion path found; this does not prove no relationship exists."}
    route = []
    cursor = target_id
    while cursor is not None:
        route.append(cursor)
        cursor = parent[cursor]
    route.reverse()
    hops = []
    for a, b in zip(route, route[1:]):
        claims = []
        pair_rows = sorted(pairs[frozenset((a, b))], key=lambda item: item["assertion_id"])
        for row in pair_rows[:50]:
            source = sources.get(row.get("source_id"), {})
            claims.append({"assertion_id": row["assertion_id"], "subject_id": row["subject_id"],
                           "object_id": row["object_id"], "predicate": row.get("predicate"),
                           "polarity": row.get("polarity"), "epistemic_kind": row.get("epistemic_kind"),
                           "scope": row.get("scope", {}), "source_id": row.get("source_id"),
                           "source_title": source.get("title"), "source_locator": source.get("source_locator"),
                           "source_version_id": source.get("source_version_id"),
                           "source_origin": source.get("origin"),
                           "evidence": [evidence[key] for key in row["evidence_ids"] if key in evidence],
                           "review_status": row.get("review_status", "needs_specialist_review"),
                           "origin_review_decision": row.get("origin_review_decision")})
        hops.append({"from_entity_id": a, "to_entity_id": b, "claim_count": len(pair_rows),
                     "omitted_claim_count": max(0, len(pair_rows) - len(claims)), "claims": claims})
    route_entities = [{"entity_id": key, "label_original": entities[key].get("label_original"),
                       "entity_type": entities[key].get("entity_type"),
                       "source_id": entities[key].get("source_id")}
                      for key in route]
    return {"found": True, "truncated": False, "entity_ids": route,
            "entities": route_entities, "hops": hops,
            "interpretation": "A path is navigational. Each parallel source assertion retains its own direction, quotation and review status; the path does not establish causation or scientific acceptance."}


def diagnose_graph(graph):
    """Small read-only integrity/coverage summary, not an accuracy score."""
    entities, sources, evidence, assertions = _indexes(graph)
    endpoints = {key for row in assertions for key in (row.get("subject_id"), row.get("object_id")) if key in entities}
    with_quote = sum(bool(row.get("evidence_ids")) and all(key in evidence for key in row["evidence_ids"]) for row in assertions)
    mismatched_evidence = sum(any(key not in evidence or evidence[key].get("source_id") != row.get("source_id")
                                  for key in row.get("evidence_ids", [])) for row in assertions)
    pairs = {(row.get("subject_id"), row.get("object_id")) for row in assertions if row.get("object_id")}
    return {"source_count": len(sources), "entity_count": len(entities),
            "active_assertion_count": len(assertions), "assertions_with_registered_evidence": with_quote,
            "assertions_with_missing_or_cross_source_evidence": mismatched_evidence,
            "isolated_entity_count": len(entities) - len(endpoints),
            "parallel_claim_count": max(0, sum(bool(row.get("object_id")) for row in assertions) - len(pairs)),
            "partial_extraction": bool(graph.get("partial_extraction")),
            "pending_batch_count": graph.get("pending_batch_count", 0),
            "interpretation": "Integrity and coverage signals only; they do not measure factual precision, recall or source independence."}
