#!/usr/bin/env python3
"""Loopback-only Ollama lifetime owned by one existing Slurm GPU allocation."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen


def disk_bytes(root):
    # Include incomplete pulls and state; do not follow symlinks or double count.
    seen, total = set(), 0
    for directory, _, names in os.walk(root, followlinks=False):
        for name in names:
            entry = (Path(directory) / name).lstat()
            identity = (entry.st_dev, entry.st_ino)
            if identity not in seen:
                total += entry.st_blocks * 512
                seen.add(identity)
    return total


def stop_group(process):
    if process is None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
    # A parent may have exited before its runner; clean its private session too.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--mode", choices=("provision", "check", "serve", "worker"), default="check")
    parser.add_argument("--worker-config", type=Path)
    parser.add_argument("--port", type=int, default=11437)
    # Worker tuning (worker mode only). Benchmark slots 1, 2, then 4.
    parser.add_argument("--slots", type=int, default=1)
    parser.add_argument("--max-keep-alive-seconds", type=int, default=0)
    # Models resident at once. 1 reloads a model whenever the task type changes
    # (translation, image description, embedding); all three fit in 32 GB.
    parser.add_argument("--max-loaded-models", type=int, default=1)
    parser.add_argument("--idle-exit-minutes", type=float, default=0)
    parser.add_argument("--chain", type=int, default=0,
                        help="Queue up to N successor allocations while the backend still has work")
    args = parser.parse_args()
    if (args.mode == "worker") != (args.worker_config is not None):
        parser.error("Worker mode requires --worker-config; other modes do not accept credentials")
    tuned = (args.slots, args.max_keep_alive_seconds, args.idle_exit_minutes, args.chain,
             args.max_loaded_models) != (1, 0, 0, 0, 1)
    if tuned and args.mode != "worker":
        parser.error("Slots, retention, idle exit and chaining apply to worker mode only")
    if not 1 <= args.slots <= 4 or not 0 <= args.max_keep_alive_seconds <= 900:
        parser.error("Use 1 to 4 slots and at most 900 seconds of model retention")
    if not 1 <= args.max_loaded_models <= 3:
        parser.error("Keep 1 to 3 models loaded (there are three approved models)")
    if not 0 <= args.chain <= 12 or args.idle_exit_minutes < 0:
        parser.error("Chain at most 12 successor allocations; idle exit cannot be negative")
    if args.chain and not args.idle_exit_minutes:
        # Without an idle limit an empty queue would hold the shared GPU for every link.
        parser.error("Chaining requires --idle-exit-minutes so an empty queue ends the chain")
    if not os.environ.get("SLURM_JOB_ID") or not os.environ.get("CUDA_VISIBLE_DEVICES"):
        parser.error("Start through the approved gpu:1 Slurm job; GPU allocation is required")
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged loopback port")
    project = args.project.expanduser().resolve()
    if not project.is_dir() or project.stat().st_uid != os.getuid() or project.stat().st_mode & 0o077:
        parser.error("Project must exist, be owned by the current user and have permissions 0700")
    pin = json.loads(Path(__file__).with_name("release.json").read_text())
    runtime = project / "runtime" / pin["version"]
    marker = runtime / "verified-release.json"
    from install_runtime import same_runtime_artifact
    if not marker.is_file() or not same_runtime_artifact(json.loads(marker.read_text()), pin):
        parser.error("Install the pinned verified runtime first")
    executable = runtime / "bin" / "ollama"
    checker = Path(__file__).parent.parent / "check_local_model_services.py"
    if args.mode in {"provision", "check"} and not checker.is_file():
        parser.error("Copy the standalone conformance checker beside minpaku_pilot/")
    if args.mode == "worker":
        from worker import load_config
        # Validate ownership, mode, project scope and staging origin before startup.
        load_config(args.worker_config, project)
    # Fail if occupied: never submit to an existing listener with unknown settings.
    with socket.socket() as candidate:
        candidate.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        candidate.bind(("127.0.0.1", args.port))
    state = project / "state-home"
    state.mkdir(mode=0o700, exist_ok=True)
    models = project / "models"
    models.mkdir(mode=0o700, exist_ok=True)
    logs = project / "logs"
    logs.mkdir(mode=0o700, exist_ok=True)
    base = "http://127.0.0.1:" + str(args.port)
    # A clean environment prevents forwarding Cloud keys or research env settings.
    environment = {
        "HOME": str(state), "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8",
        "CUDA_VISIBLE_DEVICES": os.environ["CUDA_VISIBLE_DEVICES"],
        "LD_LIBRARY_PATH": str(runtime / "lib" / "ollama") + ":/usr/lib/wsl/lib",
        "OLLAMA_HOST": base, "OLLAMA_MODELS": str(models),
        "OLLAMA_NO_CLOUD": "1", "OLLAMA_NUM_PARALLEL": str(args.slots),
        "OLLAMA_MAX_LOADED_MODELS": str(args.max_loaded_models), "OLLAMA_MAX_QUEUE": str(max(2, 2 * args.slots)),
        "OLLAMA_CONTEXT_LENGTH": "4096", "OLLAMA_KEEP_ALIVE": "0",
    }
    budget = pin["budget_bytes"]
    # Keep a 1 GB safety margin for in-flight writes between measurements.
    cutoff = budget - 1_000_000_000
    child = server = None
    job_id = os.environ["SLURM_JOB_ID"]
    if not job_id.isdigit():
        parser.error("Unexpected Slurm job ID")
    deadline = time.monotonic() + 7100  # Slurm also enforces the two-hour ceiling.

    def guard():
        if time.monotonic() >= deadline:
            raise RuntimeError("Pilot deadline reached")
        if disk_bytes(project) >= cutoff:
            raise RuntimeError("Pilot storage safety cutoff reached; stopped without deleting evidence")
        if server is not None and server.poll() is not None:
            raise RuntimeError("Ollama exited; inspect its private job log")

    def request(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        with urlopen(Request(base + "/api/" + path, data=data,
                             headers={"Content-Type": "application/json"}),
                     timeout=90 if payload is not None else 3) as response:
            return json.load(response)

    def interrupted(signum, frame):
        raise InterruptedError("Slurm job interrupted")

    # pilot.sbatch asks Slurm for SIGUSR1 five minutes before the time limit.
    draining = []

    def drain(signum, frame):
        draining.append(time.monotonic())

    def submit_successor():
        sbatch = shutil.which("sbatch")
        if not sbatch:
            print("Chain stopped: sbatch is not on PATH inside the allocation", flush=True)
            return
        here = Path(__file__).resolve().parent
        command = [sbatch, "--dependency=afterany:" + job_id, "--output=" + str(logs / "slurm-%j.out"),
                   str(here / "pilot.sbatch"), str(here), str(project), "worker", str(args.worker_config),
                   "--slots", str(args.slots), "--max-keep-alive-seconds", str(args.max_keep_alive_seconds),
                   "--max-loaded-models", str(args.max_loaded_models),
                   "--idle-exit-minutes", str(args.idle_exit_minutes), "--chain", str(args.chain - 1)]
        submitted = subprocess.run(command, capture_output=True, text=True, timeout=30)
        print(json.dumps({"event": "successor_submitted" if submitted.returncode == 0 else "successor_failed",
                          "after_job": job_id, "chain_remaining": args.chain - 1,
                          "sbatch": submitted.stdout.strip()[:120]}), flush=True)

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    signal.signal(signal.SIGUSR1, drain)
    log_path = logs / ("ollama-" + job_id + ".log")
    try:
        guard()
        with log_path.open("x") as log:
            server = subprocess.Popen([str(executable), "serve"], env=environment,
                                      stdout=log, stderr=log, start_new_session=True)
            ready = False
            for _ in range(60):
                guard()
                try:
                    if request("version").get("version") != pin["version"]:
                        raise RuntimeError("Runtime version does not match approved release")
                    ready = True
                    break
                except OSError:
                    time.sleep(1)
            if not ready:
                raise RuntimeError("Loopback model server did not become ready")
            if args.mode == "provision":
                for model in pin["models"]:
                    child = subprocess.Popen([str(executable), "pull", model], env=environment,
                                             stdout=log, stderr=log, start_new_session=True)
                    while child.poll() is None:
                        guard()
                        time.sleep(0.5)
                    if child.returncode:
                        raise RuntimeError("Approved model pull failed; cached partial data retained")
            inventory = request("tags").get("models", [])
            chosen = []
            for model in pin["models"]:
                found = next((item for item in inventory if item.get("name") == model), None)
                if not found or not found.get("digest"):
                    raise RuntimeError("Approved model is missing: " + model)
                chosen.append({key: found.get(key) for key in ("name", "digest", "size", "details")})
            manifest = {"recorded_at": datetime.now(timezone.utc).isoformat(),
                        "slurm_job_id": job_id, "runtime": pin, "models": chosen,
                        "disk_bytes": disk_bytes(project), "network_scope": "loopback-only"}
            # A successful response alone could be CPU fallback. Observe a loaded
            # synthetic model and require actual VRAM use before claiming GPU success.
            request("chat", {"model": pin["models"][0], "stream": False,
                "think": False, "keep_alive": "30s",
                "options": {"num_ctx": 4096, "num_predict": 1},
                "messages": [{"role": "user", "content": "Say OK."}]})
            active = request("ps").get("models", [])
            gpu_model = next((model for model in active
                              if model.get("name") == pin["models"][0]), None)
            if not gpu_model or not gpu_model.get("size_vram", 0) > 0:
                raise RuntimeError("GPU execution was not observed; CPU fallback is not accepted")
            manifest["observed_gpu_model"] = {key: gpu_model.get(key)
                                               for key in ("name", "digest", "size", "size_vram")}
            request("chat", {"model": pin["models"][0], "messages": [],
                              "stream": False, "keep_alive": 0})
            (logs / ("inventory-" + job_id + ".json")).write_text(json.dumps(manifest, indent=2) + "\n")
            if args.mode == "worker":
                child = subprocess.Popen([sys.executable, str(Path(__file__).with_name("worker.py")),
                    "--project", str(project), "--config", str(args.worker_config),
                    "--ollama-base", base, "--slots", str(args.slots),
                    "--max-keep-alive-seconds", str(args.max_keep_alive_seconds),
                    "--idle-exit-minutes", str(args.idle_exit_minutes)],
                    env=environment, start_new_session=True)
                print("Allocated outbound worker started in Slurm job " + job_id
                      + " with " + str(args.slots) + " slot(s)", flush=True)
                forwarded = False
                while child.poll() is None:
                    guard()
                    if draining and not forwarded:
                        forwarded = True
                        # Finish in-flight tasks (each at most 120 s), claim no more.
                        os.kill(child.pid, signal.SIGUSR1)
                        if args.chain:
                            submit_successor()
                    time.sleep(0.5)
                if child.returncode == 10:
                    print("Worker found no work within its idle limit; allocation released, chain ended", flush=True)
                elif child.returncode:
                    raise RuntimeError("Outbound worker exited; inspect its safe status output")
            elif args.mode != "serve":
                child = subprocess.Popen([sys.executable, str(checker), "--base-url", base,
                    "--chat-model", pin["models"][0], "--vision-model", pin["models"][1],
                    "--embedding-model", pin["models"][2], "--output",
                    str(logs / ("conformance-" + job_id + ".json"))],
                    env=environment, start_new_session=True)
                while child.poll() is None:
                    guard()
                    time.sleep(0.5)
                if child.returncode:
                    raise RuntimeError("Model conformance failed; review the independent service results")
                print("Synthetic checks passed; document evaluation and hosted transport remain separate")
            else:
                print("Loopback pilot ready within Slurm job " + job_id, flush=True)
                while True:
                    guard()
                    time.sleep(0.5)
    finally:
        stop_group(child)
        stop_group(server)


if __name__ == "__main__":
    main()
