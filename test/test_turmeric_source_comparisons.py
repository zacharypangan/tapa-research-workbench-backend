"""Source-reading persistence preserves evidence scope and fails before writes."""
import hashlib
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.inquiry.store import InquiryStore
from scripts import apply_turmeric_source_comparisons as source_cli
from scripts.apply_turmeric_source_comparisons import apply_source_comparisons


class TurmericSourceComparisonTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = InquiryStore(self.root / "store")
        self.ref = self.store.create({"label": "explore", "type": "explore", "title": "Exploration"}, "test")["inquiry_id"]
        with self.store.transaction(self.ref, "test") as tx:
            for q in range(1, 7):
                for label in (f"EXP-Q{q}", f"EXP-H{q}A", f"EXP-H{q}B"):
                    tx.add("claims", {"label": label, "statement": label})
            tx.add("claims", {"label": "KU11", "statement": "Paper baseline"})
            tx.add("records", {"label": "T5-27-plant", "type": "form", "fields": {"form": "ong"}})
            tx.add("records", {"label": "T5-27-product", "type": "form", "fields": {"form": "ong"}})
        self.directory = self.root / "comparisons"
        self.directory.mkdir()
        self.pdf = self.root / "local.pdf"
        self.pdf.write_bytes(b"fixture source bytes")
        self.source = {"document": "Fixture source", "path": str(self.pdf),
                       "sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest()}

    def write_pohnpei(self, *, verdict="supports_as_printed_transcription", observation="One printed row has two senses."):
        bundle = {"status": "draft", "sources": {"paper": self.source}, "inquiry_questions": ["EXP-Q1", "EXP-Q5", "EXP-Q6"],
                  "checks": [{"id": "POH-01", "status": "draft", "record_labels": ["T5-27-plant", "T5-27-product", "KU11"],
                              "source_refs": ["paper"], "observation": observation,
                              "essential_quote": "Do not persist this excerpt.",
                              "proposed_comparison": {"verdict": verdict, "scope": "as printed only"},
                              "limitations": ["Not two independent observations."]}]}
        (self.directory / "pohnpei.json").write_text(json.dumps(bundle))

    def snapshot(self):
        path = self.store.path(self.ref)
        return {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}

    def test_dry_run_and_apply_keep_baseline_and_all_additions_draft(self):
        self.write_pohnpei()
        before = self.snapshot()
        records = self.store.items(self.ref, "records")
        claims = self.store.items(self.ref, "claims")
        preview = apply_source_comparisons(self.store, self.ref, self.directory)
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["source_checks"], 2)
        self.assertEqual(self.snapshot(), before)

        result = apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        self.assertEqual((result["facts"], result["links"], result["source_checks"]), (1, 9, 2))
        after_records = self.store.items(self.ref, "records")
        self.assertEqual({k: after_records[k] for k in records}, records)
        self.assertEqual(self.store.items(self.ref, "claims"), claims)
        fact = next(r for r in after_records.values() if r["label"] == "EXP-READ-POH-01")
        self.assertEqual(fact["provenance"]["verification"]["status"], "not_checked")
        self.assertEqual(fact["fields"]["limitations"], ["Not two independent observations."])
        self.assertNotIn("essential_quote", fact["fields"]["reading_payload"])
        checks = self.store.items(self.ref, "source_checks")
        self.assertTrue(all(c["verdict"] == "supports" and c["method"] == "manual" and c["snippet"] == "" for c in checks.values()))
        self.assertTrue(all("as printed only" in c["note"] for c in checks.values()))
        self.assertTrue(all(l["role"] == "caveat" for l in self.store.items(self.ref, "links").values()))
        for collection in ("records", "links", "source_checks"):
            self.assertTrue(all(r["review"]["status"] == "draft" for r in self.store.items(self.ref, collection).values()))
        self.assertFalse((self.store.path(self.ref) / "releases").exists())
        before_repeat = self.snapshot()
        repeated = apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        self.assertEqual((repeated["facts"], repeated["source_checks"], repeated["skipped"]), (0, 0, 1))
        self.assertEqual(self.snapshot(), before_repeat)

    def test_cli_works_in_a_shallow_container_install(self):
        self.write_pohnpei()
        before = self.snapshot()
        output = io.StringIO()
        argv = ["source-comparisons", "--root", str(self.root / "store"), "--ref", self.ref,
                "--directory", str(self.directory)]
        with patch.object(source_cli, "ROOT", Path("/app")), patch("sys.argv", argv), redirect_stdout(output):
            source_cli.main()
        self.assertFalse(json.loads(output.getvalue())["applied"])
        self.assertEqual(self.snapshot(), before)

    def test_changed_payload_conflict_refuses_without_writes(self):
        self.write_pohnpei()
        apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        before = self.snapshot()
        self.write_pohnpei(observation="Changed reading requires reconciliation.")
        with self.assertRaisesRegex(ValueError, "conflicting existing source-reading"):
            apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_later_file_and_hash_fail_before_any_writes(self):
        self.write_pohnpei()
        before = self.snapshot()
        bad = self.directory / "z-invalid.json"
        bad.write_text(json.dumps({"status": "draft", "checks": []}))
        with self.assertRaisesRegex(ValueError, "missing checks"):
            apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        self.assertEqual(self.snapshot(), before)
        bad.unlink()
        self.pdf.write_bytes(b"source changed")
        with self.assertRaisesRegex(ValueError, "source hash mismatch"):
            apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        self.assertEqual(self.snapshot(), before)

    def test_heterogeneous_shapes_keep_complex_comparisons_unresolved(self):
        qc = {"status": "draft", "source": {"citation": "Fixture source", "local_pdf_path": str(self.pdf),
                         "pdf_sha256": self.source["sha256"]},
              "checks": [{"id": "QC-01", "status": "draft", "record_labels": ["T5-27-product"],
                          "source_observation": {"reading": "example"},
                          "proposed_comparison": {"verdict": "differs", "scope": "one entry only"},
                          "limitations": ["Not lexical absence."]}]}
        (self.directory / "quackenbush.json").write_text(json.dumps(qc))
        wol = {"status": "draft", "sources": {"B42": {"title": "Fixture dictionary", "pdf_path": str(self.pdf),
                                   "pdf_sha256": self.source["sha256"]}},
               "literal_forms": {"F01": {"literal": "example"}},
               "checks": [{"id": "WOLEA-C01", "status": "draft", "source": "B42", "record_labels": ["T5-27-plant"],
                           "source_observation": "Interpretation has unresolved scope.",
                           "proposed_comparison": "Partial contextual support, not a verified product sense.",
                           "locator": {"entry_form_ids": ["F01"]}, "limitations": []}]}
        (self.directory / "woleaian.json").write_text(json.dumps(wol))
        apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
        checks = list(self.store.items(self.ref, "source_checks").values())
        self.assertEqual({c["verdict"] for c in checks}, {"differs", "not_checked"})
        facts = [r for r in self.store.items(self.ref, "records").values() if r["label"].startswith("EXP-READ-")]
        dictionary_fact = next(r for r in facts if r["label"] == "EXP-READ-WOLEA-C01")
        self.assertEqual(dictionary_fact["fields"]["literal_forms"], wol["literal_forms"])
        self.assertEqual(dictionary_fact["fields"]["proposed_comparison"], wol["checks"][0]["proposed_comparison"])

    def test_non_draft_or_missing_status_refuses_before_writes(self):
        self.write_pohnpei()
        path = self.directory / "pohnpei.json"
        original = json.loads(path.read_text())
        before = self.snapshot()
        for location, status in (("bundle", "accepted"), ("check", "accepted"), ("bundle", None), ("check", None)):
            with self.subTest(location=location, status=status):
                value = json.loads(json.dumps(original))
                target = value if location == "bundle" else value["checks"][0]
                target["status"] = status
                path.write_text(json.dumps(value))
                with self.assertRaisesRegex(ValueError, "draft status"):
                    apply_source_comparisons(self.store, self.ref, self.directory, apply=True)
                self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
