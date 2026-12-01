"""A source-linked lexical comparison stays provisional and independent of claims."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries, repository
from app.inquiry.store import InquiryStore

TOKEN = "c" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
BASE = "/api/v1/inquiries/demo"


class InquiryComparisonTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.tmp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(self.tmp) / "inquiries")
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))
        self.client.post("/api/v1/inquiries", headers=OWNER,
                         json={"label": "demo", "title": "Lexical comparison", "visibility": "public"}).raise_for_status()
        self.db_path = Path(self.tmp) / "sources.sqlite"
        with sqlite3.connect(self.db_path) as connection:
            connection.executescript("""
                CREATE TABLE materials (id TEXT PRIMARY KEY, title TEXT);
                CREATE TABLE observations (id TEXT PRIMARY KEY, material_id TEXT,
                    observed_text TEXT, context_quote TEXT, source_segment_id INTEGER,
                    source_image_id TEXT, source_page_ref TEXT, source_locator TEXT, updated_at TEXT);
                INSERT INTO materials VALUES ('source-1', 'Original dictionary'), ('source-2', 'Other source');
                INSERT INTO observations VALUES ('obs-1', 'source-1', 'ong', 'ong — plant and pigment',
                    42, NULL, '106', 'entry ong', '2026-11-30T04:00:00Z');
                INSERT INTO observations VALUES ('obs-image', 'source-1', 'Image evidence p. 14', 'Saved image note',
                    NULL, 'img-7', '14', 'Table 5, row 27', '2026-11-30T04:01:00Z');
            """)
        self.stack.enter_context(patch.object(repository, "get_connection", self.connection))

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    def tearDown(self):
        self.stack.close()

    def record(self, label="f1", type="form", fields=None):
        fields = fields if fields is not None else {"language": "Pohnpei", "form": "ong", "gloss": "plant",
                                                   "group": "D", "other_printed": "retained", "place": "Pohnpei"}
        response = self.client.post(BASE + "/records", headers=OWNER,
                                    json={"label": label, "type": type, "fields": fields})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def capture(self, **updates):
        body = {"material_id": "source-1", "observation_id": "obs-1", "language": "Pohnpei", "form": "ong",
                "gloss": "plant; pigment"}
        return self.client.post(BASE + "/comparison/capture", headers=OWNER, json={**body, **updates})

    def test_source_capture_needs_no_claim_and_keeps_authoritative_source(self):
        response = self.capture()
        self.assertEqual(response.status_code, 201, response.text)
        record = response.json()
        source = record["fields"]["source_observation"]
        self.assertEqual(source["observed_text"], "ong")
        self.assertEqual(source["context_quote"], "ong — plant and pigment")
        self.assertEqual(source["segment_id"], 42)
        self.assertEqual(source["observation_id"], "obs-1")
        self.assertEqual(record["provenance"]["anchor"], {"material_id": "source-1", "document_label": "Original dictionary",
                                                          "page": "106", "locator": "entry ong"})
        self.assertEqual(record["provenance"]["verification"]["status"], "not_checked")
        self.assertEqual(record["review"]["status"], "draft")
        self.assertEqual(self.store.items("demo", "claims"), {})
        self.assertEqual(self.store.items("demo", "links"), {})

    def test_repeat_capture_is_idempotent_and_preserves_interpretation(self):
        record = self.capture().json()
        self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                          json={"form": "oŋ", "gloss": "revised sense", "comparison": {"normalized_form": "oŋ"},
                                "note": "Research transcription"}).raise_for_status()
        revision = self.store.get("demo")["revision"]
        repeated = self.capture().json()
        self.assertEqual(repeated["id"], record["id"])
        self.assertEqual(repeated["fields"]["form"], "oŋ")
        self.assertEqual(repeated["fields"]["gloss"], "revised sense")
        self.assertEqual(repeated["fields"]["comparison"]["normalized_form"], "oŋ")
        self.assertEqual(repeated["fields"]["capture_reading"],
                         {"language": "Pohnpei", "form": "ong", "gloss": "plant; pigment", "place": ""})
        self.assertEqual(self.store.get("demo")["revision"], revision)
        self.assertEqual(len(self.store.items("demo", "records")), 1)

    def test_one_observation_can_capture_multiple_lexical_readings(self):
        with sqlite3.connect(self.db_path) as connection:
            connection.execute("UPDATE observations SET observed_text = ?, context_quote = ? WHERE id = ?",
                               ("ong; ren", "ong — plant; ren — prepared pigment", "obs-1"))
        first = self.capture().json()
        second = self.capture(form="ren", gloss="prepared pigment").json()
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["fields"]["source_observation"], second["fields"]["source_observation"])
        self.assertEqual(second["fields"]["source_observation"]["observed_text"], "ong; ren")
        revision = self.store.get("demo")["revision"]
        self.assertEqual(self.capture(form="ren", gloss="prepared pigment").json()["id"], second["id"])
        self.assertEqual(self.store.get("demo")["revision"], revision)
        self.assertEqual(len(self.store.items("demo", "records")), 2)

    def test_capture_identity_includes_language_gloss_and_place(self):
        first = self.capture().json()
        readings = [self.capture(language="A different lect").json(), self.capture(gloss="pigment").json(),
                    self.capture(place="A locality").json()]
        self.assertEqual(len({first["id"], *(r["id"] for r in readings)}), 4)
        self.assertEqual(len(self.store.items("demo", "records")), 4)

    def test_capture_image_and_material_ownership(self):
        record = self.capture(observation_id="obs-image").json()
        self.assertEqual(record["fields"]["source_observation"]["image_id"], "img-7")
        self.assertEqual(record["provenance"]["anchor"]["locator"], "Table 5, row 27")
        self.assertEqual(self.capture(material_id="source-2").status_code, 404)
        self.assertEqual(self.capture(observation_id="missing").status_code, 404)
        self.assertEqual(self.capture(material_id="missing").status_code, 404)
        self.assertEqual(len(self.store.items("demo", "records")), 1)

    def test_no_caller_supplied_source_snapshot_is_accepted(self):
        self.assertEqual(self.capture(source_observation={"observed_text": "invented"}).status_code, 422)
        self.assertEqual(self.capture(page="invented").status_code, 422)

    def test_get_comparison_without_release_and_with_generic_places(self):
        form = self.record()
        self.record("Pohnpei", "language_ref", {"name": "Pohnpei", "lat": "6.85", "lon": "158.23", "note": "Island point"})
        self.record("uncertain", "language_ref", {"name": "Uncertain", "lat": "nan", "lon": "181"})
        response = self.client.get(BASE + "/comparison")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual([r["id"] for r in data["records"]], [form["id"]])
        self.assertEqual(data["revision"], self.store.get("demo")["revision"])
        self.assertEqual(data["places"]["Pohnpei"]["lat"], "6.85")
        self.assertIsNone(data["places"]["uncertain"]["lat"])
        self.assertIsNone(data["places"]["uncertain"]["lon"])

    def test_reasoned_edit_preserves_raw_group_and_old_reading(self):
        record = self.record()
        response = self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER, json={
            "form": "oŋ", "comparison": {"normalized_form": "oŋ", "senses": ["plant", "pigment"],
                "primary_group": "Working A", "alternative_groups": ["Working B"], "coverage": "unclear",
                "botanical_identification": "Curcuma sp.", "botanical_note": "No voucher inspected"},
            "note": "Corrected transcription after checking the entry", "by": "Researcher"})
        self.assertEqual(response.status_code, 200, response.text)
        fields = response.json()["fields"]
        self.assertEqual(fields["group"], "D")
        self.assertEqual(fields["other_printed"], "retained")
        self.assertEqual(fields["comparison_original"]["form"], "ong")
        self.assertEqual(fields["comparison"]["decision_by"], "Researcher")
        self.assertEqual(fields["comparison"]["alternative_groups"], ["Working B"])
        self.assertEqual(fields["comparison_history"][-1]["before"]["form"], "ong")
        self.assertEqual(fields["comparison_history"][-1]["by"], "Researcher")
        self.assertEqual(fields["comparison_history"][-1]["note"], "Corrected transcription after checking the entry")
        self.assertEqual(self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                         json={"gloss": "pigment", "note": " "}).status_code, 422)

    def test_partial_annotation_merge_does_not_erase_senses(self):
        record = self.record()
        for annotation in [{"senses": ["plant", "pigment"]}, {"normalized_form": "oŋ"}]:
            response = self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                                         json={"comparison": annotation, "note": "Inspecting the entry"})
            self.assertEqual(response.status_code, 200, response.text)
        annotation = response.json()["fields"]["comparison"]
        self.assertEqual(annotation["senses"], ["plant", "pigment"])
        self.assertEqual(annotation["normalized_form"], "oŋ")

    def test_primary_and_alternative_groups_keep_their_own_rationales(self):
        record = self.record()
        for group,alternative,note,by in [("kasol-like",False,"Reason A","Analyst A"),("yango-like",True,"Reason B","Analyst B")]:
            response = self.client.post(BASE+"/comparison/groups",headers=OWNER,json={"records":[record["id"]],
                "group":group,"alternative":alternative,"note":note,"by":by})
            self.assertEqual(response.status_code,200,response.text)
        annotation = response.json()["updated"][0]["fields"]["comparison"]
        self.assertEqual(annotation["group_note"],"Reason A")
        self.assertEqual(annotation["group_rationales"]["kasol-like"]["note"],"Reason A")
        self.assertEqual(annotation["group_rationales"]["kasol-like"]["by"],"Analyst A")
        self.assertEqual(annotation["group_rationales"]["yango-like"]["note"],"Reason B")
        self.assertEqual(annotation["group_rationales"]["yango-like"]["by"],"Analyst B")
        changed = self.client.patch(BASE+"/comparison/"+record["id"],headers=OWNER,json={
            "comparison":{"group_note":"Refined reason A"},"note":"Inspect primary rationale","by":"Analyst C"})
        self.assertEqual(changed.status_code,200,changed.text)
        revised = changed.json()["fields"]["comparison"]
        self.assertEqual(revised["group_rationales"]["kasol-like"]["note"],"Refined reason A")
        self.assertEqual(revised["group_rationales"]["yango-like"]["note"],"Reason B")

    def test_unchanged_group_assignment_does_not_invalidate_its_inputs(self):
        record = self.record()
        body = {"records":[record["id"]],"group":"A","note":"A stated resemblance","by":"Analyst"}
        first = self.client.post(BASE+"/comparison/groups",headers=OWNER,json=body)
        self.assertEqual(first.status_code,200,first.text)
        version = self.store.get("demo")["revision"]
        repeated = self.client.post(BASE+"/comparison/groups",headers=OWNER,json=body)
        self.assertEqual(repeated.status_code,200,repeated.text)
        self.assertEqual(self.store.get("demo")["revision"],version)
        self.assertEqual(first.json()["updated"],repeated.json()["updated"])

    def test_ambiguous_legacy_group_note_stays_explicitly_unallocated(self):
        record = self.record()
        with self.store.transaction("demo","test") as tx:
            fields = dict(tx.items("records")[record["id"]]["fields"])
            fields["comparison"] = {"primary_group":"A","alternative_groups":["B"],"group_note":"An older shared note","decision_by":"Earlier analyst"}
            tx.update("records",record["id"],{"fields":fields})
        response = self.client.post(BASE+"/comparison/groups",headers=OWNER,json={"records":[record["id"]],
            "group":"C","alternative":True,"note":"Reason C"})
        self.assertEqual(response.status_code,200,response.text)
        annotation = response.json()["updated"][0]["fields"]["comparison"]
        self.assertEqual(annotation["legacy_group_note"],"An older shared note")
        self.assertEqual(annotation["group_note"],"")
        self.assertNotIn("A",annotation["group_rationales"])
        self.assertNotIn("B",annotation["group_rationales"])
        self.assertEqual(annotation["group_rationales"]["C"]["note"],"Reason C")

    def test_group_assignment_is_atomic_and_alternatives_are_distinct(self):
        first, second = self.record(), self.record("f2")
        revision = self.store.get("demo")["revision"]
        body = {"records": [first["id"], second["id"]], "group": "Looks alike", "note": "Provisional resemblance", "by": "RK"}
        response = self.client.post(BASE + "/comparison/groups", headers={**OWNER, "If-Match": str(revision)}, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["revision"], revision + 1)
        alternative = self.client.post(BASE + "/comparison/groups", headers=OWNER,
                       json={**body, "alternative": True, "group": "Alternative analysis"})
        self.assertEqual(alternative.status_code, 200, alternative.text)
        for record in alternative.json()["updated"]:
            self.assertEqual(record["fields"]["group"], "D")
            self.assertEqual(record["fields"]["comparison"]["primary_group"], "Looks alike")
            self.assertEqual(record["fields"]["comparison"]["alternative_groups"], ["Alternative analysis"])
            self.assertEqual(record["review"]["status"], "draft")
        before = self.store.items("demo", "records")
        failed = self.client.post(BASE + "/comparison/groups", headers=OWNER,
                                 json={**body, "records": [first["id"], "missing"]})
        self.assertEqual(failed.status_code, 404)
        self.assertEqual(self.store.items("demo", "records"), before)
        duplicated = self.client.post(BASE + "/comparison/groups", headers=OWNER,
                                     json={**body, "records": [first["id"], "form:f1"]})
        self.assertEqual(duplicated.status_code, 422)

    def test_if_match_and_write_authorization(self):
        record = self.record()
        revision = self.store.get("demo")["revision"]
        url = BASE + "/comparison/" + record["id"]
        body = {"comparison": {"primary_group": "Provisional"}, "note": "Inspecting resemblance"}
        self.assertEqual(self.client.patch(url, json=body).status_code, 403)
        self.assertEqual(self.client.post(BASE + "/comparison/groups", json={"records": [record["id"]], "group": "X", "note": "Y"}).status_code, 403)
        self.assertEqual(self.client.post(BASE + "/comparison/capture", json={"material_id": "source-1", "observation_id": "obs-1", "language": "Pohnpei", "form": "ong"}).status_code, 403)
        self.assertEqual(self.client.patch(url, headers={**OWNER, "If-Match": str(revision - 1)}, json=body).status_code, 409)
        self.assertEqual(self.client.patch(url, headers={**OWNER, "If-Match": str(revision)}, json=body).status_code, 200)

    def test_changed_record_returns_to_draft_and_invalidates_its_check(self):
        record = self.record()
        with self.store.transaction("demo", "owner") as tx:
            tx.update("records", record["id"], {"review": {"status": "author_confirmed", "by": "Prior reviewer"}})
            run_id = tx.add("check_runs", {"input_ids": [record["id"]], "stale": False})
        response = self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                                     json={"comparison": {"coverage": "unclear"}, "note": "Reconsidering source coverage"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["review"]["status"], "draft")
        self.assertTrue(self.store.items("demo", "check_runs")[run_id]["stale"])

    def test_edit_keeps_the_saved_edition_unchanged(self):
        record = self.record()
        claim = self.client.post(BASE + "/claims", headers=OWNER,
                                 json={"label": "H1", "statement": "A provisional interpretation"}).json()
        self.client.post(BASE + "/links", headers=OWNER,
                         json={"claim": claim["id"], "target": record["id"]}).raise_for_status()
        release = self.client.post(BASE + "/releases", headers=OWNER, json={"include_drafts": True}).json()
        url = BASE + "/releases/" + release["release_id"] + "/view"
        previous = self.client.get(url).json()
        self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                          json={"gloss": "pigment", "note": "Revised reading"}).raise_for_status()
        self.assertEqual(self.client.get(url).json(), previous)
        self.assertEqual(previous["findings"][0]["evidence"]["forms"][0]["gloss"], "plant")

    def test_coordinate_and_annotation_validation(self):
        record = self.record()
        url = BASE + "/comparison/" + record["id"]
        for annotation in [{"latitude": 91}, {"longitude": -181}, {"latitude": "NaN"},
                           {"coverage": "proved loss"}, {"senses": ["x" * 1001]}, {"alternative_groups": [" "]}]:
            response = self.client.patch(url, headers=OWNER, json={"comparison": annotation, "note": "Test constraints"})
            self.assertEqual(response.status_code, 422, (annotation, response.text))
        response = self.client.patch(url, headers=OWNER,
            json={"comparison": {"latitude": 0, "longitude": 0, "location_note": "Explicit test point"}, "note": "Set location"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["fields"]["comparison"]["latitude"], 0)

    def test_nonform_cannot_be_edited_or_grouped(self):
        record = self.record("fact", "fact", {"text": "A contextual premise"})
        self.assertEqual(self.client.patch(BASE + "/comparison/" + record["id"], headers=OWNER,
                         json={"comparison": {"primary_group": "A"}, "note": "No"}).status_code, 422)
        self.assertEqual(self.client.post(BASE + "/comparison/groups", headers=OWNER,
                         json={"records": [record["id"]], "group": "A", "note": "No"}).status_code, 422)

    def test_private_comparison_hides_data(self):
        self.client.patch(BASE, headers=OWNER, json={"visibility": "private"}).raise_for_status()
        self.assertEqual(self.client.get(BASE + "/comparison").status_code, 404)
        self.assertEqual(self.client.get(BASE + "/comparison", headers=OWNER).status_code, 200)


if __name__ == "__main__":
    unittest.main()
