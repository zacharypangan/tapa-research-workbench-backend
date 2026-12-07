"""AI inference over the K2010 audit's gaps: labelled, cited, validated, and kept apart from the evidence."""
import json
import tempfile
import unittest
from pathlib import Path

from app.inquiry.ai_inference import (TARGET_VERDICTS, attach_ai_inference, infer_item, parse_json, pollex_slugs,
                                      targets, validate)
from app.inquiry.paper_audit import build_paper_audit
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore

PACKAGE = Path(__file__).resolve().parent.parent / "docs" / "turmeric" / "k2010-audit"
HELD = [{"ref_id": "bender2003", "citation": "Bender et al. 2003", "material_id": "mat-bender"}]


class FakeFetcher:
    """POLLEX answers for pulaka only; ACD is never asked in these tests."""

    def get_text(self, url):
        if url.endswith("/entry/pulaka/"):
            return ("<h2>Protoform: PULAKA [OC] Swamp Taro</h2><table><tr><td>Reconstruction:</td>"
                    "<td>Reconstructs to OC: Oceanic</td></tr></table>", "2026-12-07T00:00:00+00:00", False)
        from app.inquiry.sources import SourceUnavailable
        raise SourceUnavailable("404")


def scripted(*replies):
    calls = []

    def chat(messages):
        calls.append(messages)
        return replies[min(len(calls), len(replies)) - 1]
    chat.calls = calls
    return chat


