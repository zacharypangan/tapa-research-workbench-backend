"""Versioned provider selection outside the immutable research-pipeline modules."""
from __future__ import annotations

import hashlib
import errno
from pathlib import Path
import shutil

from app.repository.knowledge_pipeline import jobs
from app.repository.knowledge_pipeline.store import digest

_V1_RUNTIME_CODE_SHA256 = "7305af214d4fb7728727576219805100b5261984b339443e4b725edc12107a88"
_V2_RUNTIME_CODE_SHA256 = "7ee8c4092def46ea8deaab236674ab0f5a1fa5e5b5f13589261e2db0b90e7ae6"
_PRE_CACHE_RUNTIME_CODE_SHA256 = "c092bd18b3b2e1abd67a17f3a5f3e3ac01f5e6f8530c31329cf6c04a60592704"
_ENGLISH_RUNTIME_CODE_SHA256 = "2aa23f1d70a891b3056a58bfa0148c536c4e0d7593e1a778a07bc86b7727a02c"
_ENGLISH_LOCATOR_RUNTIME_CODE_SHA256 = "c51bce17b5925180e3001825ac93d8c3bd0f0d67963560869620b116c90c8587"
_PRE_ACTIVITY_RUNTIME_CODE_SHA256 = "24738ee75634dbc0bd0d6b6235d265e7b9adbb871c2520bdcd35688012971b45"
_PRE_ATOMIC_RUNTIME_CODE_SHA256 = "8d67b6e3e9a1c42062f65096ac1ae09384b05cd37ad8d1a58e9db30f0067d1d2"
# Before batches waited for the GPU worker (TUR-G2); extraction is unchanged.
_PRE_WAIT_RUNTIME_CODE_SHA256 = "10cc6ef185ec615cd0f0f788efd9491bacb119b07dd60bccec5acebcd5f20da6"
# No model was reached: the private gateway has no worker (503) or the provider
# could not be contacted. Other statuses (quota 429, 5xx) keep the checkpoint-then-pause path.
_WAIT_STATUSES = frozenset({503})
_WAIT_FAILURES = frozenset({"ConnectError", "ConnectTimeout"})


class ModelWorkerUnavailable(RuntimeError):
    """Raised before a batch is saved, so the durable queue waits and retries it."""
    provider_unavailable = True


def document_translation_cache_eligible(unit):
    if unit.get("seed_ids"):
        return False
    locator = unit.get("locator")
    for _ in range(8):
        if not isinstance(locator, dict):
            return False
        if locator.get("kind") in {"registered_extraction_segment", "pdf_page", "text_file", "text_span"}:
            return True
        locator = locator.get("parent_locator")
    return False


def checkpoint_headroom_bytes():
    """Conservative admission allowance, not a reservation on shared storage."""
    from .document_graph_candidates_v2 import LIMITS
    # Each stage saves its provider envelope and parsed response in the attempt
    # audit. Allow twice their compact size for pretty JSON, plus request JSON.
    # Two jobs can already be in flight in this API process. Other processes,
    # services and unusually expansive JSON can still consume this allowance.
    per_batch = LIMITS["max_calls"] * (
        4 * LIMITS["response_bytes"] + 2 * LIMITS["prompt_bytes"])
    return max(128 * 1024 * 1024, 2 * per_batch + 16 * 1024 * 1024)


def candidate_identity():
    from .document_graph_candidates import profile_identity
    identity = profile_identity()
    return {**identity, "version": identity["adapter_version"],
            "method": "staged_document_claims", "requires_review": True}


def experimental_candidate_identity():
    from .document_graph_candidates_v2 import profile_identity
    identity = profile_identity()
    return {**identity, "version": identity["adapter_version"],
            "method": "staged_document_claims", "requires_review": True}


def english_first_candidate_identity():
    from .document_graph_english import profile_identity
    identity = profile_identity()
    return {**identity, "version": identity["adapter_version"],
            "method": "english_grounded_claims", "requires_review": True}


def atomic_research_candidate_identity():
    from .document_graph_atomic import profile_identity
    identity = profile_identity()
    return {**identity, "version": identity["adapter_version"],
            "method": "atomic_research_claims", "requires_review": True}


def legacy_candidate_identity():
    return candidate_identity()


def legacy_execution_identity():
    return {**execution_identity(), "runtime_code_sha256": _V1_RUNTIME_CODE_SHA256}


def execution_identity():
    from app.api import repository
    return {"model": repository.OLLAMA_RETRIEVAL_MODEL,
            "provider_sha256": digest(repository.effective_ollama_base_url().rstrip("/")),
            "runtime_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def pipeline_identity():
    """Match the files pinned by RunStore, without changing their implementation."""
    directory = Path(jobs.__file__).parent
    files = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
             for path in sorted(directory.glob("*.py"))}
    shared = directory.parent / "document_representation.py"
    if shared.is_file():
        files[shared.name] = hashlib.sha256(shared.read_bytes()).hexdigest()
    return digest(files)


