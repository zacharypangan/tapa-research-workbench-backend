"""Bilingual extraction retains source anchors and rejects misplaced counts."""
import hashlib
import json
import tempfile
import unittest

import httpx

from app.repository import document_graph_english as english
from app.repository.knowledge_pipeline.ontologies import ontology_template
from app.api.model_tasks import prepare_gateway_request
from app.repository.knowledge_pipeline.service import ResearchPipeline, validate_config
from app.repository.knowledge_pipeline.store import RunStore, read_json
from pathlib import Path
from test.test_document_graph_candidates import unit

TEXT = "广西地区发现了14件石拍，分布于11个地点。作者认为石拍是制作树皮布的工具，石拍具有扁平拍打面。"


class Fixture:
    def __init__(self):
        self.prompts = []

    def __call__(self, request):
        body = json.loads(request.content)
        prompt = json.loads(body["messages"][1]["content"])
        self.prompts.append({**prompt, "output_schema": body["format"]} if isinstance(body.get("format"), dict) else prompt)
        stage = prompt["stage"]
        if stage == "translation":
            result = {"english_text": "Fourteen stone beaters were found in Guangxi across eleven sites. The authors propose they made barkcloth and have flat striking surfaces."}
        elif stage == "mentions":
            result = {"mentions": [{"original_text": original, "label_en": label, "entity_type": kind, "occurrence": 0}
                                   for original, label, kind in [("石拍", "stone beater", "ToolForm"), ("广西地区", "Guangxi", "Place"),
                                                                  ("扁平拍打面", "flat striking surface", "Feature"),
                                                                  ("制作树皮布", "making barkcloth", "ActivityType")]], "complete": True}
        elif stage in {"links", "attributes"}:
            data = prompt["input"]
            pairs, slots = english.claim_targets({"W1E1": {"entity_type": "ToolForm"}, "W1E2": {"entity_type": "Place"}, "W1E3": {"entity_type": "Feature"}, "W1E4": {"entity_type": "ActivityType"}},
                                               english.predicate_menu(ontology_template("tapa"), {"a": {"entity_type": "ToolForm"}, "b": {"entity_type": "Place"}, "c": {"entity_type": "Feature"}, "d": {"entity_type": "ActivityType"}})[0])
            pair = lambda obj: next(k for k,v in pairs.items() if v["subject"] == "W1E1" and v["object"] == obj)
            slot = lambda predicate: next(k for k,v in slots.items() if v["subject"] == "W1E1" and v["predicate"] == predicate)
            common = {"polarity": "positive", "epistemic_kind": "source_report", "rationale": "Explicit original wording."}
            result = {"links": [{**common, "predicate": "reported_at", "pair_id": pair("W1E2")},
                                {**common, "predicate": "has_feature", "pair_id": pair("W1E3")}],
                      "attributes": [{**common, "slot_id": slot("reported_count"), "value": "14", "original_value": "14", "counted_text": "14件石拍"},
                                     {**common, "slot_id": slot("reported_count"), "value": "11", "original_value": "11", "counted_text": "11个地点"},
                                     {**common, "slot_id": slot("proposed_function"), "value": "tools for making barkcloth", "original_value": "制作树皮布的工具", "counted_text": ""}],
                      "complete": True}
            result = {stage: result[stage], "complete": True}
        else:
            result = {"reviews": [{"claim_id": row["local_id"], "status": "supported", "reason": "Source supports this attributed candidate."}
                                   for row in prompt["input"]["claims"]]}
        return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {"content": json.dumps(result, ensure_ascii=False)}})


class EnglishGraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_pipeline_persists_attempt_audits_and_partial_grounded_claims(self):
        fixture = Fixture()
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.txt"
            source.write_text(TEXT)
            store = RunStore(Path(directory) / "runs", "test")
            config = validate_config({"ontology": ontology_template("tapa"), "processing": {"mode": "ollama"}})
            run = store.create([{"path": source, "title": "Chinese source", "locator": "test:source"}], config, "test")
            async def call(units, ontology):
                return await english.provider(units, ontology, "http://localhost:11434", "test", transport=httpx.MockTransport(fixture))
            pipeline = ResearchPipeline(store, provider=call)
            path = store.path(run["run_id"])
            self.assertIsNone(await pipeline._process(path, "primary", [unit(TEXT)], config))
            self.assertEqual(len(list((path / "provider_attempts").rglob("attempt-*.json"))), 5)
            saved = next((path / "rejected_batches").glob("*.json"))
            checkpoint = read_json(saved)
            self.assertEqual(len(checkpoint["validation"]["assertions"]), 4)
            self.assertEqual(checkpoint["processing_metadata"]["analysis_language"], "en")

    async def test_original_evidence_english_labels_links_and_count_referents(self):
        fixture = Fixture()
        result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                        transport=httpx.MockTransport(fixture))
        self.assertEqual(len(result["entities"]), 4)
        self.assertEqual(len(result["assertions"]), 4)
        self.assertEqual([a["attempt"] for a in result["provider_attempts"]], [1, 2, 3, 4, 5])
        self.assertEqual(sum("object_id" in row for row in result["assertions"]), 2)
        counts = [row["value"] for row in result["assertions"] if row["predicate"] == "reported_count"]
        self.assertEqual(counts, [14])
        self.assertTrue(any("count_referent" in row["reason"] for row in result["rejections"]))
        function = next(row for row in result["assertions"] if row["predicate"] == "proposed_function")
        self.assertEqual(function["epistemic_kind"], "author_interpretation")
        self.assertIn("Proposed English rendering", function["rationale"])
        self.assertEqual(result["provider_metadata"]["source_unit_hashes"]["p7"], hashlib.sha256(TEXT.encode()).hexdigest())
        for quote in result["evidence"]:
            for span in quote["character_locator"]["spans"]:
                self.assertEqual(TEXT[span["start"]:span["end"]], quote["text"])
        schema = next(prompt["output_schema"] for prompt in fixture.prompts if prompt["stage"] == "links")
        self.assertIn("pair_id", schema["properties"]["links"]["items"]["required"])
        attribute_schema = next(prompt["output_schema"] for prompt in fixture.prompts if prompt["stage"] == "attributes")
        self.assertIn("value", attribute_schema["properties"]["attributes"]["items"]["required"])
        self.assertNotIn("oneOf", json.dumps(schema))

    async def test_translation_cache_is_content_addressed_and_model_specific(self):
        fixture = Fixture()
        with tempfile.TemporaryDirectory() as directory:
            for model in ("test", "test", "other"):
                await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", model,
                                       transport=httpx.MockTransport(fixture), cache_dir=directory)
        self.assertEqual(sum(p["stage"] == "translation" for p in fixture.prompts), 2)

    def test_whitespace_mapping_copies_original_glyphs_and_rejects_semantic_fuzz(self):
        start, end, label, method = english.resolve_original("用石 拍制作", "石拍")
        self.assertEqual((start, end, label), (1, 4, "石 拍"))
        self.assertEqual(method, "whitespace_only_original_mapping")
        self.assertEqual(english.resolve_original("广西", "广西", 1)[2], "广西")
        with self.assertRaisesRegex(ValueError, "not_found"):
            english.resolve_original("石拍", "stone hammer")

    def test_source_spans_cover_original_without_splitting_only_at_spaces(self):
        text = ("这是石拍。" * 100) + "尾段"
        spans = english.source_spans([unit(text)])
        self.assertEqual("".join(row["text"] for row in spans), text)
        for row in spans:
            self.assertEqual(row["text"], text[row["start_char"]:row["end_char"]])

    def test_normal_api_batch_fits_window_budget_even_with_early_punctuation(self):
        text = ("短。" + "字" * 219) * 4 + "末" * 116
        self.assertEqual(len(text), 1000)
        spans = english.source_spans([unit(text)])
        self.assertLessEqual(len(spans), english.LIMITS["max_windows"])
        self.assertEqual("".join(row["text"] for row in spans), text)

    def test_count_grammar_requires_the_number_to_modify_the_subject(self):
        for text in ("14 件石拍", "石拍14件，"):
            self.assertTrue(english.count_matches_subject("14", "14", text, "石拍", text))
        for text in ("石拍分布于14个地点", "石拍14个地点", "-14件石拍"):
            self.assertFalse(english.count_matches_subject("14", "14", text, "石拍", text))
        self.assertTrue(english.count_matches_subject("14", "14", "14 stone beaters", "stone beaters", "14 stone beaters"))

    def test_paper_object_attributes_do_not_offer_category_definition_slot(self):
        register = {"a": {"entity_type": "ArchaeologicalObject"}, "b": {"entity_type": "Concept"}}
        predicates, _ = english.predicate_menu(ontology_template("tapa"), register)
        _, slots = english.claim_targets(register, predicates)
        self.assertFalse(any(row == {"subject": "a", "predicate": "has_definition"} for row in slots.values()))
        self.assertTrue(any(row == {"subject": "b", "predicate": "has_definition"} for row in slots.values()))

    def test_paper_schema_has_stable_report_and_interpretation_choices(self):
        register = {"a": {"entity_type": "ToolForm"}, "b": {"entity_type": "Place"}}
        ontology = ontology_template("tapa")
        predicates, _ = english.predicate_menu(ontology, register)
        props = english._schemas(ontology, "S1", register, predicates)["properties"]["links"]["items"]["properties"]
        self.assertEqual(props["polarity"]["enum"], ["positive", "negative", "uncertain"])
        self.assertEqual(props["epistemic_kind"]["enum"], ["source_report", "author_interpretation"])

    async def test_function_values_need_an_activity_and_aliases_need_naming_evidence(self):
        fixture = Fixture()
        def reply(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            if prompt["stage"] != "attributes":
                return fixture(request)
            slots = prompt["input"]["attribute_slots"]
            function = next(key for key, value in slots.items() if value == {"subject": "W1E1", "predicate": "proposed_function"})
            alias = next(key for key, value in slots.items() if value == {"subject": "W1E2", "predicate": "reported_alias"})
            common = {"polarity": "positive", "epistemic_kind": "source_report", "rationale": "Invalid candidate for guard regression.", "counted_text": ""}
            result = {"attributes": [{**common, "slot_id": function, "value": "11 locations", "original_value": "11个地点"},
                                     {**common, "slot_id": alias, "value": "stone beater", "original_value": "石拍"}], "complete": True}
            return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(result, ensure_ascii=False)}})
        result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test", transport=httpx.MockTransport(reply))
        self.assertEqual(len(result["assertions"]), 2)
        reasons = [row["reason"] for row in result["rejections"]]
        self.assertTrue(any("function_value_requires_grounded_activity" in reason for reason in reasons))
        self.assertTrue(any("alias_requires_explicit_naming_statement" in reason for reason in reasons))

    def test_existing_minpaku_gateway_preserves_intermediate_schema(self):
        ontology = ontology_template("tapa")
        register = {"E1": {"entity_type": "ToolForm"}, "E2": {"entity_type": "Place"}}
        predicates, _ = english.predicate_menu(ontology, register)
        schema = english._schemas(ontology, "S1", register, predicates)
        body = {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Synthetic fixture"}],
                "format": schema, "stream": False, "think": False, "keep_alive": 0,
                "options": {"num_ctx": 16384, "num_predict": 2048, "temperature": 0}}
        effective, timeout, audit = prepare_gateway_request("chat", body)
        self.assertEqual(effective["format"], schema)
        self.assertNotIn("max_entities", audit["effective_policy"])
        self.assertEqual(timeout, 80)

    def test_general_profile_supplies_ontology_compatible_pairs(self):
        register = {"a": {"entity_type": "Concept"}, "b": {"entity_type": "Concept"}}
        predicates, _ = english.predicate_menu(ontology_template("general"), register)
        pairs, _ = english.claim_targets(register, predicates)
        self.assertTrue(any("related_to" in row["predicates"] for row in pairs.values()))
        self.assertTrue(all(row["subject"] != row["object"] for row in pairs.values()))

    async def test_provider_outage_stops_before_later_source_sections(self):
        calls = []
        def fail(request):
            calls.append(request)
            return httpx.Response(429)
        result = await english.provider([unit("A sentence. " * 100)], ontology_template("tapa"), "http://localhost:11434", "test",
                                        transport=httpx.MockTransport(fail))
        self.assertEqual(len(calls), 1)
        self.assertTrue(any(row["status"] == "unprocessed" for row in result["provider_metadata"]["coverage"]))

    async def test_site_count_is_not_artifact_count_when_both_appear_in_one_phrase(self):
        text = "石拍分布于11个地点。"
        def reply(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            stage = prompt["stage"]
            if stage == "translation":
                result = {"english_text": "Stone beaters are distributed across eleven sites."}
            elif stage == "mentions":
                result = {"mentions": [{"original_text": "石拍", "label_en": "stone beater", "entity_type": "ToolForm", "occurrence": 0}], "complete": True}
            elif stage == "attributes":
                slot = next(key for key, value in prompt["input"]["attribute_slots"].items() if value["predicate"] == "reported_count")
                result = {"attributes": [{"slot_id": slot, "value": "11", "original_value": "11",
                    "counted_text": "石拍分布于11个地点", "polarity": "positive", "epistemic_kind": "source_report", "rationale": "Eleven sites are mentioned."}], "complete": True}
            elif stage == "verify":
                # Even an overconfident verifier must not bypass the referent guard.
                result = {"reviews": [{"claim_id": claim["local_id"], "status": "supported", "reason": "Matches original."}
                                      for claim in prompt["input"]["claims"]]}
            else:
                raise AssertionError(stage)
            return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(result, ensure_ascii=False)}})
        result = await english.provider([unit(text)], ontology_template("tapa"), "http://localhost:11434", "test",
                                        transport=httpx.MockTransport(reply))
        self.assertFalse(any(claim["predicate"] == "reported_count" for claim in result["assertions"]))
        self.assertTrue(any("count_referent" in row["reason"] for row in result["rejections"]))

    async def test_later_stage_outages_preserve_grounded_links_as_unverified(self):
        for failed_stage, expected_assertions in (("attributes", 2), ("verify", 4)):
            with self.subTest(stage=failed_stage):
                fixture = Fixture()
                def reply(request):
                    prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
                    return httpx.Response(429) if prompt["stage"] == failed_stage else fixture(request)
                result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                                transport=httpx.MockTransport(reply))
                self.assertEqual(len(result["assertions"]), expected_assertions)
                self.assertEqual(sum("object_id" in claim for claim in result["assertions"]), 2)
                self.assertTrue(result["provider_metadata"].get("verification_pending"))
                self.assertFalse(result["provider_metadata"]["complete"])
                self.assertTrue(any(f"english_{failed_stage}:provider_http_429" in row["reason"] for row in result["rejections"]))
                self.assertEqual(len(result["provider_response"]["assertions"]), expected_assertions)
                for quote in result["evidence"]:
                    for span in quote["character_locator"]["spans"]:
                        self.assertEqual(TEXT[span["start"]:span["end"]], quote["text"])

    async def test_unsupported_review_withholds_that_claim_while_retaining_other_links(self):
        fixture = Fixture()
        def reply(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            response = fixture(request)
            if prompt["stage"] == "verify":
                rejected_id = next(claim["local_id"] for claim in prompt["input"]["claims"] if claim["predicate"] == "reported_at")
                envelope = response.json()
                answer = json.loads(envelope["message"]["content"])
                next(review for review in answer["reviews"] if review["claim_id"] == rejected_id).update(status="unsupported", reason="Location link is unsupported.")
                envelope["message"]["content"] = json.dumps(answer)
                return httpx.Response(200, json=envelope)
            return response
        result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                        transport=httpx.MockTransport(reply))
        self.assertFalse(any(claim["predicate"] == "reported_at" for claim in result["assertions"]))
        self.assertTrue(any(claim["predicate"] == "has_feature" and "object_id" in claim for claim in result["assertions"]))
        self.assertTrue(any("claim_withheld_as_unsupported" in row["reason"] for row in result["rejections"]))

    async def test_unsupported_review_is_withheld_even_when_its_reason_is_malformed(self):
        for reason in ("", None):
            with self.subTest(reason=reason):
                fixture = Fixture()
                def reply(request):
                    prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
                    response = fixture(request)
                    if prompt["stage"] == "verify":
                        rejected_id = next(claim["local_id"] for claim in prompt["input"]["claims"] if claim["predicate"] == "reported_at")
                        envelope = response.json()
                        answer = json.loads(envelope["message"]["content"])
                        review = next(row for row in answer["reviews"] if row["claim_id"] == rejected_id)
                        review["status"] = "unsupported"
                        if reason is None:
                            review.pop("reason")
                        else:
                            review["reason"] = reason
                        envelope["message"]["content"] = json.dumps(answer)
                        return httpx.Response(200, json=envelope)
                    return response
                result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                                transport=httpx.MockTransport(reply))
                self.assertFalse(any(claim["predicate"] == "reported_at" for claim in result["assertions"]))
                self.assertFalse(result["provider_metadata"]["complete"])
                self.assertTrue(any(row["window"] == 1 and "verify" in row["reason"] for row in result["rejections"]))

    async def test_malformed_earlier_review_cannot_hide_a_later_unsupported_claim(self):
        fixture = Fixture()
        def reply(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            response = fixture(request)
            if prompt["stage"] == "verify":
                envelope = response.json()
                answer = json.loads(envelope["message"]["content"])
                answer["reviews"][0].update(status="supported", reason="")
                rejected_id = next(claim["local_id"] for claim in prompt["input"]["claims"] if claim["predicate"] == "has_feature" and "object" in claim)
                next(review for review in answer["reviews"] if review["claim_id"] == rejected_id).update(status="unsupported", reason="The feature link is unsupported.")
                envelope["message"]["content"] = json.dumps(answer)
                return httpx.Response(200, json=envelope)
            return response
        result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                        transport=httpx.MockTransport(reply))
        self.assertFalse(any(claim["predicate"] == "has_feature" and "object_id" in claim for claim in result["assertions"]))
        self.assertTrue(result["provider_metadata"].get("verification_pending"))
        self.assertFalse(result["provider_metadata"]["complete"])

    async def test_paper_profile_rejects_contextless_dates_vague_types_recovery_and_project_requests(self):
        cases = (
            ("assigned_period", "14", "14", "source_report", "temporal_literal_requires_context"),
            ("reported_alias", "different types", "石拍", "source_report", "uninformative_attribute_value"),
            ("reported_alias", "various", "石拍", "source_report", "uninformative_attribute_value"),
            ("proposed_function", "discovered", "发现", "source_report", "recovery_is_not_tool_function"),
            ("reported_alias", "stone beater", "石拍", "project_request", "epistemic_kind_outside_reading_profile"),
        )
        for predicate, value, original_value, epistemic, rejection in cases:
            with self.subTest(predicate=predicate, value=value, epistemic=epistemic):
                fixture = Fixture()
                def reply(request):
                    body = json.loads(request.content)
                    prompt = json.loads(body["messages"][1]["content"])
                    if prompt["stage"] == "attributes":
                        schema = body["format"]["properties"]["attributes"]["items"]["properties"]
                        self.assertEqual(schema["polarity"]["enum"], ["positive", "negative", "uncertain"])
                        self.assertEqual(schema["epistemic_kind"]["enum"], ["source_report", "author_interpretation"])
                        slot = next(key for key, target in prompt["input"]["attribute_slots"].items()
                                    if target["subject"] == "W1E1" and target["predicate"] == predicate)
                        answer = {"attributes": [{"slot_id": slot, "value": value, "original_value": original_value,
                            "counted_text": "", "polarity": "positive", "epistemic_kind": epistemic,
                            "rationale": "A proposed attribute from the original passage."}], "complete": True}
                        return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(answer, ensure_ascii=False)}})
                    return fixture(request)
                result = await english.provider([unit(TEXT)], ontology_template("tapa"), "http://localhost:11434", "test",
                                                transport=httpx.MockTransport(reply))
                self.assertFalse(any("value" in claim for claim in result["assertions"]))
                self.assertEqual(sum("object_id" in claim for claim in result["assertions"]), 2)
                self.assertTrue(any(rejection in row["reason"] for row in result["rejections"]))


if __name__ == "__main__":
    unittest.main()