class ValidatorTests(unittest.TestCase):
    def test_uncited_facts_become_assumptions_and_closed_needs_no_assumption(self):
        data = {"steps": [{"kind": "fact", "text": "Bender lists k > k.", "cites": ["G1"]},
                          {"kind": "fact", "text": "So it was borrowed.", "cites": ["K10-p05-03"]},
                          {"kind": "inference", "text": "Hence irregular.", "cites": ["G9", "G1"]}],
                "gap": "closed", "still_needed": "", "summary": "s"}
        clean, notes = validate(data, {"G1", "E09"}, {"K10-p05-03"})
        self.assertEqual([s["kind"] for s in clean["steps"]], ["fact", "assumption", "inference"])
        self.assertEqual(clean["steps"][2]["cites"], ["G1"])
        self.assertEqual(clean["gap"], "narrowed")
        self.assertEqual(len(notes), 3)

    def test_a_fact_the_cited_piece_does_not_state_is_shown_as_an_assumption(self):
        texts = {"G6": "POLLEX KAPE1 Protoform: KAPE.1 [PN] A plant (Alocasia macrorrhiza) … 30 reflexes: Gilbertese Kabe"}
        data = {"steps": [{"kind": "fact", "text": "KAPE.1 names Alocasia macrorrhiza; Gilbertese has Kabe.", "cites": ["G6"]},
                          {"kind": "fact", "text": "Alocasia is a fibrous plant used for string and cordage making.", "cites": ["G6"]}],
                "gap": "open"}
        clean, notes = validate(data, {"G6"}, set(), texts)
        self.assertEqual([s["kind"] for s in clean["steps"]], ["fact", "assumption"])
        self.assertIn("not in the cited piece", notes[0])

    def test_shape_errors_are_refused(self):
        for bad in ({"steps": [], "gap": "open"}, {"steps": [{"kind": "fact", "text": "x"}], "gap": "maybe"},
                    {"steps": [{"kind": "guess", "text": "x"}], "gap": "open"}):
            with self.assertRaises(ValueError):
                validate(bad, set(), set())

    def test_replies_are_read_past_think_blocks_and_fences(self):
        self.assertEqual(parse_json('<think>hm</think>```json\n{"gap": "open"}\n```'), {"gap": "open"})
        self.assertEqual(pollex_slugs("*Kape.1"), ["kape1"])
        self.assertEqual(pollex_slugs("pulaka"), ["pulaka", "pulaka1"])


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = InquiryStore(Path(self.tmp.name) / "inquiries")
        self.ref = build_paper_audit(self.store, PACKAGE)["inquiry"]["inquiry_id"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_27_gaps_are_the_targets(self):
        found = targets(build_view(self.store, self.ref, True))
        self.assertEqual(len(found), 27)
        self.assertTrue(all(f["audit"]["verdict"] in TARGET_VERDICTS for f in found))

    def test_an_item_run_cites_what_it_found_and_never_the_paper(self):
        view = build_view(self.store, self.ref, True)
        by_label = {f["id"]: f for f in view["findings"]}
        plan = json.dumps({"searches": [{"terms": "Kiribati", "source": "bender2003", "why": "reflexes"},
                                        {"terms": "what does Kiribati do?", "source": "", "why": "too long a query"}],
                           "lookups": [{"database": "pollex", "form": "*pulaka", "meaning": "", "why": "level"}]})
        reason = json.dumps({"steps": [{"kind": "fact", "text": "Bender gives the Kiribati reflex.", "cites": ["G1"]},
                                       {"kind": "fact", "text": "POLLEX has PULAKA at Oceanic.", "cites": ["G3"]},
                                       {"kind": "assumption", "text": "The reflex applies to kabe.", "cites": []}],
                             "gap": "narrowed", "still_needed": "The reflex of *p.", "summary": "Partly bridged."})
        chat = scripted(plan, "not json", reason)
        searched = []

        def search(terms, material_id):
            searched.append((terms, material_id))
            return [{"material_id": "paper", "material_title": "The paper", "snippet_text": "circular"},
                    {"material_id": "mat-bender", "material_title": "Kiribati grammar", "material_authors": "Bender",
                     "page_ref": "page:12", "snippet_text": "k > k; p > b"}]
        result = infer_item(by_label["K10-p05-04"], by_label, chat=chat, search=search, fetcher=FakeFetcher(),
                            held=HELD, excluded={"paper"}, model="qwen3:8b")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["attempts"], 2)  # the unreadable reply was retried once
        self.assertEqual(searched, [("Kiribati", "mat-bender")])  # the question-shaped search was dropped
        self.assertEqual([g["id"] for g in result["gathered"]], ["G1", "G2"])
        self.assertNotIn("circular", json.dumps(result))
        self.assertEqual(result["gathered"][1]["source"], "POLLEX PULAKA")
        self.assertEqual(result["steps"][1]["kind"], "assumption")  # G3 does not exist
        self.assertEqual(result["review"], {"status": "unreviewed"})
        # The model was given our restatement and the audit's notes, never the paper's sentence.
        prompt = json.dumps(chat.calls[0], ensure_ascii=False)
        self.assertIn(by_label["K10-p05-04"]["claim"], prompt)

    def test_the_layer_reaches_each_finding_and_changes_no_evidence(self):
        before = build_view(self.store, self.ref, True)
        result = {"item": "K10-p05-04", "status": "ok", "audit_verdict": "not_checkable", "model": "qwen3:8b",
                  "generated_at": "t", "steps": [{"kind": "assumption", "text": "x", "cites": []}], "gap": "open",
                  "still_needed": "y", "summary": "z", "gathered": [], "searched": [], "validator_notes": [],
                  "review": {"status": "unreviewed"}}
        failed = {"item": "K10-p04-09", "status": "failed", "errors": ["timeout"]}
        attach_ai_inference(self.store, self.ref, {"model": "qwen3:8b", "items": {"K10-p05-04": result,
                                                                                   "K10-p04-09": failed}})
        after = build_view(self.store, self.ref, True)
        self.assertEqual(after["ai_inference"]["items"], ["K10-p05-04"])
        self.assertEqual(after["ai_inference"]["failed"], ["K10-p04-09"])
        self.assertIn("not evidence", after["ai_inference"]["note"])
        findings = {f["id"]: f for f in after["findings"]}
        self.assertEqual(findings["K10-p05-04"]["ai_inference"]["gap"], "open")
        self.assertNotIn("ai_inference", findings["K10-p04-09"])
        for old in before["findings"]:  # evidence, audit verdicts and review states are untouched
            new = findings[old["id"]]
            self.assertEqual((old["evidence"], old.get("audit"), old["review"]), (new["evidence"], new.get("audit"), new["review"]))

    def test_results_for_unknown_items_are_refused(self):
        revision = self.store.get(self.ref)["revision"]
        with self.assertRaises(KeyError):
            attach_ai_inference(self.store, self.ref, {"items": {"K10-nope": {"status": "ok"}}})
        self.assertEqual(self.store.get(self.ref)["revision"], revision)


if __name__ == "__main__":
    unittest.main()
