"""Whether GPU work is waiting, so the workstation can start a worker on demand.

The workstation's dispatcher (scripts/minpaku_pilot/dispatch_worker.py) asks
`GET /model-workers/demand` every few minutes and submits a Slurm worker only
when this reports demand and the GPU is free. Counts and ages only: no source
text, model output, credentials or addresses.

Demand comes from three places:
- a gateway request refused because no worker was connected (readiness probes
  excluded, so opening the site does not wake the GPU);
- the document graph queue pausing while it waits for a worker;
- translation jobs that stopped because the worker was missing. These are put
  back in the queue once a worker is connected, from their saved checkpoints.

Kept out of `translations.py` and `knowledge_pipeline/` on purpose: both pin
their own source hashes, and editing them would supersede existing jobs.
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


def stopped_translations(root: Path | None = None) -> list[str]:
    """Translation jobs that ended because the model worker was missing."""
    root = root if root is not None else _translation_root()
    if not root.exists():
        return []
    stopped = []
    for path in sorted(root.glob("*/job.json")):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            if job.get("status") not in {"error", "partial"}:
                continue
            for checkpoint in path.parent.glob("*.json"):
                if checkpoint.name in {"job.json", "units.json"}:
                    continue
                unit = json.loads(checkpoint.read_text(encoding="utf-8"))
                if unit.get("status") == "error" and unit.get("http_status") == WORKER_MISSING_STATUS:
                    stopped.append(job["job_id"])
                    break
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return stopped


def requeue_stopped_translations(*, clock=time.monotonic, force: bool = False) -> int:
    """Put stopped translations back in the queue; at most once a minute.

    Called when a worker claims, so the worker is known to be connected. Jobs
    whose source or implementation changed are left for a person to retry.
    """
    global _last_requeue
    now = clock()
    with _lock:
        if not force and now - _last_requeue < REQUEUE_INTERVAL_SECONDS:
            return 0
        _last_requeue = now
    stopped = stopped_translations()
    if not stopped:
        return 0
    from app.repository.translations import get_translation_scheduler
    scheduler = get_translation_scheduler()
    requeued = 0
    for job_id in stopped[:MAX_REQUEUE_PER_PASS]:
        try:
            job = scheduler.get(job_id)
            if scheduler.is_stale(job):
                continue
            scheduler.retry(job_id)
            requeued += 1
        except (OSError, ValueError, KeyError):
            continue
    if requeued:
        LOG.info("Re-queued %s translation job(s) stopped by a missing model worker", requeued)
    return requeued


def graph_queue_waiting() -> bool:
    from app.repository.knowledge_pipeline import jobs
    scheduler = jobs._scheduler  # read only; never create the scheduler here
    return bool(scheduler and scheduler.waiting_for_worker())


def demand(gateway_status: dict | None = None) -> dict:
    refusals = recent_refusals()
    translations = len(stopped_translations())
    graph_waiting = graph_queue_waiting()
    pending = int((gateway_status or {}).get("pending_count") or 0)
    return {"checked_at": time.time(),
            "demand": bool(refusals or translations or graph_waiting or pending),
            "refused_recently": refusals, "graph_queue_waiting": graph_waiting,
            "translations_waiting": translations, "gateway_pending": pending,
            "refusal_window_seconds": REFUSAL_WINDOW_SECONDS}
