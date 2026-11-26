"""Provider dispatch and immutable routing checks; no live model or network."""
import asyncio
import copy
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from app.api import repository
from app.repository import document_graph_candidates as candidates
from app.repository import document_graph_candidates_v2 as candidates_v2
from app.repository import document_graph_english as english
from app.repository import document_graph_atomic as atomic
from app.repository import document_graph_runtime as runtime
from app.repository.inference_activity import is_active
from app.repository.knowledge_pipeline import jobs
from app.repository.knowledge_pipeline.store import RunStore, digest, read_json


class DocumentGraphRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.legacy_provider = AsyncMock(return_value={"legacy": True})
        self.staged_provider = AsyncMock(return_value={"staged": True})
        self.pipeline = SimpleNamespace(provider=self.legacy_provider)
        self.store = object()
        self.units = [{"unit_id": "source:unit:1", "text": "Stone beaters process barkcloth."}]
        self.base = "https://provider.example/api"
        self.patchers = [
            patch.object(jobs, "configured_pipeline", return_value=self.pipeline),
            patch.object(repository, "OLLAMA_RETRIEVAL_MODEL", "test-model:1"),
            patch.object(repository, "effective_ollama_base_url", return_value=self.base),
            patch.object(repository, "ollama_headers", return_value={"X-Test": "local-fixture"}),
            patch.object(candidates, "provider", self.staged_provider),
            patch.object(candidates_v2, "provider", self.staged_provider),
            patch.object(english, "provider", self.staged_provider),
            patch.object(atomic, "provider", self.staged_provider),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.identity = runtime.candidate_identity()
        self.execution = runtime.execution_identity()

    def ontology(self):
        return {"version": "test", "extraction_guidance": {
            "candidate_provider": copy.deepcopy(self.identity),
            "execution_identity": copy.deepcopy(self.execution)}}

    async def test_legacy_runs_keep_the_original_provider_and_input_protocol(self):
        configured = runtime.configured_pipeline(self.store)
        for ontology in ({"version": "legacy"}, {"version": "legacy", "extraction_guidance": {"focus": "old guidance"}}):
            before = copy.deepcopy(ontology)
            self.assertEqual(await configured.provider(self.units, ontology), {"legacy": True})
            self.assertEqual(ontology, before)
        self.assertEqual(self.legacy_provider.await_count, 2)
        self.staged_provider.assert_not_awaited()

    async def test_matching_pinned_provider_receives_exact_units_ontology_and_routing(self):
        ontology = self.ontology()
        before = copy.deepcopy(ontology)
        configured = runtime.configured_pipeline(self.store)
        self.assertIs(configured, self.pipeline)
        self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})
        self.staged_provider.assert_awaited_once_with(
            self.units, ontology, self.base, "test-model:1", {"X-Test": "local-fixture"})
        self.assertEqual(ontology, before)
        self.legacy_provider.assert_not_awaited()

    async def test_old_pinned_run_still_uses_v1_provider(self):
        self.assertEqual(runtime.legacy_candidate_identity()["code_sha256"],
                         "7d6b4f8af0b4d29dcbe3673b32d2bf34d04a37cf1e4cf1916be91301eea41ff8")
        self.assertEqual(runtime.legacy_execution_identity()["runtime_code_sha256"],
                         "7305af214d4fb7728727576219805100b5261984b339443e4b725edc12107a88")
        ontology = {"version": "test", "extraction_guidance": {
            "candidate_provider": runtime.legacy_candidate_identity(),
            "execution_identity": runtime.legacy_execution_identity()}}
        configured = runtime.configured_pipeline(self.store)
        with patch.object(candidates_v2, "provider", side_effect=AssertionError("v2 selected for v1 run")):
            self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})
        self.staged_provider.assert_awaited_once()
        self.legacy_provider.assert_not_awaited()

    async def test_experimental_provider_is_selected_only_by_its_pinned_identity(self):
        ontology = self.ontology()
        ontology["extraction_guidance"]["candidate_provider"] = runtime.experimental_candidate_identity()
        configured = runtime.configured_pipeline(self.store)
        with patch.object(candidates, "provider", side_effect=AssertionError("v1 selected for experimental run")):
            self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})
        self.staged_provider.assert_awaited_once()

    async def test_english_provider_uses_its_own_pinned_identity(self):
        ontology = self.ontology()
        ontology["extraction_guidance"]["candidate_provider"] = runtime.english_first_candidate_identity()
        configured = runtime.configured_pipeline(self.store)
        with patch.object(candidates, "provider", side_effect=AssertionError("v1 selected")), patch.object(candidates_v2, "provider", side_effect=AssertionError("v2 selected")):
            self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})
        self.staged_provider.assert_awaited_once()

    async def test_atomic_provider_is_pinned_and_receives_managed_document_cache(self):
        ontology = self.ontology()
        identity = runtime.atomic_research_candidate_identity()
        self.assertEqual(identity["adapter_version"], "atomic-research-candidates/4")
        self.assertEqual(identity["method"], "atomic_research_claims")
        ontology["extraction_guidance"]["candidate_provider"] = identity
        units = [{**self.units[0], "locator": {"kind": "pdf_page"}}]
        with patch.object(english, "provider", side_effect=AssertionError("English method selected for atomic run")):
            result = await runtime.configured_pipeline(self.store).provider(units, ontology)
        self.assertEqual(result, {"staged": True})
        self.staged_provider.assert_awaited_once_with(
            units, ontology, self.base, "test-model:1", {"X-Test": "local-fixture"},
            cache_dir=Path(repository.STORAGE_ROOT) / "graph_translation_cache")

    async def test_pre_atomic_runtime_identities_remain_resumable_for_all_prior_methods(self):
        for identity in (runtime.candidate_identity(), runtime.experimental_candidate_identity(),
                         runtime.english_first_candidate_identity()):
            with self.subTest(adapter=identity["adapter_version"]):
                ontology = self.ontology()
                ontology["extraction_guidance"]["candidate_provider"] = identity
                ontology["extraction_guidance"]["execution_identity"]["runtime_code_sha256"] = runtime._PRE_ATOMIC_RUNTIME_CODE_SHA256
                self.pipeline.provider = self.legacy_provider
                self.assertEqual(await runtime.configured_pipeline(self.store).provider(self.units, ontology), {"staged": True})
        self.assertEqual(self.staged_provider.await_count, 3)

    async def test_pre_english_v2_runtime_identity_remains_resumable(self):
        ontology = self.ontology()
        ontology["extraction_guidance"]["candidate_provider"] = runtime.experimental_candidate_identity()
        ontology["extraction_guidance"]["execution_identity"]["runtime_code_sha256"] = runtime._V2_RUNTIME_CODE_SHA256
        self.assertEqual(await runtime.configured_pipeline(self.store).provider(self.units, ontology), {"staged": True})

    async def test_pre_activity_v1_and_v2_runtime_identities_remain_resumable(self):
        for identity in (runtime.candidate_identity(), runtime.experimental_candidate_identity()):
            with self.subTest(adapter=identity["adapter_version"]):
                ontology = self.ontology()
                ontology["extraction_guidance"]["candidate_provider"] = identity
                ontology["extraction_guidance"]["execution_identity"]["runtime_code_sha256"] = runtime._PRE_ACTIVITY_RUNTIME_CODE_SHA256
                self.pipeline.provider = self.legacy_provider
                result = await runtime.configured_pipeline(self.store).provider(self.units, ontology)
                self.assertEqual(result, {"staged": True})
        self.assertEqual(self.staged_provider.await_count, 2)
        self.legacy_provider.assert_not_awaited()

    async def test_loopback_activity_spans_provider_await_and_clears_on_exception(self):
        base = "http://127.0.0.1:11434/api"
        for fail in (False, True):
            with self.subTest(provider_raises=fail):
                async def staged(*args, **kwargs):
                    self.assertTrue(is_active(base))
                    await asyncio.sleep(0)
                    self.assertTrue(is_active(base))
                    if fail:
                        raise RuntimeError("interrupted fixture batch")
                    return {"staged": True}
                with patch.object(repository, "effective_ollama_base_url", return_value=base), \
                        patch.object(candidates, "provider", new=AsyncMock(side_effect=staged)) as provider:
                    ontology = self.ontology()
                    ontology["extraction_guidance"]["execution_identity"] = runtime.execution_identity()
                    self.pipeline.provider = self.legacy_provider
                    configured = runtime.configured_pipeline(self.store)
                    self.assertFalse(is_active(base))
                    if fail:
                        with self.assertRaisesRegex(RuntimeError, "interrupted fixture batch"):
                            await configured.provider(self.units, ontology)
                    else:
                        self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})
                    self.assertFalse(is_active(base))
                    provider.assert_awaited_once()

    async def test_english_document_units_use_managed_translation_cache(self):
        ontology = self.ontology()
        ontology["extraction_guidance"]["candidate_provider"] = runtime.english_first_candidate_identity()
        units = [{**self.units[0], "locator": {"kind": "text_span"}}]
        await runtime.configured_pipeline(self.store).provider(units, ontology)
        self.assertEqual(self.staged_provider.await_args.kwargs,
                         {"cache_dir": Path(repository.STORAGE_ROOT) / "graph_translation_cache"})

    def test_cache_resolves_batched_document_locators_without_caching_web_units(self):
        self.assertTrue(runtime.document_translation_cache_eligible({"locator": {"parent_locator": {"kind": "pdf_page"}}}))
        self.assertFalse(runtime.document_translation_cache_eligible({"locator": "web:example"}))
        self.assertFalse(runtime.document_translation_cache_eligible({"locator": {"kind": "pdf_page"}, "seed_ids": ["web-seed"]}))

    async def test_candidate_code_or_limit_drift_fails_closed_without_legacy_fallback(self):
        configured = runtime.configured_pipeline(self.store)
        for key, value in (("code_sha256", "different-code"), ("limits", {"max_calls": 999}), ("adapter_version", "future-version")):
            with self.subTest(key=key):
                ontology = self.ontology()
                ontology["extraction_guidance"]["candidate_provider"][key] = value
                with self.assertRaisesRegex(ValueError, "Candidate provider changed"):
                    await configured.provider(self.units, ontology)
        self.staged_provider.assert_not_awaited()
        self.legacy_provider.assert_not_awaited()

    async def test_model_or_provider_routing_drift_fails_closed(self):
        ontology = self.ontology()
        configured = runtime.configured_pipeline(self.store)
        with patch.object(repository, "OLLAMA_RETRIEVAL_MODEL", "different-model:2"):
            with self.assertRaisesRegex(ValueError, "model routing changed"):
                await configured.provider(self.units, ontology)
        with patch.object(repository, "effective_ollama_base_url", return_value="https://other-provider.example/api"):
            with self.assertRaisesRegex(ValueError, "model routing changed"):
                await configured.provider(self.units, ontology)
        self.staged_provider.assert_not_awaited()
        self.legacy_provider.assert_not_awaited()

    async def test_missing_or_changed_execution_hash_fails_closed(self):
        configured = runtime.configured_pipeline(self.store)
        for replacement in (None, {}, {**self.execution, "runtime_code_sha256": "old-runtime"}, {**self.execution, "provider_sha256": "old-provider"}):
            with self.subTest(identity=replacement):
                ontology = self.ontology()
                ontology["extraction_guidance"]["execution_identity"] = replacement
                with self.assertRaisesRegex(ValueError, "model routing changed"):
                    await configured.provider(self.units, ontology)
        self.staged_provider.assert_not_awaited()
        self.legacy_provider.assert_not_awaited()

    async def test_staged_provider_failure_is_never_replayed_through_legacy_provider(self):
        self.staged_provider.side_effect = RuntimeError("synthetic provider failure")
        configured = runtime.configured_pipeline(self.store)
        with self.assertRaisesRegex(RuntimeError, "synthetic provider failure"):
            await configured.provider(self.units, self.ontology())
        self.legacy_provider.assert_not_awaited()

    async def test_quota_failure_is_checkpointed_before_further_batch_calls_pause(self):
        self.staged_provider.return_value = {"provider_attempts": [{"http_status": 429}], "provider_metadata": {}}
        configured = runtime.configured_pipeline(self.store)
        result = await configured.provider(self.units, self.ontology())
        self.assertEqual(result["provider_metadata"]["pause_after_checkpoint"], "provider_unavailable")
        with self.assertRaisesRegex(RuntimeError, "saved checkpoints remain resumable"):
            await configured.provider(self.units, self.ontology())
        self.staged_provider.assert_awaited_once()

    async def test_missing_worker_raises_before_the_batch_is_saved_and_does_not_pause(self):
        configured = runtime.configured_pipeline(self.store)
        for attempts in ([{"http_status": 503}], [{"http_status": 200}, {"failure_category": "ConnectError"}]):
            with self.subTest(attempts=attempts):
                self.staged_provider.return_value = {"provider_attempts": attempts, "provider_metadata": {}}
                with self.assertRaises(runtime.ModelWorkerUnavailable) as raised:
                    await configured.provider(self.units, self.ontology())
                self.assertTrue(raised.exception.provider_unavailable)
        # No checkpoint-then-pause: the next batch call still reaches the provider.
        self.staged_provider.return_value = {"staged": True}
        self.assertEqual(await configured.provider(self.units, self.ontology()), {"staged": True})
        self.assertEqual(self.staged_provider.await_count, 3)

    async def test_pre_wait_runtime_identity_remains_resumable_for_every_method(self):
        for identity in (runtime.candidate_identity(), runtime.experimental_candidate_identity(),
                         runtime.english_first_candidate_identity(), runtime.atomic_research_candidate_identity()):
            with self.subTest(adapter=identity["adapter_version"]):
                ontology = self.ontology()
                ontology["extraction_guidance"]["candidate_provider"] = identity
                ontology["extraction_guidance"]["execution_identity"]["runtime_code_sha256"] = runtime._PRE_WAIT_RUNTIME_CODE_SHA256
                self.assertEqual(await runtime.configured_pipeline(self.store).provider(self.units, ontology), {"staged": True})

    async def test_storage_above_old_guard_but_below_batch_headroom_stops_inference(self):
        configured = runtime.configured_pipeline(self.store)
        with tempfile.TemporaryDirectory() as directory, patch.object(repository, "STORAGE_ROOT", directory), \
                patch.object(runtime.shutil, "disk_usage", return_value=SimpleNamespace(free=64 * 1024 * 1024)):
            with self.assertRaisesRegex(OSError, "checkpoint storage is low"):
                await configured.provider(self.units, self.ontology())
        self.staged_provider.assert_not_awaited()

    async def test_storage_headroom_boundary_prevents_model_call_below_but_allows_at_limit(self):
        configured = runtime.configured_pipeline(self.store)
        required = runtime.checkpoint_headroom_bytes()
        with tempfile.TemporaryDirectory() as directory, patch.object(repository, "STORAGE_ROOT", directory), \
                patch.object(runtime.shutil, "disk_usage") as usage:
            usage.return_value = SimpleNamespace(free=required - 1)
            with self.assertRaisesRegex(OSError, "checkpoint storage is low"):
                await configured.provider(self.units, self.ontology())
            self.staged_provider.assert_not_awaited()
            usage.return_value = SimpleNamespace(free=required)
            self.assertEqual(await configured.provider(self.units, self.ontology()), {"staged": True})
        self.staged_provider.assert_awaited_once()

    def test_storage_headroom_tracks_call_and_response_limits_with_minimum_floor(self):
        with patch.dict(candidates_v2.LIMITS, {"max_calls": 20, "response_bytes": 2 * 1024 * 1024,
                                           "prompt_bytes": 11000}):
            self.assertEqual(runtime.checkpoint_headroom_bytes(),
                             2 * 20 * (4 * 2 * 1024 * 1024 + 2 * 11000) + 16 * 1024 * 1024)
        with patch.dict(candidates_v2.LIMITS, {"max_calls": 1, "response_bytes": 1, "prompt_bytes": 1}):
            self.assertEqual(runtime.checkpoint_headroom_bytes(), 128 * 1024 * 1024)

    async def test_equivalent_trailing_slash_does_not_change_provider_identity(self):
        ontology = self.ontology()
        configured = runtime.configured_pipeline(self.store)
        with patch.object(repository, "effective_ollama_base_url", return_value=self.base + "/"):
            self.assertEqual(runtime.execution_identity(), self.execution)
            self.assertEqual(await configured.provider(self.units, ontology), {"staged": True})

    def test_identity_hashes_runtime_and_route_without_exposing_provider_endpoint(self):
        self.assertEqual(self.identity["version"], self.identity["adapter_version"])
        self.assertTrue(self.identity["requires_review"])
        self.assertEqual(self.execution["provider_sha256"], digest(self.base))
        self.assertEqual(self.execution["runtime_code_sha256"], hashlib.sha256(Path(runtime.__file__).read_bytes()).hexdigest())
        self.assertNotIn("https://", str(self.execution))

    def test_unconfigured_legacy_provider_is_preserved_without_implicit_model_call(self):
        self.pipeline.provider = None
        configured = runtime.configured_pipeline(self.store)
        self.assertIs(configured, self.pipeline)
        self.assertIsNone(configured.provider)
        self.staged_provider.assert_not_called()


