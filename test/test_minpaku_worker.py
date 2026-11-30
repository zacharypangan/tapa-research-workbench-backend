"""Worker admission/security and lease tests; no credentials or network required."""

import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest


SPEC = importlib.util.spec_from_file_location("minpaku_worker", Path(__file__).parents[1] / "scripts/minpaku_pilot/worker.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def task():
    body = {"model": "qwen3:8b", "messages": [{"role": "user", "content": "Synthetic fixture"}],
            "stream": False, "think": False, "keep_alive": 0,
            "options": {"num_ctx": 16384, "num_predict": 32, "temperature": 0}}
    return {"id": "test-task", "operation": "chat", "body": body,
            "request_hash": MODULE.request_hash("chat", body), "worker_id": "fixture-worker",
            "lease_token": "fixture-lease", "deadline_at": time.time() + 60, "lease_until": time.time() + 20}


class WorkerTests(unittest.TestCase):
    def config(self):
        return {"backend_base_url": "https://" + MODULE.STAGING_HOST + "/api/v1",
                "worker_id": "fixture-worker", "token": "fixture-" + "x" * 32}

    def test_only_private_owned_staging_config_is_accepted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "worker.json"
            path.write_text(json.dumps(self.config()))
            path.chmod(0o600)
            self.assertEqual(MODULE.load_config(path, root)["worker_id"], "fixture-worker")
            for url in ("http://" + MODULE.STAGING_HOST, "https://production.example/api/v1",
                        "https://user@" + MODULE.STAGING_HOST, "https://" + MODULE.STAGING_HOST + "/api/v1?token=x"):
                path.write_text(json.dumps({**self.config(), "backend_base_url": url}))
                with self.subTest(url=url), self.assertRaises(ValueError):
                    MODULE.load_config(path, root)
            turmeric = "https://" + MODULE.TURMERIC_HOST + "/api/v1/"
            path.write_text(json.dumps({**self.config(), "backend_base_url": turmeric}))
            self.assertEqual(MODULE.load_config(path, root)["backend_base_url"],
                             "https://" + MODULE.TURMERIC_HOST + "/api/v1")
            for url in ("https://tapa-research-workbench-backend-production.up.railway.app/api/v1",
                        "http://" + MODULE.TURMERIC_HOST + "/api/v1"):
                path.write_text(json.dumps({**self.config(), "backend_base_url": url}))
                with self.subTest(url=url), self.assertRaises(ValueError):
                    MODULE.load_config(path, root)
            path.write_text(json.dumps(self.config()))
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                MODULE.load_config(path, root)

    def test_only_fixed_loopback_runtime_origin(self):
        for origin in ("http://example.test", "https://127.0.0.1:11437", "http://127.0.0.1:11437/api/pull",
                       "http://user@127.0.0.1:11437"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                MODULE.Worker(self.config(), origin)

    def test_hash_includes_operation_and_body_exactly(self):
        current = task()
        MODULE.validate_task(current)
        mutated = copy.deepcopy(current)
        mutated["body"]["messages"][0]["content"] = "Changed"
        with self.assertRaises(ValueError):
            MODULE.validate_task(mutated)
        self.assertNotEqual(MODULE.request_hash("chat", current["body"]), MODULE.request_hash("generate", current["body"]))

    def test_rejects_unapproved_model_endpoint_and_unbounded_options(self):
        cases = [lambda item: item.update(operation="pull"),
                 lambda item: item["body"].update(model="other-model"),
                 lambda item: item["body"].update(stream=True),
                 lambda item: item["body"].update(think=True),
                 lambda item: item["body"].update(keep_alive="24h"),
                 lambda item: item["body"]["options"].update(num_ctx=32768),
                 lambda item: item["body"]["options"].update(num_predict=-1),
                 lambda item: item["body"]["options"].update(num_gpu=0),
                 lambda item: item.update(deadline_at=time.time() - 1)]
        for mutate in cases:
            current = task()
            mutate(current)
            current["request_hash"] = MODULE.request_hash(current["operation"], current["body"])
            with self.subTest(task=current), self.assertRaises(ValueError):
                MODULE.validate_task(current)

    def worker(self):
        worker = MODULE.Worker(self.config(), "http://127.0.0.1:11437")
        worker.capabilities = {"models": list(MODULE.APPROVED_MODELS),
                               "digests": {name: "a" * 64 for name in MODULE.APPROVED_MODELS}}
        worker.heartbeat_seconds = 0.005
        return worker

    def test_heartbeat_renews_lease_and_exact_result_hash_is_returned(self):
        worker, calls = self.worker(), []

        def broker(operation, payload):
            calls.append((operation, payload))
            return {"lease_until": time.time() + 20, "status": "running"}

        def local(url, payload=None, **kwargs):
            time.sleep(0.025)
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        current = task()
        self.assertEqual(worker.process_task(current), "succeeded")
        self.assertTrue(any(operation == "heartbeat" for operation, payload in calls))
        result = next(payload for operation, payload in calls if operation == "result")
        self.assertEqual(result["request_hash"], current["request_hash"])
        self.assertEqual(result["audit"], {"model_digest": "a" * 64})

    def test_expired_task_is_reported_as_timing_not_a_bad_request(self):
        current = task()
        current["deadline_at"] = current["lease_until"] = time.time() - 1
        with self.assertRaises(MODULE.TaskExpired):
            MODULE.validate_task(current)
        worker = MODULE.Worker(self.config(), "http://127.0.0.1:11437")
        sent = []
        worker.broker = lambda operation, payload: sent.append((operation, payload)) or {}
        self.assertEqual(worker.process_task(current), "deadline_exceeded")
        self.assertEqual(sent[0][1]["category"], "deadline_exceeded")
        self.assertTrue(sent[0][1]["retryable"])

    def test_lost_lease_discards_result_without_submission(self):
        worker, calls = self.worker(), []

        def broker(operation, payload):
            calls.append(operation)
            if operation == "heartbeat":
                raise MODULE.HTTPError("fixture", 409, "Lost lease", {}, None)
            return {}

        def local(url, payload=None, **kwargs):
            time.sleep(0.025)
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        self.assertEqual(worker.process_task(task()), "lease_lost")
        self.assertNotIn("result", calls)
        self.assertNotIn("failure", calls)

    def test_embedding_legacy_model_attribution_is_explicit(self):
        worker, calls = self.worker(), []
        worker.broker = lambda operation, payload: calls.append((operation, payload)) or {}
        worker.http = lambda *args, **kwargs: {"embedding": [0.1, 0.2]}
        current = task()
        current["operation"] = "embeddings"
        current["body"] = {"model": MODULE.APPROVED_MODELS[2], "prompt": "Synthetic fixture", "keep_alive": 0}
        current["request_hash"] = MODULE.request_hash(current["operation"], current["body"])
        self.assertEqual(worker.process_task(current), "succeeded")
        result = next(payload for operation, payload in calls if operation == "result")
        self.assertTrue(result["audit"]["response_model_inferred"])


class WallClockStepTests(unittest.TestCase):
    """On 30 Nov stl_workstation's WSL2 clock stepped ~27 s ahead for ~0.25 s every ~5.5 s.

    Leases (25 s) are shorter than the step, so any check made during a step dropped the
    task: job 149 refused 221 fresh claims and discarded 201 finished answers.
    """

    STEP = 27.0

    def process(self, server_time, step_at):
        from unittest.mock import patch
        real, step, calls = time.time, [0.0], []
        worker = self.fixture_worker()
        current = task()  # deadline_at and lease_until on the backend's (true) clock

        def broker(operation, payload):
            calls.append(operation)
            reply = {"status": "running", "lease_until": real() + 25}
            return {**reply, "server_time": real()} if server_time else reply

        def local(url, payload=None, **kwargs):
            if step_at == "model call":
                step[0] = self.STEP
            time.sleep(0.03)  # several heartbeats at heartbeat_seconds=0.005
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        claim = {"task": current, **({"server_time": real()} if server_time else {})}
        step[0] = self.STEP if step_at == "claim" else 0.0
        with patch.object(MODULE.time, "time", lambda: real() + step[0]):
            state = worker.process_task(current, offset=MODULE.backend_offset(claim, time.monotonic()))
        return state, calls

    def test_leases_survive_a_wall_clock_step_when_the_backend_sends_its_clock(self):
        for step_at in ("claim", "model call"):
            with self.subTest(step_at=step_at):
                state, calls = self.process(server_time=True, step_at=step_at)
                self.assertEqual(state, "succeeded")
                self.assertIn("heartbeat", calls)
                self.assertIn("result", calls)

    def test_without_server_time_the_old_wall_clock_rule_still_applies(self):
        self.assertEqual(self.process(server_time=False, step_at="claim")[0], "deadline_exceeded")
        state, calls = self.process(server_time=False, step_at="model call")
        self.assertEqual(state, "lease_lost")
        self.assertNotIn("result", calls)

    def test_offset_uses_only_a_finite_numeric_server_time(self):
        self.assertEqual(MODULE.backend_offset({"server_time": 1000.0}, 50.0), -950.0)
        for value in (None, True, float("nan"), float("inf"), "1000"):
            with self.subTest(value=value):
                self.assertIsNone(MODULE.backend_offset({"server_time": value}, 50.0))
        self.assertIsNone(MODULE.backend_offset(None, 50.0))
        self.assertAlmostEqual(MODULE.wall_offset(), time.monotonic() - time.time(), delta=0.5)

    def test_each_heartbeat_places_the_deadline_again(self):
        """The workstation's monotonic clock ran 9.6% fast (30 Nov); here the backend runs at half speed."""
        worker, start = self.fixture_worker(), time.time()
        backend = lambda: start + 0.5 * (time.time() - start)
        current = task()
        current["deadline_at"] = current["lease_until"] = start + 1.2  # backend seconds

        def broker(operation, payload):
            now = backend()
            return {"status": "running", "server_time": now, "deadline_at": current["deadline_at"],
                    "lease_until": min(now + 25, current["deadline_at"])}

        def local(url, payload=None, **kwargs):
            time.sleep(0.3)  # 0.15 backend seconds: well inside the deadline
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        offset = MODULE.backend_offset({"server_time": backend()}, time.monotonic())
        # Placed once, the deadline would fall 1.2 s after the claim and the 1 s lease margin at 0.2 s.
        self.assertEqual(worker.process_task(current, offset=offset), "succeeded")

    def fixture_worker(self):
        worker = MODULE.Worker({"backend_base_url": "https://" + MODULE.TURMERIC_HOST + "/api/v1",
                                "worker_id": "fixture-worker", "token": "fixture-" + "x" * 32},
                               "http://127.0.0.1:11437")
        worker.capabilities = {"models": list(MODULE.APPROVED_MODELS),
                               "digests": {name: "a" * 64 for name in MODULE.APPROVED_MODELS}}
        worker.heartbeat_seconds = 0.005
        return worker


class WorkerSlotTests(unittest.TestCase):
    """Parallel slots, bounded retention, drain and idle exit (TUR-G2)."""

    def worker(self, **options):
        config = {"backend_base_url": "https://" + MODULE.TURMERIC_HOST + "/api/v1",
                  "worker_id": "fixture-worker", "token": "fixture-" + "x" * 32}
        worker = MODULE.Worker(config, "http://127.0.0.1:11437", **options)
        worker.inventory = lambda: None
        worker.capabilities = {"models": list(MODULE.APPROVED_MODELS),
                               "digests": {name: "a" * 64 for name in MODULE.APPROVED_MODELS}}
        worker.heartbeat_seconds = 0.005
        return worker

    def test_retention_is_admitted_only_up_to_the_worker_limit(self):
        current = task()
        current["body"]["keep_alive"] = 600
        current["request_hash"] = MODULE.request_hash("chat", current["body"])
        with self.assertRaises(ValueError):
            MODULE.validate_task(current)
        self.assertEqual(MODULE.validate_task(current, max_keep_alive=600)[0], "chat")
        with self.assertRaises(ValueError):
            MODULE.validate_task(current, max_keep_alive=300)
        current["body"]["keep_alive"] = "10m"
        current["request_hash"] = MODULE.request_hash("chat", current["body"])
        with self.assertRaises(ValueError):
            MODULE.validate_task(current, max_keep_alive=900)

    def test_rejects_out_of_range_slots_and_retention(self):
        for options in ({"slots": 0}, {"slots": 5}, {"max_keep_alive": 901}, {"idle_exit_seconds": -1}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.worker(**options)

    def test_slots_run_tasks_in_parallel_and_drain_finishes_in_flight_work(self):
        import threading
        worker = self.worker(slots=2)
        lock, issued, active, peak, results = threading.Lock(), [0], [0], [0], []

        def broker(operation, payload):
            if operation == "claim":
                with lock:
                    if issued[0] >= 2:
                        return {"task": None, "poll_after_seconds": 1}
                    issued[0] += 1
                    current = task()
                    current["id"] = "task-" + str(issued[0])
                    current["worker_id"] = payload["worker_id"]  # the backend leases to the claimer
                    return {"task": current}
            if operation == "result":
                results.append(payload["task_id"])
            return {"lease_until": time.time() + 20}

        def local(url, payload=None, **kwargs):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.15)
            with lock:
                active[0] -= 1
            if not worker.drain.is_set():
                worker.drain.set()  # Slurm's warning arrives while both tasks run.
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        self.assertEqual(worker.run(), "drained")
        self.assertEqual(peak[0], 2)
        self.assertEqual(sorted(results), ["task-1", "task-2"])

    def test_slots_never_run_the_same_task_twice(self):
        """The backend returns a worker's own running task on claim; slots must not share it."""
        import threading
        worker = self.worker(slots=2)
        lock, queued, running, runs, results = threading.Lock(), ["task-1", "task-2"], {}, [], []

        def broker(operation, payload):
            with lock:
                if operation == "claim":
                    claimer = payload["worker_id"]
                    held = [task_id for task_id, owner in running.items() if owner == claimer]
                    if held:  # same rule as ModelTaskStore.claim
                        task_id = held[0]
                    elif queued:
                        task_id = queued.pop(0)
                        running[task_id] = claimer
                    else:
                        if not running:
                            worker.drain.set()
                        return {"task": None, "poll_after_seconds": 1}
                    current = task()
                    current["id"], current["worker_id"] = task_id, claimer
                    return {"task": current}
                if operation in {"result", "failure"}:
                    results.append((payload["task_id"], payload["worker_id"]))
                    running.pop(payload["task_id"], None)
                return {"lease_until": time.time() + 20}

        def local(url, payload=None, **kwargs):
            with lock:
                runs.append(threading.current_thread().name)
            time.sleep(0.1)
            return {"model": payload["model"], "done": True, "message": {"content": "OK"}}

        worker.broker, worker.http = broker, local
        worker.run()
        self.assertEqual(len(runs), 2)  # one model call per task, not one per slot
        self.assertEqual(sorted(task_id for task_id, _ in results), ["task-1", "task-2"])
        self.assertEqual({owner for _, owner in results}, {"fixture-worker-s0", "fixture-worker-s1"})
        self.assertEqual(worker.slot_worker_id(0), "fixture-worker-s0")
        self.assertEqual(self.worker(slots=1).slot_worker_id(0), "fixture-worker")

    def test_idle_worker_releases_the_allocation(self):
        worker = self.worker(idle_exit_seconds=0.05)
        worker.broker = lambda operation, payload: {"task": None, "poll_after_seconds": 1}
        worker.stop.wait = lambda seconds: time.sleep(0.06)
        self.assertEqual(worker.run(), "idle")

    def test_rejected_credentials_stop_every_slot(self):
        worker = self.worker(slots=3)

        def broker(operation, payload):
            raise MODULE.HTTPError("fixture", 401, "Unauthorized", {}, None)

        worker.broker = broker
        self.assertEqual(worker.run(), "stopped")
        self.assertTrue(worker.auth_rejected)


if __name__ == "__main__":
    unittest.main()


class LauncherOptionTests(unittest.TestCase):
    def setUp(self):
        import sys
        spec = importlib.util.spec_from_file_location("minpaku_run_pilot", Path(__file__).parents[1] / "scripts/minpaku_pilot/run_pilot.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.sys = sys

    def rejects(self, *arguments):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        with patch.object(self.sys, "argv", ["run_pilot.py", "--project", "/nonexistent", *arguments]), \
                patch.dict(os.environ, {"SLURM_JOB_ID": "1", "CUDA_VISIBLE_DEVICES": "0"}), \
                redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit):
            self.module.main()
        return errors.getvalue()

    def test_chaining_needs_an_idle_limit_and_tuning_is_worker_only(self):
        worker = ("--mode", "worker", "--worker-config", "/nonexistent/config.json")
        self.assertIn("idle-exit", self.rejects(*worker, "--chain", "3"))
        self.assertIn("worker mode only", self.rejects("--mode", "serve", "--slots", "2"))
        self.assertIn("1 to 4 slots", self.rejects(*worker, "--slots", "8"))
        self.assertIn("900 seconds", self.rejects(*worker, "--max-keep-alive-seconds", "3600"))
        self.assertIn("1 to 3 models", self.rejects(*worker, "--max-loaded-models", "4"))
        self.assertIn("worker mode only", self.rejects("--mode", "serve", "--max-loaded-models", "3"))
        self.assertIn("12 successor", self.rejects(*worker, "--chain", "50", "--idle-exit-minutes", "10"))
