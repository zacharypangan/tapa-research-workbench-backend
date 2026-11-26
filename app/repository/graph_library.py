"""Corpus graph preparation using the existing durable document and graph jobs.

No model calls run in a request handler. Readiness keeps preparation, passage
processing and researcher review separate; source snapshots are frozen by the
preparation worker, not by a browser session.
"""
import hashlib
from pathlib import Path

from .graph_networks import LOCATOR, _registered_documents
from .knowledge_pipeline.store import read_json
from .knowledge_pipeline.jobs import SHARED_WORKSPACE

RUNNING = {"created", "queued", "running"}


def library_preparation():
    from app.api import repository

    root = Path(repository.STORAGE_ROOT)
    run_root = root / "research_runs" / hashlib.sha256(SHARED_WORKSPACE.encode()).hexdigest()[:32]
    runs = {}
    unavailable_runs = 0
    for path in run_root.iterdir() if run_root.is_dir() else ():
        if not path.is_dir() or path.is_symlink():
            continue
        try:
            inputs, state = read_json(path / "inputs.json"), read_json(path / "state.json")
            if state.get("cancelled") is True:
                # Owner-cancelled duplicates are not this file's graph; an older
                # run (or none, meaning not prepared) describes it.
                continue
            expected = {batch["batch_id"] for artifact in path.glob("*batches.json")
                        for batch in read_json(artifact, [])}
            validated = {item.stem for item in (path / "processed").glob("*.json")
                         if not read_json(item, {}).get("rejections")}
            run = {"run_id": path.name, "status": state["status"],
                   "created_at": inputs["created_at"], "batch_count": len(expected),
                   "validated_batch_count": len(expected & validated),
                   "pending_batch_count": len(expected - validated),
                   "waiting_for_worker": state.get("waiting_for") == "model_worker" and state["status"] in RUNNING}
            for document in inputs["documents"]:
                match = LOCATOR.fullmatch(document.get("original_locator", ""))
                if match:
                    key = match.groups()
                    previous = runs.get(key)
                    if previous is None or (run["created_at"], run["run_id"]) > (previous["created_at"], previous["run_id"]):
                        runs[key] = run
        except (OSError, ValueError, KeyError, TypeError):
            unavailable_runs += 1

    preparations = {}
    for path in (root / "processing_jobs").glob("*.json"):
        try:
            job = read_json(path)
            if job.get("kind") == "group" or "graph" not in job.get("stages", []):
                continue
            previous = preparations.get(job["material_id"])
            if previous is None or (job["created_at"], job["job_id"]) > (previous["created_at"], previous["job_id"]):
                preparations[job["material_id"]] = job
        except (OSError, ValueError, KeyError, TypeError):
            continue

    materials = _registered_documents()
    counts = {key: 0 for key in ("files", "needs_text", "not_prepared", "processing", "needs_attention", "candidate_ready", "reviewed", "waiting_for_worker")}
    for material in materials:
        job = preparations.get(material["material_id"])
        material["preparation_job_id"] = job["job_id"] if job else None
        material["preparation_status"] = job["status"] if job else None
        for file in material["files"]:
            run = runs.get((material["material_id"], file["file_id"]))
            status = "needs_text" if not file["extracted_segment_count"] else "not_prepared"
            if run:
                status = ("processing" if run["status"] in RUNNING else
                          "reviewed" if run["status"] == "released" and not run["pending_batch_count"] else
                          "candidate_ready" if run["status"] == "awaiting_review" and not run["pending_batch_count"] else
                          "needs_attention")
            if job and job["status"] in {"queued", "running"}:
                status = "processing"
            elif job and job["status"] == "error" and status not in {"candidate_ready", "reviewed"}:
                status = "needs_attention"
            file.update(graph_status=status, run=run)
            counts["files"] += 1
            counts[status] += 1
            counts["waiting_for_worker"] += bool(status == "processing" and run and run["waiting_for_worker"])
        material["graph_status"] = ("source_snapshot_needed" if material.get("source_url") else "document_needed") if not material["files"] else None
    return {"materials": materials, "material_count": len(materials), "counts": counts,
            "unavailable_run_count": unavailable_runs,
            "automatic_extraction_available": repository.ai_chat_configured(),
            "model_worker": model_worker_state(),
            "interpretation": "Saved job and passage states, not an assertion of scientific accuracy. Preparing a source is separate from completing and reviewing its graph. Source changes are checked when preparing new snapshots."}


def model_worker_state():
    """Whether the private GPU worker is connected; None when another provider is used."""
    from .knowledge_pipeline import jobs

    connected = jobs.model_worker_ready()
    # Read the running scheduler only; a GET never creates one (or its storage).
    scheduler = jobs._scheduler
    return {"connected": connected, "queue_waiting": bool(scheduler and scheduler.waiting_for_worker()),
            "interpretation": None if connected is None else
            "Graph work runs on the GPU server only while its worker is connected; queued passages wait and resume when it reconnects."}


def prepare_library_graphs():
    from app.api import repository
    from .processing_jobs import get_processing_scheduler

    if not repository.ai_chat_configured():
        raise ValueError("Automatic graph extraction is unavailable. Configure the server provider before preparing the library.")
    scheduler = get_processing_scheduler()
    queued, unavailable = [], []
    for material in _registered_documents():
        if not material["files"]:
            unavailable.append({"material_id": material["material_id"], "reason": "A captured source document is needed before graph extraction."})
            continue
        try:
            # Reuse readable extraction; native extraction/OCR is needed only
            # when an attached file has no registered readable passages.
            stages = ("extract", "graph") if any(not file["extracted_segment_count"] for file in material["files"]) else ("graph",)
            job = scheduler.enqueue(material["material_id"], stages)
            queued.append({"material_id": material["material_id"], "job_id": job["job_id"], "status": job["status"]})
        except (ValueError, OSError):
            unavailable.append({"material_id": material["material_id"], "reason": "Source preparation could not be queued; check managed files and storage."})
    scheduler.wake()
    return {"jobs": queued, "unavailable": unavailable, "submitted_count": len(queued),
            "interpretation": "Durable preparation jobs submitted or reused. Graph extraction continues on the server and produces candidates for review."}
