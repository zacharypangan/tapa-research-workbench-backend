"""Bounded payloads preserve source evidence and never fabricate graph edges."""
import copy
import unittest

from app.repository.graph_views import network_view


def fixture_graph(count=20):
    return {
        "sources": [{"source_id": "source", "title": "Research source"}],
        "entities": [{"entity_id": f"e{index:03d}", "source_id": "source", "entity_type": "Concept",
                      "label_original": f"Concept {index}", "evidence_ids": [f"q{index:03d}"]} for index in range(count)],
        "evidence": [{"evidence_id": f"q{index:03d}", "source_id": "source", "text": f"Exact quotation {index}",
                      "locator": {"page": index + 1}} for index in range(count)],
        "assertions": [{"assertion_id": f"a{index:03d}", "subject_id": f"e{index:03d}",
                        "object_id": f"e{index + 1:03d}", "source_id": "source", "predicate": "related_to",
                        "polarity": "positive", "scope": {}, "evidence_ids": [f"q{index:03d}"]} for index in range(count - 1)],
        "alignments": [], "inferences": [], "origin_decisions": [], "partial_extraction": False,
    }


class GraphViewTests(unittest.TestCase):
    def test_large_overview_has_bounded_nodes_statements_and_resolved_evidence(self):
        graph = fixture_graph(1000)
        original = copy.deepcopy(graph)
        result = network_view(graph, limit=40)
        ids = {row["entity_id"] for row in result["entities"]}
        quotes = {row["evidence_id"] for row in result["evidence"]}
        self.assertEqual(len(ids), 40)
        self.assertTrue(result["view"]["truncated"])
        self.assertEqual(result["view"]["total_entities"], 1000)
        for row in result["assertions"]:
            self.assertIn(row["subject_id"], ids)
            self.assertIn(row["object_id"], ids)
            self.assertTrue(set(row["evidence_ids"]).issubset(quotes))
        self.assertEqual(graph, original)

    def test_exact_one_and_two_hop_neighborhoods(self):
        graph = fixture_graph()
        one = network_view(graph, "e005", hops=1)
        two = network_view(graph, "e005", hops=2)
        self.assertEqual({row["entity_id"] for row in one["entities"]}, {"e004", "e005", "e006"})
        self.assertEqual({row["entity_id"] for row in two["entities"]}, {"e003", "e004", "e005", "e006", "e007"})
        self.assertEqual(one["evidence"][0]["locator"], {"page": 5})

    def test_literals_stay_as_properties_and_do_not_expand_the_neighborhood(self):
        graph = fixture_graph()
        graph["assertions"].append({"assertion_id": "literal", "subject_id": "e005", "value": "e019",
                                    "predicate": "description", "source_id": "source", "evidence_ids": ["q005"]})
        result = network_view(graph, "e005", hops=1)
        self.assertNotIn("e019", {row["entity_id"] for row in result["entities"]})
        self.assertEqual(next(row for row in result["assertions"] if row["assertion_id"] == "literal")["value"], "e019")

    def test_rejected_entities_and_their_connections_are_omitted(self):
        graph = fixture_graph()
        graph["origin_decisions"] = [{"candidate_id": "e006", "decision": "reject"}]
        result = network_view(graph, "e005", hops=2)
        self.assertEqual({row["entity_id"] for row in result["entities"]}, {"e003", "e004", "e005"})
        with self.assertRaises(ValueError):
            network_view(graph, "e006")

    def test_suggestions_are_optional_and_keep_their_original_layer(self):
        graph = fixture_graph()
        graph["inferences"] = [{"inference_id": "suggestion", "subject_id": "e005", "object_id": "e019",
                                 "predicate": "possibly_same_concept", "evidence_ids": ["q005", "q019"], "scope": {}}]
        self.assertEqual(network_view(graph, "e005", include_suggestions=True)["inferences"], graph["inferences"])
        self.assertEqual(network_view(graph, "e005", include_suggestions=False)["inferences"], [])
        self.assertNotIn("e019", {row["entity_id"] for row in network_view(graph, "e005", include_suggestions=False)["entities"]})

    def test_context_entities_are_retained_without_becoming_reported_edges(self):
        graph = fixture_graph()
        graph["assertions"][5]["scope"] = {"place_id": "e019"}
        result = network_view(graph, "e005", limit=10)
        self.assertIn("e019", {row["entity_id"] for row in result["entities"]})
        self.assertFalse(any(row.get("object_id") == "e019" for row in result["assertions"]))

    def test_invalid_bounds_and_unknown_roots_fail_closed(self):
        for options in ({"limit": 1001}, {"limit": 0}, {"hops": 3}, {"entity_id": "missing"}):
            with self.assertRaises(ValueError):
                network_view(fixture_graph(), **options)
