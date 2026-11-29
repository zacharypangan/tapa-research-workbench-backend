"""Source checks (ACD lookup -> candidates -> comparison -> saved draft -> review) and the consistency scan.

No network: the ACD answers come from a fake fetcher shaped like the live DataTables JSON (checked 26 Nov 2026).
"""
import json
import os
import tempfile
import unittest
import urllib.parse
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry import scan
from app.inquiry.importer import import_findings_bundle
from app.inquiry.sources import (ACD, Fetcher, Glottolog, SourceUnavailable, base_form, compare, compare_language,
                                 form_variants)
from app.inquiry.store import InquiryStore

TOKEN = "t" * 40
OWNER = {"X-Workbench-Admin-Token": TOKEN}
BUNDLE = Path(__file__).resolve().parents[1] / "docs/turmeric/findings/findings_bundle.json"


def acd_row(proto, pk, form, initial, meaning):
    return [proto, f'<a class="Cognateset" href="https://acd.clld.org/cognatesets/{pk}" title="{form}">{form}</a>',
            initial, meaning]


ACD_ROWS = {
    ("form", "kúnij"): [],
    ("form", "kunij"): [acd_row("PMP", 30461, "*kunij", "k", "turmeric: Curcuma longa")],
    ("form", "aŋo"): [acd_row("POC", 32113, "*aŋo", "a", "turmeric: Curcuma longa"),
                      acd_row("POC", 1, "*paŋoda", "p", "hunt for shellfish on the reef")],
    ("meaning", "turmeric"): [acd_row("POC", 32113, "*aŋo", "a", "turmeric: Curcuma longa"),
                              acd_row("PPh", 33429, "*diláw", "d", "turmeric; yellow"),
                              acd_row("PMP", 30461, "*kunij", "k", "turmeric: Curcuma longa"),
                              acd_row("PWMP", 32251, "*tamu₂", "t", "turmeric: Curcuma zedoaria")],
}


class FakeFetcher:
    def __init__(self, down=False):
        self.calls, self.down = [], down

    def get_json(self, url, headers=None):
        if self.down:
            raise SourceUnavailable("acd.clld.org did not answer (URLError)")
        self.calls.append(url)
        if url.startswith("https://glottolog.org/"):
            return GlottologFetcher().get_json(url, headers)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        key = ("form", q["sSearch_1"]) if "sSearch_1" in q else ("meaning", q["sSearch_3"])
        return {"aaData": ACD_ROWS.get(key, []), "sEcho": "1"}, "2026-11-26T09:00:00+00:00", False


class ComparisonTests(unittest.TestCase):
    def test_forms_and_variants(self):
        self.assertEqual(base_form("*tamu₂"), "tamu")
        self.assertEqual(base_form("(*kape)"), "kape")
        self.assertEqual(form_variants("*(y)aŋo"), ["yaŋo", "aŋo"])
        self.assertEqual(form_variants("*deŋ(w)a"), ["deŋwa", "deŋa"])
        self.assertEqual(form_variants("-"), [])

    def test_accent_level_and_homonym(self):
        kunij = {"form": "*kunij", "protolanguage": "PMP", "protolanguage_name": "Proto-Malayo-Polynesian",
                 "meaning": "turmeric: Curcuma longa"}
        c = compare({"form": "*kúnij", "protolanguage": "Proto-Malayo-Polynesian (questioned)", "meaning": "turmeric"},
                    kunij, "ACD")
        self.assertEqual((c["form"], c["level"], c["meaning"], c["verdict"]),
                         ("same_except_marks", "same", "same", "supports"))
        c = compare({"form": "*kúnij", "protolanguage": "Proto-Extra-Formosan", "meaning": "turmeric"}, kunij, "ACD")
        self.assertEqual((c["level"], c["verdict"]), ("different", "differs"))
        self.assertIn("Proto-Extra-Formosan", c["detail"])
        semen = {"form": "*biRaq₂", "protolanguage": "PAN", "protolanguage_name": "Proto-Austronesian",
                 "meaning": "semen, smegma"}
        c = compare({"form": "*biRaq", "protolanguage": "Proto-Austronesian", "meaning": "Alocasia"}, semen, "ACD")
        self.assertEqual((c["form"], c["meaning"], c["verdict"]), ("same", "different", "differs"))
        self.assertIn("homonym", c["detail"])


