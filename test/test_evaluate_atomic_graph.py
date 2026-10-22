"""The offline CLI validates provenance and never reaches external model hosts."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from scripts import evaluate_atomic_graph as cli


class AtomicCLItests(unittest.TestCase):
    def test_loopback_endpoint_rejects_remote_credentials_and_proxy_paths(self):
        for value in ("https://localhost:11434", "http://example.com", "http://user@localhost:11434",
                      "http://localhost:11434?token=secret", "http://localhost:11434/proxy", "http://localhost:wrong"):
            with self.assertRaises(ValueError):
                cli.validate_endpoint(value)
        self.assertEqual(cli.validate_endpoint("http://[::1]:11434/api/"), "http://[::1]:11434/api")

    def test_pdf_source_page_selection_keeps_offsets_and_does_not_hide_blanks(self):
        import fitz
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.pdf"
            document = fitz.open()
            document.new_page().insert_text((30, 50), "A stone beater was examined.")
            document.new_page()
            document.save(path)
            document.close()
            units, ingestion = cli.source_units(path, language="en")
            self.assertEqual(len(units), 1)
            self.assertEqual(ingestion["unreadable_pages"], [2])
            self.assertEqual(units[0]["text"], ingestion["pages"][0]["text"])
            self.assertEqual(units[0]["language"], "en")
            self.assertEqual(units[0]["locator"]["pdf_page"], 1)
            self.assertTrue(units[0]["locator"]["layout_blocks"])
            with self.assertRaisesRegex(ValueError, "No readable"):
                cli.source_units(path, page=2)
            with self.assertRaisesRegex(ValueError, "outside"):
                cli.source_units(path, page=3)

    def test_html_units_point_into_original_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.html"
            original = "<h1>Methods</h1><p>Stone beaters were examined.</p>"
            path.write_text(original)
            units, ingestion = cli.source_units(path)
        self.assertEqual(len(units), 2)
        for unit in units:
            locator = unit["locator"]
            self.assertEqual(unit["text"], original[locator["start_char"]:locator["end_char"]])
        self.assertTrue(any("cross-element" in value for value in ingestion["limitations"]))

    def test_run_uses_existing_provider_once_and_writes_private_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.txt"
            source.write_text("A stone beater was examined.")
            output = root / "new-evaluation"
            args = argparse.Namespace(input=None, source=source, page=None, language="en", output_dir=output,
                                      model="fixture", base_url="http://127.0.0.1:11434", ontology="tapa")
            fixture = {"entities": [], "assertions": [], "evidence": [], "rejections": [],
                       "provider_metadata": {"complete": True, "fixture": True}}
            with patch.object(cli, "provider", new=AsyncMock(return_value=fixture)) as provider:
                result = cli.run(args)
                self.assertEqual(provider.await_count, 1)
            self.assertFalse(result["partial_extraction"])
            self.assertEqual(output.stat().st_mode & 0o777, 0o700)
            self.assertEqual({path.name for path in output.iterdir()},
                             {"ingestion.json", "input.json", "result.json", "summary.json", "graphanalysis.json"})
            self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in output.iterdir()))
            saved = json.loads((output / "result.json").read_text())
            self.assertEqual(saved["sources"][0]["source_id"], "DOC_001")
            with self.assertRaisesRegex(ValueError, "new"):
                cli.run(args)

    def test_bad_source_hash_is_rejected_before_provider_or_output_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.json"
            source.write_text(json.dumps({"source_bundle": {"units": [{"source_id": "DOC_001", "source_version_id": "v1",
                "unit_id": "u1", "text": "Original text", "text_sha256": hashlib.sha256(b"Different").hexdigest(), "locator": "fixture"}]}}))
            args = argparse.Namespace(input=source, source=None, page=None, language=None, output_dir=root / "out",
                                      model="fixture", base_url="http://127.0.0.1:11434", ontology="tapa")
            with patch.object(cli, "provider", new=AsyncMock()) as provider:
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    cli.run(args)
                self.assertEqual(provider.await_count, 0)
            self.assertFalse(args.output_dir.exists())


if __name__ == "__main__":
    unittest.main()
