"""Owner-only cancel of queued graph runs; local files only."""
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.api import research_runs
from app.repository.knowledge_pipeline.store import read_json


class FakeStore:
    def __init__(self, root):
        self.root = Path(root)

    def path(self, run_id):
        path = self.root / run_id
        if not path.is_dir():
            raise FileNotFoundError(run_id)
        return path

    @contextmanager
    def lock(self, path):
        yield

    def describe(self, run_id):
        return read_json(self.path(run_id) / "state.json")

    def state(self, path, status, stage, **details):
        value = {"run_id": path.name, "status": status, "stage": stage, **details}
        (path / "state.json").write_text(json.dumps(value))
        return value


class CancelRunTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.store = FakeStore(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def run_dir(self, run_id, status, job_status):
        path = Path(self.temporary.name) / run_id
        path.mkdir()
        (path / "state.json").write_text(json.dumps({"run_id": run_id, "status": status, "stage": "ingest"}))
        (path / ".job.json").write_text(json.dumps({"run_id": run_id, "status": job_status}))
        return path

    def test_queued_run_is_cancelled_and_leaves_the_queue(self):
        path = self.run_dir("r1", "queued", "queued")
        result = research_runs.cancel_queued_run(self.store, "r1")
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["cancelled"])
        self.assertEqual(read_json(path / ".job.json")["status"], "cancelled")

    def test_running_and_released_runs_are_refused(self):
        self.run_dir("r2", "running", "running")
        self.run_dir("r3", "released", "completed")
        for run_id in ("r2", "r3"):
            with self.subTest(run_id=run_id), self.assertRaises(ValueError):
                research_runs.cancel_queued_run(self.store, run_id)

    def test_route_requires_the_owner_token(self):
        token = "t" * 40
        with patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": token}):
            for header in (None, "wrong", "t" * 39):
                with self.subTest(header=header), self.assertRaises(HTTPException) as caught:
                    asyncio.run(research_runs.cancel_run("r1", header))
                self.assertEqual(caught.exception.status_code, 403)
        with patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": ""}), self.assertRaises(HTTPException):
            asyncio.run(research_runs.cancel_run("r1", ""))


class CancelledRunListingTests(unittest.TestCase):
    def test_cancelled_runs_leave_the_listing(self):
        from app.repository.knowledge_pipeline.store import RunStore
        with tempfile.TemporaryDirectory() as root:
            store = RunStore(Path(root), "test-org")
            for run_id in ("a", "b"):
                (store.root / run_id).mkdir()
            summaries = {"a": {"run_id": "a", "created_at": "1", "status": "failed", "cancelled": True},
                         "b": {"run_id": "b", "created_at": "2", "status": "queued"}}
            with patch.object(RunStore, "summary", lambda self, run_id: summaries[run_id]):
                listed = store.list_runs()
            self.assertEqual([item["run_id"] for item in listed["items"]], ["b"])
            self.assertEqual(listed["total"], 1)


if __name__ == "__main__":
    unittest.main()