class AcdLookupTests(unittest.TestCase):
    def test_lookup_keeps_exact_or_same_meaning_hits(self):
        out = ACD().lookup({"form": "*(y)aŋo", "protolanguage": "Proto-Oceanic", "meaning": "turmeric"}, FakeFetcher())
        self.assertEqual(out["query"], {"form": "aŋo", "meaning": "turmeric"})
        forms = [c["form"] for c in out["candidates"]]
        self.assertEqual(forms[0], "*aŋo")
        self.assertNotIn("*paŋoda", forms)        # substring hit with another meaning is dropped
        top = out["candidates"][0]
        self.assertEqual((top["source_id"], top["comparison"]["verdict"]), ("acd:32113", "supports"))
        self.assertEqual(sorted(top["matched_by"]), ["form", "meaning"])
        self.assertEqual(len(out["requests"]), 2)

    def test_lookup_needs_a_term(self):
        with self.assertRaises(ValueError):
            ACD().lookup({"form": "-"}, FakeFetcher())

    def test_fetcher_serves_from_cache_with_its_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Fetcher(Path(tmp))
            url = "https://acd.clld.org/cognatesets?sSearch_1=kunij"
            stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            f._cache_path(url).write_text(json.dumps({"url": url, "fetched_at": stamp, "data": {"aaData": []}}))
            self.assertEqual(f.get_json(url), ({"aaData": []}, stamp, True))


class SourceCheckApiTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.tmp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.store = InquiryStore(Path(self.tmp))
        self.fetcher = FakeFetcher()
        self.stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
        self.stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
        self.stack.enter_context(patch.object(inquiries, "get_fetcher", side_effect=lambda: self.fetcher))
        app = FastAPI()
        app.include_router(inquiries.router, prefix="/api/v1")
        self.client = self.stack.enter_context(TestClient(app))
        r = self.client.post("/api/v1/inquiries", headers=OWNER,
                             json={"label": "demo", "title": "Demo", "type": "question", "question": "Q?"})
        self.assertEqual(r.status_code, 201, r.text)
        for label, fields in (("P1", {"form": "*kúnij", "protolanguage": "Proto-Malayo-Polynesian", "meaning": "turmeric"}),
                              ("P2", {"form": "*(y)aŋo", "protolanguage": "Proto-Oceanic", "meaning": "turmeric"})):
            r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                                 json={"label": label, "type": "reconstruction", "fields": fields})
            self.assertEqual(r.status_code, 201, r.text)
        r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                             json={"label": "F1", "type": "form", "fields": {"language": "Malay", "form": "kunyit"}})
        self.assertEqual(r.status_code, 201, r.text)

    def tearDown(self):
        self.stack.close()

    def url(self, path):
        return f"/api/v1/inquiries/demo/{path}"

    def test_adapters_are_listed(self):
        r = self.client.get("/api/v1/inquiries/source-adapters")
        self.assertEqual([a["id"] for a in r.json()], ["acd", "glottolog"])
        self.assertEqual([f["key"] for f in r.json()[0]["query_fields"]], ["form", "meaning"])
        self.assertEqual([f["key"] for f in r.json()[1]["query_fields"]], ["name"])

    def test_lookup_save_review_path(self):
        queue = self.client.get(self.url("source-checks/queue"), headers=OWNER).json()
        self.assertEqual([q["label"] for q in queue], ["P1", "P2"])          # forms are not ACD's to check
        self.assertEqual(self.client.post(self.url("source-checks/lookup"), json={"record": "P1"}).status_code, 403)
        r = self.client.post(self.url("source-checks/lookup"), headers=OWNER, json={"record": "P1"})
        self.assertEqual(r.status_code, 200, r.text)
        hit = r.json()["candidates"][0]
        self.assertEqual((hit["form"], hit["comparison"]["form"], hit["comparison"]["verdict"]),
                         ("*kunij", "same_except_marks", "supports"))
        revision = self.store.get("demo")["revision"]
        self.assertEqual(self.store.items("demo", "source_checks"), {})       # a lookup saves nothing
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "adapter": "acd", "candidate_id": "acd:30461"})
        self.assertEqual(r.status_code, 201, r.text)
        sc = r.json()
        self.assertEqual(sc["label"], "SC-P1-1")
        self.assertEqual(sc["source"]["url"], "https://acd.clld.org/cognatesets/30461")
        self.assertEqual(sc["source"]["accessed_at"], "2026-11-26T09:00:00+00:00")
        self.assertEqual((sc["found_value"], sc["verdict"], sc["review"]["status"]), ("PMP *kunij", "supports", "draft"))
        self.assertEqual(self.store.get("demo")["revision"], revision + 1)
        record = self.store.items("demo", "records")[sc["record_id"]]
        self.assertEqual(record["review"]["status"], "draft")                 # the record itself is untouched
        r = self.client.post(self.url("review"), headers=OWNER,
                             json={"items": [{"collection": "source_checks", "target": "SC-P1-1",
                                              "status": "owner_reviewed"}]})
        self.assertEqual(r.status_code, 200, r.text)
        queue = self.client.get(self.url("source-checks/queue"), headers=OWNER).json()
        self.assertEqual(queue[0]["label"], "P2")                              # unchecked first
        self.assertEqual(queue[1]["last_check"]["review"]["status"], "owner_reviewed")
        gaps = self.client.get(self.url("gaps"), headers=OWNER).json()
        self.assertEqual(gaps["source_checks_by_verdict"], {"supports": 1})
        self.assertEqual(gaps["records_awaiting_source_check"], 1)

    def test_researcher_can_override_and_record_not_found(self):
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "adapter": "acd", "candidate_id": "acd:30461", "verdict": "differs",
                                   "note": "PEF in KR2007 fn. 2"})
        self.assertEqual((r.json()["verdict"], r.json()["proposed_verdict"]), ("differs", "supports"))
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "adapter": "acd", "query": {"form": "kúnij", "meaning": ""}})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual((r.json()["label"], r.json()["verdict"], r.json()["found_value"]), ("SC-P1-2", "not_found", ""))
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "adapter": "acd", "candidate_id": "acd:99999"})
        self.assertEqual(r.status_code, 422)

    def test_glottolog_check_on_a_language_record(self):
        r = self.client.post("/api/v1/inquiries/demo/records", headers=OWNER,
                             json={"label": "L1", "type": "language_ref",
                                   "fields": {"name": "Ulithi", "matched": "Ulithian", "lat": "9.9667", "lon": "139.6667"}})
        self.assertEqual(r.status_code, 201, r.text)
        queue = self.client.get(self.url("source-checks/queue"), headers=OWNER).json()
        self.assertEqual({q["label"]: q["adapters"] for q in queue}, {"L1": ["glottolog"], "P1": ["acd"], "P2": ["acd"]})
        r = self.client.post(self.url("source-checks/lookup"), headers=OWNER, json={"record": "L1"})
        self.assertEqual(r.status_code, 422)                                  # the default database is the ACD
        r = self.client.post(self.url("source-checks/lookup"), headers=OWNER, json={"record": "L1", "adapter": "glottolog"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["query"], {"name": "Ulithian"})
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "L1", "adapter": "glottolog", "candidate_id": "glottolog:ulit1238"})
        self.assertEqual(r.status_code, 201, r.text)
        sc = r.json()
        self.assertEqual((sc["label"], sc["found_value"], sc["verdict"], sc["review"]["status"]),
                         ("SC-L1-1", "Ulithian [ulit1238]", "supports", "draft"))
        self.assertEqual((sc["source"]["name"], sc["source"]["url"], sc["source"]["license"]),
                         ("Glottolog (Glottolog)", "https://glottolog.org/resource/languoid/id/ulit1238", "CC BY 4.0"))

    def test_wrong_record_type_and_unavailable_database(self):
        r = self.client.post(self.url("source-checks/lookup"), headers=OWNER, json={"record": "F1"})
        self.assertEqual(r.status_code, 422)
        self.fetcher = FakeFetcher(down=True)
        r = self.client.post(self.url("source-checks/lookup"), headers=OWNER, json={"record": "P1"})
        self.assertEqual(r.status_code, 503)
        self.assertIn("by hand", r.json()["detail"])
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "source": {"kind": "cited_reference", "name": "Blust 1980"}})
        self.assertEqual(r.status_code, 422)                                  # a manual check needs a verdict
        r = self.client.post(self.url("source-checks"), headers=OWNER,
                             json={"record": "P1", "verdict": "supports", "found_value": "*kunij",
                                   "source": {"kind": "cited_reference", "name": "Blust 1980", "url": "https://example.org/b"}})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual((r.json()["method"], r.json()["source"]["name"]), ("manual", "Blust 1980"))


def glotto_row(code, name, family, lat, lon):
    return [code, f'<span class="level-language"><a class="Language" href="https://glottolog.org/resource/languoid/id/{code}" title="{name}">{name}</a></span>',
            f'<span class="level-family"><a class="Language" href="https://glottolog.org/resource/languoid/id/aust1307" title="{family}">{family}</a></span>',
            "", "Papunesia", 0, lat, lon]


