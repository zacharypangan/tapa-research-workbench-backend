"""Document inference prevents competing loopback generation/embedding probes."""
import asyncio
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.api import repository
from app.repository.inference_activity import inference_activity, is_active, is_loopback
from app.repository.model_worker_readiness import STAGING_GATEWAY

BASE = "http://127.0.0.1:11434"


class ActivityTests(unittest.TestCase):
    def test_nested_counts_normalize_paths_and_release_after_error(self):
        self.assertFalse(is_active(BASE))
        with inference_activity(BASE):
            self.assertTrue(is_active(BASE + "/api/"))
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with inference_activity(BASE + "/api"):
                    raise RuntimeError("interrupted")
            self.assertTrue(is_active(BASE))
            self.assertFalse(is_active("http://127.0.0.1:11435"))
        self.assertFalse(is_active(BASE))

    def test_only_literal_loopback_origins_are_tracked(self):
        for url in (BASE, "http://localhost:11434/api", "http://[::1]:11434"):
            self.assertTrue(is_loopback(url))
        for url in (STAGING_GATEWAY, "http://127.0.0.1.example.org", "http://192.168.1.5:11434", "not-a-url"):
            with inference_activity(url):
                self.assertFalse(is_active(url))
                self.assertFalse(is_loopback(url))


class LocalReadinessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        repository._READINESS_CACHE.clear()
        self.base = patch.object(repository, "OLLAMA_REPOSITORY_BASE_URL", BASE)
        self.base.start()
        self.addCleanup(self.base.stop)
        self.addCleanup(repository._READINESS_CACHE.clear)

    async def test_active_batch_defers_both_checks_without_caching_synthetic_failures(self):
        with patch.object(repository, "EMBEDDING_PROVIDER", "ollama"), \
                patch.object(repository, "_probe_ollama_generation_readiness", new=AsyncMock(return_value=(True, "ready"))) as generation, \
                patch.object(repository, "_probe_embedding_readiness", new=AsyncMock(return_value=(True, "ready"))) as embedding:
            with inference_activity(BASE):
                for check in (repository.check_ollama_generation_readiness, repository.check_embedding_readiness):
                    ready, detail = await check()
                    self.assertFalse(ready)
                    self.assertIn("deferred", detail)
                    self.assertIn("unverified", detail)
            generation.assert_not_awaited()
            embedding.assert_not_awaited()
            self.assertEqual(repository._READINESS_CACHE, {})
            self.assertTrue((await repository.check_ollama_generation_readiness())[0])
            generation.assert_awaited_once()

    async def test_fresh_cache_is_labelled_and_never_refreshed_while_busy(self):
        probe = AsyncMock(return_value=(True, "successful original check"))
        with patch.object(repository, "time", SimpleNamespace(monotonic=lambda: 100)):
            self.assertTrue((await repository._cached_readiness("generation", ("fixture",), probe))[0])
        for age, expected in ((30, True), (61, False)):
            with patch.object(repository, "time", SimpleNamespace(monotonic=lambda: 100 + age)), inference_activity(BASE):
                ready, detail = await repository._cached_readiness("generation", ("fixture",), probe)
            self.assertEqual(ready, expected)
            self.assertIn("deferred", detail)
            self.assertIn("Cached check" if expected else "unverified", detail)
        probe.assert_awaited_once()
        self.assertEqual(repository._READINESS_CACHE[("generation", ("fixture",))][0], 100)

    async def test_failed_cache_has_ten_second_lifetime_and_remote_embedding_still_probes(self):
        probe = AsyncMock(return_value=(False, "previously unavailable"))
        repository._READINESS_CACHE[("generation", ("fixture",))] = (100, (False, "previously unavailable"))
        with patch.object(repository, "time", SimpleNamespace(monotonic=lambda: 111)), inference_activity(BASE):
            self.assertIn("unverified", (await repository._cached_readiness("generation", ("fixture",), probe))[1])
        probe.assert_not_awaited()
        with patch.object(repository, "EMBEDDING_PROVIDER", "gemini"), inference_activity(BASE):
            await repository._cached_readiness("embedding", ("remote-fixture",), probe)
        probe.assert_awaited_once()

    async def test_bridge_metadata_bypasses_cache_and_activity_deferral(self):
        probe = AsyncMock(side_effect=[(True, "fresh"), (False, "disconnected")])
        with patch.object(repository, "OLLAMA_REPOSITORY_BASE_URL", STAGING_GATEWAY), inference_activity(BASE):
            self.assertTrue((await repository._cached_readiness("generation", ("bridge",), probe))[0])
            self.assertFalse((await repository._cached_readiness("generation", ("bridge",), probe))[0])
        self.assertEqual(probe.await_count, 2)

    async def test_local_generation_probe_has_strict_model_budgets(self):
        bodies = []
        def answer(request):
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"response": "OK", "done": True})
        client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        with patch.object(repository, "ai_chat_configured", return_value=True), \
                patch("app.repository.model_worker_readiness.bridge_readiness", new=AsyncMock(return_value=None)), \
                patch.object(repository.httpx, "AsyncClient", return_value=client):
            self.assertTrue((await repository._probe_ollama_generation_readiness())[0])
        self.assertEqual(bodies[0]["options"], {"num_ctx": 4096, "num_predict": 4})
        self.assertIs(bodies[0]["think"], False)
        self.assertEqual(bodies[0]["keep_alive"], 0)


if __name__ == "__main__":
    unittest.main()
