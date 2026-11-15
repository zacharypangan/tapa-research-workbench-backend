"""Small contract tests for the queue's staging boundary; no network or paid model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock
import importlib
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts" / "turmeric_intake"))
runner = importlib.import_module("batch_runner")
graph = runner.graph

from app.repository.knowledge_pipeline.adapters import _unit
from app.repository.knowledge_pipeline.ontologies import ontology_template


class DraftBoundaryTests(TestCase):
    def fixture(self, extra_unit=False, stale_verdict=False):
        text = "kesol means turmeric."
        unit = _unit("DOC", "DOC:1", {"kind": "pdf_page", "pdf_page": 9}, text)
        rid, bid, key = "source-test", "batch-test", "full-window"
        entities = [
            {"local_id": "f", "entity_type": "Concept", "label_original": "kesol",
             "scope": {}, "evidence": [{"unit_id": unit["unit_id"], "start_char": 0, "end_char": 5}]},
            {"local_id": "g", "entity_type": "Concept", "label_original": "turmeric", "scope": {},
             "evidence": [{"unit_id": unit["unit_id"], "start_char": 12, "end_char": 20}]},
        ]
        assertion = {"local_id": "source-gloss", "subject": "f", "object": "g", "predicate": "has_definition",
                     "polarity": "positive", "epistemic_kind": "source_report", "scope": {},
                     "rationale": "Candidate for specialist review.",
                     "evidence": [{"unit_id": unit["unit_id"], "start_char": 0, "end_char": len(text)}]}
        checked_claim = {"id": "source-gloss", "subject": "kesol", "predicate": "has_definition",
                         "object": "turmeric", "quote": text, "attribution": "source_report"}
        units = [unit]
        if extra_unit:
            units.append(_unit("DOC", "DOC:1", {"kind": "pdf_page", "pdf_page": 10}, "Unvisited source."))
        graph.save(graph.root / "snapshots" / (rid + ".json"),
                   {"info": {"status": "awaiting_annotations", "missing_batch_ids": [bid]},
                    "ontology": ontology_template("general"), "batches": [{"batch_id": bid, "units": units}]})
        graph.save(graph.root / "gpu-windows" / (key + ".json"),
                   {"offsets": [0, len(text)], "response": {"entities": entities, "assertions": [assertion]}})
        graph.save(graph.root / "verdicts" / (key + ".json"),
                   {"status": "screened", "claims_sha256": graph.digest([checked_claim]) if not stale_verdict else "other",
                    "verdict": {"source-gloss": "draft"}})
        p = graph.root / "progress.json"
        graph.save(p, [{"run_id": rid, "batch_id": bid, "key": key, "unit_id": unit["unit_id"], "status": "scanned"}])
        return p

    def test_dry_run_stages_exact_claim_without_api_access(self):
        with TemporaryDirectory() as tmp, mock.patch.object(graph, "root", Path(tmp)), mock.patch.object(graph, "req") as api:
            rows = runner.submit_drafts(self.fixture(), apply=False)
            api.assert_not_called()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["assertion_count"], 1)
            self.assertTrue((Path(tmp) / "draft-payloads/source-test.json").is_file())

    def test_partial_batch_and_stale_verdict_both_stay_local(self):
        for flags in ({"extra_unit": True}, {"stale_verdict": True}):
            with self.subTest(flags=flags), TemporaryDirectory() as tmp, mock.patch.object(graph, "root", Path(tmp)):
                self.assertEqual(runner.submit_drafts(self.fixture(**flags), apply=False), [])
