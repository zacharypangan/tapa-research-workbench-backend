"""Derived research navigation keeps evidence, identities and negative claims distinct."""
import copy
import unittest

from app.repository.graph_research_analysis import analyze_graph


def graph_fixture():
    graph = {"sources": [], "entities": [], "evidence": [], "assertions": [], "origin_decisions": []}
    for source in ("paper", "web"):
        graph["sources"].append({"source_id": source, "source_version_id": source + ":v1", "source_locator": "test:" + source})
    return graph


def entity(graph, identifier, label, kind="ToolForm", source="paper", **extra):
    ref = "quote:" + identifier
    graph["evidence"].append({"evidence_id": ref, "source_id": source, "source_version_id": source + ":v1", "text": label})
    graph["entities"].append({"entity_id": identifier, "entity_type": kind, "source_id": source,
                              "source_version_id": source + ":v1", "label_original": label,
                              "label_en": extra.pop("label_en", None), "evidence_ids": [ref], **extra})


def edge(graph, identifier, first, second, polarity="positive", **extra):
    graph["assertions"].append({"assertion_id": identifier, "subject_id": first, "object_id": second,
                                "source_id": "paper", "source_version_id": "paper:v1", "predicate": "related_to",
                                "polarity": polarity, "evidence_ids": ["quote:" + first], **extra})


