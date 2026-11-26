"""Bounded evidence-preserving views of saved networks; no inference requests."""
from collections import defaultdict, deque

CONTEXT_KEYS = {"place_id", "time_id", "scheme_id", "production_case_id", "case_id", "typology_scheme_id"}


def network_view(graph, entity_id=None, hops=1, limit=500, include_suggestions=True):
    if not 1 <= hops <= 2 or not 1 <= limit <= 1000:
        raise ValueError("Choose one or two hops and a node limit from 1 to 1000")
    rejected = {row["candidate_id"] for row in graph.get("origin_decisions", []) if row.get("decision") == "reject"}

    def active(row, identifier):
        return (row.get(identifier) not in rejected and row.get("origin_review_decision") != "reject"
                and row.get("review_status") not in {"rejected", "excluded", "reject", "exclude"})

    entities = {row["entity_id"]: row for row in graph["entities"] if active(row, "entity_id")}
    if entity_id is not None and entity_id not in entities:
        raise ValueError("Select a visible entity from this network")
    layers = {"assertions": "assertion_id", "supported_relationships": "assertion_id"}
    if include_suggestions:
        layers.update(alignments="alignment_id", inferences="inference_id")
    rows = {field: [row for row in graph.get(field, []) if active(row, key)
                    and row.get("subject_id") in entities
                    and (not row.get("object_id") or row["object_id"] in entities)]
            for field, key in layers.items()}
    adjacency = defaultdict(set)
    for field_rows in rows.values():
        for row in field_rows:
            if row.get("object_id"):
                a, b = row["subject_id"], row["object_id"]
                adjacency[a].add(b)
                adjacency[b].add(a)
    ranked = sorted(entities, key=lambda key: (-len(adjacency[key]), key))
    selected = set()
    queue = deque([(entity_id, 0)] if entity_id else [])
    discovered = {entity_id} if entity_id else set()
    truncated = False

    def visit():
        nonlocal truncated
        while queue:
            current, depth = queue.popleft()
            if current in selected:
                continue
            if len(selected) >= limit:
                truncated = True
                return
            selected.add(current)
            if entity_id and depth >= hops:
                continue
            for neighbor in sorted(adjacency[current]):
                if neighbor not in discovered:
                    discovered.add(neighbor)
                    queue.append((neighbor, depth + 1))

    if entity_id:
        visit()
    else:
        for root in ranked:
            if root in selected:
                continue
            if len(selected) >= limit:
                truncated = True
                break
            queue.append((root, 0))
            discovered.add(root)
            visit()

    # Preserve declared context endpoints along with each retained statement.
    # Never turn a literal or a context reference into a semantic relationship.
    kept = {field: [] for field in layers}
    statement_count = 0
    for field, field_rows in rows.items():
        for row in field_rows:
            endpoints = {row["subject_id"], *([row["object_id"]] if row.get("object_id") else [])}
            if not endpoints.issubset(selected):
                continue
            context = {value for key, value in (row.get("scope") or {}).items()
                       if key in CONTEXT_KEYS and isinstance(value, str) and value in entities}
            context.update(key for key in row.get("via_entity_ids", []) if key in entities)
            missing = context - selected
            if len(selected) + len(missing) > limit or statement_count >= 2000:
                truncated = True
                continue
            selected.update(missing)
            kept[field].append(row)
            statement_count += 1
    for field in ("assertions", "alignments", "inferences", "supported_relationships"):
        kept.setdefault(field, [])
    selected_entities = [entities[key] for key in sorted(selected)]
    evidence_ids = {key for row in [*selected_entities, *(row for records in kept.values() for row in records)]
                    for key in row.get("evidence_ids", [])}
    evidence = [row for row in graph["evidence"] if row["evidence_id"] in evidence_ids]
    source_ids = {row["source_id"] for row in [*selected_entities, *evidence]}
    source_ids.update(row["source_id"] for records in kept.values() for row in records if row.get("source_id"))
    candidate_ids = {row["entity_id"] for row in selected_entities}
    candidate_ids.update(row.get(key) for field, key in layers.items() for row in kept[field])
    return {**kept, "entities": selected_entities, "evidence": evidence,
            "sources": [row for row in graph["sources"] if row["source_id"] in source_ids],
            "network_id": graph.get("network_id"), "read_only": True,
            "partial_extraction": graph.get("partial_extraction", False),
            "pending_batch_count": graph.get("pending_batch_count", 0),
            "origin_decisions": [row for row in graph.get("origin_decisions", []) if row.get("candidate_id") in candidate_ids],
            "decisions": [], "inference_report": graph.get("inference_report", {}),
            "view": {"root_entity_id": entity_id, "hops": hops, "limit": limit,
                     "total_entities": len(entities), "returned_entities": len(selected_entities),
                     "truncated": truncated or len(selected_entities) < len(entities),
                     "interpretation": "A bounded graph view. Search the library to open other neighborhoods; full records remain in the export."}}