class DocumentGraphSchedulerIdentityTests(unittest.TestCase):
    def test_existing_durable_scheduler_is_reused_and_factory_is_wrapped_once(self):
        scheduler = SimpleNamespace(pipeline_factory=jobs.configured_pipeline)
        with patch.object(jobs, "get_scheduler", return_value=scheduler) as existing:
            self.assertIs(runtime.get_scheduler(), scheduler)
            self.assertIs(scheduler.pipeline_factory, runtime.configured_pipeline)
            self.assertIs(runtime.get_scheduler(), scheduler)
            self.assertEqual(existing.call_count, 2)

    def test_custom_scheduler_factory_is_not_overwritten(self):
        custom = object()
        scheduler = SimpleNamespace(pipeline_factory=custom)
        with patch.object(jobs, "get_scheduler", return_value=scheduler):
            self.assertIs(runtime.get_scheduler().pipeline_factory, custom)

    def test_pipeline_identity_matches_the_exact_files_pinned_by_run_store(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "source.txt"
            original.write_text("A source passage.", encoding="utf-8")
            store = RunStore(root / "runs", "local-test")
            run = store.create([{"path": original, "title": "Source", "locator": "test:source"}],
                               {"ontology": {"version": "test"}}, "test")
            inputs = read_json(store.path(run["run_id"]) / "inputs.json")
            self.assertEqual(runtime.pipeline_identity(), digest(inputs["implementation_sha256"]))