class GraphResearchAnalysisTests(unittest.TestCase):
    def test_cross_source_category_proposal_preserves_members_versions_and_evidence(self):
        graph = graph_fixture()
        entity(graph, "a", "石 拍", label_en="stone beater")
        entity(graph, "b", "石拍", source="web", label_en="Stone beater")
        original = copy.deepcopy(graph)
        result = analyze_graph(graph)
        self.assertEqual(graph, original)
        self.assertEqual(len(result["canonicalization_proposals"]), 1)
        proposal = result["canonicalization_proposals"][0]
        self.assertEqual(proposal["member_entity_ids"], ["a", "b"])
        self.assertTrue(proposal["cross_source"])
        self.assertFalse(proposal["entities_merged"])
        self.assertFalse(proposal["identity_established"])
        self.assertEqual({m["source_version_id"] for m in proposal["members"]}, {"paper:v1", "web:v1"})
        self.assertEqual(proposal["evidence_ids"], ["quote:a", "quote:b"])
        self.assertEqual(proposal["review_status"], "needs_specialist_review")

    def test_english_matches_are_weaker_and_physical_names_are_not_canonicalized(self):
        graph = graph_fixture()
        entity(graph, "a", "石拍", label_en="stone beater")
        entity(graph, "b", "tapa beater", source="web", label_en="stone beater")
        for kind in ("ArchaeologicalObject", "ToolInstance", "Assemblage", "Place", "Person", "Author", "Dataset"):
            entity(graph, kind + "1", "same name", kind)
            entity(graph, kind + "2", "same name", kind, "web")
        proposals = analyze_graph(graph)["canonicalization_proposals"]
        self.assertEqual(len(proposals), 1)
        self.assertTrue(proposals[0]["translation_involved"])
        self.assertEqual(proposals[0]["strength"], "weaker_translation_candidate")

    def test_incompatible_types_scopes_and_unversioned_typologies_do_not_group(self):
        graph = graph_fixture()
        entity(graph, "a", "beater", "ToolForm", scope={"case_id": "case-a"})
        entity(graph, "b", "beater", "ToolForm", "web", scope={"case_id": "case-b"})
        entity(graph, "c", "beater", "Concept")
        entity(graph, "d", "Type I", "TypeCategory")
        entity(graph, "e", "Type I", "TypeCategory", "web")
        self.assertEqual(analyze_graph(graph)["canonicalization_proposals"], [])

    def test_rejected_entities_and_claims_are_excluded_and_nonpositive_edges_do_not_connect(self):
        graph = graph_fixture()
        for identifier in ("a", "b", "c", "d", "e"):
            entity(graph, identifier, identifier)
        edge(graph, "ab", "a", "b")
        edge(graph, "bc", "b", "c", "negative")
        edge(graph, "cd", "c", "d", "uncertain")
        edge(graph, "ad", "a", "d")
        edge(graph, "ae", "a", "e")
        graph["origin_decisions"] = [{"candidate_id": "ad", "decision": "reject"}, {"candidate_id": "e", "decision": "reject"}]
        result = analyze_graph(graph)
        self.assertEqual(result["counts"]["eligible_entities"], 4)
        self.assertEqual(result["counts"]["positive_entity_edges"], 1)
        self.assertEqual([row["member_entity_ids"] for row in result["communities"]], [["a", "b"], ["c"], ["d"]])
        self.assertEqual(result["counts"]["isolates"], 2)
        self.assertEqual(result["excluded"]["rejected_entities"], 1)
        self.assertEqual(result["communities"][0]["assertion_ids"], ["ab"])

    def test_source_mismatch_missing_quotes_and_version_mismatch_cannot_enter_analysis(self):
        graph = graph_fixture()
        for identifier in ("a", "b", "c", "d"):
            entity(graph, identifier, "stone beater")
        graph["evidence"][1]["source_id"] = "web"
        graph["evidence"][2]["text"] = ""
        graph["evidence"][3]["source_version_id"] = "paper:v0"
        result = analyze_graph(graph)
        self.assertEqual(result["counts"]["eligible_entities"], 1)
        self.assertEqual(result["excluded"]["entities_without_matching_source_evidence"], 3)

    def test_components_are_deterministic_extractive_and_count_scientific_types(self):
        graph = graph_fixture()
        kinds = ["ResearchQuestion", "Method", "Dataset", "Metric", "Hypothesis", "Author", "Result"]
        for kind in kinds:
            entity(graph, kind, kind, kind)
        edge(graph, "question-method", "ResearchQuestion", "Method")
        before = analyze_graph(graph)
        graph["entities"].reverse()
        graph["assertions"].reverse()
        after = analyze_graph(graph)
        self.assertEqual(before, after)
        self.assertEqual(before["scientific_type_counts"], {kind: 1 for kind in kinds})
        self.assertEqual(before["community_method"], "connected_components_positive_assertions")
        self.assertFalse(before["communities"][0]["semantic_theme_established"])
        self.assertIn("ResearchQuestion", before["communities"][0]["summary"])
        self.assertEqual(before["communities"][0]["source_version_ids"], ["paper:v1"])

    def test_limits_fail_explicitly_and_duplicate_identities_are_invalid(self):
        graph = graph_fixture()
        graph["entities"] = [{}] * 5001
        with self.assertRaisesRegex(ValueError, "at most"):
            analyze_graph(graph)
        graph = graph_fixture()
        graph["assertions"] = [{}] * 20001
        with self.assertRaisesRegex(ValueError, "at most"):
            analyze_graph(graph)
        graph = graph_fixture()
        entity(graph, "a", "a")
        graph["entities"].append(copy.deepcopy(graph["entities"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate entity_id"):
            analyze_graph(graph)

    def test_positive_derived_markers_do_not_make_reported_components(self):
        for marker in ({"layer": "concept_alignment"}, {"epistemic_kind": "inference"},
                       {"derived_from_assertion_id": "premise"}, {"recovery_method": "exact_literal_entity_recovery"},
                       {"origin": "literal_relation_recovery"}, {"scientific_status": "source_claim_reexpression"}):
            with self.subTest(marker=marker):
                graph = graph_fixture()
                entity(graph, "a", "first")
                entity(graph, "b", "second")
                edge(graph, "derived", "a", "b", **marker)
                result = analyze_graph(graph)
                self.assertEqual(result["counts"]["positive_entity_edges"], 0)
                self.assertEqual(result["counts"]["isolates"], 2)

    def test_assertion_evidence_cannot_connect_a_foreign_source_endpoint(self):
        graph = graph_fixture()
        entity(graph, "a", "first", source="paper")
        entity(graph, "b", "second", source="web")
        edge(graph, "foreign", "a", "b")
        result = analyze_graph(graph)
        self.assertEqual(result["counts"]["positive_entity_edges"], 0)
        self.assertEqual(result["counts"]["isolates"], 2)

    def test_assertion_and_endpoint_versions_must_agree(self):
        graph = graph_fixture()
        entity(graph, "a", "first")
        entity(graph, "b", "second")
        edge(graph, "stale", "a", "b", source_version_id="paper:v0")
        result = analyze_graph(graph)
        self.assertEqual(result["counts"]["positive_entity_edges"], 0)
        self.assertEqual(result["excluded"]["edges_with_foreign_or_unverified_endpoint_versions"], 1)


if __name__ == "__main__":
    unittest.main()
