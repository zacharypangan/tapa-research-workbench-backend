"""Verify the bridge consumes original GIS API bytes, not research graph artifacts."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

from app.repository.turmeric_pilot.gis import build_layers
from scripts.preview_fansan_layers import save_preview, time_match


class FanSanPreviewTests(TestCase):
    def test_http_fixture_keeps_senses_separate_and_excludes_pending_geometry(self):
        shared = {
            "original_form": "sáno", "language_variety": "Synthetic only", "reported_place": "Fixture Island",
            "place_id": "same-island", "gis_cleared": True,
            "location": {"precision": "island", "source": "Test geometry",
                         "geometry": {"type": "Point", "coordinates": [145, 15]}},
            "evidence": {"id": "cite", "run_id": "fixture", "title": "Test source", "source_version_id": "doc:v1",
                         "locator": {"page_ref": "page:7"}, "text": "Private text stays outside the bridge"},
        }
        _, files = build_layers([
            {**shared, "id": "form-a", "sense_class": "plant", "date": {"start_year": -15, "end_year": -3}},
            {**shared, "id": "form-b", "sense_class": "processed_product"},
            {**shared, "id": "held", "sense_class": "plant", "gis_cleared": False},
        ], [], root_url="/gis/", edition_id="fixture-edition", graph_sha256="1" * 64, baseline=None, synthetic=True)
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                calls.append(self.path)
                body = files[self.path.removeprefix("/gis/")]
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if self.path.endswith(".json") else "application/geo+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/gis/manifest.json"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "synthetic"):
                save_preview(url, root / "held")
            calls.clear()
            preview = save_preview(url, root / "views", allow_synthetic=True)
            self.assertEqual(len(calls), 5)
            self.assertEqual((root / "views/attestations.geojson").read_bytes(), files["attestations.geojson"])
            self.assertEqual({k for k in preview["semantic"]["records"]}, {"form-a", "form-b"})
            self.assertEqual({k for k in preview["temporal"]["records"]}, {"form-a", "form-b"})
            self.assertEqual(preview["semantic"]["records"]["form-b"]["sense_class"], "processed_product")
            self.assertNotIn("Private", (root / "views/semantic.json").read_text())
            self.assertEqual(time_match(preview["temporal"]["records"]["form-a"], -3, 3), "intersects")
            self.assertEqual(time_match(preview["temporal"]["records"]["form-b"], -3, 3), "undated")
            self.assertEqual(preview["semantic"]["records"]["form-a"]["citation"]["locator"]["page_ref"], "page:7")

    def test_half_known_bounds_are_possible_or_outside(self):
        self.assertEqual(time_match({"start_year": 1900, "end_year": None}, 1890, 1899), "outside")
        self.assertEqual(time_match({"start_year": 1900, "end_year": None}, 1910, 1920), "possible")
        self.assertEqual(time_match({"start_year": None, "end_year": 1950}, 1951, 1960), "outside")
        with self.assertRaisesRegex(ValueError, "reversed"):
            time_match({}, 1950, 1900)
