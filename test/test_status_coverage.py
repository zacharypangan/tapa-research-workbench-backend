"""The status check's corpus coverage must not hold up the rest of the backend."""
import asyncio
import contextlib
import time
import unittest
from unittest.mock import AsyncMock, patch

from app.api import repository


class StatusCoverageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        repository._STATUS_COVERAGE.clear()
        self.addCleanup(repository._STATUS_COVERAGE.clear)
        self.calls = 0

        def slow_coverage(con):
            self.calls += 1
            time.sleep(0.3)  # stands in for re-checking every stored vector
            return {"embedded_segment_count": self.calls}
        for name, value in (("embedding_coverage", slow_coverage), ("init_repository_db", lambda: None),
                            ("get_connection", lambda: contextlib.nullcontext(None))):
            patcher = patch.object(repository, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def test_other_requests_keep_running_and_concurrent_checks_share_one_computation(self):
        ticks = 0

        async def other_requests():
            nonlocal ticks
            while True:
                ticks += 1
                await asyncio.sleep(0.02)
        running = asyncio.create_task(other_requests())
        results = await asyncio.gather(*(repository.status_coverage() for _ in range(3)))
        running.cancel()
        self.assertEqual(self.calls, 1)
        self.assertEqual([result["embedded_segment_count"] for result in results], [1, 1, 1])
        self.assertGreaterEqual(ticks, 8)  # on the event loop this would be 1

    async def test_coverage_serves_for_a_minute_then_is_recomputed(self):
        await repository.status_coverage()
        await repository.status_coverage()
        self.assertEqual(self.calls, 1)
        key, (computed_at, value) = next(iter(repository._STATUS_COVERAGE.items()))
        repository._STATUS_COVERAGE[key] = (computed_at - repository.STATUS_COVERAGE_SECONDS - 1, value)
        self.assertEqual((await repository.status_coverage())["embedded_segment_count"], 2)

    async def test_status_route_uses_it(self):
        with patch.object(repository, "check_ollama_generation_readiness", new=AsyncMock(return_value=(True, "ready"))), \
                patch.object(repository, "check_embedding_readiness", new=AsyncMock(return_value=(True, "ready"))), \
                patch.object(repository, "local_ocr_runtime", new=AsyncMock(return_value={"engine_version": "5.5.0", "installed": ["eng"]})):
            response = await repository.get_ai_status()
        self.assertEqual((response["embedded_segment_count"], self.calls), (1, 1))


if __name__ == "__main__":
    unittest.main()
