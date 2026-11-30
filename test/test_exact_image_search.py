"""Exact search also finds images by their labels and OCR text (literal terms, no schema change)."""
import asyncio
from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.api import repository
from app.repository import lexical_search


class ExactImageSearchTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for symbol, value in {"STORAGE_ROOT": root, "FILES_ROOT": root / "files", "IMAGES_ROOT": root / "images",
                              "DB_PATH": root / "repository.sqlite"}.items():
            self.stack.enter_context(patch.object(repository, symbol, str(value)))
        repository.init_repository_db()
        with repository.get_connection() as con:
            for material_id in ("one", "two"):
                con.execute("""INSERT INTO materials (id, title, source_type, status, created_at, updated_at)
                    VALUES (?, ?, 'other', 'uploaded', 'test', 'test')""", (material_id, "Source " + material_id))
            for image_id, material_id, page, kind, ocr, caption in (
                    ("ocr-only", "one", 1, "file_pdf", "A map of Palau drawn by hand", ""),
                    ("labelled", "one", 2, "file_pdf", "", "map; Palau; scale bar"),
                    ("mapping", "one", 3, "file_pdf", "mapping the reef", "maps; diagram"),
                    ("german", "one", 4, "file_pdf", "Der Häuptling trägt Tapa", "figure; text"),
                    ("cjk", "two", 1, "file_pdf", "广西地区发现石拍用于制作树皮布", ""),
                    ("old", "one", 5, "historical_file_pdf", "", "map; Palau"),
                    ("other-source", "two", 2, "file_pdf", "", "map; Fiji")):
                con.execute("""INSERT INTO image_evidence (id, material_id, evidence_type, source_kind, source_locator,
                    page_ref, page_index, image_path, extraction_method, ocr_text, visual_caption, created_at)
                    VALUES (?, ?, 'document_image', ?, 'synthetic.pdf', ?, ?, 'unused.png', 'test', ?, ?, 'test')""",
                            (image_id, material_id, kind, f"page:{page}", page, ocr, caption))

    def ids(self, query, material_id=None):
        with repository.get_connection() as con:
            return [row["image_id"] for row in lexical_search.search_image_rows(con, query, material_id)]

    def test_whole_words_in_labels_or_ocr_text_with_labelled_images_first(self):
        self.assertEqual(self.ids("map"), ["labelled", "other-source", "ocr-only"])
        self.assertEqual(self.ids("MAP palau"), ["labelled", "ocr-only"])
        self.assertEqual(self.ids("maps"), ["mapping"])
        self.assertEqual(self.ids("map", "two"), ["other-source"])
        self.assertEqual(self.ids("map fiji palau"), [])

    def test_terms_may_match_across_labels_and_ocr_text(self):
        with repository.get_connection() as con:
            [row] = lexical_search.search_image_rows(con, "palau hand")
        self.assertEqual(row["image_id"], "ocr-only")
        self.assertEqual(row["matched_in"], ["OCR text"])
        with repository.get_connection() as con:
            [row] = lexical_search.search_image_rows(con, "scale-bar")
        self.assertEqual((row["image_id"], row["retrieval_basis"]), ("labelled", "Exact match in image labels"))

    def test_non_ascii_case_and_cjk_substrings(self):
        self.assertEqual(self.ids("HÄUPTLING tapa"), ["german"])
        self.assertEqual(self.ids("häuptling"), ["german"])
        self.assertEqual(self.ids("石拍 树皮"), ["cjk"])
        self.assertEqual(self.ids("石拍%"), [])

    def test_historical_images_are_left_out(self):
        self.assertNotIn("old", self.ids("palau"))

    def test_search_route_returns_image_results_with_urls_in_literal_mode_only(self):
        response = asyncio.run(repository.search_extracted_text(q="map", material_id="one", limit=20, advanced=False))
        self.assertEqual([row["image_id"] for row in response["image_results"]], ["labelled", "ocr-only"])
        self.assertEqual(response["image_results"][0]["image_url"], "/repository/materials/one/images/labelled")
        self.assertNotIn("image_path", response["image_results"][0])
        advanced = asyncio.run(repository.search_extracted_text(q="map", material_id=None, limit=20, advanced=True))
        self.assertEqual(advanced["image_results"], [])


if __name__ == "__main__":
    unittest.main()
