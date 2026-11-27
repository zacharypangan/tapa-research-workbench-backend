"""The workstation dispatcher: submit a worker only for waiting work on a free GPU."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "minpaku_pilot" / "dispatch_worker.py"
spec = importlib.util.spec_from_file_location("dispatch_worker", SCRIPT)
dispatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)

WAITING = {"demand": True, "refused_recently": {"qwen3:8b": 30}, "graph_queue_waiting": False,
           "translations_waiting": 0, "gateway_pending": 0}
IDLE = {"demand": False}


class DecisionTests(unittest.TestCase):
    def test_free_gpu_and_waiting_work_submits(self):
        action, reason = dispatch.decide([], WAITING)
        self.assertEqual(action, "submit")
        self.assertIn("refused qwen3:8b", reason)

    def test_no_work_waits(self):
        self.assertEqual(dispatch.decide([], IDLE)[0], "wait")

    def test_any_gpu_job_blocks_submission(self):
        jobs = dispatch.gpu_jobs("7|someone|train|RUNNING|gres/gpu:1\n8|zachary|notes|RUNNING|cpu=2\n")
        self.assertEqual([job["id"] for job in jobs], ["7"])
        self.assertEqual(dispatch.decide(jobs, WAITING)[0], "wait")

    def test_pending_gpu_job_of_someone_else_blocks_submission(self):
        jobs = dispatch.gpu_jobs("9|someone|train|PENDING|gres:gpu:1\n")
        self.assertIn("GPU in use", dispatch.decide(jobs, WAITING)[1])

    def test_our_worker_counts_even_without_gres_text(self):
        jobs = dispatch.gpu_jobs("5|zachary|stling-model-pilot|PENDING|N/A\n6|x|done|COMPLETED|gres/gpu:1\n")
        self.assertEqual(dispatch.decide(jobs, WAITING), ("wait", "worker job 5 is pending"))


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "worker.json"
        self.path.write_text(json.dumps({"backend_base_url": "https://backend.invalid/api/v1",
                                         "worker_id": "w", "token": "t" * 40}))
        os.chmod(self.path, 0o600)

    def tearDown(self):
        self.temporary.cleanup()

    def test_private_config_loads(self):
        self.assertEqual(dispatch.load_config(self.path)["worker_id"], "w")

    def test_group_readable_config_is_refused(self):
        os.chmod(self.path, 0o640)
        with self.assertRaises(ValueError):
            dispatch.load_config(self.path)


class MainTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project = Path(self.temporary.name)
        config = self.project / "worker-turmeric.json"
        config.write_text(json.dumps({"backend_base_url": "https://backend.invalid/api/v1",
                                      "worker_id": "w", "token": "secret-" + "t" * 40}))
        os.chmod(config, 0o600)

    def tearDown(self):
        self.temporary.cleanup()

    def run_main(self, jobs, demand, *options):
        submitted = []
        with patch.object(dispatch, "gpu_jobs", return_value=jobs), \
                patch.object(dispatch, "fetch_demand", return_value=demand), \
                patch.object(dispatch, "submit", side_effect=lambda *a: submitted.append(a) or "42"):
            code = dispatch.main(["--project", str(self.project), *options])
        return code, submitted

    def test_submits_once_with_default_options_and_logs_without_token(self):
        code, submitted = self.run_main([], WAITING)
        self.assertEqual(code, 0)
        self.assertEqual(submitted[0][2], dispatch.DEFAULT_WORKER_OPTIONS)
        log = (self.project / "logs" / "dispatcher.log").read_text()
        self.assertIn("submitted worker job 42", log)
        self.assertNotIn("secret-", log)

    def test_extra_options_reach_the_worker(self):
        _, submitted = self.run_main([], WAITING, "--slots", "1", "--idle-exit-minutes", "10")
        self.assertEqual(submitted[0][2], ["--slots", "1", "--idle-exit-minutes", "10"])

    def test_idle_runs_log_one_line_per_change(self):
        for _ in range(3):
            self.run_main([], IDLE)
        self.assertEqual((self.project / "logs" / "dispatcher.log").read_text().count("no work waiting"), 1)

    def test_busy_gpu_skips_the_backend_call(self):
        with patch.object(dispatch, "fetch_demand", side_effect=AssertionError("called")):
            code, submitted = self.run_main([{"id": "7", "user": "x", "name": "train", "state": "RUNNING"}], None)
        self.assertEqual((code, submitted), (0, []))


if __name__ == "__main__":
    unittest.main()
