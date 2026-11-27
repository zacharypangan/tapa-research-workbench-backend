"""Releases of an exploratory inquiry keep claim kinds, rivals, baseline findings and evidence needs."""
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.exploration import build_turmeric_exploration
from app.inquiry.importer import import_findings_bundle
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore
from app.inquiry.view_extras import add_exploration_fields

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "turmeric" / "findings" / "findings_bundle.json"
TOKEN = "t" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
EXTRA = ("kind", "competes_with", "baseline", "needs")


class ViewExtrasTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.store = InquiryStore(Path(self.stack.enter_context(tempfile.TemporaryDirectory())))
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))

    def tearDown(self):
        self.stack.close()

    def test_exploration_release_carries_agenda_fields(self):
        ref = build_turmeric_exploration(self.store, BUNDLE)["inquiry"]["label"]
        r = self.client.post(f"/api/v1/inquiries/{ref}/releases", headers=OWNER, json={"include_drafts": True})
        self.assertEqual(r.status_code, 201, r.text)
        view = self.client.get(f"/api/v1/inquiries/{ref}/releases/latest/view", headers=OWNER).json()
        by_id = {f["id"]: f for f in view["findings"]}
        self.assertEqual(by_id["EXP-Q1"]["kind"], "sub_question")
        self.assertEqual(by_id["EXP-Q1"]["baseline"], ["TM5", "TM7", "KU8", "KU11"])
        self.assertEqual(by_id["EXP-H1A"]["kind"], "hypothesis")
        self.assertEqual(by_id["EXP-H1A"]["competes_with"], ["EXP-H1B"])
        self.assertEqual(by_id["EXP-H1B"]["competes_with"], ["EXP-H1A"])
        self.assertEqual(sum(len(f.get("needs", [])) for f in view["findings"]), 12)
        self.assertTrue(all(n["status"] == "missing" and n["description"] for f in view["findings"] for n in f.get("needs", [])))
        # Paper claims stay in the plain v2 shape.
        self.assertFalse(any(k in by_id["AL1"] for k in EXTRA))
        self.assertFalse(any(k in by_id["M1"] for k in EXTRA))

    def test_replication_view_is_unchanged(self):
        ref = import_findings_bundle(self.store, BUNDLE, label="rep", title="Rep", question="Q")["inquiry"]["inquiry_id"]
        plain = build_view(self.store, ref, True)
        extra = add_exploration_fields(build_view(self.store, ref, True), self.store, ref, True)
        plain.pop("generated_at"), extra.pop("generated_at")
        self.assertEqual(extra, plain)

    def test_rejected_rival_and_need_are_left_out(self):
        result = build_turmeric_exploration(self.store, BUNDLE)
        ref = result["inquiry"]["inquiry_id"]
        claims = self.store.items(ref, "claims")
        h1b = next(cid for cid, c in claims.items() if c["label"] == "EXP-H1B")
        h1a = next(cid for cid, c in claims.items() if c["label"] == "EXP-H1A")
        need = next(rid for rid, r in self.store.items(ref, "requirements").items() if r["claim_id"] == h1a)
        with self.store.transaction(ref, "test") as tx:
            tx.review("claims", h1b, "rejected", "test")
            tx.review("requirements", need, "rejected", "test")
        view = add_exploration_fields(build_view(self.store, ref, True), self.store, ref, True)
        by_id = {f["id"]: f for f in view["findings"]}
        self.assertNotIn("EXP-H1B", by_id)
        self.assertNotIn("competes_with", by_id["EXP-H1A"])
        self.assertNotIn("needs", by_id["EXP-H1A"])

    def test_a_change_between_reads_is_refused(self):
        ref = build_turmeric_exploration(self.store, BUNDLE)["inquiry"]["inquiry_id"]
        view = build_view(self.store, ref, True)
        claim = next(iter(self.store.items(ref, "claims")))
        with self.store.transaction(ref, "test") as tx:
            tx.review("claims", claim, "owner_reviewed", "test")
        with self.assertRaises(ValueError):
            add_exploration_fields(view, self.store, ref, True)


if __name__ == "__main__":
    unittest.main()
