"""Reference client checks against the real GIS serializer over loopback HTTP."""

import hashlib
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from app.repository.turmeric_pilot.gis import build_layers
from scripts.fetch_turmeric_gis import LAYERS, fetch_feed


class GisReferenceClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest, files = build_layers([{
            "id": "synthetic-attestation", "original_form": "sáno", "language_variety": "Synthetic",
            "sense_class": "plant", "reported_place": "Fixture island", "place_id": "fixture",
            "gis_cleared": True, "location": {
                "precision": "island", "source": "fixture map",
                "geometry": {"type": "Point", "coordinates": [145.0, 15.0]},
            },
            "evidence": {"id": "citation", "run_id": "fixture-run", "title": "Fixture source",
                         "source_version_id": "source:version", "source_locator": "workbench:material/m/file/f",
                         "locator": {"page_ref": "page:1", "source_locator": "/srv/private-storage/fixture.pdf"}},
        }], [], root_url="/v1/gis/", edition_id="fixture-edition", graph_sha256="a" * 64,
            baseline=None, synthetic=True)
        self.files = {f"/v1/gis/{name}": raw for name, raw in files.items()}
        self.calls = []
        self.redirect = None
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fixture.calls.append(self.path)
                if self.path == fixture.redirect:
                    self.send_response(302)
                    self.send_header("Location", "/private")
                    self.end_headers()
                    return
                body = fixture.files.get(self.path)
                if body is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if self.path.endswith(".json") else "application/geo+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/v1/gis/manifest.json"
        self.target = self.root / "edition"

    def _update_manifest(self):
        self.files["/v1/gis/manifest.json"] = json.dumps(self.manifest).encode("utf-8")

    def test_roundtrip_preserves_exact_bytes_and_refuses_existing_directory(self):
        self.assertEqual(fetch_feed(self.url, self.target), self.manifest)
        self.assertEqual(len(self.calls), len(LAYERS) + 1)
        self.assertEqual({path.name for path in self.target.iterdir()}, {
            "manifest.json", *(f"{layer}.geojson" for layer in LAYERS),
        })
        for path in self.target.iterdir():
            self.assertEqual(path.read_bytes(), self.files[f"/v1/gis/{path.name}"])
        citation = json.loads((self.target / "attestations.geojson").read_bytes())["features"][0]["properties"]["citation"]
        self.assertEqual(citation["locator"], {"page_ref": "page:1"})
        self.assertEqual(citation["source_locator"], "workbench:material/m/file/f")
        with self.assertRaisesRegex(ValueError, "must not already exist"):
            fetch_feed(self.url, self.target)
        self.assertEqual(len(self.calls), len(LAYERS) + 1)

    def test_no_partial_files_after_hash_or_count_failure(self):
        layer = self.manifest["layers"][1]
        url = layer["url"]
        self.files[url] += b" "
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            fetch_feed(self.url, self.target)
        self.assertEqual(list(self.root.iterdir()), [])

        layer["sha256"] = hashlib.sha256(self.files[url]).hexdigest()
        layer["count"] += 1
        self._update_manifest()
        with self.assertRaisesRegex(ValueError, "Feature count"):
            fetch_feed(self.url, self.target)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_manifest_rejects_external_layer_and_client_never_follows_redirect(self):
        row = self.manifest["layers"][0]
        original = row["url"]
        row["url"] = "//another-host.example/private"
        self._update_manifest()
        with self.assertRaisesRegex(ValueError, "same-origin"):
            fetch_feed(self.url, self.target)
        self.assertEqual(self.calls, ["/v1/gis/manifest.json"])
        self.assertFalse(self.target.exists())

        row["url"] = original
        self._update_manifest()
        self.redirect = original
        with self.assertRaises(HTTPError):
            fetch_feed(self.url, self.target)
        self.assertNotIn("/private", self.calls)
        self.assertEqual(list(self.root.iterdir()), [])
