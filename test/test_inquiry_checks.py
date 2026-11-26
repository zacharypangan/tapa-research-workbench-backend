"""Check library: the generic checks reproduce results the turmeric pilot computed by hand, and go stale on change."""
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.importer import import_findings_bundle
from app.inquiry.release import build_view
from app.inquiry.runs import rerun, run_and_store
from app.inquiry.store import InquiryStore

BUNDLE = Path(__file__).resolve().parent.parent / "docs" / "turmeric" / "findings" / "findings_bundle.json"
TOKEN = "t" * 40


class CheckLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = InquiryStore(Path(self.tmp.name))
        import_findings_bundle(self.store, BUNDLE, label="t", title="T", question="Q")

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, claim, check_id, params, types=("form",)):
        with self.store.transaction("t", "test") as tx:
            return run_and_store(tx, claim, check_id, params, list(types), None, None)

    def test_cooccurrence_matches_pilot_chk_tm4c(self):
        run = self.run_check("TM4", "cooccurrence", {"a": "Set B", "b": "Set C"})
        self.assertEqual(len(run["result"]["both"]), 6)
        self.assertEqual(run["result"]["both"], ["Chuuk Lagoon", "Nama", "Namonuito", "Pulap", "Puluwat", "Satawal"])
        self.assertEqual(len(run["result"]["only_Set C"]), 5)
        self.assertEqual(run["result"]["only_Set B"], [])
        self.assertEqual(run["label"], "CHK-TM4-4")          # TM4 already had 3 imported checks

    def test_distance_matches_pilot_chk_tm4a(self):
        run = self.run_check("TM4", "distance_from_place", {"center": "tm:chuuk"})
        self.assertEqual(run["result"]["Set B"]["max_km"], 518)
        self.assertEqual(run["result"]["Set C"]["max_km"], 2169)

    def test_pattern_fit_finds_the_borrowed_forms(self):
        run = self.run_check("AL3", "pattern_fit", {"pattern": "(k|ʔ)ape"})
        self.assertEqual(run["result"]["fit"], 7)
        self.assertEqual(sorted(run["result"]["misfit"]), ["Tongan via", "cf. Kiribati kabe", "cf. Kiribati kapi"])

    def test_crosstab_and_input_caveats(self):
        run = self.run_check("KU4", "crosstab", {"row_field": "source", "col_field": "gloss"})
        self.assertEqual(sum(run["result"]["Madulid 2001"].values()), 8)
        self.assertTrue(any("drafts" in c for c in run["caveats"]))

    def test_record_change_makes_run_stale_and_rerun_fixes_it(self):
        run = self.run_check("TM4", "count_by", {"field": "group"})
        form = run["input_ids"][0]
        with self.store.transaction("t", "test") as tx:
            rec = tx.items("records")[form]
            tx.update("records", form, {"fields": {**rec["fields"], "group": "Set X"}})
        stale = self.store.items("t", "check_runs")[run["id"]]
        self.assertTrue(stale["stale"])
        view = build_view(self.store, "t")
        tm4 = next(f for f in view["findings"] if f["id"] == "TM4")
        self.assertTrue(any("Out of date" in c for c in tm4["evidence"]["checks"][-1]["caveats"]))
        with self.store.transaction("t", "test") as tx:
            fresh = rerun(tx, run["label"])
        self.assertFalse(fresh["stale"])
        self.assertIn("Set X 1", fresh["reading"])

    def test_imported_runs_cannot_be_rerun_and_bad_params_fail(self):
        with self.store.transaction("t", "test") as tx:
            with self.assertRaises(ValueError):
                rerun(tx, "CHK-TM4a")
            with self.assertRaises(ValueError):
                run_and_store(tx, "TM4", "cooccurrence", {"a": "Set B"}, ["form"], None, None)
            with self.assertRaises(ValueError):
                run_and_store(tx, "M1", "count_by", {"field": "group"}, ["form"], None, None)


class CheckApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        tmp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(tmp))
        import_findings_bundle(self.store, BUNDLE, label="t", title="T", question="Q", visibility="public")
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))

    def tearDown(self):
        self.stack.close()

    def test_catalog_and_run(self):
        cat = self.client.get("/api/v1/inquiries/check-catalog").json()
        self.assertIn("cooccurrence", cat)
        body = {"claim": "TM4", "check_id": "cooccurrence", "params": {"a": "Set B", "b": "Set C"}, "record_types": ["form"]}
        self.assertEqual(self.client.post("/api/v1/inquiries/t/checks", json=body).status_code, 403)
        r = self.client.post("/api/v1/inquiries/t/checks", json=body, headers={"X-Workbench-Admin-Token": TOKEN})
        self.assertEqual(r.status_code, 201, r.text)
        label = r.json()["label"]
        runs = self.client.get("/api/v1/inquiries/t/check-runs?claim=TM4").json()
        self.assertIn(label, [x["label"] for x in runs])
        r = self.client.post(f"/api/v1/inquiries/t/check-runs/{label}/rerun", headers={"X-Workbench-Admin-Token": TOKEN})
        self.assertEqual(r.status_code, 200, r.text)


if __name__ == "__main__":
    unittest.main()
