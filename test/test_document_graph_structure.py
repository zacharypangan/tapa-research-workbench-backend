"""Structure hints preserve original offsets and expose bounded coverage."""
from pathlib import Path
import tempfile
import unittest

from app.repository.document_graph_structure import chunk_contexts, parse_elements


def unit(text, page=1, key="U1", source="PAPER"):
    return {"unit_id": key, "source_id": source, "text": text, "locator": {"pdf_page": page}}


class StructureTests(unittest.TestCase):
    def test_overlap_covers_original_without_crossing_headings(self):
        text = "# Methods\n" + "A beater is described. " * 12 + "\n# Results\n" + "石拍见于广西。" * 30
        result = chunk_contexts([unit(text)], max_chars=120, overlap_chars=20)
        boundary = text.index("# Results")
        seen = set()
        self.assertTrue(any(w["overlap_chars"] for w in result["windows"]))
        for window in result["windows"]:
            start, end = window["start_char"], window["end_char"]
            self.assertEqual(window["text"], text[start:end])
            self.assertFalse(start < boundary < end)
            self.assertLessEqual(end - start, 120)
            seen.update(range(start, end))
        self.assertEqual(len(seen), len(text))
        self.assertEqual(result["coverage"]["covered_characters"], len(text))
        self.assertTrue(result["coverage"]["complete"])

    def test_repeat_annotations_require_three_distinct_same_source_pages(self):
        pages = [unit(f"Journal of archaeology\nBody page {i}.\nCopyright 2026\n", i, f"U{i}") for i in range(1, 4)]
        two = chunk_contexts(pages[:2])
        self.assertFalse(two["exclusions"])
        result = chunk_contexts(pages)
        self.assertEqual(len(result["exclusions"]), 6)
        self.assertTrue(all(not row["excluded_from_model"] for row in result["exclusions"]))
        mixed = chunk_contexts([unit("Same journal\nBody", i, f"M{i}", str(i)) for i in range(1, 4)])
        self.assertFalse(mixed["exclusions"])

    def test_validation_and_page_budget(self):
        for overlap in (-1, 300, True):
            with self.assertRaises(ValueError):
                chunk_contexts([], overlap_chars=overlap)
        result = chunk_contexts([unit("Text", p, str(p)) for p in range(1, 42)])
        self.assertEqual(result["coverage"]["input_units"], 40)
        self.assertFalse(result["coverage"]["complete"])
        empty = chunk_contexts([unit(" ")])
        self.assertEqual(empty["coverage"]["unreadable_units"], ["U1"])

    def test_html_skips_executable_content_with_exact_raw_offsets(self):
        source = "<h1>Methods</h1>\n<p>Beat &amp; inspect &#x77;ood. A &amp B.</p><script>ignore()</script><style>bad</style>"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.html"
            path.write_text(source)
            result = parse_elements(path)
        joined = "".join(row["text"] for row in result["elements"])
        self.assertIn("&amp;", joined)
        self.assertNotIn("ignore", joined)
        self.assertNotIn("bad", joined)
        for row in result["elements"]:
            self.assertEqual(row["text"], source[row["start_char"]:row["end_char"]])

    def test_tex_never_reads_include_or_executes_macros(self):
        source = "\\section{Methods}\nStudy stone beaters. % hidden note\n\\input{/etc/passwd}\nEscaped \\% remains."
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.tex"
            path.write_text(source)
            result = parse_elements(path)
        joined = "".join(row["text"] for row in result["elements"])
        self.assertNotIn("hidden note", joined)
        self.assertIn("\\input{/etc/passwd}", joined)
        self.assertIn("\\%", joined)
        self.assertTrue(all(row["section_path"] == ["Methods"] for row in result["elements"]))
        for row in result["elements"]:
            self.assertEqual(row["text"], source[row["start_char"]:row["end_char"]])

    def test_native_pdf_metadata_is_page_grounded_and_scans_are_explicit(self):
        import fitz
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.pdf"
            document = fitz.open()
            page = document.new_page()
            page.insert_text((40, 60), "Methods", fontsize=20)
            page.insert_text((40, 100), "Stone beaters were examined.", fontsize=10)
            document.new_page()
            document.save(path)
            document.close()
            result = parse_elements(path)
        self.assertTrue(result["pages"][1]["unreadable"])
        self.assertTrue(any(row["kind"] == "heading" for row in result["elements"]))
        self.assertTrue(any("no OCR" in value for value in result["limitations"]))
        for row in result["elements"]:
            text = result["pages"][row["page"] - 1]["text"]
            self.assertEqual(row["text"], text[row["start_char"]:row["end_char"]])
            self.assertEqual(len(row["bbox"]), 4)


if __name__ == "__main__":
    unittest.main()
