"""Joining the confirmatory and exploratory inquiries keeps provenance and adds the bridges between them."""
import tempfile
import unittest
from pathlib import Path

from app.inquiry.exploration import build_turmeric_exploration
from app.inquiry.importer import import_findings_bundle
from app.inquiry.integration import build_integrated
from app.inquiry.release import build_view
from app.inquiry.store import COLLECTIONS, InquiryStore, digest
from app.inquiry.view_extras import add_exploration_fields, cited_sources

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "turmeric" / "findings" / "findings_bundle.json"


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = InquiryStore(Path(self.tmp.name))
        import_findings_bundle(self.store, BUNDLE, label="turmeric-findings", title="Rep", question="Q")
        build_turmeric_exploration(self.store, BUNDLE)
        # A concluded source reading of a Table 5 row, as the exploration's source work adds them.
        with self.store.transaction("turmeric-exploration", "test") as tx:
            row = tx.resolve("records", "form:T5-14")
            tx.add("records", {"label": "EXP-READ-T", "type": "fact", "fields": {"text": "Quackenbush row reads otherwise."}})
            tx.add("source_checks", {"label": "EXP-SRC-T-T5-14", "record_id": row, "record_label": "T5-14",
                                     "verdict": "differs", "method": "manual", "source_reading_label": "EXP-READ-T",
                                     "source": {"kind": "cited_reference", "name": "Quackenbush 1968"}, "detail": "d"})
            tx.add("source_checks", {"label": "EXP-SRC-U-T5-14", "record_id": row, "record_label": "T5-14",
                                     "verdict": "not_checked", "method": "manual", "source_reading_label": "EXP-READ-T",
                                     "source": {"kind": "cited_reference", "name": "Other"}, "detail": "d"})

    def tearDown(self):
        self.tmp.cleanup()

    def snapshot(self, ref):
        return {c: digest(self.store.items(ref, c)) for c in COLLECTIONS}, self.store.get(ref)["revision"]

    def test_integration_copies_both_inputs_with_provenance_and_bridges(self):
        before = [self.snapshot(r) for r in ("turmeric-findings", "turmeric-exploration")]
        result = build_integrated(self.store, "turmeric-findings", "turmeric-exploration")
        self.assertEqual(before, [self.snapshot(r) for r in ("turmeric-findings", "turmeric-exploration")])
        counts = result["counts"]
        self.assertEqual(counts["claims"], 33 + 18)
        self.assertEqual(counts["source_checks"], 2)
        ref = result["inquiry"]["inquiry_id"]
        meta = self.store.get(ref)
        self.assertEqual(meta["type"], "question")
        self.assertEqual([i["role"] for i in meta["integration"]["inputs"]], ["confirmatory", "exploratory"])
        for c in COLLECTIONS:
            for item in self.store.items(ref, c).values():
                self.assertIn("derived_from", item, c)
                self.assertTrue(all(i["review"]["status"] == "draft" for i in [item]))
        claims = self.store.items(ref, "claims")
        by_label = {c["label"]: c for c in claims.values()}
        q1 = by_label["EXP-Q1"]
        self.assertEqual([claims[d]["label"] for d in q1["depends_on"]], ["TM5", "TM7", "KU8", "KU11"])
        self.assertEqual(claims[by_label["EXP-H1A"]["competes_with"][0]]["label"], "EXP-H1B")
        self.assertEqual(claims[by_label["EXP-H1A"]["origin"]["question_id"]]["label"], "EXP-Q1")
        # Only the concluded reading is bridged, to each finding that uses the checked row as data.
        records = self.store.items(ref, "records")
        bridges = [lk for lk in self.store.items(ref, "links").values()
                   if (lk.get("derived_from") or {}).get("role") == "integration"]
        self.assertTrue(bridges)
        self.assertEqual(counts["reading_bridges"], len(bridges))
        self.assertTrue(all(records[lk["target_id"]]["label"] == "EXP-READ-T" and lk["role"] == "caveat"
                            and "differs" in lk["note"] for lk in bridges))
        # Agenda links point at the confirmatory copies, not at duplicates.
        self.assertEqual(len({(r["type"], r["label"]) for r in records.values()}), len(records))

    def test_release_carries_source_profiles_and_row_checks(self):
        ref = build_integrated(self.store, "turmeric-findings", "turmeric-exploration")["inquiry"]["inquiry_id"]
        view = add_exploration_fields(build_view(self.store, ref, True), self.store, ref, True)
        self.assertEqual(view["integration"]["inputs"][0]["label"], "turmeric-findings")
        self.assertNotIn("digests", view["integration"]["inputs"][0])
        by_id = {f["id"]: f for f in view["findings"]}
        users = [f for f in view["findings"] if any(r.get("id") == "T5-14" for r in f["evidence"].get("forms", []))]
        # Candidates link the same row for comparison only, so they get no source profile.
        candidates = [f for f in users if f.get("kind")]
        self.assertTrue(candidates)
        self.assertTrue(all("provenance" not in f for f in candidates))
        users = [f for f in users if not f.get("kind")]
        self.assertTrue(users)
        for f in users:
            prov = f["provenance"]
            self.assertEqual(prov["independence"], "not_established")
            self.assertGreaterEqual(prov["read_against_source"], 1)
            self.assertEqual(prov["verdicts"].get("differs"), 1)
            row = next(r for r in f["evidence"]["forms"] if r.get("id") == "T5-14")
            self.assertEqual([c["verdict"] for c in row["source_checks"]], ["differs", "not_checked"])
            self.assertIn("Quackenbush 1968", dict(prov["cited_sources"]))
        self.assertEqual(by_id["EXP-Q1"]["kind"], "sub_question")
        self.assertNotIn("provenance", by_id["EXP-Q1"])

    def test_inputs_that_disagree_are_refused(self):
        with self.store.transaction("turmeric-exploration", "test") as tx:
            rec = tx.resolve("records", "form:T5-14")
            tx.update("records", rec, {"fields": {**tx.items("records")[rec]["fields"], "form": "xx"}})
        with self.assertRaisesRegex(ValueError, "T5-14"):
            build_integrated(self.store, "turmeric-findings", "turmeric-exploration")
        self.assertNotIn("turmeric-integrated", [m["label"] for m in self.store.list()])

    def test_label_is_never_overwritten(self):
        build_integrated(self.store, "turmeric-findings", "turmeric-exploration")
        with self.assertRaises(ValueError):
            build_integrated(self.store, "turmeric-findings", "turmeric-exploration")

    def test_cited_sources_drop_pages(self):
        self.assertEqual(cited_sources("Barrau 1961; Whistler 1991:58"), ["Barrau 1961", "Whistler 1991"])
        self.assertEqual(cited_sources(None), [])


if __name__ == "__main__":
    unittest.main()
