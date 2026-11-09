"""A reviewed synthetic table through the existing manual and assisted extractors."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from app.repository import document_graph_atomic
from app.repository.document_representation import extract_document
from app.repository.knowledge_pipeline.adapters import ingest_document
from app.repository.knowledge_pipeline.graph import build_release
from app.repository.knowledge_pipeline.processing import process_response
from app.repository.knowledge_pipeline.store import file_hash
from app.repository.research_ontology import ontology_template, ontology_templates
from app.repository.turmeric_pilot.extraction import TURMERIC_ONTOLOGY_ID
from app.repository.turmeric_pilot.ingest import prepare_table, transcribed_locator


class TurmericIngestTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.original = self.root / "synthetic-original.txt"
        self.original.write_text("Synthetic test source only\nála | living plant | Test Island\n", encoding="utf-8")
        self.csv = self.root / "synthetic.csv"
        self.data = ("\ufeffsource_row,source_cells,Form,Gloss,Locality\r\n"
                     "7,A7:C7,ála,living plant,Test Island\r\n"
                     "8,A8:C8,téke,prepared dye,Other Test Island\r\n").encode("utf-8")
        self.csv.write_bytes(self.data)
        self.source_locator = "workbench:material/example/file/source"
        self.table_locator = "p. 2 / table ~1"
        self.ontology = ontology_template("turmeric")

    def prepare(self, name="prepared"):
        directory = self.root / name
        manifest = prepare_table(self.csv, self.original, directory, source_locator=self.source_locator,
                                 table_locator=self.table_locator, reviewed_by="Fixture reviewer")
        return directory, manifest

    def ingest(self, path, name="ingested"):
        with patch("app.repository.document_representation.extract_document", side_effect=lambda *a, **kw:
                   extract_document(*a, cache_root=self.root / "cache", **kw)):
            return ingest_document(path, "DOC_001", "Synthetic table", self.root / name)

    def test_table_replays_exact_source_rows_and_anchors_reviewed_release(self):
        prepared, manifest = self.prepare()
        replay, replay_manifest = self.prepare("replayed")
        self.assertEqual(manifest, replay_manifest)
        self.assertEqual((prepared / "transcription.csv").read_bytes(), self.data)
        self.assertEqual(file_hash(prepared / "table.json"), manifest["derived"]["sha256"])
        first = self.ingest(prepared / "table.json")
        second = self.ingest(replay / "table.json", "replay-ingest")
        self.assertEqual(first["units"], second["units"])
        self.assertEqual(len(first["units"]), 2)
        unit = first["units"][0]
        locator = transcribed_locator(unit["locator"])
        self.assertEqual(unit["locator"]["json_pointer"], manifest["rows"][0]["json_pointer"])
        self.assertEqual(locator, {"source_sha256": file_hash(self.original), "csv_sha256": file_hash(self.csv),
                                  "source_locator": self.source_locator, "table_locator": self.table_locator,
                                  "row": "7", "cells": "A7:C7"})
        self.assertEqual(unit["text"], "Form: ála; Gloss: living plant; Locality: Test Island")
        entities = [{"local_id": name, "entity_type": kind, "label_original": label,
                     "evidence": [{"unit_id": unit["unit_id"], "quote": label}]}
                    for name, kind, label in (("form", "WordForm", "ála"), ("sense", "Sense", "living plant"))]
        claim = {"local_id": "sense_claim", "subject": "form", "predicate": "has_sense", "object": "sense",
                 "scope": {}, "polarity": "positive", "epistemic_kind": "source_report",
                 "rationale": "The reviewed row explicitly glosses the form.",
                 "evidence": [{"unit_id": unit["unit_id"], "quote": "Form: ála; Gloss: living plant"}]}
        output = process_response({"entities": entities, "assertions": [claim]}, first["units"], self.ontology)
        self.assertEqual(output["rejections"], [])
        accepted = [e["entity_id"] for e in output["entities"]] + [output["assertions"][0]["assertion_id"]]
        review = [{"candidate_id": ident, "decision": "accept", "actor_id": "fixture-reviewer",
                   "rationale": "Synthetic fixture checked", "at": "2026-11-09T00:00:00Z"} for ident in accepted]
        destination = self.root / "accepted"
        build_release(destination, self.ontology, [first["source"]], output["entities"], output["evidence"],
                      output["assertions"], [], review)
        graph = json.loads((destination / "graph.json").read_text())
        evidence = {e["evidence_id"]: e for e in graph["evidence"]}[graph["assertions"][0]["evidence_ids"][0]]
        self.assertEqual(evidence["text"], "Form: ála; Gloss: living plant")
        self.assertEqual(transcribed_locator(evidence["locator"]), locator)

    def test_bad_input_cannot_replace_an_existing_preparation(self):
        directory, _ = self.prepare()
        before = file_hash(directory / "table.json")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.csv.write_text("source_row,source_cells,Form\n1,A1,first\n1,A1,duplicate\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate source row"):
            self.prepare("invalid")
        self.assertFalse((self.root / "invalid").exists())
        self.assertEqual(file_hash(directory / "table.json"), before)

    def test_word_with_unknown_meaning_can_be_annotated_without_invented_endpoints(self):
        self.csv.write_text("source_row,source_cells,Form,Gloss\n3,A3:B3,ála,\n", encoding="utf-8")
        prepared, _ = self.prepare()
        unit = self.ingest(prepared / "table.json")["units"][0]
        quote = [{"unit_id": unit["unit_id"], "quote": "ála"}]
        output = process_response({"entities": [{"local_id": "form", "entity_type": "WordForm",
                                                  "label_original": "ála", "evidence": quote}],
                                   "assertions": [{"local_id": "record", "subject": "form", "predicate": "records_word_form",
                                                   "value": "ála", "scope": {}, "polarity": "positive",
                                                   "epistemic_kind": "source_report", "rationale": "Only the form is stated.",
                                                   "evidence": quote}]}, [unit], self.ontology)
        self.assertEqual(output["rejections"], [])
        self.assertEqual(output["assertions"][0]["value"], "ála")
        self.assertNotIn("object_id", output["assertions"][0])

    async def test_atomic_extraction_uses_profile_on_same_anchored_source_unit(self):
        self.assertIn("turmeric", {row["id"] for row in ontology_templates()})
        self.assertEqual(self.ontology["ontology_id"], TURMERIC_ONTOLOGY_ID)
        prepared, _ = self.prepare()
        unit = self.ingest(prepared / "table.json")["units"][0]
        stages = []

        def model(request):
            prompt = json.loads(json.loads(request.content)["messages"][1]["content"])
            stage = prompt["stage"]
            stages.append(stage)
            self.assertEqual(prompt["input"]["original_text"], unit["text"])
            if stage == "translation":
                answer = {"english_text": unit["text"]}
            elif stage == "links":
                self.assertIn("sense_reported_at", prompt["input"]["predicate_definitions"])
                frame = {"subject": {"original": "ála", "english": "ála", "type": "WordForm"},
                         "predicate": "has_sense",
                         "object": {"original": "living plant", "english": "living plant", "type": "Sense"},
                         "quote": "Form: ála; Gloss: living plant", "polarity": "positive", "epistemic_kind": "source_report"}
                bad = {**frame, "quote": "invented quote"}
                answer = {"claims": [frame, bad], "complete": True}
            else:
                answer = {"claims": [], "complete": True}
            return httpx.Response(200, json={"done": True, "done_reason": "stop", "message": {"content": json.dumps(answer)}})

        result = await document_graph_atomic.provider([unit], self.ontology, "http://localhost:11434", "fixture",
                                                       transport=httpx.MockTransport(model))
        self.assertEqual(stages, ["translation", "links", "recovery"])
        self.assertEqual([c["predicate"] for c in result["assertions"]], ["has_sense"])
        self.assertTrue(result["rejections"])
        self.assertTrue(all(transcribed_locator(e["locator"])["row"] == "7" for e in result["evidence"]))


if __name__ == "__main__":
    unittest.main()
