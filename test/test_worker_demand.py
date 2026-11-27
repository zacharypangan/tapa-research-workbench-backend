"""The demand signal the workstation dispatcher uses to start a GPU worker."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
import httpx

from app.api import model_tasks as api
from app.repository import worker_demand
from app.repository.model_tasks import ModelTaskStore
from app.repository.service_readiness import service_capabilities

GATEWAY = "fixture-gateway-" + "g" * 32
WORKER = "fixture-worker-" + "w" * 32
ROOT = "/api/v1"
CHAT = {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Private synthetic passage"}]}


def write_job(root, job_id, status, units):
    directory = Path(root) / job_id
    directory.mkdir(parents=True)
    (directory / "job.json").write_text(json.dumps({"job_id": job_id, "status": status}))
    (directory / "units.json").write_text(json.dumps({"units": []}))
    for number, unit in enumerate(units):
        (directory / f"u{number}.json").write_text(json.dumps(unit))


class FakeScheduler:
    """Reads and writes job files like TranslationScheduler, without a database."""
    def __init__(self, root, stale=()):
        self.root, self.stale, self.retried = Path(root), set(stale), []

    def directory(self, job_id):
        return self.root / job_id

    def get(self, job_id):
        return json.loads((self.directory(job_id) / "job.json").read_text())

    def update(self, job_id, **values):
        job = {**self.get(job_id), **values}
        (self.directory(job_id) / "job.json").write_text(json.dumps(job))
        return job

    def is_stale(self, job):
        return job["job_id"] in self.stale

    def retry(self, job_id):  # like TranslationScheduler.retry, which resets the auto-retry record
        self.retried.append(job_id)
        self.update(job_id, status="queued", gpu_auto_retry=None)


class WorkerDemandApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        worker_demand._refusals.clear()
        self.temporary = tempfile.TemporaryDirectory()
        self.translations = Path(self.temporary.name) / "translations"
        self.store = ModelTaskStore(Path(self.temporary.name) / "tasks", clock=lambda: 1000.0)
        self.patches = [patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": GATEWAY, "MODEL_WORKER_TOKEN": WORKER}),
                        patch.object(api, "get_model_task_store", return_value=self.store),
                        patch.object(worker_demand, "_translation_root", return_value=self.translations),
                        patch.object(worker_demand, "_processing_root", return_value=Path(self.temporary.name) / "processing_jobs")]
        for item in self.patches:
            item.start()
        application = FastAPI()
        application.include_router(api.router, prefix=ROOT)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=application, raise_app_exceptions=False),
                                        base_url="http://fixture.invalid")

    async def asyncTearDown(self):
        await self.client.aclose()
        for item in reversed(self.patches):
            item.stop()
        self.temporary.cleanup()
        worker_demand._refusals.clear()

    async def demand(self, token=WORKER):
        return await self.client.get(ROOT + "/model-workers/demand", headers={"Authorization": "Bearer " + token})

    async def test_no_demand_until_real_work_is_refused(self):
        response = await self.demand()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["demand"])

    async def test_readiness_probe_does_not_wake_the_gpu(self):
        headers = {"Authorization": "Bearer " + GATEWAY, worker_demand.PROBE_HEADER: "1"}
        response = await self.client.post(ROOT + "/model-gateway/api/chat", json=CHAT, headers=headers)
        self.assertEqual(response.status_code, 503)
        self.assertFalse((await self.demand()).json()["demand"])

    async def test_refused_request_reports_demand_without_content(self):
        response = await self.client.post(ROOT + "/model-gateway/api/chat", json=CHAT,
                                          headers={"Authorization": "Bearer " + GATEWAY})
        self.assertEqual(response.status_code, 503)
        body = (await self.demand()).json()
        self.assertTrue(body["demand"])
        self.assertEqual(list(body["refused_recently"]), ["qwen3:8b"])
        self.assertNotIn("Private synthetic passage", json.dumps(body))

    async def test_demand_needs_the_worker_token(self):
        self.assertEqual((await self.demand(GATEWAY)).status_code, 401)
        self.assertEqual((await self.client.get(ROOT + "/model-workers/demand")).status_code, 401)

    async def test_stopped_search_indexing_is_demand(self):
        write_preparation(Path(self.temporary.name) / "processing_jobs", "index-job")
        body = (await self.demand()).json()
        self.assertTrue(body["demand"])
        self.assertEqual(body["preparations_waiting"], 1)

    async def test_translation_stopped_by_missing_worker_is_demand(self):
        write_job(self.translations, "a", "error", [{"status": "error", "http_status": 503}])
        self.assertEqual((await self.demand()).json()["translations_waiting"], 1)


def write_preparation(root, job_id, status="error", stage_errors=None, indexed=0, **extra):
    root.mkdir(parents=True, exist_ok=True)
    job = {"job_id": job_id, "status": status, "stages": ["extract", "text_index", "image_index"],
           "stage_errors": stage_errors if stage_errors is not None else {"text_index": {"retryable": True}},
           "stage_progress": {"text_index": {"indexed_count": indexed}}, **extra}
    (root / f"{job_id}.json").write_text(json.dumps(job))


class FakeProcessingScheduler(FakeScheduler):
    def get(self, job_id):
        return json.loads((self.root / f"{job_id}.json").read_text())

    def update(self, job_id, **values):
        job = {**self.get(job_id), **values}
        (self.root / f"{job_id}.json").write_text(json.dumps(job))
        return job


class StoppedPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        write_preparation(self.root, "gpu-stopped")
        write_preparation(self.root, "image-stopped", stage_errors={"image_index": {"retryable": True}})
        write_preparation(self.root, "not-configured", stage_errors={"text_index": {"retryable": False}}, retryable=False)
        write_preparation(self.root, "extract-failed", stage_errors={"extract": {"retryable": True}})
        write_preparation(self.root, "running", status="running")
        write_preparation(self.root, "given-up", gpu_auto_retry={"gave_up": "no_progress"})
        (self.root / "group.json").write_text(json.dumps({"job_id": "group", "kind": "group", "status": "error"}))

    def tearDown(self):
        self.temporary.cleanup()

    def requeue(self, scheduler):
        with patch.object(worker_demand, "_processing_root", return_value=self.root), \
                patch("app.repository.processing_jobs.get_processing_scheduler", return_value=scheduler):
            return worker_demand._requeue_preparations()

    def test_only_index_stages_stopped_by_retryable_failures_are_found(self):
        self.assertEqual(worker_demand.stopped_preparations(self.root), ["gpu-stopped", "image-stopped"])

    def test_requeue_resumes_and_gives_up_without_progress(self):
        scheduler = FakeProcessingScheduler(self.root)
        for _ in range(worker_demand.MAX_STALLED_RETRIES + 2):
            self.requeue(scheduler)
            scheduler.update("gpu-stopped", status="error")  # failed again, nothing indexed
            scheduler.update("image-stopped", status="error",
                             stage_progress={"text_index": {"indexed_count": 10 * len(scheduler.retried)}})
        self.assertEqual(scheduler.retried.count("gpu-stopped"), worker_demand.MAX_STALLED_RETRIES)
        self.assertEqual(scheduler.get("gpu-stopped")["gpu_auto_retry"]["gave_up"], "no_progress")
        self.assertNotIn("gave_up", scheduler.get("image-stopped")["gpu_auto_retry"])  # it kept progressing
        self.assertEqual(worker_demand.stopped_preparations(self.root), ["image-stopped"])


class WakeOnRequestTests(unittest.IsolatedAsyncioTestCase):
    ASLEEP = ('Ollama generation health check failed with HTTP 503: '
              '{"detail":"No recent private model worker is available for this model."}')

    def setUp(self):
        worker_demand._refusals.clear()
        self.addCleanup(worker_demand._refusals.clear)

    async def test_search_while_the_gpu_sleeps_wakes_it_and_says_so(self):
        from app.api import repository
        from app.repository.schemas import SemanticSearchRequest
        with patch.object(repository, "check_ollama_generation_readiness", AsyncMock(return_value=(False, self.ASLEEP))):
            response = await repository.semantic_search(SemanticSearchRequest(query="turmeric"))
        self.assertTrue(response["gpu_starting"])
        self.assertEqual(response["evidence_note"], repository.GPU_STARTING_MESSAGE)
        self.assertIn(repository.OLLAMA_RETRIEVAL_MODEL, worker_demand.recent_refusals())

    async def test_other_failures_do_not_wake_the_gpu(self):
        from app.api import repository
        self.assertIsNone(repository.wake_gpu_for("qwen3:8b", "Gemini embedding API key is missing."))
        self.assertEqual(worker_demand.recent_refusals(), {})

    async def test_embedding_status_check_is_marked_as_a_probe(self):
        from app.api import repository
        sent = []

        async def handler(request):
            sent.append(request.headers.get(worker_demand.PROBE_HEADER))
            return httpx.Response(200, json={"embeddings": [[1.0, 0.0]]})
        client_class = httpx.AsyncClient
        with patch.object(repository, "ollama_endpoint", return_value="https://gateway.invalid/api/embed"), \
                patch.object(repository.httpx, "AsyncClient",
                             side_effect=lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs)):
            await repository.request_ollama_embedding("health check", probe=True)
            await repository.request_ollama_embedding("a passage")
        self.assertEqual(sent, ["1", None])


class OwnGatewayReadinessTests(unittest.TestCase):
    URL = "https://backend.invalid/api/v1/model-gateway"

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.now = 1000.0
        self.store = ModelTaskStore(Path(self.temporary.name) / "tasks", clock=lambda: self.now)
        patcher = patch.object(api, "get_model_task_store", return_value=self.store)
        patcher.start()
        self.addCleanup(patcher.stop)

    def readiness(self, url=None, model="qwen3:8b", domain="backend.invalid"):
        from app.repository.model_worker_readiness import own_gateway_readiness
        with patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": domain}):
            return own_gateway_readiness(url or self.URL, model)

    def test_other_providers_and_other_services_gateways_are_probed_as_before(self):
        self.assertIsNone(self.readiness("http://127.0.0.1:11437"))
        self.assertIsNone(self.readiness(domain="elsewhere.invalid"))

    def test_no_worker_reads_as_asleep_without_any_request(self):
        ready, detail = self.readiness()
        self.assertFalse(ready)
        self.assertIn("No recent private model worker", detail)  # shown as "Starts on request"

    def test_connected_worker_is_ready_even_while_busy(self):
        self.store.claim("slot-0", {"models": ["qwen3:8b", "qwen3-embedding:0.6b"]})
        self.store.enqueue("embed", {"model": "qwen3-embedding:0.6b", "input": "x", "truncate": False})
        ready, detail = self.readiness()
        self.assertTrue(ready)
        self.assertIn("1 waiting", detail)
        self.assertFalse(self.readiness(model="qwen3-vl:8b-instruct")[0])  # not advertised
        self.now += 60  # heartbeat older than 35 s
        self.assertFalse(self.readiness()[0])


class StoppedTranslationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        write_job(self.root, "worker-missing", "partial", [{"status": "done"}, {"status": "error", "http_status": 503}])
        write_job(self.root, "worker-error", "partial", [{"status": "done"}, {"status": "error", "http_status": 502}])
        write_job(self.root, "other-error", "error", [{"status": "error", "http_status": 400}])
        write_job(self.root, "bad-output", "partial", [{"status": "error", "http_status": None, "error": "Translation output was incomplete"}])
        write_job(self.root, "finished", "done", [{"status": "done"}])
        write_job(self.root, "changed-source", "error", [{"status": "error", "http_status": 503}])

    def tearDown(self):
        self.temporary.cleanup()

    def requeue(self, scheduler):
        with patch.object(worker_demand, "_translation_root", return_value=self.root), \
                patch("app.repository.translations.get_translation_scheduler", return_value=scheduler):
            return worker_demand.requeue_stopped_translations(force=True)

    def fail_again(self, job_id, status=502):
        directory = self.root / job_id
        job = json.loads((directory / "job.json").read_text())
        (directory / "job.json").write_text(json.dumps({**job, "status": "partial"}))
        (directory / "u1.json").write_text(json.dumps({"status": "error", "http_status": status}))

    def test_gpu_service_failures_are_found_and_output_failures_are_not(self):
        self.assertEqual(worker_demand.stopped_translations(self.root), ["changed-source", "worker-error", "worker-missing"])

    def test_requeue_resumes_jobs_and_gives_up_on_changed_sources(self):
        scheduler = FakeScheduler(self.root, stale={"changed-source"})
        self.assertEqual(self.requeue(scheduler), 2)
        self.assertEqual(sorted(scheduler.retried), ["worker-error", "worker-missing"])
        self.assertEqual(scheduler.get("changed-source")["gpu_auto_retry"]["gave_up"], "source_changed")
        # Given-up jobs no longer count as demand, so they cannot keep waking the GPU.
        self.fail_again("worker-error"), self.fail_again("worker-missing", 503)
        self.assertNotIn("changed-source", worker_demand.stopped_translations(self.root))

    def test_retries_without_progress_stop_after_the_limit(self):
        scheduler = FakeScheduler(self.root)
        for _ in range(worker_demand.MAX_STALLED_RETRIES + 2):
            self.requeue(scheduler)
            self.fail_again("worker-error")
        self.assertEqual(scheduler.retried.count("worker-error"), worker_demand.MAX_STALLED_RETRIES)
        self.assertEqual(scheduler.get("worker-error")["gpu_auto_retry"]["gave_up"], "no_progress")
        self.assertNotIn("worker-error", worker_demand.stopped_translations(self.root))

    def test_progress_resets_the_limit(self):
        scheduler = FakeScheduler(self.root)
        for number in range(worker_demand.MAX_STALLED_RETRIES + 2):
            self.requeue(scheduler)
            (self.root / "worker-error" / f"done-{number}.json").write_text(json.dumps({"status": "done"}))
            self.fail_again("worker-error")
        self.assertNotIn("gave_up", scheduler.get("worker-error")["gpu_auto_retry"])

    def test_missing_worker_never_counts_against_the_limit(self):
        scheduler = FakeScheduler(self.root)
        for _ in range(worker_demand.MAX_STALLED_RETRIES + 2):
            self.requeue(scheduler)
            self.fail_again("worker-missing", 503)
        self.assertNotIn("gave_up", scheduler.get("worker-missing")["gpu_auto_retry"])

    def test_requeue_is_throttled(self):
        clock = iter([100.0, 110.0]).__next__
        with patch.object(worker_demand, "_translation_root", return_value=self.root), \
                patch("app.repository.translations.get_translation_scheduler", return_value=FakeScheduler(self.root)), \
                patch.object(worker_demand, "_last_requeue", 0.0):
            self.assertEqual(worker_demand.requeue_stopped_translations(clock=clock), 3)
            self.assertEqual(worker_demand.requeue_stopped_translations(clock=clock), 0)  # within a minute

    def test_old_refusals_expire(self):
        worker_demand._refusals.clear()
        worker_demand.record_refusal("qwen3:8b", clock=lambda: 0.0)
        self.assertEqual(worker_demand.recent_refusals(clock=lambda: 60.0), {"qwen3:8b": 60})
        self.assertEqual(worker_demand.recent_refusals(clock=lambda: 60.0 * 16), {})


class StandbyStateTests(unittest.TestCase):
    def services(self, detail):
        return service_capabilities(
            generation_configured=True, generation_ready=False, generation_detail=detail,
            generation_provider="ollama", generation_model="qwen3:8b", embedding_configured=False,
            embedding_ready=False, embedding_detail="", embedding_provider="gemini", embedding_model="m",
            vision_configured=True, vision_model="v")

    def test_sleeping_worker_reads_as_standby_for_text_services(self):
        services = self.services('Ollama generation health check failed with HTTP 503: '
                                 '{"detail":"No recent private model worker is available for this model."}')
        for key in ("generation", "translation", "graph_extraction"):
            self.assertEqual(services[key]["state"], "standby", key)
            self.assertIn("starts automatically", services[key]["detail"])

    def test_other_failures_stay_unavailable(self):
        services = self.services("Ollama generation health check failed with HTTP 500: boom")
        self.assertEqual(services["generation"]["state"], "unavailable")


if __name__ == "__main__":
    unittest.main()
