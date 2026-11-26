"""The turmeric findings package imports as Inquiry #1 and its release reproduces the Findings page.

Parity (contract research-inquiry/1, section 7): 33 claims (31 with evidence), 795 evidence links
(the package's 1,098 link rows minus 303 place rows, which are reached through forms), 33 check runs
with the package's readings, 160 places, and a release whose content equals the package bundle that
the live Findings page shows.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.inquiry.importer import import_findings_bundle
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "docs" / "turmeric" / "findings"
BUNDLE = PACKAGE / "findings_bundle.json"


def strip_v2(view: dict) -> dict:
    """Drop what v2 adds (review, provenance, metadata) so the content can be compared with bundle v1."""
    out = {k: v for k, v in view.items() if k not in ("bundle_version", "generated_at", "inquiry", "release", "counts")}
    findings = []
    for f in out["findings"]:
        f = {k: v for k, v in f.items() if k != "review"}
        f["evidence"] = {b: [{k: v for k, v in item.items() if k not in ("review", "provenance")} for item in items]
                         for b, items in f["evidence"].items()}
        findings.append(f)
    out["findings"] = findings
    return out


class TurmericImportParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = InquiryStore(Path(cls.tmp.name))
        cls.result = import_findings_bundle(cls.store, BUNDLE, label="turmeric-findings", title="T", question="Q")
        cls.bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_counts(self):
        c = self.result["counts"]
        self.assertEqual(c["claims"], 33)
        self.assertEqual(c["links"], 795)
        self.assertEqual(c["check_runs"], 33)
        self.assertEqual(c["places"], 160)
        claims = self.store.items("turmeric-findings", "claims")
        links = self.store.items("turmeric-findings", "links")
        linked = {lk["claim_id"] for lk in links.values()}
        self.assertEqual(sum(1 for k in claims if k in linked), 31)
        self.assertEqual(sorted(c["label"] for k, c in claims.items() if k not in linked), ["M1", "M2"])

    def test_package_link_rows(self):
        rows = 0
        places = 0
        for g in ("tm", "ku", "al", "cy"):
            lines = (PACKAGE / f"evidence_links_{g}.csv").read_text(encoding="utf-8").splitlines()[1:]
            rows += len(lines)
            places += sum(1 for line in lines if line.split(",")[2] == "place")
        self.assertEqual((rows, places, rows - places), (1098, 303, 795))

    def test_check_readings_match_package(self):
        runs = {r["label"]: r for r in self.store.items("turmeric-findings", "check_runs").values()}
        for g in ("tm", "ku", "al", "cy"):
            for c in json.loads((PACKAGE / f"checks_{g}.json").read_text(encoding="utf-8"))["checks"]:
                self.assertEqual(runs[c["check_id"]]["reading"], c["reading"], c["check_id"])
                self.assertEqual(runs[c["check_id"]]["caveats"], c["caveats"], c["check_id"])

    def test_everything_starts_as_draft_with_provenance(self):
        for collection in ("claims", "records", "links", "check_runs"):
            for item in self.store.items("turmeric-findings", collection).values():
                self.assertEqual(item["review"]["status"], "draft")
        records = self.store.items("turmeric-findings", "records").values()
        methods = {r["provenance"]["method"] for r in records}
        self.assertTrue({"as_printed", "read_from_image", "imported"} <= methods)
        image = [r for r in records if r["provenance"]["method"] == "read_from_image"]
        self.assertTrue(all(r["provenance"]["verification"]["status"] == "read_by_eye" for r in image))

    def test_release_reproduces_the_findings_bundle(self):
        view = build_view(self.store, "turmeric-findings")
        expected = {k: v for k, v in self.bundle.items() if k not in ("bundle_version", "generated_at")}
        self.assertEqual(strip_v2(view), expected)
        self.assertEqual(view["counts"], {"claims": 33, "linked_claims": 31, "evidence_items": 795, "places": 160})

    def test_package_bundle_is_current(self):
        """The committed bundle must equal a fresh export of the package (guards against drift)."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "bundle.json"
            subprocess.run([sys.executable, "-I", str(PACKAGE / "export_bundle.py"), "--out", str(out)],
                           check=True, capture_output=True)
            fresh = json.loads(out.read_text(encoding="utf-8"))
        fresh.pop("generated_at")
        committed = {k: v for k, v in self.bundle.items() if k != "generated_at"}
        self.assertEqual(fresh, committed)


if __name__ == "__main__":
    unittest.main()
