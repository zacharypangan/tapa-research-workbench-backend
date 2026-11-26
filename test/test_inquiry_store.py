"""Inquiry file store: create, labels, transactions, revisions, review transitions, releases."""
import json
import tempfile
import unittest
from pathlib import Path

from app.inquiry.models import check_transition
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore, NotFound, RevisionConflict


def meta(label="demo", visibility="private"):
    return {"label": label, "title": "Demo", "type": "question", "question": "Q?", "scope": "", "anchors": [],
            "pack": "linguistics/1", "reviewers": ["owner"], "visibility": visibility, "presentation": {}}


class InquiryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = InquiryStore(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_resolve_and_idempotency(self):
        a = self.store.create(meta(), "t", idempotency_key="k1")
        b = self.store.create(meta(), "t", idempotency_key="k1")
        self.assertEqual(a["inquiry_id"], b["inquiry_id"])
        self.assertEqual(self.store.resolve("demo"), a["inquiry_id"])
        self.assertEqual(a["revision"], 1)
        with self.assertRaises(ValueError):
            self.store.create(meta(), "t")            # duplicate label
        with self.assertRaises(NotFound):
            self.store.resolve("missing")
        with self.assertRaises(NotFound):
            self.store.path("../etc")

    def test_link_visibility_gets_a_key(self):
        m = self.store.create(meta("shared", "link"), "t")
        self.assertEqual(len(m["link_key"]), 32)

    def test_transaction_revision_labels_and_events(self):
        self.store.create(meta(), "t")
        with self.store.transaction("demo", "t", expected_revision=1) as tx:
            cid = tx.add("claims", {"label": "C1", "statement": "s", "order": 0})
            rid = tx.add("records", {"label": "x", "type": "form", "fields": {"language": "L", "form": "x"}})
            tx.add("records", {"label": "x", "type": "fact", "fields": {"text": "t"}})  # same label, other type: ok
            with self.assertRaises(ValueError):
                tx.add("records", {"label": "x", "type": "form", "fields": {"language": "L", "form": "y"}})
            tx.add("links", {"claim_id": cid, "target_kind": "record", "target_id": rid, "role": "data", "note": "", "order": 0})
        self.assertEqual(self.store.get("demo")["revision"], 2)
        with self.assertRaises(RevisionConflict):
            with self.store.transaction("demo", "t", expected_revision=1):
                pass
        with self.store.transaction("demo", "t") as tx:
            self.assertEqual(tx.resolve("records", "form:x"), rid)
            with self.assertRaises(ValueError):
                tx.resolve("records", "x")                # ambiguous across types
        actions = [e["action"] for e in self.store.events("demo")]
        self.assertEqual(actions.count("create"), 5)      # inquiry + claim + 2 records + link (the duplicate was refused)

    def test_empty_transaction_keeps_revision(self):
        self.store.create(meta(), "t")
        with self.store.transaction("demo", "t"):
            pass
        self.assertEqual(self.store.get("demo")["revision"], 1)

    def test_review_transitions(self):
        check_transition("draft", "owner_reviewed", "")
        with self.assertRaises(ValueError):
            check_transition("draft", "author_confirmed", "")
        with self.assertRaises(ValueError):
            check_transition("draft", "rejected", "")
        self.store.create(meta(), "t")
        with self.store.transaction("demo", "owner") as tx:
            tx.add("claims", {"label": "C1", "statement": "s", "order": 0})
        with self.store.transaction("demo", "owner") as tx:
            item = tx.review("claims", "C1", "owner_reviewed", "checked against p. 12")
        self.assertEqual(item["review"]["status"], "owner_reviewed")
        self.assertEqual(item["review"]["by"], "owner")

    def test_release_is_idempotent_and_filters_drafts(self):
        self.store.create(meta(), "t")
        with self.store.transaction("demo", "t") as tx:
            a = tx.add("claims", {"label": "A", "statement": "a", "order": 0})
            tx.add("claims", {"label": "B", "statement": "b", "order": 1})
            rid = tx.add("records", {"label": "f1", "type": "form", "fields": {"language": "L", "form": "x"}})
            tx.add("links", {"claim_id": a, "target_kind": "record", "target_id": rid, "role": "data", "note": "", "order": 0})
            tx.review("claims", "A", "owner_reviewed")
        view = build_view(self.store, "demo")
        self.assertEqual([f["id"] for f in view["findings"]], ["A", "B"])
        self.assertEqual(view["findings"][0]["evidence"]["forms"][0]["form"], "x")
        r1 = self.store.save_release("demo", view, "t", True)
        r2 = self.store.save_release("demo", build_view(self.store, "demo"), "t", True)
        self.assertEqual(r1["release_id"], r2["release_id"])
        reviewed = build_view(self.store, "demo", include_drafts=False)
        self.assertEqual([f["id"] for f in reviewed["findings"]], ["A"])
        self.assertEqual(reviewed["findings"][0]["evidence"], {})   # the record is still a draft
        snap = self.store.release_view("demo")
        self.assertEqual(snap["release"]["release_id"], r1["release_id"])
        json.dumps(snap)


if __name__ == "__main__":
    unittest.main()
