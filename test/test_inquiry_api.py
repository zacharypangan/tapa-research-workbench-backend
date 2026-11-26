"""Inquiries API: owner-only writes, private-by-default reads, link keys, If-Match, releases with ETag."""
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.store import InquiryStore

TOKEN = "t" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}


class InquiryApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.tmp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(self.tmp))
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))

    def tearDown(self):
        self.stack.close()

    def create(self, label="demo", visibility="private"):
        r = self.client.post("/api/v1/inquiries", headers=OWNER,
                             json={"label": label, "title": "Demo", "type": "question", "question": "Q?",
                                   "visibility": visibility})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_writes_need_the_owner_token(self):
        r = self.client.post("/api/v1/inquiries", json={"label": "demo", "title": "Demo"})
        self.assertEqual(r.status_code, 403)
        r = self.client.post("/api/v1/inquiries", headers={"X-Workbench-Admin-Token": "wrong"},
                             json={"label": "demo", "title": "Demo"})
        self.assertEqual(r.status_code, 403)

    def test_private_inquiry_is_hidden_without_token(self):
        self.create()
        self.assertEqual(self.client.get("/api/v1/inquiries").json(), [])
        self.assertEqual(self.client.get("/api/v1/inquiries/demo").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/inquiries/demo", headers=OWNER).status_code, 200)

    def test_link_inquiry_reads_with_key(self):
        meta = self.create("shared", "link")
        self.assertEqual(self.client.get("/api/v1/inquiries/shared").status_code, 404)
        r = self.client.get(f"/api/v1/inquiries/shared?key={meta['link_key']}")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("link_key", r.json())

    def test_claim_record_link_review_release_flow(self):
        self.create(visibility="public")
        h = {**OWNER, "If-Match": "1"}
        r = self.client.post("/api/v1/inquiries/demo/claims", headers=h,
                             json={"label": "H1", "statement": "Turmeric dye was used on barkcloth.", "reasoning": ["hypothesis"]})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.client.post("/api/v1/inquiries/demo/claims", headers=h, json={"label": "H2", "statement": "x"})
        self.assertEqual(r.status_code, 409)              # stale revision
        r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                             json={"label": "f1", "type": "form", "fields": {"language": "Tongan", "form": "ago"}})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                             json={"label": "bad", "type": "form", "fields": {"language": "Tongan"}})
        self.assertEqual(r.status_code, 422)              # pack validation: form is required
        r = self.client.post("/api/v1/inquiries/demo/links", headers=OWNER,
                             json={"claim": "H1", "target": "form:f1", "role": "key_example"})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.client.post("/api/v1/inquiries/demo/review", headers=OWNER,
                             json={"items": [{"collection": "claims", "target": "H1", "status": "author_confirmed"}]})
        self.assertEqual(r.status_code, 422)              # must be owner-reviewed first
        r = self.client.post("/api/v1/inquiries/demo/review", headers=OWNER,
                             json={"items": [{"collection": "claims", "target": "H1", "status": "owner_reviewed"}]})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/v1/inquiries/demo/releases", headers=OWNER, json={})
        self.assertEqual(r.status_code, 201, r.text)
        r = self.client.get("/api/v1/inquiries/demo/releases/latest/view")
        self.assertEqual(r.status_code, 200)
        view = r.json()
        self.assertEqual(view["findings"][0]["review"]["status"], "owner_reviewed")
        self.assertEqual(view["findings"][0]["evidence"]["forms"][0]["form"], "ago")
        etag = r.headers["etag"]
        self.assertEqual(self.client.get("/api/v1/inquiries/demo/releases/latest/view",
                                         headers={"If-None-Match": etag}).status_code, 304)
        claims = self.client.get("/api/v1/inquiries/demo/claims").json()
        self.assertEqual([c["label"] for c in claims], ["H1"])
        links = self.client.get("/api/v1/inquiries/demo/links?claim=H1").json()
        self.assertEqual(len(links), 1)
        gaps = self.client.get("/api/v1/inquiries/demo/gaps").json()
        self.assertEqual(gaps["claims_without_evidence"], [])
        self.assertEqual(self.client.get("/api/v1/inquiries/demo/events").status_code, 403)
        self.assertEqual(len(self.client.get("/api/v1/inquiries/demo/events", headers=OWNER).json()), 5)

    def test_bad_labels_and_unknown_types(self):
        r = self.client.post("/api/v1/inquiries", headers=OWNER, json={"label": "Bad Label", "title": "x"})
        self.assertEqual(r.status_code, 422)
        self.create()
        r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                             json={"label": "x", "type": "pottery_sherd", "fields": {"a": 1}})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get("/api/v1/inquiries/demo/releases/latest/view", headers=OWNER).status_code, 404)


if __name__ == "__main__":
    unittest.main()
