"""Corpus preparation and passage readiness without any inference or network."""
import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import graph_networks, repository
from app.repository.knowledge_pipeline.jobs import GraphScheduler, SHARED_WORKSPACE
from app.repository.knowledge_pipeline.registered_extraction import registered_documents
from app.repository.knowledge_pipeline.store import RunStore, write_json
from app.repository.processing_jobs import ProcessingScheduler
from test import test_document_graph_inventory as fixtures

OWNER_TOKEN = "owner-token-for-tests-0123456789abcdef"


class GraphLibraryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.DocumentGraphInventoryTests("test_unknown_material_has_no_eligible_input")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.scheduler = ProcessingScheduler(self.root / "processing_jobs")
        self.graphs = GraphScheduler(RunStore(self.root / "research_runs", SHARED_WORKSPACE))
        for target, value in (("app.repository.processing_jobs.get_processing_scheduler", self.scheduler),
                              ("app.repository.document_graph_runtime.get_scheduler", self.graphs)):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        configured = patch.object(repository, "ai_chat_configured", return_value=True)
        configured.start()
        self.addCleanup(configured.stop)
        app = FastAPI()
        app.include_router(graph_networks.router, prefix="/api/v1")
        owner = patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": OWNER_TOKEN})
        owner.start()
        self.addCleanup(owner.stop)
        self.client = TestClient(app, headers={"X-Workbench-Admin-Token": OWNER_TOKEN})
        self.addCleanup(self.client.close)

    def create_run(self, status="queued", expected=(), validated=()):
        documents = registered_documents(self.fixture.material, [self.fixture.file])
        run = self.graphs.store.create(documents, {"ontology": {"version": "test"}}, "test")
        path = self.graphs.store.path(run["run_id"])
        self.graphs.store.state(path, status, "primary")
        write_json(path / "primary_batches.json", [{"batch_id": item} for item in expected])
        for item in validated:
            write_json(path / "processed" / (item + ".json"), {"rejections": []})
        return run["run_id"]

    def test_inventory_is_read_only_and_accounts_for_unprocessed_attachments(self):
        with patch("pathlib.Path.write_text", side_effect=AssertionError("GET wrote a file")), \
                patch("pathlib.Path.mkdir", side_effect=AssertionError("GET created a directory")):
            response = self.client.get("/api/v1/graph-networks/library/preparation")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["counts"]["files"], 2)
        self.assertEqual(response.json()["counts"]["needs_text"], 1)
        self.assertEqual(response.json()["counts"]["not_prepared"], 1)
        self.assertNotIn(str(self.root), response.text)
        self.assertNotIn("第一頁", response.text)

    def test_queue_is_durable_idempotent_and_requires_no_browser_or_inference(self):
        first = self.client.post("/api/v1/graph-networks/library/preparation")
        second = self.client.post("/api/v1/graph-networks/library/preparation")
        self.assertEqual(first.status_code, 202, first.text)
        self.assertEqual(first.json()["jobs"], second.json()["jobs"])
        self.assertEqual(first.json()["submitted_count"], 1)
        job = self.scheduler.get(first.json()["jobs"][0]["job_id"])
        self.assertEqual(job["stages"], ["extract", "graph"])
        self.assertEqual(self.client.get("/api/v1/graph-networks/library/preparation").json()["counts"]["processing"], 2)

    def test_queue_reuses_readable_text_without_requesting_ocr(self):
        self.fixture.add_segment("file-b", "Readable second file.")
        result = self.client.post("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(self.scheduler.get(result["jobs"][0]["job_id"])["stages"], ["graph"])

    def test_preparation_done_does_not_claim_queued_graph_is_complete(self):
        run_id = self.create_run()
        job = self.scheduler.enqueue(self.fixture.material, ("graph",))
        self.scheduler.update(job["job_id"], status="done", completed_stages={"graph": {"result": {"run_id": run_id}}})
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["counts"]["processing"], 1)
        self.assertEqual(result["counts"]["candidate_ready"], 0)

    def test_missing_passages_are_not_counted_as_ready(self):
        self.create_run("awaiting_review", expected=("one", "two"), validated=("one",))
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["counts"]["needs_attention"], 1)
        self.assertEqual(result["counts"]["candidate_ready"], 0)
        file = next(row for row in result["materials"][0]["files"] if row["file_id"] == self.fixture.file)
        self.assertEqual(file["run"]["pending_batch_count"], 1)

    def test_owner_cancelled_duplicate_does_not_hide_the_files_real_state(self):
        self.create_run("awaiting_review", expected=("one",), validated=("one",))
        duplicate = self.create_run("failed")
        path = self.graphs.store.path(duplicate)
        self.graphs.store.state(path, "failed", "ingest", cancelled=True)
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["counts"]["candidate_ready"], 1)
        self.assertEqual(result["counts"]["needs_attention"], 0)

    def test_file_with_only_a_cancelled_run_is_not_prepared(self):
        duplicate = self.create_run("failed")
        self.graphs.store.state(self.graphs.store.path(duplicate), "failed", "ingest", cancelled=True)
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["counts"]["needs_attention"], 0)
        self.assertEqual(result["counts"]["not_prepared"], 1)

    def test_rejected_checkpoint_is_not_validated_coverage(self):
        run_id = self.create_run("awaiting_review", expected=("one",), validated=("one",))
        write_json(self.graphs.store.path(run_id) / "processed" / "one.json", {"rejections": [{"reason": "bad evidence"}]})
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["counts"]["candidate_ready"], 0)
        self.assertEqual(result["counts"]["needs_attention"], 1)

    def test_library_preparation_requires_the_owner_token(self):
        for headers in ({"X-Workbench-Admin-Token": ""}, {"X-Workbench-Admin-Token": "wrong-token"}):
            response = self.client.post("/api/v1/graph-networks/library/preparation", headers=headers)
            self.assertEqual(response.status_code, 403, response.text)
        with TestClient(self.client.app) as anonymous:
            self.assertEqual(anonymous.post("/api/v1/graph-networks/library/preparation").status_code, 403)
            self.assertEqual(anonymous.get("/api/v1/graph-networks/library/preparation").status_code, 200)
        self.assertEqual(self.scheduler.pending(), [])

    def test_unconfigured_provider_does_not_submit_jobs(self):
        with patch.object(repository, "ai_chat_configured", return_value=False):
            response = self.client.post("/api/v1/graph-networks/library/preparation")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.scheduler.pending(), [])

    def test_reference_only_source_remains_in_the_register(self):
        with repository.get_connection() as connection:
            connection.execute("INSERT INTO materials (id,title,source_type,status,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                               ("reference", "Reference without a document", "other", "new", self.fixture.now, self.fixture.now))
        result = self.client.get("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(result["material_count"], 2)
        self.assertEqual(next(row for row in result["materials"] if row["material_id"] == "reference")["graph_status"], "document_needed")
        queued = self.client.post("/api/v1/graph-networks/library/preparation").json()
        self.assertEqual(queued["unavailable"][0]["material_id"], "reference")
