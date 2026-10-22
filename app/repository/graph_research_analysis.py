"""Read-only, evidence-linked research navigation; no merged identities or facts."""
from collections import Counter, defaultdict
import hashlib
import json
import re
import unicodedata

VERSION = "research-graph-analysis/1"
MAX_NODES = 5000
MAX_EDGES = 20000
_REJECTED = {"reject", "rejected", "exclude", "excluded"}
_DERIVED_LAYERS = {"concept_alignment", "context_association", "alignment", "inference", "rule_inference"}
_CONCEPT_TYPES = {"Concept", "ActivityType", "ArtifactType", "ToolForm", "Material", "MaterialKind",
                  "PlantTaxon", "Feature", "DesignConcept", "Role", "EnvironmentContext",
                  "TypeCategory", "Language", "LanguageVariety", "Method", "Metric"}
_CONTEXT = ("case_id", "production_case_id", "place_id", "time_id", "scheme_id", "typology_scheme_id",
            "namespace", "taxonomy_namespace", "taxon_rank", "rank", "language")
_SCIENTIFIC_TYPES = {"ResearchQuestion": ("ResearchQuestion",), "Method": ("Method", "MethodProposal", "ResearchMethod"),
                     "Dataset": ("Dataset", "DataSet"), "Metric": ("Metric", "EvaluationMetric"),
                     "Hypothesis": ("Hypothesis", "ComparisonHypothesis"), "Author": ("Author",),
                     "Result": ("Result", "ResearchResult", "Finding")}


def _normal(value):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    value = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", value)
    return " ".join(value.split())