GLOTTOLOG_ROWS = {   # shaped like the live /glottolog/language DataTables JSON (checked 30 Nov 2026)
    "Ulithian": [glotto_row("ulit1238", "Ulithian", "Austronesian", "10.02", "139.79")],
    "Rote": [glotto_row("iyoj1235", "Riverine Chorote", "Mataguayan", "-22.19", "-63.24")],
    "Woleaian": [glotto_row("wole1240", "Woleaian", "Austronesian", "7.37", "143.91"),
                 glotto_row("", "a row without a code", "Austronesian", "", "")],
}


class GlottologFetcher:
    def __init__(self):
        self.calls = []

    def get_json(self, url, headers=None):
        self.calls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        return {"aaData": GLOTTOLOG_ROWS.get(q["sSearch_1"], []), "sEcho": "1"}, "2026-11-30T02:00:00+00:00", False


class GlottologTests(unittest.TestCase):
    def test_query_uses_the_matched_language_without_dialect_note(self):
        self.assertEqual(Glottolog().default_query({"name": "Fais", "matched": "Ulithian (Fais dialect)"}), {"name": "Ulithian"})
        self.assertEqual(Glottolog().default_query({"name": "Yap"}), {"name": "Yap"})

    def test_name_and_distance(self):
        rec = {"name": "Ulithi", "matched": "Ulithian", "lat": "9.9667", "lon": "139.6667"}
        r = Glottolog().lookup(rec, GlottologFetcher())
        hit = r["candidates"][0]
        self.assertEqual((hit["glottocode"], hit["found_value"], hit["url"]),
                         ("ulit1238", "Ulithian [ulit1238]", "https://glottolog.org/resource/languoid/id/ulit1238"))
        self.assertEqual((hit["comparison"]["name"], hit["comparison"]["location"], hit["comparison"]["verdict"]),
                         ("same", "near", "supports"))
        r = Glottolog().lookup({"name": "Roti", "matched": "Rote", "lat": "-10.7", "lon": "123.1"}, GlottologFetcher())
        c = r["candidates"][0]["comparison"]          # a substring hit far away is listed but does not support
        self.assertEqual((c["name"], c["location"], c["verdict"]), ("partial", "far", "differs"))
        self.assertIn("km", c["detail"])

    def test_rows_without_a_glottocode_are_dropped_and_coordinates_optional(self):
        r = Glottolog().lookup({"name": "Woleai", "matched": "Woleaian"}, GlottologFetcher())
        self.assertEqual([c["glottocode"] for c in r["candidates"]], ["wole1240"])
        self.assertEqual(r["candidates"][0]["comparison"]["location"], "not_stated")
        with self.assertRaises(ValueError):
            Glottolog().lookup({"name": ""}, GlottologFetcher())

    def test_compare_language_without_points(self):
        c = compare_language({"name": "Yap", "matched": "Yapese"}, {"name": "Yapese", "glottocode": "yape1248"})
        self.assertEqual((c["name"], c["distance_km"], c["verdict"]), ("same", None, "supports"))


class ConsistencyScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = InquiryStore(Path(cls.tmp.name))
        import_findings_bundle(store, BUNDLE, label="turmeric", title="t", question="q", scope="",
                               visibility="public", actor="test")
        cls.records = list(store.items("turmeric", "records").values())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_options_list_documents_and_papers(self):
        docs = scan.options(self.records)["form"]["documents"]
        self.assertEqual((docs["K2010"], docs["K2010 Table 5"], docs["KR2007"]), (106, 61, 133))
        self.assertTrue(scan.in_doc("K2010 T1", "K2010") and not scan.in_doc("K2010x", "K2010"))

    def test_k2010_against_kr2007_by_language(self):
        out = scan.scan(self.records, "form", "K2010", "KR2007", ["language"], ["form"])
        self.assertEqual(out["counts"]["matched_keys"], 8)
        tongan = next(d for d in out["differing"] if d["key"] == "Tongan")
        self.assertEqual((tongan["value_a"], tongan["value_b"]), ("kape; via", "tamutamu"))
        self.assertIn("KR2007 text, p. 351", tongan["where_b"])
        with self.assertRaises(ValueError):
            scan.scan(self.records, "form", "K2010", "K2010", ["language"], ["form"])

    def test_same_values_are_not_listed(self):
        recs = [{"type": "form", "label": f"{d}-{i}", "fields": {"language": "L", "form": f},
                 "provenance": {"anchor": {"document_label": d}}}
                for i, (d, f) in enumerate([("A", "x"), ("B", "X"), ("A", "y"), ("B", "y ")])]
        out = scan.scan(recs, "form", "A", "B", ["language"], ["form"])
        self.assertEqual((out["counts"]["same"], out["differing"]), (1, []))


if __name__ == "__main__":
    unittest.main()
