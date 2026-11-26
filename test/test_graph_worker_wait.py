"""Graph runs wait for the private GPU worker instead of failing (TUR-G2)."""
import asyncio
from pathlib import Path
import tempfile
import time
import unittest

from app.repository.knowledge_pipeline.jobs import GraphScheduler, SHARED_WORKSPACE
from app.repository.knowledge_pipeline.processing import ExtractionProviderError
from app.repository.knowledge_pipeline.service import ResearchPipeline, validate_config
from app.repository.knowledge_pipeline.store import RunStore, read_json
from test.test_knowledge_pipeline_service import ONTOLOGY


def unavailable(*_):
    raise ExtractionProviderError("Extraction provider returned HTTP 503",
                                  [{"attempt": n, "http_status": 503} for n in (1, 2, 3)])


class ProviderErrorClassificationTests(unittest.TestCase):
    def test_only_errors_that_never_reached_a_model_mean_unavailable(self):
        self.assertTrue(ExtractionProviderError("x", [{"http_status": 503}, {"error": "timeout"}]).provider_unavailable)
        self.assertTrue(ExtractionProviderError("x", [{"http_status": 504}]).provider_unavailable)
        self.assertFalse(ExtractionProviderError("x", []).provider_unavailable)
        self.assertFalse(ExtractionProviderError("x", [{"http_status": 401}]).provider_unavailable)
        self.assertFalse(ExtractionProviderError("x", [{"http_status": 502}]).provider_unavailable)
        self.assertFalse(ExtractionProviderError("x", [{"http_status": 503}, {"http_status": 200, "raw_content": "{"}]).provider_unavailable)


class GraphWorkerWaitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.store = RunStore(root / "runs", SHARED_WORKSPACE)
        self.runs = []
        for name in ("a", "b"):
            document = root / f"{name}.txt"
            document.write_text("A stone beater processes barkcloth.")
            config = validate_config({"ontology": ONTOLOGY, "augmentation": {"enabled": False},
                                      "processing": {"mode": "ollama"}})
            self.runs.append(self.store.create([{"path": document}], config, "fixture")["run_id"])
        self.ready = False
        self.calls = 0

        def provider(units, ontology):
            self.calls += 1
            return unavailable()

        async def async_provider(units, ontology):
            return provider(units, ontology)

        self.scheduler = GraphScheduler(self.store, pipeline_factory=lambda store: ResearchPipeline(store, provider=async_provider),
                                        poll_seconds=0.01, consumers=2, provider_ready=lambda: self.ready)
        for run_id in self.runs:
            self.scheduler.enqueue(run_id)

    def test_missing_worker_keeps_the_run_queued_and_pauses_the_queue(self):
        run_id = self.runs[0]
        self.assertTrue(asyncio.run(self.scheduler.process(run_id)))
        path = self.store.path(run_id)
        job, state = read_json(path / ".job.json"), read_json(path / "state.json")
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["waiting_for"], "model_worker")
        self.assertEqual(job["attempts"], 0)
        self.assertEqual(state["status"], "queued")
        self.assertEqual(state["waiting_for"], "model_worker")
        self.assertTrue(self.scheduler.waiting_for_worker())
        self.assertIn(run_id, self.scheduler.pending())

    def test_paused_queue_does_not_start_other_runs_until_the_worker_returns(self):
        async def scenario():
            consumer = asyncio.create_task(self.scheduler._consume())
            await asyncio.sleep(0.2)
            calls_while_paused = self.calls
            self.ready = True
            await asyncio.sleep(0.3)
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
            return calls_while_paused
        # Each run makes one provider call per pass; only one run is tried
        # before the 30 s pause, and a reconnect lifts the pause early.
        self.assertEqual(asyncio.run(scenario()), 1)
        self.assertGreater(self.calls, 1)

    def test_staged_provider_wait_saves_no_rejected_batch(self):
        from app.repository.document_graph_runtime import ModelWorkerUnavailable

        async def staged(units, ontology):
            raise ModelWorkerUnavailable("no worker")

        self.scheduler.pipeline_factory = lambda store: ResearchPipeline(store, provider=staged)
        run_id = self.runs[1]
        self.assertTrue(asyncio.run(self.scheduler.process(run_id)))
        path = self.store.path(run_id)
        self.assertEqual(read_json(path / ".job.json")["status"], "queued")
        self.assertEqual(read_json(path / "state.json")["waiting_for"], "model_worker")
        self.assertEqual(list((path / "rejected_batches").glob("*.json")), [])
        self.assertEqual(list((path / "processed").glob("*.json")), [])

    def test_backoff_grows_and_is_capped(self):
        for _ in range(8):
            asyncio.run(self.scheduler.process(self.runs[0]))
        remaining = self.scheduler._paused_until - time.monotonic()
        self.assertLessEqual(remaining, GraphScheduler.WAIT_MAX_SECONDS)
        self.assertGreater(remaining, GraphScheduler.WAIT_MAX_SECONDS - 5)


if __name__ == "__main__":
    unittest.main()
