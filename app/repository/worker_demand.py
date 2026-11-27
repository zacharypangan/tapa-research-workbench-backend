"""Whether GPU work is waiting, so the workstation can start a worker on demand.

The workstation's dispatcher (scripts/minpaku_pilot/dispatch_worker.py) asks
`GET /model-workers/demand` every few minutes and submits a Slurm worker only
when this reports demand and the GPU is free. Counts and ages only: no source
text, model output, credentials or addresses.

Demand comes from four places:
- a gateway request refused because no worker was connected, or a person's
  request that a route turned away because the worker is asleep
  (`wake_gpu_for`). Readiness probes are excluded, so opening the site does not
  wake the GPU;
- the document graph queue pausing while it waits for a worker;
- translation jobs stopped by the GPU service (no worker, or a transient worker
  or gateway error);
- preparation jobs whose search-index stages (text and image embeddings, image
  descriptions) stopped the same way.
Stopped translations and preparations are put back in the queue once a worker
is connected and resume from their saved progress; each gives up after
MAX_STALLED_RETRIES retries in a row without progress.

Kept out of `knowledge_pipeline/` on purpose: it pins its own source hashes,
and editing it would orphan existing graph runs.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
import threading
import time

LOG = logging.getLogger(__name__)
PROBE_HEADER = "X-Workbench-Readiness-Probe"
REFUSAL_WINDOW_SECONDS = 15 * 60
REQUEUE_INTERVAL_SECONDS = 60.0
MAX_REQUEUE_PER_PASS = 20
# The gateway's 503 when no worker is connected; worker-capacity 503s also count.
WORKER_MISSING_STATUS = 503
# Gateway answers that a later attempt can fix: no worker or capacity (503),
# failed or lost worker task (502), deadline (504), throttling (408/425/429).
RETRYABLE_STATUSES = {408, 425, 429, 502, 503, 504}
MAX_STALLED_RETRIES = 3

_lock = threading.Lock()
_refusals: dict[str, float] = {}
_last_requeue = 0.0


def record_refusal(model: str, *, clock=time.time) -> None:
    """Remember that a real request for `model` found no worker."""
    with _lock:
        _refusals[str(model)[:80]] = clock()


def recent_refusals(*, clock=time.time, window: float = REFUSAL_WINDOW_SECONDS) -> dict[str, int]:
    now = clock()
    with _lock:
        for model in [model for model, at in _refusals.items() if now - at > window]:
            _refusals.pop(model, None)
        return {model: max(0, int(now - at)) for model, at in _refusals.items()}


def _translation_root() -> Path:
    # Same folder TranslationScheduler uses; read without creating anything.
    from app.api import repository
    return Path(repository.STORAGE_ROOT) / "translations"


def _gpu_failure(unit: dict) -> bool:
    if unit.get("status") != "error":
        return False
    return (unit.get("http_status") in RETRYABLE_STATUSES
            or (unit.get("http_status") is None and "temporarily unreachable" in str(unit.get("error", ""))))


def _units(directory: Path) -> list[dict]:
    units = []
    for checkpoint in directory.glob("*.json"):
        if checkpoint.name not in {"job.json", "units.json"}:
            try:
                units.append(json.loads(checkpoint.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    return units


def stopped_translations(root: Path | None = None) -> list[str]:
    """Translation jobs stopped by the GPU service, which a worker can resume.

    That is: a unit failed with a transient gateway status (no worker, capacity,
    timeout, worker error) and automatic retries have not given up on the job.
    Model-output failures are left for a person to retry.
    """
    root = root if root is not None else _translation_root()
    if not root.exists():
        return []
    stopped = []
    for path in sorted(root.glob("*/job.json")):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            if job.get("status") not in {"error", "partial"} or (job.get("gpu_auto_retry") or {}).get("gave_up"):
                continue
            if any(_gpu_failure(unit) for unit in _units(path.parent)):
                stopped.append(job["job_id"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return stopped


def _throttled(clock, force) -> bool:
    global _last_requeue
    now = clock()
    with _lock:
        if not force and now - _last_requeue < REQUEUE_INTERVAL_SECONDS:
            return True
        _last_requeue = now
    return False


def requeue_stopped_work(*, clock=time.monotonic, force: bool = False) -> int:
    """Called when a worker claims: resume translations and search indexing; once a minute."""
    if _throttled(clock, force):
        return 0
    return _requeue_translations() + _requeue_preparations()


def requeue_stopped_translations(*, clock=time.monotonic, force: bool = False) -> int:
    """Put stopped translations back in the queue; at most once a minute.

    Called when a worker claims, so the worker is known to be connected. Each
    retry resumes from saved units. A job is given up (and stops counting as
    demand) when its source changed, or after MAX_STALLED_RETRIES retries in a
    row that translated nothing new; failures from a missing worker never count,
    since they spent no GPU time.
    """
    if _throttled(clock, force):
        return 0
    return _requeue_translations()


def _requeue_translations() -> int:
    stopped = stopped_translations()
    if not stopped:
        return 0
    from app.repository.translations import get_translation_scheduler
    scheduler = get_translation_scheduler()
    requeued = 0
    for job_id in stopped[:MAX_REQUEUE_PER_PASS]:
        try:
            job = scheduler.get(job_id)
            state = dict(job.get("gpu_auto_retry") or {})
            if scheduler.is_stale(job):
                scheduler.update(job_id, gpu_auto_retry={**state, "gave_up": "source_changed"})
                continue
            units = _units(scheduler.directory(job_id))
            done = sum(unit.get("status") == "done" for unit in units)
            worker_missing_only = all(unit.get("http_status") == WORKER_MISSING_STATUS
                                      for unit in units if _gpu_failure(unit))
            stalled = 0 if worker_missing_only or done > state.get("done", -1) else state.get("stalled", 0) + 1
            if stalled >= MAX_STALLED_RETRIES:
                scheduler.update(job_id, gpu_auto_retry={"done": done, "stalled": stalled, "gave_up": "no_progress"})
                LOG.warning("Stopped retrying translation job=%s: no progress after %s retries", job_id, stalled)
                continue
            # retry() clears the record (a person's retry starts afresh), so write it after.
            scheduler.retry(job_id)
            scheduler.update(job_id, gpu_auto_retry={"done": done, "stalled": stalled,
                                                     "retries": state.get("retries", 0) + 1})
            requeued += 1
        except (OSError, ValueError, KeyError):
            continue
    if requeued:
        LOG.info("Re-queued %s translation job(s) stopped by the GPU service", requeued)
    return requeued


INDEX_STAGES = ("text_index", "image_index")


def _processing_root() -> Path:
    from app.api import repository
    return Path(repository.STORAGE_ROOT) / "processing_jobs"


def _index_progress(job: dict) -> int:
    progress = job.get("stage_progress") or {}
    return sum(int((progress.get(stage) or {}).get("indexed_count") or 0) for stage in INDEX_STAGES)


def stopped_preparations(root: Path | None = None) -> list[str]:
    """Preparation jobs whose search-index stages stopped on a retryable failure.

    Indexing calls the GPU for every passage and image. Without a worker the
    stages fail fast, the job spends its three attempts and ends in "error"
    long before a worker can boot; these are resumed once one connects.
    """
    root = root if root is not None else _processing_root()
    if not root.exists():
        return []
    stopped = []
    for path in sorted(root.glob("*.json")):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            if (job.get("kind") == "group" or job.get("status") != "error" or job.get("retryable") is False
                    or (job.get("gpu_auto_retry") or {}).get("gave_up")):
                continue
            errors = job.get("stage_errors") or {}
            if any(stage in errors and (errors[stage] or {}).get("retryable", True) is not False
                   for stage in INDEX_STAGES):
                stopped.append(job["job_id"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return stopped


def _requeue_preparations() -> int:
    stopped = stopped_preparations()
    if not stopped:
        return 0
    from app.repository.processing_jobs import get_processing_scheduler
    scheduler = get_processing_scheduler()
    requeued = 0
    for job_id in stopped[:MAX_REQUEUE_PER_PASS]:
        try:
            job = scheduler.get(job_id)
            state = dict(job.get("gpu_auto_retry") or {})
            done = _index_progress(job)
            stalled = 0 if done > state.get("done", -1) else state.get("stalled", 0) + 1
            if stalled >= MAX_STALLED_RETRIES:
                scheduler.update(job_id, gpu_auto_retry={"done": done, "stalled": stalled, "gave_up": "no_progress"})
                LOG.warning("Stopped retrying preparation job=%s: no indexing progress after %s retries", job_id, stalled)
                continue
            scheduler.retry(job_id)  # clears the record; write it after
            scheduler.update(job_id, gpu_auto_retry={"done": done, "stalled": stalled,
                                                     "retries": state.get("retries", 0) + 1})
            requeued += 1
        except (OSError, ValueError, KeyError):
            continue
    if requeued:
        LOG.info("Re-queued %s preparation job(s) whose search indexing stopped on the GPU", requeued)
    return requeued


def graph_queue_waiting() -> bool:
    from app.repository.knowledge_pipeline import jobs
    scheduler = jobs._scheduler  # read only; never create the scheduler here
    return bool(scheduler and scheduler.waiting_for_worker())


def demand(gateway_status: dict | None = None) -> dict:
    refusals = recent_refusals()
    translations = len(stopped_translations())
    preparations = len(stopped_preparations())
    graph_waiting = graph_queue_waiting()
    pending = int((gateway_status or {}).get("pending_count") or 0)
    return {"checked_at": time.time(),
            "demand": bool(refusals or translations or preparations or graph_waiting or pending),
            "refused_recently": refusals, "graph_queue_waiting": graph_waiting,
            "translations_waiting": translations, "preparations_waiting": preparations,
            "gateway_pending": pending, "refusal_window_seconds": REFUSAL_WINDOW_SECONDS}
