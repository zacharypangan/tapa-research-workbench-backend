"""Research changes invalidate known dependency chains without inventing ancestry."""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.api.inquiry_revision import router as revision_router
from app.inquiry.impact import impact_report, record_digest
from app.inquiry.lineage import LineageIn, LineageReviewIn, lineage_view, review_edge, save_lineage
from app.inquiry.models import InquiryCreate
from app.inquiry.reasoning import ReasoningIn, ReasoningReviewIn, review_reasoning, save_reasoning
from app.inquiry.store import InquiryStore

TOKEN = "v" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
BASE = "/api/v1/inquiries/demo"


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        root = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(root))
        self.store.create(InquiryCreate(label="demo", title="Dependency test", visibility="public").model_dump(), "test")
        with self.store.transaction("demo", "test") as tx:
            self.form = tx.add("records", {"label": "first", "type": "form", "fields": {
                "language": "Lect A", "form": "oŋ", "gloss": "plant", "place": "Island A"}, "provenance": {}})
            self.place = tx.add("records", {"label": "Island A", "type": "language_ref", "fields": {"name": "Island A", "lat": 1, "lon": 2}, "provenance": {}})
            self.other = tx.add("records", {"label": "Island B", "type": "language_ref", "fields": {"name": "Island B", "lat": 3, "lon": 4}, "provenance": {}})

    def tearDown(self):
        self.stack.close()

    def explain(self, statement="Conditional explanation", observations=None, dependencies=None, ref=None):
        body = ReasoningIn(statement=statement, analysis={"observations": observations if observations is not None else [{"record_id": self.form}]},
                           depends_on=dependencies or [], note="Inspected current inputs")
        with self.store.transaction("demo", "test") as tx:
            return save_reasoning(tx, body, ref)

    def impacts(self):
        with self.store.transaction("demo", "reader") as tx:
            return {item["claim_id"]: item for item in impact_report(tx)["items"]}

    def edit_form(self):
        with self.store.transaction("demo", "test") as tx:
            record = tx.items("records")[self.form]
            tx.update("records", self.form, {"fields": {**record["fields"], "gloss": "pigment"}})

    def lineage_body(self, relation="copied_from"):
        return LineageIn(nodes=[{"id":"field","title":"Original collection","kind":"collection_event"},
                                {"id":"dictionary","title":"Dictionary","kind":"publication"}],
                         edges=[{"id":"edge","from_node":"dictionary","to_node":"field","relation":relation,"basis":"Collector's stated attribution."}],
                         assignments=[{"record_id":self.form,"node_id":"dictionary"}], note="Recorded source evidence")

    def test_fresh_baseline_is_current_and_read_does_not_change_revision(self):
        claim = self.explain()
        revision = self.store.get("demo")["revision"]
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        self.assertEqual(self.store.get("demo")["revision"], revision)

    def test_source_change_propagates_through_three_claims(self):
        first = self.explain("A")
        second = self.explain("B", observations=[], dependencies=[first["id"]])
        third = self.explain("C", observations=[], dependencies=[second["id"]])
        self.edit_form()
        report = self.impacts()
        for claim in (first, second, third):
            self.assertEqual(report[claim["id"]]["status"], "needs_reconsideration")
        self.assertIn(first["id"], report[second["id"]]["affected_by"])
        self.assertIn(second["id"], report[third["id"]]["affected_by"])

    def test_revised_tree_assumption_changes_the_basis_of_a_dependent_conclusion(self):
        premise = self.explain("Premise")
        dependent = self.explain("Depends on premise", observations=[], dependencies=[premise["id"]])
        with self.store.transaction("demo", "test") as tx:
            save_reasoning(tx, ReasoningIn(statement="Premise", analysis={"observations":[{"record_id":self.form}],
                "assumptions":[{"id":"tree","kind":"language_tree","statement":"Use revised tree T2","version":"T2"}]},
                note="Reconsidered the subgrouping"), premise["id"])
        self.assertEqual(self.impacts()[premise["id"]]["status"], "current")
        self.assertEqual(self.impacts()[dependent["id"]]["status"], "needs_reconsideration")

    def test_legacy_source_quote_needs_no_invented_analysis_but_its_evidence_is_tracked(self):
        with self.store.transaction("demo", "test") as tx:
            source = tx.add("claims", {"label":"Paper","statement":"Source quotation","origin":{"kind":"paper"},"depends_on":[]})
            tx.add("links", {"claim_id":source,"target_kind":"record","target_id":self.form,"role":"data","note":""})
        claim = self.explain("Interpret source quote", observations=[], dependencies=[source])
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        self.edit_form()
        report = self.impacts()
        self.assertEqual(report[source]["status"], "baseline_missing")
        self.assertEqual(report[claim["id"]]["status"], "needs_reconsideration")

    def test_unmanaged_linked_record_changes_are_identified(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            extra = tx.add("records", {"label":"extra","type":"form","fields":{"form":"kasol"},"provenance":{}})
            tx.add("links", {"claim_id":claim["id"],"target_kind":"record","target_id":extra,"role":"data","note":"Additional evidence"})
        self.explain(ref=claim["id"])
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        with self.store.transaction("demo", "test") as tx:
            tx.update("records", extra, {"fields":{"form":"kasol","gloss":"plant"}})
        impacted = self.impacts()[claim["id"]]
        self.assertEqual(impacted["status"], "needs_reconsideration")
        self.assertEqual(impacted["changed_records"], [extra])

    def test_legacy_dependency_closure_tracks_ancestor_evidence_and_context(self):
        with self.store.transaction("demo", "test") as tx:
            source = tx.add("claims", {"label":"Paper","statement":"Source quotation","depends_on":[]})
            link = tx.add("links", {"claim_id":source,"target_kind":"record","target_id":self.form,"role":"data","note":""})
            intermediate = tx.add("claims", {"label":"Legacy interpretation","statement":"Earlier interpretation","depends_on":["Paper"]})
        claim = self.explain("Interpret legacy chain", observations=[], dependencies=[intermediate])
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        for change in ("record", "place", "source_check", "link", "statement"):
            with self.subTest(change=change):
                with self.store.transaction("demo", "test") as tx:
                    if change == "record":
                        tx.update("records", self.form, {"fields":{**tx.items("records")[self.form]["fields"],"gloss":"pigment"}})
                    elif change == "place":
                        tx.update("records", self.place, {"fields":{"name":"Island A","lat":10,"lon":20}})
                    elif change == "source_check":
                        tx.add("source_checks", {"label":"SRC","record_id":self.form,"verdict":"differs","detail":"Revised reading"})
                    elif change == "link":
                        tx.update("links", link, {"note":"A revised evidence association"})
                    else:
                        tx.update("claims", source, {"statement":"Corrected source quotation"})
                impacted = self.impacts()[claim["id"]]
                self.assertEqual(impacted["status"], "needs_reconsideration")
                self.assertIn(intermediate, impacted["affected_by"])
                self.assertTrue(any("supporting evidence changed" in reason for reason in impacted["reasons"]))
                self.explain("Interpret legacy chain", observations=[], dependencies=[intermediate], ref=claim["id"])
                self.assertEqual(self.impacts()[claim["id"]]["status"], "current")

    def test_premise_analysis_observations_are_tracked_without_generic_links(self):
        with self.store.transaction("demo", "test") as tx:
            source = tx.add("claims", {"label":"Old explanation","statement":"Earlier reading","depends_on":[],
                "analysis":{"observations":[{"record_id":self.form}],
                            "input_digests":{self.form:record_digest(tx.items("records")[self.form])}}})
            intermediate = tx.add("claims", {"label":"Legacy interpretation","statement":"Earlier interpretation","depends_on":[source]})
        claim = self.explain("Interpret observation chain", observations=[], dependencies=[intermediate])
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        self.edit_form()
        impacted = self.impacts()[claim["id"]]
        self.assertEqual(impacted["status"], "needs_reconsideration")
        self.assertTrue(any("supporting evidence changed" in reason for reason in impacted["reasons"]))

    def test_place_change_is_relevant_and_unrelated_place_stays_out(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            tx.update("records", self.other, {"fields":{"name":"Island B","lat":30,"lon":40}})
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        with self.store.transaction("demo", "test") as tx:
            tx.update("records", self.place, {"fields":{"name":"Island A","lat":10,"lon":20}})
        self.assertTrue(any("place registry" in reason for reason in self.impacts()[claim["id"]]["reasons"]))

    def test_source_check_and_association_changes_need_reconsideration(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            tx.add("source_checks", {"label":"SRC","record_id":self.form,"verdict":"differs","detail":"Different reading"})
        self.assertTrue(any("source comparison" in reason for reason in self.impacts()[claim["id"]]["reasons"]))
        self.explain(ref=claim["id"])
        with self.store.transaction("demo", "test") as tx:
            link = next(link for link in tx.items("links").values() if link["claim_id"] == claim["id"])
            tx.delete("links", link["id"])
        self.assertTrue(any("associations" in reason for reason in self.impacts()[claim["id"]]["reasons"]))

    def test_lineage_revision_reopens_independence_context_and_review_requires_save(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, self.lineage_body())
        self.assertTrue(any("lineage" in reason for reason in self.impacts()[claim["id"]]["reasons"]))
        with self.assertRaisesRegex(ValueError, "dependencies need reconsideration"):
            with self.store.transaction("demo", "test") as tx:
                review_reasoning(tx, claim["id"], ReasoningReviewIn(dimension="interpretation", status="reviewed", note="Reviewed"))
        self.explain(ref=claim["id"])
        with self.store.transaction("demo", "test") as tx:
            reviewed = review_reasoning(tx, claim["id"], ReasoningReviewIn(dimension="interpretation", status="reviewed", note="Reconsidered lineage"))
        self.assertEqual(reviewed["analysis"]["reviews"]["interpretation"]["status"], "reviewed")

    def test_unrelated_source_units_and_bookkeeping_do_not_reopen_explanations(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, LineageIn(nodes=[{"id":"unrelated","title":"Unassigned publication"}], note="Add unrelated source"))
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, self.lineage_body())
        self.explain(ref=claim["id"])
        with self.store.transaction("demo", "test") as tx:
            lineage = deepcopy(tx.meta["source_lineage"])
            lineage.update({"version":999,"updated_at":"later","updated_by":"another editor","revision_note":"Bookkeeping"})
            tx.set_meta({"source_lineage":lineage})
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        with self.store.transaction("demo", "test") as tx:
            review_edge(tx, "edge", LineageReviewIn(status="reviewed",note="Confirmed the derivative source"))
        self.assertEqual(self.impacts()[claim["id"]]["status"], "needs_reconsideration")

    def test_relevant_source_chain_is_tracked_through_a_legacy_premise(self):
        with self.store.transaction("demo", "test") as tx:
            premise = tx.add("claims", {"label":"Paper","statement":"Source quotation","depends_on":[]})
            tx.add("links", {"claim_id":premise,"target_kind":"record","target_id":self.form,"role":"data"})
            save_lineage(tx, self.lineage_body())
        claim = self.explain(observations=[], dependencies=[premise])
        changed = self.lineage_body().model_dump()
        changed["nodes"][0]["observed_date"] = "An uncertain nineteenth-century collection"
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, LineageIn(**changed))
        self.assertEqual(self.impacts()[claim["id"]]["status"], "needs_reconsideration")

    def test_unresolved_locations_do_not_depend_on_every_other_place(self):
        with self.store.transaction("demo", "test") as tx:
            tx.update("records", self.form, {"fields":{"language":"Unresolved lect","place":"Unmapped island","form":"ong"}})
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            tx.update("records", self.other, {"fields":{"name":"Island B","lat":30,"lon":40}})
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")
        with self.store.transaction("demo", "test") as tx:
            tx.add("records", {"label":"Unmapped island","type":"language_ref","fields":{"name":"Unmapped island","lat":1,"lon":2}})
        self.assertEqual(self.impacts()[claim["id"]]["status"], "needs_reconsideration")

    def test_real_turmeric_package_ignores_unassigned_source_additions(self):
        from app.inquiry.importer import import_findings_bundle
        bundle = Path(__file__).resolve().parents[1] / "docs/turmeric/findings/findings_bundle.json"
        ref = import_findings_bundle(self.store,bundle,label="turmeric-review",title="Review",question="Scoped impact")["inquiry"]["inquiry_id"]
        forms = [record for record in self.store.items(ref,"records").values() if record["type"] == "form"][:4]
        with self.store.transaction(ref,"test") as tx:
            claims = [save_reasoning(tx, ReasoningIn(statement=f"Conditional explanation {index}",
                analysis={"observations":[{"record_id":record["id"]}]},note="Inspect the printed input")) for index,record in enumerate(forms)]
        with self.store.transaction(ref,"test") as tx:
            save_lineage(tx, LineageIn(nodes=[{"id":"unassigned","title":"Unrelated source"}],note="Add unrelated publication"))
        with self.store.transaction(ref,"reader") as tx:
            statuses = {item["claim_id"]:item["status"] for item in impact_report(tx)["items"]}
        self.assertTrue(all(statuses[claim["id"]] == "current" for claim in claims))

    def test_phase2_baseline_is_explicitly_missing_until_reasoned_save(self):
        claim = self.explain()
        with self.store.transaction("demo", "test") as tx:
            analysis = deepcopy(tx.items("claims")[claim["id"]]["analysis"])
            analysis.pop("dependency_basis")
            tx.update("claims", claim["id"], {"analysis":analysis})
        self.assertEqual(self.impacts()[claim["id"]]["status"], "baseline_missing")
        self.explain(ref=claim["id"])
        self.assertEqual(self.impacts()[claim["id"]]["status"], "current")

    def test_manual_dependency_cycle_does_not_hang_report(self):
        first = self.explain("A")
        second = self.explain("B", observations=[], dependencies=[first["id"]])
        with self.store.transaction("demo", "test") as tx:
            tx.update("claims", first["id"], {"depends_on":[second["id"]]})
        report = self.impacts()
        self.assertEqual(len(report), 2)
        self.assertEqual(report[first["id"]]["status"], "needs_reconsideration")

    def test_lineage_reviews_join_known_origin_groups_without_claiming_independence(self):
        with self.store.transaction("demo", "test") as tx:
            saved = save_lineage(tx, self.lineage_body())
        self.assertEqual(len(saved["families"]), 2)
        self.assertEqual(saved["lineage"]["edges"][0]["review"]["status"], "proposed")
        with self.store.transaction("demo", "test") as tx:
            reviewed = review_edge(tx, "edge", LineageReviewIn(status="reviewed", note="Inspected attribution"))
        self.assertEqual(len(reviewed["families"]), 1)
        self.assertEqual(reviewed["independence"], "not_established")
        changed = self.lineage_body().model_dump()
        changed["nodes"][0]["collector"] = "Revised collector"
        with self.store.transaction("demo", "test") as tx:
            result = save_lineage(tx, LineageIn(**changed))
        self.assertEqual(result["lineage"]["edges"][0]["review"]["status"], "needs_revision")
        self.assertEqual(len(result["families"]), 2)

    def test_reviewed_possible_origin_does_not_establish_shared_origin(self):
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, self.lineage_body("possible_shared_origin"))
            result = review_edge(tx, "edge", LineageReviewIn(status="reviewed", note="The possibility is documented."))
        self.assertEqual(len(result["families"]), 2)
        self.assertEqual(result["independence"], "not_established")

    def test_invalid_assignment_and_cycles_leave_prior_lineage_unchanged(self):
        with self.store.transaction("demo", "test") as tx:
            save_lineage(tx, self.lineage_body())
        before = deepcopy(self.store.get("demo"))
        body = self.lineage_body().model_dump()
        body["assignments"][0]["record_id"] = "missing"
        with self.assertRaises(KeyError):
            with self.store.transaction("demo", "test") as tx:
                save_lineage(tx, LineageIn(**body))
        self.assertEqual(self.store.get("demo"), before)
        body = self.lineage_body().model_dump()
        body["edges"].append({"id":"back","from_node":"field","to_node":"dictionary","relation":"derived_from","basis":""})
        with self.assertRaises(ValueError):
            LineageIn(**body)

    def test_api_permissions_and_stale_writes_follow_existing_inquiry_controls(self):
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN":TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        if not any(route.path == BASE.replace('/demo', '/{ref}')+'/source-lineage' for route in app.routes):
            app.include_router(revision_router, prefix="/api/v1/inquiries")
        client = self.stack.enter_context(TestClient(app))
        self.assertEqual(client.get(BASE+'/revision-impact').status_code, 200)
        body = self.lineage_body().model_dump()
        self.assertEqual(client.put(BASE+'/source-lineage', json=body).status_code, 403)
        revision = self.store.get('demo')['revision']
        response = client.put(BASE+'/source-lineage', headers={**OWNER,'If-Match':str(revision)}, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(client.put(BASE+'/source-lineage', headers={**OWNER,'If-Match':str(revision)}, json=body).status_code, 409)
        with self.store.transaction('demo','test') as tx:
            tx.set_meta({'visibility':'private'})
        self.assertEqual(client.get(BASE+'/revision-impact').status_code, 404)
        self.assertEqual(client.get(BASE+'/source-lineage').status_code, 404)


if __name__ == '__main__':
    unittest.main()
