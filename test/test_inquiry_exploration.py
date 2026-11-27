"""A local exploratory inquiry preserves the baseline and never accepts or releases proposals."""
import json
import tempfile
import unittest
from pathlib import Path

from app.inquiry.exploration import AGENDA, build_turmeric_exploration
from app.inquiry.importer import import_findings_bundle
from app.inquiry.store import InquiryStore

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "turmeric" / "findings" / "findings_bundle.json"


class TurmericExplorationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = InquiryStore(Path(self.tmp.name))

    def test_separate_exploration_preserves_baseline_and_all_work_stays_draft(self):
        original_bytes = BUNDLE.read_bytes()
        baseline = import_findings_bundle(self.store, BUNDLE, label="baseline", title="Baseline", question="Q")
        baseline_path = self.store.path(baseline["inquiry"]["inquiry_id"])
        before = {p.name: p.read_bytes() for p in baseline_path.iterdir() if p.is_file()}

        result = build_turmeric_exploration(self.store, BUNDLE)
        self.assertEqual(result["inquiry"]["type"], "explore")
        self.assertEqual(result["inquiry"]["visibility"], "private")
        self.assertFalse(result["release_created"])
        self.assertEqual(result["added"]["claims"], 18)
        self.assertEqual(result["added"]["requirements"], 12)
        ref = result["inquiry"]["inquiry_id"]
        claims = self.store.items(ref, "claims")
        self.assertEqual(len(claims), 51)
        self.assertEqual(sum(c["origin"]["kind"] == "hypothesis" for c in claims.values()), 12)
        for collection in ("claims", "records", "links", "check_runs", "requirements"):
            self.assertTrue(all(i["review"]["status"] == "draft" for i in self.store.items(ref, collection).values()))
        self.assertFalse((self.store.path(ref) / "releases").exists())
        self.assertEqual(self.store.items(ref, "source_checks"), {})
        self.assertEqual(BUNDLE.read_bytes(), original_bytes)
        self.assertEqual({p.name: p.read_bytes() for p in baseline_path.iterdir() if p.is_file()}, before)

        source_claims = {f["id"]: f for f in json.loads(original_bytes)["findings"]}
        for c in claims.values():
            if c["label"] in source_claims:
                self.assertEqual(c["statement"], source_claims[c["label"]]["claim"])
                self.assertIn(c["origin"]["kind"], ("paper", "method"))

    def test_rival_ids_counterevidence_and_unverified_source_lead(self):
        result = build_turmeric_exploration(self.store, BUNDLE)
        ref = result["inquiry"]["inquiry_id"]
        claims = self.store.items(ref, "claims")
        by_label = {c["label"]: c for c in claims.values()}
        for topic in AGENDA:
            a = by_label["EXP-H" + topic["id"] + "A"]
            b = by_label["EXP-H" + topic["id"] + "B"]
            self.assertEqual(a["competes_with"], [b["id"]])
            self.assertEqual(b["competes_with"], [a["id"]])
            self.assertEqual(a["depends_on"], [by_label["EXP-Q" + topic["id"]]["id"]])
            self.assertEqual(a["origin"]["source_lineage"]["source_independence"], "not_established")
        records = self.store.items(ref, "records")
        h1 = by_label["EXP-H1A"]["id"]
        contrary = {records[l["target_id"]]["label"] for l in self.store.items(ref, "links").values()
                    if l["claim_id"] == h1 and l["role"] == "counterpoint"}
        self.assertEqual(contrary, {"T5-27-product"})
        pohnpei_links = [l for l in self.store.items(ref, "links").values()
                        if l["claim_id"] == h1 and records[l["target_id"]]["label"].startswith("T5-27-")]
        self.assertEqual(len(pohnpei_links), 2)
        self.assertTrue(all("share printed row T5-27" in l["note"] for l in pohnpei_links))
        plant_link = next(l for l in pohnpei_links if records[l["target_id"]]["label"] == "T5-27-plant")
        self.assertEqual(plant_link["role"], "data")
        lead = next(r for r in records.values() if r["label"] == "EXP-LEAD-GC-03")
        self.assertEqual(lead["type"], "fact")
        self.assertEqual(lead["fields"]["epistemic_status"], "research_lead")
        self.assertEqual(lead["provenance"]["verification"]["status"], "not_checked")
        self.assertEqual(lead["provenance"]["anchor"]["page"], "202")
        self.assertTrue(all(r["status"] == "missing" for r in self.store.items(ref, "requirements").values()))

    def test_duplicate_label_refuses_without_mutating_existing_inquiry(self):
        result = build_turmeric_exploration(self.store, BUNDLE, label="explore-once")
        path = self.store.path(result["inquiry"]["inquiry_id"])
        before = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_turmeric_exploration(self.store, BUNDLE, label="explore-once")
        self.assertEqual(len(self.store.list()), 1)
        self.assertEqual({p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}, before)

    def test_wrong_package_fails_before_creating_inquiry(self):
        bad = Path(self.tmp.name) / "incomplete.json"
        bad.write_text(json.dumps({"bundle_version": 1, "findings": []}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing findings"):
            build_turmeric_exploration(self.store, bad)
        self.assertEqual(self.store.list(), [])

    def test_external_context_remains_unverified_and_keeps_distinct_dates(self):
        manifest = Path(self.tmp.name) / "external.json"
        manifest.write_text(json.dumps({"candidates": [{
            "id": "EXT-01", "title": "Atoll cultivation report", "url": "https://example.org/report",
            "locator": "PDF p. 3", "observation": "The article reports cultivation on an atoll.",
            "questions": ["Q2", "Q6"], "publication_date": "2026-02-24", "observed_dates": ["1970"],
            "limitations": ["Does not establish powder yield."], "review_status": "draft",
            "access": {"read_date": "2026-11-27", "method": "pdf_image_and_text",
                       "original_observation_checked": False},
        }]}), encoding="utf-8")
        result = build_turmeric_exploration(self.store, BUNDLE, external_candidates=manifest)
        ref = result["inquiry"]["inquiry_id"]
        candidate = next(r for r in self.store.items(ref, "records").values() if r["label"] == "EXP-EXT-01")
        self.assertEqual(candidate["review"]["status"], "draft")
        self.assertEqual(candidate["provenance"]["method"], "manual")
        self.assertEqual(candidate["provenance"]["verification"]["status"], "not_checked")
        self.assertEqual(candidate["fields"]["publication_date"], "2026-02-24")
        self.assertEqual(candidate["fields"]["observed_dates"], ["1970"])
        links = [l for l in self.store.items(ref, "links").values() if l["target_id"] == candidate["id"]]
        self.assertEqual(len(links), 6)
        self.assertTrue(all(l["role"] == "caveat" for l in links))
        self.assertFalse(result["release_created"])

    def test_invalid_external_context_is_rejected_before_creating_inquiry(self):
        manifest = Path(self.tmp.name) / "external.json"
        manifest.write_text(json.dumps({"candidates": [{"id": "bad"}]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "needs title"):
            build_turmeric_exploration(self.store, BUNDLE, external_candidates=manifest)
        self.assertEqual(self.store.list(), [])


if __name__ == "__main__":
    unittest.main()
