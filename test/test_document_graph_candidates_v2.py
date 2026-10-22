"""Graphify-inspired boundary handling without losing original evidence offsets."""
import copy
import hashlib
import unittest
from unittest.mock import patch

import httpx

from app.repository import document_graph_candidates as v1
from app.repository import document_graph_candidates_v2 as v2
from app.repository.knowledge_pipeline.ontologies import ontology_template
from test.test_document_graph_candidates import Fixture, ONTOLOGY, TEXT, unit


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    def test_versioned_identity_is_distinct(self):
        self.assertNotEqual(v1.profile_identity(), v2.profile_identity())
        self.assertEqual(v1.ADAPTER_VERSION, "staged-document-candidates/1")
        self.assertEqual(v2.ADAPTER_VERSION, "staged-document-candidates/2")

    def test_boundary_preference_and_complete_exact_coverage(self):
        passage = "A" * 548 + ".\n\n" + "B" * 570 + "。" + "C" * 610
        source = unit(passage)
        old, _ = v1._windows([source])
        spans, windows = v2._windows([source])
        self.assertEqual(old[0]["end_char"], 600)
        self.assertEqual(spans[0]["end_char"], 551)
        self.assertGreater(len(windows), 0)
        self.assertEqual(spans[0]["start_char"], 0)
        self.assertEqual(spans[-1]["end_char"], len(passage))
        for current, following in zip(spans, spans[1:]):
            self.assertEqual(current["text"], passage[current["start_char"]:current["end_char"]])
            self.assertLessEqual(following["start_char"], current["end_char"])
            self.assertGreater(following["end_char"], current["end_char"])
        self.assertEqual(spans[-1]["text"], passage[spans[-1]["start_char"]:])

    def test_large_tapa_predicate_catalog_is_fully_partitioned(self):
        _, predicates = v2._catalog(ontology_template("tapa"))
        register = {"E1": {"entity_type": "Concept"}, "E2": {"entity_type": "ToolForm"}}
        applicable = v2._applicable_predicates(predicates, register)
        groups = v2._predicate_groups(applicable)
        self.assertEqual(len(groups), 2)
        self.assertEqual(set().union(*(set(group) for group in groups)), set(applicable))
        self.assertFalse(set(groups[0]) & set(groups[1]))
        self.assertGreater(v2.LIMITS["max_calls"], v1.LIMITS["max_calls"])

    async def test_validated_graph_uses_original_source_ranges(self):
        fixture = Fixture()
        result = await v2.provider([unit(TEXT)], ONTOLOGY, "https://gateway.invalid/model-gateway",
                                   "test-model", transport=httpx.MockTransport(fixture))
        self.assertEqual(len(result["entities"]), 4)
        self.assertEqual(len(result["assertions"]), 1)
        self.assertEqual(result["provider_metadata"]["adapter_version"], v2.ADAPTER_VERSION)
        self.assertEqual(result["provider_metadata"]["source_unit_hashes"]["p7"], hashlib.sha256(TEXT.encode()).hexdigest())
        for evidence in result["evidence"]:
            for span in evidence["character_locator"]["spans"]:
                self.assertEqual(TEXT[span["start"]:span["end"]], evidence["text"])

    async def test_entity_typing_cannot_invent_context_and_relation_catalog_compacts(self):
        fixture = Fixture()
        original = v2._applicable_predicates
        def inflated_catalog(predicates, register):
            return {name: {**rule, "definition": "x" * 5000}
                    for name, rule in original(predicates, register).items()}
        with patch.object(v2, "_applicable_predicates", side_effect=inflated_catalog):
            result = await v2.provider([unit(TEXT)], ONTOLOGY, "https://gateway.invalid/model-gateway",
                                       "test-model", transport=httpx.MockTransport(fixture))
        typing = next(prompt for _, _, prompt in fixture.requests if prompt["stage"] == "typing")
        schema = typing["output_schema"]["properties"]["types"]["items"]["properties"]["scope"]
        self.assertEqual(schema["properties"], {})
        self.assertFalse(schema["additionalProperties"])
        relation = next(row for row in result["provider_attempts"] if row["stage"] == "relations")
        self.assertEqual(relation["catalog_compaction"], "omit_predicate_definitions")
        self.assertEqual(len(result["assertions"]), 1)

    async def test_two_relation_passes_cover_large_catalog_and_keep_one_claim(self):
        ontology = copy.deepcopy(ONTOLOGY)
        ontology["predicates"].update({f"other_{index}": {} for index in range(20)})
        def respect_catalog(stage, answer, prompt, *_):
            if stage == "relations" and "uses_tool_form" not in prompt["input"]["predicates"]:
                answer["relations"] = []
        fixture = Fixture(respect_catalog)
        result = await v2.provider([unit(TEXT)], ontology, "https://gateway.invalid/model-gateway",
                                   "test-model", transport=httpx.MockTransport(fixture))
        relation_calls = [prompt for _, _, prompt in fixture.requests if prompt["stage"] == "relations"]
        self.assertEqual(len(relation_calls), 2)
        self.assertEqual(set().union(*(set(prompt["input"]["predicates"]) for prompt in relation_calls)),
                         set(ontology["predicates"]) - {"uses_material"})
        self.assertEqual(len(result["assertions"]), 1)


if __name__ == "__main__":
    unittest.main()
