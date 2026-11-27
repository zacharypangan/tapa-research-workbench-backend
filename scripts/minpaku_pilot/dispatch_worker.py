#!/usr/bin/env python3
"""Start the GPU worker when the Workbench has work waiting and the GPU is free.

Run from the workstation user's crontab every two minutes (see README.md):

    */2 * * * * /home/zachary/.conda/envs/zac-research/bin/python \
        /home/zachary/workbench-inference/scripts/minpaku_pilot/dispatch_worker.py

Each run is short and does at most one thing:
1. If any Slurm job holds or waits for the GPU (ours or anyone's), it does nothing.
2. It asks the backend `GET /model-workers/demand` with the worker token.
3. If work is waiting, it submits one `pilot.sbatch worker` job. That worker
   releases the GPU after `--idle-exit-minutes` without tasks, and at the
   two-hour limit; the next run here starts another if work remains.

Standard library only. Never prints or logs the token; logs one line per
change of decision to logs/dispatcher.log.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import urllib.error
import urllib.request

PROJECT = Path("/home/zachary/workbench-inference")
WORKER_JOB_NAME = "stling-model-pilot"
ACTIVE_STATES = {"PENDING", "RUNNING", "CONFIGURING", "COMPLETING", "SUSPENDED", "REQUEUED", "RESIZING"}
# Keep all three models loaded and admit the gateway's keep-alive, so a mix of
# translation, image-description and embedding tasks does not reload a model
# on every switch (27 Nov: 5,881 loads in 22 minutes, 40% of tasks failed).
DEFAULT_WORKER_OPTIONS = ["--slots", "2", "--idle-exit-minutes", "20",
                          "--max-keep-alive-seconds", "900", "--max-loaded-models", "3"]
MAX_LOG_BYTES = 512 * 1024


def gpu_jobs(squeue=None) -> list[dict]:
    """Active Slurm jobs that hold or want a GPU, plus any worker job of ours."""
    output = squeue if squeue is not None else subprocess.run(
        ["/usr/bin/squeue", "-h", "-o", "%i|%u|%j|%T|%b"], check=True, capture_output=True,
        text=True, timeout=30).stdout
    jobs = []
    for line in output.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 5:
            continue
        job_id, user, name, state, tres = parts
        if state.upper() in ACTIVE_STATES and ("gpu" in tres.lower() or name == WORKER_JOB_NAME):
            jobs.append({"id": job_id, "user": user, "name": name, "state": state})
    return jobs


def load_config(path: Path) -> dict:
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise ValueError(f"{path.name} must not be readable by others (mode {mode:o})")
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or set(config) != {"backend_base_url", "worker_id", "token"}:
        raise ValueError("Worker configuration requires backend_base_url, worker_id and token only")
    if not str(config["backend_base_url"]).startswith("https://"):
        raise ValueError("The backend URL must use HTTPS")
    return config


def fetch_demand(config: dict, opener=None) -> dict:
    request = urllib.request.Request(config["backend_base_url"].rstrip("/") + "/model-workers/demand",
                                     headers={"Authorization": "Bearer " + config["token"],
                                              "Accept": "application/json"})
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=20) as response:
        body = json.loads(response.read(64 * 1024))
    if not isinstance(body, dict) or type(body.get("demand")) is not bool:
        raise ValueError("Unexpected demand response")
    return body


def submit(project: Path, config_path: Path, options: list[str]) -> str:
    scripts = project / "scripts" / "minpaku_pilot"
    (project / "logs").mkdir(exist_ok=True)
    result = subprocess.run(
        ["/usr/bin/sbatch", "--parsable", f"--output={project / 'logs' / 'slurm-%j.out'}",
         str(scripts / "pilot.sbatch"), str(scripts), str(project), "worker", str(config_path), *options],
        check=True, capture_output=True, text=True, timeout=60)
    return result.stdout.strip().split(";")[0]


def decide(jobs: list[dict], demand: dict | None) -> tuple[str, str]:
    """(action, reason). action is 'submit' or 'wait'."""
    ours = [job for job in jobs if job["name"] == WORKER_JOB_NAME]
    if ours:
        return "wait", f"worker job {ours[0]['id']} is {ours[0]['state'].lower()}"
    if jobs:
        return "wait", f"GPU in use by job {jobs[0]['id']} ({jobs[0]['name']}, {jobs[0]['state'].lower()})"
    if demand is None:
        return "wait", "demand unknown"
    if not demand["demand"]:
        return "wait", "no work waiting"
    reasons = [f"refused {','.join(sorted(demand.get('refused_recently') or {}))}" if demand.get("refused_recently") else "",
               "graph queue waiting" if demand.get("graph_queue_waiting") else "",
               f"{demand.get('translations_waiting')} translation(s)" if demand.get("translations_waiting") else "",
               f"{demand.get('gateway_pending')} gateway task(s)" if demand.get("gateway_pending") else ""]
    return "submit", "work waiting: " + "; ".join(reason for reason in reasons if reason)


def log_change(project: Path, line: str, *, force: bool = False):
    logs = project / "logs"
    logs.mkdir(exist_ok=True)
    state = logs / "dispatcher-last.txt"
    previous = state.read_text(encoding="utf-8") if state.exists() else ""
    if line == previous and not force:
        return
    state.write_text(line, encoding="utf-8")
    log = logs / "dispatcher.log"
    if log.exists() and log.stat().st_size > MAX_LOG_BYTES:
        log.write_bytes(log.read_bytes()[-MAX_LOG_BYTES // 2:])
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {line}\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--project", type=Path, default=PROJECT)
    parser.add_argument("--config", type=Path, help="private worker config (default: PROJECT/worker-turmeric.json)")
    parser.add_argument("--dry-run", action="store_true", help="print the decision; submit nothing")
    # Any other options (e.g. --slots 1) go to run_pilot.py, which validates them.
    args, worker_options = parser.parse_known_args(argv)
    worker_options = worker_options or DEFAULT_WORKER_OPTIONS
    project, config_path = args.project, args.config or args.project / "worker-turmeric.json"
    (project / "logs").mkdir(exist_ok=True)
    with open(project / "logs" / "dispatcher.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0  # another run is still deciding
        try:
            jobs = gpu_jobs()
            demand = None
            if not jobs:
                try:
                    demand = fetch_demand(load_config(config_path))
                except (OSError, ValueError, urllib.error.URLError) as exc:
                    log_change(project, f"wait: demand check failed ({type(exc).__name__})")
                    if args.dry_run:
                        print(f"wait: demand check failed ({type(exc).__name__}: {exc})")
                    return 1
            action, reason = decide(jobs, demand)
            if args.dry_run:
                print(f"{action}: {reason}")
                return 0
            if action == "submit":
                job_id = submit(project, config_path, worker_options)
                log_change(project, f"submitted worker job {job_id}: {reason}", force=True)
            else:
                log_change(project, f"wait: {reason}")
        except subprocess.SubprocessError as exc:
            log_change(project, f"error: Slurm command failed ({type(exc).__name__})")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