def configured_pipeline(store):
    legacy = jobs.configured_pipeline(store)
    old_provider = legacy.provider
    if old_provider is None:
        return legacy
    pause_reason = None

    async def provider(units, ontology):
        nonlocal pause_reason
        guidance = ontology.get("extraction_guidance", {})
        selected = guidance.get("candidate_provider")
        # Old immutable runs keep their original extraction protocol.
        if selected is None:
            return await old_provider(units, ontology)
        if selected == atomic_research_candidate_identity():
            expected_executions = [execution_identity(), {**execution_identity(), "runtime_code_sha256": _PRE_WAIT_RUNTIME_CODE_SHA256}]
            from .document_graph_atomic import provider as staged_provider
        elif selected == english_first_candidate_identity():
            expected_executions = [execution_identity(), *[{**execution_identity(), "runtime_code_sha256": sha} for sha in (_ENGLISH_RUNTIME_CODE_SHA256, _ENGLISH_LOCATOR_RUNTIME_CODE_SHA256, _PRE_ACTIVITY_RUNTIME_CODE_SHA256, _PRE_ATOMIC_RUNTIME_CODE_SHA256, _PRE_WAIT_RUNTIME_CODE_SHA256)]]
            from .document_graph_english import provider as staged_provider
        elif selected == experimental_candidate_identity():
            expected_executions = [execution_identity(), *[{**execution_identity(), "runtime_code_sha256": sha} for sha in (_V2_RUNTIME_CODE_SHA256, _PRE_CACHE_RUNTIME_CODE_SHA256, _PRE_ACTIVITY_RUNTIME_CODE_SHA256, _PRE_ATOMIC_RUNTIME_CODE_SHA256, _PRE_WAIT_RUNTIME_CODE_SHA256)]]
            from .document_graph_candidates_v2 import provider as staged_provider
        elif selected == candidate_identity():
            expected_executions = [execution_identity(), legacy_execution_identity(),
                                   *[{**execution_identity(), "runtime_code_sha256": sha} for sha in (_V2_RUNTIME_CODE_SHA256, _PRE_CACHE_RUNTIME_CODE_SHA256, _PRE_ACTIVITY_RUNTIME_CODE_SHA256, _PRE_ATOMIC_RUNTIME_CODE_SHA256, _PRE_WAIT_RUNTIME_CODE_SHA256)]]
            from .document_graph_candidates import provider as staged_provider
        else:
            raise ValueError("Candidate provider changed; create a new graph run to preserve its method identity")
        if not any(guidance.get("execution_identity") == expected for expected in expected_executions):
            raise ValueError("Graph model routing changed; create a new graph run with the current model")
        if pause_reason:
            raise RuntimeError("Model processing paused after a provider availability failure; saved checkpoints remain resumable")
        from app.api import repository
        storage = Path(repository.STORAGE_ROOT)
        if storage.is_dir() and shutil.disk_usage(storage).free < checkpoint_headroom_bytes():
            raise OSError(errno.ENOSPC, "Graph processing paused because checkpoint storage is low")
        options = ({"cache_dir": storage / "graph_translation_cache"} if selected in (english_first_candidate_identity(), atomic_research_candidate_identity())
                   and all(document_translation_cache_eligible(unit) for unit in units) else {})
        from .inference_activity import inference_activity
        base_url = repository.effective_ollama_base_url()
        with inference_activity(base_url):
            result = await staged_provider(units, ontology, base_url,
                                           repository.OLLAMA_RETRIEVAL_MODEL, repository.ollama_headers(), **options)
        attempts = result.get("provider_attempts", []) if isinstance(result, dict) else []
        if any(attempt.get("http_status") in _WAIT_STATUSES or attempt.get("failure_category") in _WAIT_FAILURES
               for attempt in attempts):
            # Saving this batch would record it as rejected, and rejected
            # batches are never retried. Leave it unprocessed and wait instead.
            raise ModelWorkerUnavailable("No model worker answered; this batch runs when the GPU worker reconnects")
        # Persist this failed batch through the existing pipeline before stopping
        # the next call. A quota outage must not cause requests for every passage.
        for attempt in attempts:
            status = attempt.get("http_status")
            failure = attempt.get("failure_category")
            if status in {401, 403, 429, 500, 502, 503, 504} or failure in {
                "ConnectError", "ReadTimeout", "ConnectTimeout", "WriteTimeout", "PoolTimeout", "RemoteProtocolError"
            }:
                pause_reason = "provider_unavailable"
                result.setdefault("provider_metadata", {})["pause_after_checkpoint"] = pause_reason
                break
        return result

    legacy.provider = provider
    return legacy


def get_scheduler():
    """Reuse the existing durable singleton, locks and restart behavior."""
    scheduler = jobs.get_scheduler()
    if scheduler.pipeline_factory is jobs.configured_pipeline:
        scheduler.pipeline_factory = configured_pipeline
    return scheduler
