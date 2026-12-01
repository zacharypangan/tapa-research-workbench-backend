"""Explicit linguistic arguments preserve attestations, conditions and review scope."""
from copy import deepcopy
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.store import InquiryStore

TOKEN = "r" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
BASE = "/api/v1/inquiries/demo"


class InquiryReasoningTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        root = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(root))
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))
        self.client.post("/api/v1/inquiries", headers=OWNER,
                         json={"label": "demo", "title": "Linguistic analysis", "visibility": "public"}).raise_for_status()
        self.form = self.record("first", "form", {"language": "Example A", "form": "oŋ", "gloss": "plant", "group": "D"})
        self.second = self.record("second", "form", {"language": "Example B", "form": "ren", "gloss": "pigment", "group": "E"})

    def tearDown(self):
        self.stack.close()

    def record(self, label, type, fields):
        response = self.client.post(BASE + "/records", headers=OWNER,
                                    json={"label": label, "type": type, "fields": fields,
                                          "provenance": {"anchor": {"document_label": "Dictionary", "page": "3"},
                                                         "verification": {"status": "matched"}}})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def body(self, **overrides):
        return {"statement": "The forms may reflect inheritance with semantic specialization.",
                "analysis": {"question": "Which history fits these observations?", "mechanisms": ["inheritance", "semantic_change"],
                             "observations": [{"record_id": self.form["id"], "role": "observation", "note": "Keep the printed meaning."}],
                             "conditional_conclusion": "Under the stated tree and correspondence rules, inheritance is possible."},
                "note": "Initial explicit argument", **overrides}

    def create(self, body=None):
        response = self.client.post(BASE + "/reasoning", headers=OWNER, json=body or self.body())
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def update(self, claim, body):
        return self.client.patch(BASE + "/reasoning/" + claim["id"], headers=OWNER, json=body)

    def review(self, claim, dimension="grouping", status="reviewed"):
        return self.client.post(BASE + "/reasoning/" + claim["id"] + "/review", headers=OWNER,
                                json={"dimension": dimension, "status": status, "note": "Inspected this aspect only.", "by": "Analyst"})

    def test_create_from_observations_does_not_require_a_source_claim(self):
        before = self.store.items("demo", "records")
        claim = self.create()
        self.assertEqual(claim["label"], "Explanation 1")
        self.assertEqual(claim["origin"], {"kind": "hypothesis"})
        self.assertEqual(claim["analysis"]["version"], 1)
        self.assertEqual(claim["analysis"]["assessment"], "unresolved")
        self.assertEqual(claim["analysis"]["reviews"]["interpretation"]["status"], "unreviewed")
        self.assertEqual(claim["analysis_inputs_changed"], [])
        self.assertEqual(self.store.items("demo", "records"), before)
        link = next(iter(self.store.items("demo", "links").values()))
        self.assertEqual((link["role"], link["target_id"], link["reasoning_managed"]), ("data", self.form["id"], True))
        self.assertEqual(self.create()["label"], "Explanation 2")

    def test_read_is_consistent_and_does_not_change_revision(self):
        claim = self.create()
        revision = self.store.get("demo")["revision"]
        response = self.client.get(BASE + "/reasoning")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["revision"], revision)
        self.assertEqual(data["claims"][0]["id"], claim["id"])
        self.assertEqual(len(data["records"]), 2)
        self.assertEqual(self.store.get("demo")["revision"], revision)

    def test_initial_and_revised_analysis_retain_server_attributed_authorship(self):
        claim = self.create(self.body(by="Researcher display name"))
        self.assertEqual(claim["analysis"]["updated_by"], "Researcher display name")
        self.assertTrue(claim["analysis"]["updated_at"])
        self.assertEqual(claim["analysis"]["revision_note"], "Initial explicit argument")
        updated = self.update(claim, self.body(statement="A later conditional reading", by="Second researcher",
                                               note="Revised after inspection")).json()
        self.assertEqual(updated["analysis"]["updated_by"], "Second researcher")
        self.assertEqual(updated["analysis"]["revision_note"], "Revised after inspection")
        self.assertEqual(updated["analysis_history"][0]["analysis"]["updated_by"], "Researcher display name")

    def test_explicit_assumptions_and_manual_alignments_do_not_decide_cognacy(self):
        body = self.body()
        body["analysis"]["assumptions"] = [{"id": "tree", "kind": "language_tree", "title": "Working subgrouping",
                                               "statement": "Assume the named subgroup for this comparison.", "source": "Researcher-supplied reference",
                                               "version": "edition 2", "status": "contested"}]
        body["analysis"]["correspondences"] = [{"id": "row", "record_id": "form:first", "proto_form": "*aŋ",
                                                   "rule": "Declared vowel correspondence", "environment": "first syllable",
                                                   "expected": ["o", "ŋ", "–"], "observed": ["o", "ŋ", "–"],
                                                   "judgment": "fits_stated_rule", "note": "Conditional local fit only."}]
        claim = self.create(body)
        analysis = claim["analysis"]
        self.assertEqual(analysis["assumptions"][0]["version"], "edition 2")
        self.assertEqual(analysis["correspondences"][0]["observed"], ["o", "ŋ", "–"])
        self.assertEqual(analysis["correspondences"][0]["record_id"], self.form["id"])
        self.assertEqual(analysis["assessment"], "unresolved")
        self.assertEqual(self.store.items("demo", "records")[self.form["id"]]["fields"]["form"], "oŋ")

    def test_alignment_must_have_equal_columns_when_both_sides_are_provided(self):
        body = self.body()
        body["analysis"]["correspondences"] = [{"id": "c", "record_id": self.form["id"], "expected": ["o", "ŋ"], "observed": ["oŋ"]}]
        response = self.client.post(BASE + "/reasoning", headers=OWNER, json=body)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.store.items("demo", "claims"), {})

    def test_correspondence_requires_a_selected_form(self):
        body = self.body()
        body["analysis"]["correspondences"] = [{"id": "c", "record_id": self.second["id"]}]
        self.assertEqual(self.client.post(BASE + "/reasoning", headers=OWNER, json=body).status_code, 422)
        fact = self.record("context", "fact", {"text": "A cited ecological premise"})
        body["analysis"]["observations"] = [{"record_id": fact["id"]}]
        body["analysis"]["correspondences"][0]["record_id"] = fact["id"]
        self.assertEqual(self.client.post(BASE + "/reasoning", headers=OWNER, json=body).status_code, 422)

    def test_bad_references_and_duplicate_ids_roll_back_the_whole_argument(self):
        for analysis in [
            {"observations": [{"record_id": self.form["id"]}, {"record_id": "not-a-record"}]},
            {"observations": [{"record_id": self.form["id"]}, {"record_id": "form:first"}]},
            {"assumptions": [{"id": "same"}, {"id": "same"}]},
            {"correspondences": [{"id": "same", "record_id": self.form["id"]}, {"id": "same", "record_id": self.form["id"]}]},
        ]:
            response = self.client.post(BASE + "/reasoning", headers=OWNER, json=self.body(analysis=analysis))
            self.assertIn(response.status_code, (404, 422), response.text)
            self.assertEqual(self.store.items("demo", "claims"), {})
            self.assertEqual(self.store.items("demo", "links"), {})

    def test_rivals_and_dependencies_resolve_to_ids_and_reject_self_reference(self):
        other = self.create()
        claim = self.create(self.body(competes_with=[other["label"]], depends_on=[other["label"]]))
        self.assertEqual(claim["competes_with"], [other["id"]])
        self.assertEqual(claim["depends_on"], [other["id"]])
        self.assertEqual(self.update(claim, self.body(competes_with=[claim["id"]])).status_code, 422)
        self.assertEqual(self.update(other, self.body(depends_on=[claim["id"]])).status_code, 422)

    def test_existing_source_attribution_and_unknown_claim_fields_are_preserved(self):
        response = self.client.post(BASE + "/claims", headers=OWNER,
                                    json={"label": "Paper claim", "statement": "Author's stated argument",
                                          "origin": {"kind": "paper", "anchor": {"document_label": "K2010", "page": "14"}}})
        source_claim = response.json()
        with self.store.transaction("demo", "qa") as tx:
            tx.update("claims", source_claim["id"], {"source_lineage": {"unmodified": True}})
        updated = self.update(source_claim, self.body(statement=source_claim["statement"])).json()
        self.assertEqual(updated["origin"], source_claim["origin"])
        self.assertEqual(updated["source_lineage"], {"unmodified": True})

    def test_review_dimensions_are_independent_from_transcription_and_global_claim_review(self):
        claim = self.create()
        grouping = self.review(claim).json()
        self.assertEqual(grouping["analysis"]["reviews"]["grouping"]["status"], "reviewed")
        self.assertEqual(grouping["analysis"]["reviews"]["interpretation"]["status"], "unreviewed")
        self.assertEqual(grouping["review"]["status"], "draft")
        interpretation = self.review(claim, "interpretation").json()
        self.assertEqual(interpretation["analysis"]["reviews"]["grouping"]["status"], "reviewed")
        self.assertEqual(interpretation["analysis"]["reviews"]["interpretation"]["status"], "reviewed")
        self.assertEqual(self.store.items("demo", "records")[self.form["id"]]["provenance"]["verification"]["status"], "matched")

    def test_revisions_keep_previous_argument_and_reopen_only_prior_scientific_reviews(self):
        claim = self.create()
        self.review(claim)
        self.client.post(BASE + "/review", headers=OWNER, json={"items": [{"collection": "claims", "target": claim["id"], "status": "owner_reviewed"}]}).raise_for_status()
        body = self.body(statement="A revised, explicitly conditional argument")
        updated = self.update(claim, body).json()
        self.assertEqual(updated["analysis"]["version"], 2)
        review = updated["analysis"]["reviews"]["grouping"]
        self.assertEqual(review["status"], "needs_revision")
        self.assertIsNone(review["by"])
        self.assertIn("Automatically reopened", review["note"])
        self.assertEqual(updated["analysis"]["reviews"]["interpretation"]["status"], "unreviewed")
        self.assertEqual(updated["review"]["status"], "draft")
        previous = updated["analysis_history"][0]
        self.assertEqual(previous["statement"], claim["statement"])
        self.assertEqual(previous["analysis"]["reviews"]["grouping"]["by"], "Analyst")
        self.assertEqual(previous["review"]["status"], "owner_reviewed")

    def test_old_claim_editor_cannot_change_a_reviewed_explanations_basis(self):
        claim = self.create()
        self.review(claim, "interpretation")
        for changes in ({"statement": "Changed outside reasoning"}, {"reasoning": ["R1"]}, {"depends_on": ["anything"]}):
            response = self.client.patch(BASE + "/claims/" + claim["id"], headers=OWNER, json=changes)
            self.assertEqual(response.status_code, 422)
            self.assertIn("Develop explanations", response.json()["detail"])
        stored = self.store.items("demo", "claims")[claim["id"]]
        self.assertEqual(stored["statement"], claim["statement"])
        self.assertEqual(stored["analysis"]["reviews"]["interpretation"]["status"], "reviewed")

    def test_changed_source_inputs_are_detected_and_cannot_be_reviewed_until_reconsidered(self):
        claim = self.create()
        self.review(claim, "interpretation")
        changed = {**self.form["fields"], "gloss": "plant and pigment"}
        self.client.patch(BASE + "/records/" + self.form["id"], headers=OWNER, json={"fields": changed}).raise_for_status()
        data = self.client.get(BASE + "/reasoning").json()
        self.assertEqual(data["claims"][0]["analysis_inputs_changed"], [self.form["id"]])
        self.assertEqual(self.review(claim, "interpretation").status_code, 422)
        updated = self.update(claim, self.body(note="Reconsidered the revised source reading")).json()
        self.assertEqual(updated["analysis_inputs_changed"], [])
        self.assertEqual(updated["analysis"]["version"], 2)
        self.assertEqual(updated["analysis"]["reviews"]["interpretation"]["status"], "needs_revision")
        self.assertEqual(self.review(claim, "interpretation").status_code, 200)

    def test_source_review_change_alone_does_not_change_the_reading_digest(self):
        claim = self.create()
        self.client.post(BASE + "/review", headers=OWNER, json={"items": [{"collection": "records", "target": self.form["id"], "status": "owner_reviewed"}]}).raise_for_status()
        self.assertEqual(self.client.get(BASE + "/reasoning").json()["claims"][0]["analysis_inputs_changed"], [])
        self.assertEqual(self.review(claim, "grouping").status_code, 200)

    def test_unmanaged_evidence_links_are_neither_duplicated_nor_removed(self):
        claim = self.create()
        existing = next(iter(self.store.items("demo", "links").values()))
        with self.store.transaction("demo", "qa") as tx:
            tx.update("links", existing["id"], {"reasoning_managed": False, "note": "Imported independent argument link"})
        self.update(claim, self.body(statement="Revised argument, same observation")).raise_for_status()
        self.assertEqual(len(self.store.items("demo", "links")), 1)
        body = self.body(analysis={"observations": []})
        self.update(claim, body).raise_for_status()
        retained = self.store.items("demo", "links")
        self.assertEqual(retained[existing["id"]]["note"], "Imported independent argument link")

    def test_membership_and_role_changes_make_direct_claim_checks_stale(self):
        claim = self.create()
        with self.store.transaction("demo", "qa") as tx:
            run = tx.add("check_runs", {"label": "test-run", "claim_id": claim["id"], "stale": False, "input_ids": [self.form["id"]]})
        body = self.body()
        body["analysis"]["observations"][0]["role"] = "counterevidence"
        self.update(claim, body).raise_for_status()
        self.assertTrue(self.store.items("demo", "check_runs")[run]["stale"])
        links = list(self.store.items("demo", "links").values())
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["role"], "counterpoint")

    def test_noop_save_does_not_create_a_false_version_or_revision(self):
        claim = self.create()
        revision = self.store.get("demo")["revision"]
        self.assertEqual(self.update(claim, self.body()).json()["analysis"]["version"], 1)
        self.assertEqual(self.store.get("demo")["revision"], revision)

    def test_version_history_is_bounded_but_versions_remain_monotonic(self):
        claim = self.create()
        for index in range(23):
            response = self.update(claim, self.body(statement=f"Conditional analysis version {index}"))
            self.assertEqual(response.status_code, 200, response.text)
        updated = response.json()
        self.assertEqual(updated["analysis"]["version"], 24)
        self.assertEqual(len(updated["analysis_history"]), 20)

    def test_permissions_private_reads_conflicts_and_server_fields(self):
        self.assertEqual(self.client.post(BASE + "/reasoning", json=self.body()).status_code, 403)
        revision = self.store.get("demo")["revision"]
        self.create()
        response = self.client.post(BASE + "/reasoning", headers={**OWNER, "If-Match": str(revision)}, json=self.body())
        self.assertEqual(response.status_code, 409)
        body = self.body()
        body["analysis"]["reviews"] = {"interpretation": {"status": "reviewed"}}
        self.assertEqual(self.client.post(BASE + "/reasoning", headers=OWNER, json=body).status_code, 422)
        self.client.patch(BASE, headers=OWNER, json={"visibility": "private"}).raise_for_status()
        self.assertEqual(self.client.get(BASE + "/reasoning").status_code, 404)
        self.assertEqual(self.client.get(BASE + "/reasoning", headers=OWNER).status_code, 200)

    def test_saved_release_remains_unchanged_when_reasoning_is_revised(self):
        claim = self.create()
        response = self.client.post(BASE + "/releases", headers=OWNER, json={"include_drafts": True})
        self.assertEqual(response.status_code, 201, response.text)
        release_id = response.json()["release_id"]
        before = deepcopy(self.store.release_view("demo", release_id))
        self.update(claim, self.body(statement="A later interpretation")).raise_for_status()
        self.assertEqual(self.store.release_view("demo", release_id), before)
        self.assertEqual(before["findings"][0]["claim"], claim["statement"])


if __name__ == "__main__":
    unittest.main()
