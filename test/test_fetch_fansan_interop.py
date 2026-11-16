"""FanSan's reference consumer verifies one edition before committing it locally."""

from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

from app.repository.turmeric_pilot.gis import build_layers
from scripts.fetch_fansan_interop import fetch_interop


class FanSanInteropClientTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.target = self.root / "edition"
        self.prefix = "/api/v1/research-runs/run-1/turmeric/v1/editions/edition-1"
        self.interop = self.prefix + "/interop/"
        self.gis = self.prefix + "/gis/"
        self.calls = []
        self.identity = {
            "format_version": 1, "dataset_id": "turmeric:run-1", "run_id": "run-1",
            "edition_id": "edition-1", "graph_sha256": "a" * 64, "synthetic": True,
        }
        _, files = build_layers([{
            "id": "attestation-1", "original_form": "sáno", "language_variety": "Synthetic",
            "sense_class": "plant", "reported_place": "Fixture island", "place_id": "fixture",
            "gis_cleared": True, "location": {
                "precision": "island", "source": "fixture map",
                "geometry": {"type": "Point", "coordinates": [145.0, 15.0]},
            },
            "evidence": {"id": "citation", "run_id": "run-1", "title": "Fixture source",
                         "source_version_id": "source:version", "locator": {"page_ref": "page:1"}},
        }], [], root_url=self.gis, edition_id=self.identity["edition_id"],
            graph_sha256=self.identity["graph_sha256"], baseline=None, synthetic=True)
        self.files = {self.gis + name: data for name, data in files.items()}
        gis_path = self.gis + "manifest.json"
        self.manifest = {**self.identity, "baseline": None,
                         "geographic": {"url": gis_path, "sha256": sha256(self.files[gis_path]).hexdigest()}}
        self._sidecar("semantic", {"attestation-1": {"record_id": "attestation-1", "sense_class": "plant"}})
        self._sidecar("temporal", {"attestation-1": {"record_id": "attestation-1", "start_year": None}})
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fixture.calls.append(self.path)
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
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}{self.interop}manifest.json"

    def _update_manifest(self):
        self.files[self.interop + "manifest.json"] = json.dumps(self.manifest).encode("utf-8")

    def _sidecar(self, name, records, identity=None):
        path = self.interop + name + ".json"
        data = json.dumps({**(identity or self.identity), "records": records}).encode("utf-8")
        self.files[path] = data
        self.manifest[name] = {"url": path, "count": len(records), "sha256": sha256(data).hexdigest()}
        self._update_manifest()

    def test_roundtrip_preserves_exact_bytes(self):
        manifest = fetch_interop(self.url, self.target, allow_synthetic=True)
        self.assertEqual(manifest, self.manifest)
        self.assertEqual(len(self.calls), 8)
        for source, body in self.files.items():
            if source.startswith(self.gis):
                path = self.target / "gis" / source.removeprefix(self.gis)
            else:
                path = self.target / source.removeprefix(self.interop)
            self.assertEqual(path.read_bytes(), body)

    def test_refuses_synthetic_before_loading_layers(self):
        with self.assertRaisesRegex(ValueError, "opt-in"):
            fetch_interop(self.url, self.target)
        self.assertEqual(self.calls, [self.interop + "manifest.json"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_refuses_a_path_outside_the_edition(self):
        self.manifest["temporal"]["url"] = "/api/v1/private"
        self._update_manifest()
        with self.assertRaisesRegex(ValueError, "temporal URL"):
            fetch_interop(self.url, self.target, allow_synthetic=True)
        self.assertEqual(self.calls, [self.interop + "manifest.json"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_hash_mismatch_and_leaves_no_partial_download(self):
        self.files[self.interop + "semantic.json"] += b" "
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch for semantic"):
            fetch_interop(self.url, self.target, allow_synthetic=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_valid_hash_with_mismatched_feature_set(self):
        self._sidecar("temporal", {"different-id": {"record_id": "different-id"}})
        with self.assertRaisesRegex(ValueError, "record IDs"):
            fetch_interop(self.url, self.target, allow_synthetic=True)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_valid_hash_with_mismatched_identity(self):
        self._sidecar("semantic", {"attestation-1": {}}, {**self.identity, "dataset_id": "other"})
        with self.assertRaisesRegex(ValueError, "different edition"):
            fetch_interop(self.url, self.target, allow_synthetic=True)
        self.assertEqual(list(self.root.iterdir()), [])