def _identifier(prefix, value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + hashlib.sha256(data.encode()).hexdigest()[:24]


def _index(rows, key):
    result = {}
    if not isinstance(rows, list):
        raise ValueError("Graph records must be lists")
    for row in rows:
        identifier = row.get(key) if isinstance(row, dict) else None
        if not isinstance(identifier, str) or not identifier or identifier in result:
            raise ValueError("Missing or duplicate " + key)
        result[identifier] = row
    return result


def _active(row, identifier, decisions):
    return all(str(value).lower() not in _REJECTED for value in
               (row.get("review_status", ""), row.get("origin_review_decision", ""), decisions.get(identifier, "")))


def _derived(row):
    """Mixed/imported assertion lists must not promote analytical connections."""
    return (row.get("layer") in _DERIVED_LAYERS or row.get("epistemic_kind") in _DERIVED_LAYERS
            or row.get("predicate") == "aligns_reported_concept_with"
            or row.get("origin") == "literal_relation_recovery"
            or row.get("scientific_status") == "source_claim_reexpression"
            or any(row.get(key) for key in ("inference_id", "alignment_id", "derived_from_assertion_id", "recovery_method", "premise_ids")))


def _references(row, evidence, sources):
    """Require complete, same-source evidence rather than just a dangling ID."""
    source_id = row.get("source_id")
    source = sources.get(source_id)
    refs = row.get("evidence_ids")
    if not source or not isinstance(refs, list) or not refs or any(not isinstance(key, str) for key in refs):
        return []
    version = row.get("source_version_id") or source.get("source_version_id")
    for key in refs:
        quote = evidence.get(key)
        if (not quote or quote.get("source_id") != source_id or not isinstance(quote.get("text"), str)
                or not quote["text"].strip() or (version and quote.get("source_version_id") != version)):
            return []
    if row.get("source_version_id") and source.get("source_version_id") and row["source_version_id"] != source["source_version_id"]:
        return []
    return sorted(set(refs))


def _member(entity, refs, sources):
    source = sources[entity["source_id"]]
    return {"entity_id": entity["entity_id"], "entity_type": entity.get("entity_type"),
            "label_original": entity.get("label_original"), "label_en": entity.get("label_en"),
            "source_id": entity["source_id"], "source_version_id": entity.get("source_version_id") or source.get("source_version_id"),
            "source_locator": source.get("source_locator"), "evidence_ids": refs,
            "origin_run_id": entity.get("origin_run_id"), "review_status": entity.get("review_status", "needs_specialist_review")}


def _canonical_proposals(entities, refs, sources):
    buckets = {"original": defaultdict(list), "english": defaultdict(list)}
    for identifier, row in sorted(entities.items()):
        if row.get("entity_type") not in _CONCEPT_TYPES or row.get("is_instance") is True:
            continue
        scope = row.get("scope") if isinstance(row.get("scope"), dict) else {}
        context = {key: scope.get(key, row.get(key)) for key in _CONTEXT if scope.get(key, row.get(key)) not in (None, "")}
        if row["entity_type"] == "TypeCategory" and not (context.get("scheme_id") or context.get("typology_scheme_id")):
            continue
        context_key = json.dumps(context, ensure_ascii=False, sort_keys=True)
        for lane, field in (("original", "label_original"), ("english", "label_en")):
            label = _normal(row.get(field))
            if label and not label.isnumeric():
                buckets[lane][(row["entity_type"], label, context_key)].append(identifier)
    proposals, seen = [], set()
    for lane in ("original", "english"):
        for (entity_type, label, context), members in sorted(buckets[lane].items()):
            ids = tuple(sorted(members))
            if len(ids) < 2 or ids in seen:
                continue
            seen.add(ids)
            source_ids = sorted({entities[key]["source_id"] for key in ids})
            proposals.append({"proposal_id": _identifier("CANON:", [lane, entity_type, label, context, ids]),
                "proposal_kind": "canonical_label_group", "basis": "normalized_original_and_type" if lane == "original" else "proposed_english_label_and_type",
                "strength": "original_label_candidate" if lane == "original" else "weaker_translation_candidate",
                "normalized_label": label, "entity_type": entity_type, "context": json.loads(context),
                "member_entity_ids": list(ids), "members": [_member(entities[key], refs[key], sources) for key in ids],
                "source_ids": source_ids, "cross_source": len(source_ids) > 1,
                "evidence_ids": sorted({ref for key in ids for ref in refs[key]}),
                "translation_involved": lane == "english", "review_status": "needs_specialist_review",
                "identity_established": False, "entities_merged": False, "facts_transferred": False,
                "source_independence": "not_established"})
    return proposals


def analyze_graph(graph):
    """Bounded deterministic overview of source-specific research candidates.

    Oversized graphs fail explicitly rather than presenting a partial community
    census as complete. Components use positive original assertions only; weak
    alignments, inferences, negative and uncertain claims never create a theme.
    """
    if not isinstance(graph, dict):
        raise ValueError("Expected a graph object")
    raw_entities, raw_edges = graph.get("entities", []), graph.get("assertions", [])
    if not isinstance(raw_entities, list) or not isinstance(raw_edges, list):
        raise ValueError("Graph entities and assertions must be lists")
    if len(raw_entities) > MAX_NODES or len(raw_edges) > MAX_EDGES:
        raise ValueError(f"Research analysis supports at most {MAX_NODES} nodes and {MAX_EDGES} assertions")
    sources = _index(graph.get("sources", []), "source_id")
    evidence = _index(graph.get("evidence", []), "evidence_id")
    entity_index = _index(raw_entities, "entity_id")
    assertion_index = _index(raw_edges, "assertion_id")
    decisions = {}
    for field in ("origin_decisions", "decisions"):
        rows = graph.get(field, [])
        if not isinstance(rows, list):
            raise ValueError("Graph decisions must be lists")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Graph decisions must be objects")
            decisions[row.get("candidate_id")] = row.get("decision")
    entities, refs = {}, {}
    excluded = Counter()
    for identifier, row in sorted(entity_index.items()):
        if not _active(row, identifier, decisions):
            excluded["rejected_entities"] += 1
            continue
        reference_ids = _references(row, evidence, sources)
        if not reference_ids:
            excluded["entities_without_matching_source_evidence"] += 1
            continue
        entities[identifier], refs[identifier] = row, reference_ids
    parents = {key: key for key in entities}
    def find(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key
    edges = []
    for identifier, row in sorted(assertion_index.items()):
        if not _active(row, identifier, decisions):
            excluded["rejected_assertions"] += 1
            continue
        if _derived(row):
            excluded["derived_connections"] += 1
            continue
        if row.get("polarity") != "positive":
            excluded["nonpositive_assertions"] += 1
            continue
        first, second = row.get("subject_id"), row.get("object_id")
        if not second:
            excluded["literal_attributes"] += 1
            continue
        if first not in entities or second not in entities or first == second:
            excluded["edges_without_two_active_entities"] += 1
            continue
        owner = row.get("source_id")
        version = row.get("source_version_id") or sources.get(owner, {}).get("source_version_id")
        if not version or any(entities[key].get("source_id") != owner or
                              (entities[key].get("source_version_id") or sources.get(entities[key].get("source_id"), {}).get("source_version_id")) != version
                              for key in (first, second)):
            excluded["edges_with_foreign_or_unverified_endpoint_versions"] += 1
            continue
        evidence_ids = _references(row, evidence, sources)
        if not evidence_ids:
            excluded["edges_without_matching_source_evidence"] += 1
            continue
        edges.append((identifier, first, second, evidence_ids))
        a, b = find(first), find(second)
        parents[max(a, b)] = min(a, b)
    groups = defaultdict(list)
    for identifier in sorted(entities):
        groups[find(identifier)].append(identifier)
    grouped_edges = defaultdict(list)
    for row in edges:
        grouped_edges[find(row[1])].append(row)
    communities = []
    for members in sorted(groups.values(), key=lambda items: (-len(items), items)):
        component_edges = grouped_edges[find(members[0])]
        labels = [entities[key].get("label_en") or entities[key].get("label_original") or key for key in members]
        source_ids = sorted({entities[key]["source_id"] for key in members})
        communities.append({"component_id": _identifier("COMP:", members), "member_entity_ids": members,
            "label": " / ".join(str(value) for value in labels[:4]),
            "summary": "Source terms: " + "; ".join(str(value) for value in labels[:12]),
            "summary_method": "extractive_label_template", "summary_truncated": len(labels) > 12,
            "entity_count": len(members), "assertion_ids": [edge[0] for edge in component_edges],
            "positive_entity_edge_count": len(component_edges), "isolate": len(members) == 1,
            "source_ids": source_ids, "source_version_ids": sorted({entities[key].get("source_version_id") or sources[entities[key]["source_id"]].get("source_version_id") or "unspecified" for key in members}),
            "evidence_ids": sorted({ref for key in members for ref in refs[key]} | {ref for edge in component_edges for ref in edge[3]}),
            "review_status": "needs_specialist_review", "semantic_theme_established": False})
    type_counts = Counter(row.get("entity_type") for row in entities.values())
    return {"method_version": VERSION, "read_only": True, "entities_merged": False, "new_assertions": 0,
            "canonicalization_proposals": _canonical_proposals(entities, refs, sources),
            "communities": communities, "community_method": "connected_components_positive_assertions",
            "community_interpretation": "Deterministic connected components, not Leiden communities or verified semantic themes. Labels quote existing entity labels; source independence and scientific truth are not established.",
            "counts": {"input_entities": len(raw_entities), "eligible_entities": len(entities),
                       "positive_entity_edges": len(edges), "components": len(communities),
                       "isolates": sum(row["isolate"] for row in communities)},
            "scientific_type_counts": {key: sum(type_counts[kind] for kind in kinds) for key, kinds in _SCIENTIFIC_TYPES.items() if any(type_counts[kind] for kind in kinds)},
            "classification_type_mapping": {key: list(value) for key, value in _SCIENTIFIC_TYPES.items()},
            "excluded": dict(sorted(excluded.items())), "limits": {"max_nodes": MAX_NODES, "max_edges": MAX_EDGES},
            "partial_extraction": bool(graph.get("partial_extraction")), "review_required": True}
