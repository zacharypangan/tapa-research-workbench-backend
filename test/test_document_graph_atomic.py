"""Atomic frames retain both original endpoints, counted referents and partial work."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from app.repository import document_graph_atomic as atomic
from app.repository.knowledge_pipeline.ontologies import ontology_template
from app.repository.research_ontology import ontology_template as research_template
from test.test_document_graph_candidates import unit

TEXT = "广西发现14件石拍，分布于11个地点。作者认为石拍是制作树皮布的工具。"


def endpoint(original, english, kind):
    return {"original": original, "english": english, "type": kind}


def link(subject, predicate, obj, quote):
    return {"subject": subject, "predicate": predicate, "object": obj, "quote": quote,
            "polarity": "positive", "epistemic_kind": "source_report"}


class TapaFixture:
    def __init__(self, override=None):
        self.override = override
        self.prompts = []

    def __call__(self, request):
        prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
        self.prompts.append(prompt)
        stage = prompt["stage"]
        if self.override:
            overridden = self.override(prompt)
            if overridden is not None:
                return overridden
        if stage == "translation":
            answer = {"english_text": "Fourteen stone beaters were found in Guangxi across eleven sites. The authors propose they were tools for making barkcloth."}
        elif stage == "links":
            answer = {"claims": [link(endpoint("石拍", "stone beater", "ToolForm"), "reported_at",
                endpoint("广西", "Guangxi", "Place"), "广西发现14件石拍")], "complete": True}
        elif stage == "counts":
            answer = {"counts": [{"subject": endpoint("石拍", "stone beaters", "Assemblage"), "value": value,
                "counted_text": counted, "quote": "广西发现14件石拍，分布于11个地点。", "polarity": "positive"}
                for value, counted in ((14, "14件石拍"), (11, "石拍，分布于11个地点"))], "complete": True}
        elif stage == "recovery":
            answer = {"functions": [{"tool": endpoint("石拍", "stone beater", "ToolForm"),
                "activity_original": "制作树皮布", "activity_english": "making barkcloth",
                "quote": "作者认为石拍是制作树皮布的工具。", "polarity": "positive"}], "complete": True}
        else:
            raise AssertionError(stage)
        return response(answer)


def response(answer):
    return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {"content": json.dumps(answer, ensure_ascii=False)}})


class AtomicDocumentTests(unittest.IsolatedAsyncioTestCase):
    def test_translated_numeric_values_preserve_sign_and_notation(self):
        self.assertNotEqual(atomic._numbers("−81.3%"), atomic._numbers("81.3%"))
        self.assertEqual(atomic._numbers("−1,234.5"), atomic._numbers("-1234.5"))
        self.assertEqual(atomic._numbers("+1,25e-3"), atomic._numbers("0.00125"))

    async def test_unnamed_location_count_does_not_create_a_place_identity(self):
        def override(prompt):
            if prompt["stage"] == "links":
                return response({"claims": [link(endpoint("石拍", "stone beaters", "ArchaeologicalObject"),
                    "has_reported_place_context", endpoint("11个地点", "11 sites", "Place"),
                    "广西发现14件石拍，分布于11个地点。")], "complete": True})
        result = await self.extract(TapaFixture(override))
        self.assertFalse(any(e["label_original"] == "11个地点" for e in result["entities"]))
        self.assertTrue(any("unnamed_location_group" in r["reason"] for r in result["rejections"]))
        self.assertTrue(any(c["predicate"] == "proposed_function" for c in result["assertions"]))

    async def extract(self, fixture, text=TEXT, ontology=None, **options):
        return await atomic.provider([unit(text)], ontology or ontology_template("tapa"),
            "http://localhost:11434", "test", transport=httpx.MockTransport(fixture), **options)

    async def test_atomic_links_count_and_full_function_have_exact_original_anchors(self):
        fixture = TapaFixture()
        result = await self.extract(fixture)
        self.assertEqual([p["stage"] for p in fixture.prompts], ["translation", "recovery", "counts", "links"])
        counts = [c["value"] for c in result["assertions"] if c["predicate"] == "reported_count"]
        self.assertEqual(counts, [14])
        self.assertTrue(any("count_referent" in row["reason"] for row in result["rejections"]))
        self.assertEqual(sum("object_id" in c for c in result["assertions"]), 2)
        by_id = {e["entity_id"]: e for e in result["entities"]}
        function = next(c for c in result["assertions"] if c["predicate"] == "proposed_function")
        self.assertEqual(by_id[function["object_id"]]["label_original"], "制作树皮布")
        self.assertEqual(function["epistemic_kind"], "author_interpretation")
        self.assertEqual(by_id[next(c for c in result["assertions"] if c["predicate"] == "reported_count")["subject_id"]]["entity_type"], "Assemblage")
        for quote in result["evidence"]:
            for selection in quote["character_locator"]["spans"]:
                self.assertEqual(TEXT[selection["start"]:selection["end"]], quote["text"])

    async def test_unanchored_quote_or_unknown_endpoint_is_rejected(self):
        for invalid in ("quote", "endpoint", "predicate"):
            with self.subTest(invalid=invalid):
                def override(prompt):
                    if prompt["stage"] == "links":
                        row = link(endpoint("石拍", "stone beater", "ToolForm"), "reported_at", endpoint("广西", "Guangxi", "Place"), "广西发现14件石拍")
                        if invalid == "quote":
                            row["quote"] = "广西博物馆发现了石拍。"
                        elif invalid == "endpoint":
                            row["object"]["original"] = "不存在的地点"
                        else:
                            row["predicate"] = "invented_relationship"
                        return response({"claims": [row], "complete": True})
                    if prompt["stage"] in {"counts", "recovery"}:
                        return response({"counts" if prompt["stage"] == "counts" else "functions": [], "complete": True})
                result = await self.extract(TapaFixture(override))
                self.assertEqual(result["assertions"], [])
                self.assertEqual(result["entities"], [])
                self.assertTrue(result["rejections"])

    async def test_count_frame_cannot_smuggle_an_object_to_bypass_count_referent_guard(self):
        def override(prompt):
            if prompt["stage"] == "counts":
                row = {"subject": endpoint("石拍", "stone beaters", "Assemblage"), "value": 11,
                    "counted_text": "11个地点", "quote": "广西发现14件石拍，分布于11个地点。", "polarity": "positive",
                    "object": endpoint("广西", "Guangxi", "Place")}
                return response({"counts": [row], "complete": True})
        result = await self.extract(TapaFixture(override))
        self.assertFalse(any(c["predicate"] == "reported_count" for c in result["assertions"]))
        self.assertTrue(any(row["window"] == 1 and "counts" in row["reason"] for row in result["rejections"]))

    async def test_discovery_is_not_recovered_as_a_tool_function(self):
        def override(prompt):
            if prompt["stage"] == "recovery":
                return response({"functions": [{"tool": endpoint("石拍", "stone beater", "ToolForm"),
                    "activity_original": "发现", "activity_english": "discovery", "quote": "广西发现14件石拍",
                    "polarity": "positive"}], "complete": True})
        result = await self.extract(TapaFixture(override))
        self.assertFalse(any(c["predicate"] == "proposed_function" for c in result["assertions"]))

    async def test_later_outage_keeps_earlier_function_and_stops_model_requests(self):
        def override(prompt):
            if prompt["stage"] == "counts":
                return httpx.Response(429)
        fixture = TapaFixture(override)
        result = await self.extract(fixture)
        self.assertEqual([p["stage"] for p in fixture.prompts], ["translation", "recovery", "counts"])
        self.assertEqual(len(result["assertions"]), 1)
        self.assertEqual(result["assertions"][0]["predicate"], "proposed_function")
        self.assertFalse(result["provider_metadata"]["complete"])
        self.assertTrue(any("provider_http_429" in row["reason"] for row in result["rejections"]))

    async def test_translation_cache_is_reused_and_corruption_is_retranslated(self):
        fixture = TapaFixture()
        with tempfile.TemporaryDirectory() as directory:
            await self.extract(fixture, cache_dir=directory)
            await self.extract(fixture, cache_dir=directory)
            self.assertEqual(sum(p["stage"] == "translation" for p in fixture.prompts), 1)
            next(Path(directory).glob("*.json")).write_text("not JSON")
            result = await self.extract(fixture, cache_dir=directory)
        self.assertEqual(sum(p["stage"] == "translation" for p in fixture.prompts), 2)
        self.assertTrue(result["provider_metadata"]["cache_diagnostics"])

    async def test_scientific_method_dataset_relation_is_recovered_and_deduplicated(self):
        text = "Method Alpha evaluates on Dataset Beta."
        stages = []
        def fixture(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            stages.append(prompt["stage"])
            if prompt["stage"] == "translation":
                return response({"english_text": prompt["input"]["original_text"]})
            if prompt["stage"] == "values":
                return response({"values": [], "complete": True})
            row = link(endpoint("Method Alpha", "Method Alpha", "Method"), "evaluates_on", endpoint("Dataset Beta", "Dataset Beta", "Dataset"), text)
            return response({"claims": [row], "complete": True})
        result = await self.extract(fixture, text, research_template("research"))
        self.assertEqual(stages, ["translation", "links", "values", "recovery"])
        self.assertEqual(len(result["assertions"]), 1)
        self.assertEqual(len(result["entities"]), 2)
        self.assertEqual(result["assertions"][0]["predicate"], "evaluates_on")

    async def test_overlapping_windows_do_not_duplicate_same_atomic_source_claim(self):
        quote = "Stone beaters occur in Guangxi."
        text = "x" * 80 + quote + " " * 70
        def fixture(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            stage = prompt["stage"]
            if stage == "translation":
                return response({"english_text": prompt["input"]["original_text"]})
            if stage == "links":
                rows = [link(endpoint("Stone beaters", "stone beaters", "ToolForm"), "reported_at", endpoint("Guangxi", "Guangxi", "Place"), quote)] if quote in prompt["input"]["original_text"] else []
                return response({"claims": rows, "complete": True})
            return response({"counts" if stage == "counts" else "functions": [], "complete": True})
        with patch.dict(atomic.LIMITS, {"context_chars": 120, "overlap_chars": 50}):
            result = await self.extract(fixture, text)
        self.assertGreater(len(result["provider_metadata"]["coverage"]), 1)
        self.assertEqual(len(result["assertions"]), 1)
        self.assertEqual(len(result["entities"]), 2)

    async def test_scientific_metric_value_is_grounded_and_unanchored_value_is_withheld(self):
        text = "Accuracy was 81.3% on Dataset Beta."
        for original_value, english_value, retained in (("81.3%", "81.3%", True), ("99.9%", "99.9%", False), ("81.3%", "99.9%", False)):
            with self.subTest(original_value=original_value, english_value=english_value):
                def fixture(request):
                    prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
                    stage = prompt["stage"]
                    if stage == "translation":
                        return response({"english_text": text})
                    if stage == "values":
                        return response({"values": [{"subject": endpoint("Accuracy", "accuracy", "Metric"),
                            "value_original": original_value, "value_english": english_value,
                            "quote": text, "polarity": "positive", "epistemic_kind": "source_report"}], "complete": True})
                    return response({"claims": [], "complete": True})
                result = await self.extract(fixture, text, research_template("research"))
                values = [claim for claim in result["assertions"] if claim["predicate"] == "reported_value"]
                self.assertEqual(len(values), 1 if retained else 0)
                if retained:
                    self.assertEqual(values[0]["value"], "81.3%")
                    self.assertEqual(result["entities"][0]["label_original"], "Accuracy")
                    for quote in result["evidence"]:
                        for selection in quote["character_locator"]["spans"]:
                            self.assertEqual(text[selection["start"]:selection["end"]], quote["text"])
                else:
                    self.assertTrue(any("values" in row["reason"] for row in result["rejections"]))

    async def test_original_measurement_is_authoritative_and_english_is_unverified_audit_only(self):
        cases = (("Latency was 2 ms.", "Latency", "2 ms", "2 s", True),
                 ("误差为−2 毫秒。", "误差", "−2 毫秒", "-2 milliseconds", True),
                 ("误差为−2 毫秒。", "误差", "−2 毫秒", "2 milliseconds", False),
                 ("准确率为８１．３％。", "准确率", "８１．３％", "81.3 percent", True),
                 ("准确率为８１．３％。", "准确率", "８１．３％", "81.3", False))
        for text, label, original, english, retained in cases:
            with self.subTest(original=original, proposed_english=english):
                def fixture(request):
                    prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
                    if prompt["stage"] == "translation":
                        return response({"english_text": "A source measurement is reported."})
                    if prompt["stage"] == "values":
                        return response({"values": [{"subject": endpoint(label, "measurement", "Metric"),
                            "value_original": original, "value_english": english, "quote": text,
                            "polarity": "positive", "epistemic_kind": "source_report"}], "complete": True})
                    return response({"claims": [], "complete": True})
                result = await self.extract(fixture, text, research_template("research"))
                values = [claim for claim in result["assertions"] if claim["predicate"] == "reported_value"]
                audits = result["provider_metadata"].get("value_translations", [])
                self.assertEqual(len(values), 1 if retained else 0)
                self.assertEqual(len(audits), 1 if retained else 0)
                if retained:
                    self.assertEqual(values[0]["value"], original)
                    audit = audits[0]
                    self.assertEqual(audit["original_value"], original)
                    self.assertEqual(audit["proposed_english_value"], english)
                    self.assertFalse(audit["translation_verified"])
                    self.assertTrue(audit["review_required"])
                    self.assertEqual(audit["claim_id"], values[0]["local_id"])
                    self.assertEqual(audit["assertion_id"], values[0]["assertion_id"])
                    selected = audit["source_selection"]
                    self.assertEqual(text[selected["start_char"]:selected["end_char"]], original)
                    self.assertNotIn(english, values[0]["rationale"])

    async def test_french_source_is_translated_before_scientific_extraction(self):
        text = "La méthode Alpha est évaluée sur le corpus Beta."
        stages = []
        def fixture(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            stage = prompt["stage"]
            stages.append(stage)
            if stage == "translation":
                return response({"english_text": "Method Alpha is evaluated on corpus Beta."})
            return response({"values" if stage == "values" else "claims": [], "complete": True})
        await self.extract(fixture, text, research_template("research"))
        self.assertEqual(stages[0], "translation")

    async def test_nominal_endpoint_cannot_be_a_complete_chinese_sentence(self):
        quote = "广西发现14件石拍，分布于11个地点。"
        def override(prompt):
            if prompt["stage"] == "links":
                row = link(endpoint(quote, "stone beaters", "ToolForm"), "reported_at", endpoint("广西", "Guangxi", "Place"), quote)
                return response({"claims": [row], "complete": True})
            if prompt["stage"] in {"counts", "recovery"}:
                return response({"counts" if prompt["stage"] == "counts" else "functions": [], "complete": True})
        result = await self.extract(TapaFixture(override))
        self.assertEqual(result["entities"], [])
        self.assertEqual(result["assertions"], [])
        self.assertTrue(any("sentence_is_not_nominal" in row["reason"] for row in result["rejections"]))

    async def test_plural_physical_object_counts_project_to_assemblage_only_after_grounding(self):
        for kind, value, counted, retained in (("ArchaeologicalObject", 14, "14件石拍", True),
                                               ("ToolInstance", 14, "14件石拍", True),
                                               ("ArchaeologicalObject", 11, "11个地点", False)):
            with self.subTest(kind=kind, value=value):
                def override(prompt):
                    stage = prompt["stage"]
                    if stage == "counts":
                        return response({"counts": [{"subject": endpoint("石拍", "stone beaters", kind), "value": value,
                            "counted_text": counted, "quote": "广西发现14件石拍，分布于11个地点。", "polarity": "positive"}], "complete": True})
                    if stage in {"links", "recovery"}:
                        return response({"claims" if stage == "links" else "functions": [], "complete": True})
                result = await self.extract(TapaFixture(override))
                projections = result["provider_metadata"].get("schema_projections", [])
                self.assertEqual(len(result["assertions"]), 1 if retained else 0)
                self.assertEqual(len(projections), 1 if retained else 0)
                if retained:
                    self.assertEqual(result["entities"][0]["entity_type"], "Assemblage")
                    self.assertEqual(projections[0]["from_type"], kind)
                    self.assertEqual(projections[0]["to_type"], "Assemblage")
                    self.assertTrue(projections[0]["review_required"])
                    self.assertEqual(projections[0]["claim_id"], result["provider_response"]["assertions"][0]["local_id"])
                    original = next(attempt["stage_response"] for attempt in result["provider_attempts"] if attempt["stage"] == "counts")
                    self.assertEqual(original["counts"][0]["subject"]["type"], kind)

    async def test_discovery_place_projection_is_weaker_audited_and_requires_exact_evidence(self):
        for text, quote, retained in ((TEXT, "广西发现14件石拍", True),
                                      ("石拍位于广西。", "石拍位于广西。", False),
                                      (TEXT, "在广西发现石拍。", False)):
            with self.subTest(quote=quote):
                def override(prompt):
                    stage = prompt["stage"]
                    if stage == "links":
                        return response({"claims": [link(endpoint("石拍", "stone beater", "ToolForm"), "found_in_context", endpoint("广西", "Guangxi", "Place"), quote)], "complete": True})
                    if stage in {"counts", "recovery"}:
                        return response({"counts" if stage == "counts" else "functions": [], "complete": True})
                result = await self.extract(TapaFixture(override), text)
                projections = result["provider_metadata"].get("schema_projections", [])
                self.assertEqual(len(result["assertions"]), 1 if retained else 0)
                self.assertEqual(len(projections), 1 if retained else 0)
                if retained:
                    self.assertEqual(result["assertions"][0]["predicate"], "has_reported_place_context")
                    self.assertEqual(projections[0]["from_predicate"], "found_in_context")
                    self.assertEqual(projections[0]["to_predicate"], "has_reported_place_context")
                    self.assertEqual(projections[0]["claim_id"], result["provider_response"]["assertions"][0]["local_id"])

    async def test_malformed_nested_count_subject_is_rejected_without_crashing(self):
        for subject in (None, [], "石拍", {"original": "石拍"}):
            with self.subTest(subject=subject):
                def override(prompt):
                    stage = prompt["stage"]
                    if stage == "counts":
                        return response({"counts": [{"subject": subject, "value": 14,
                            "counted_text": "14件石拍", "quote": "广西发现14件石拍", "polarity": "positive"}], "complete": True})
                    if stage in {"links", "recovery"}:
                        return response({"claims" if stage == "links" else "functions": [], "complete": True})
                result = await self.extract(TapaFixture(override))
                self.assertEqual(result["assertions"], [])
                self.assertTrue(any("counts" in row["reason"] for row in result["rejections"]))


if __name__ == "__main__":
    unittest.main()
