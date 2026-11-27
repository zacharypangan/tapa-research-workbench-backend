"""A release exported as a CLDF Wordlist keeps its provenance, resolves every reference and is reproducible."""
import csv
import io
import json
import os
import re
import tempfile
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import inquiries
from app.inquiry.cldf import NOT_COGNATE, bib_key, build_tables, dataset_zip, load_reference
from app.inquiry.exploration import build_turmeric_exploration
from app.inquiry.importer import import_findings_bundle
from app.inquiry.integration import build_integrated
from app.inquiry.release import build_view
from app.inquiry.store import InquiryStore
from app.inquiry.view_extras import add_exploration_fields

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "turmeric" / "findings" / "findings_bundle.json"
TOKEN = "t" * 40
ID = re.compile(r"^[a-zA-Z0-9_\-]+$")


def release(store, ref):
    view = add_exploration_fields(build_view(store, ref, True), store, ref, True)
    store.save_release(ref, view, "test", True)
    return store.release_view(ref, "latest")


class CldfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        cls.store = InquiryStore(Path(cls.stack.enter_context(tempfile.TemporaryDirectory())))
        import_findings_bundle(cls.store, BUNDLE, label="turmeric-findings", title="Rep", question="Q")
        build_turmeric_exploration(cls.store, BUNDLE)
        with cls.store.transaction("turmeric-exploration", "test") as tx:
            row = tx.resolve("records", "form:T5-14")
            tx.add("records", {"label": "EXP-READ-T", "type": "fact", "fields": {"text": "Reads otherwise."}})
            tx.add("source_checks", {"label": "EXP-SRC-T-T5-14", "record_id": row, "record_label": "T5-14", "verdict": "differs",
                                     "method": "manual", "source_reading_label": "EXP-READ-T", "detail": "d",
                                     "source": {"kind": "cited_reference", "name": "Quackenbush 1968, From Sonsorol to Truk"}})
        build_integrated(cls.store, "turmeric-findings", "turmeric-exploration", visibility="public")
        cls.snap = release(cls.store, "turmeric-integrated")
        release(cls.store, "turmeric-findings")  # private
        cls.built = build_tables(cls.snap)

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def test_every_reference_resolves(self):
        t = self.built["tables"]
        ids = {name: {r["ID"] for r in rows} for name, rows in t.items()}
        for name, rows in t.items():
            self.assertEqual(len(ids[name]), len(rows), f"duplicate ids in {name}")
            self.assertTrue(all(ID.match(r["ID"]) for r in rows), name)
        for f in t["forms.csv"]:
            self.assertIn(f["Language_ID"], ids["languages.csv"])
            self.assertIn(f["Parameter_ID"], ids["parameters.csv"])
            self.assertTrue(f["Form"])
            self.assertTrue(f["Document"], f"{f['ID']} has no document")
        for c in t["cognates.csv"]:
            self.assertIn(c["Form_ID"], ids["forms.csv"])
            self.assertIn(c["Cognateset_ID"], ids["cognatesets.csv"])
        for link in t["finding_forms.csv"]:
            self.assertIn(link["Finding_ID"], ids["findings.csv"])
            self.assertIn(link["Form_ID"], ids["forms.csv"])
        keys = set(re.findall(r"@\w+\{([^,]+),", self.built["bib"]))
        for name in ("forms.csv", "cognates.csv", "cognatesets.csv", "source_readings.csv"):
            for row in t[name]:
                for ref in row.get("Source", []):
                    self.assertIn(ref.split("[")[0], keys, f"{name} {row['ID']}")

    def test_content_keeps_the_documents_judgements_and_provenance(self):
        t = self.built["tables"]
        forms = {f["ID"]: f for f in t["forms.csv"]}
        self.assertEqual(forms["T5-14"]["Source"], ["Kikusawa2010[13]", "Quackenbush1968"])
        self.assertEqual(forms["T5-14"]["Source_Readings"], ["EXP-SRC-T-T5-14"])
        self.assertIn("TM4", forms["T5-14"]["Findings"])
        self.assertNotIn("EXP-H4A", forms["T5-14"]["Findings"])  # candidates only compare
        excluded = {f["ID"] for f in t["forms.csv"] if f["Document_Status"] in NOT_COGNATE}
        self.assertTrue(excluded)
        self.assertFalse(excluded & {c["Form_ID"] for c in t["cognates.csv"]})
        reading = next(r for r in t["source_readings.csv"] if r["ID"] == "EXP-SRC-T-T5-14")
        self.assertEqual((reading["Verdict"], reading["Source"]), ("differs", ["Quackenbush1968"]))
        langs = {lang["ID"]: lang for lang in t["languages.csv"]}
        self.assertEqual(langs["tm-sonsorol"]["Glottocode"], "sons1243")
        self.assertEqual(langs["proto-oceanic"]["Is_Proto"], "true")
        q1 = next(f for f in t["findings.csv"] if f["ID"] == "EXP-Q1")
        self.assertEqual((q1["Kind"], q1["Taken_From"]), ("sub_question", ["TM5", "TM7", "KU8", "KU11"]))

    def test_zip_is_reproducible_valid_csv_and_records_its_inputs(self):
        data = dataset_zip(self.snap)
        self.assertEqual(data, dataset_zip(self.snap))
        zf = zipfile.ZipFile(io.BytesIO(data))
        folder = f"turmeric-integrated-{self.snap['release']['release_id']}-cldf/"
        meta = json.loads(zf.read(folder + "cldf/Wordlist-metadata.json"))
        self.assertTrue(meta["dc:conformsTo"].endswith("#Wordlist"))
        derived = json.dumps(meta["prov:wasDerivedFrom"])
        self.assertIn(self.snap["release"]["digest"], derived)
        self.assertIn("turmeric-exploration", derived)
        self.assertIn("sha256:", derived)
        for table in meta["tables"]:
            text = zf.read(folder + "cldf/" + table["url"]).decode("utf-8")
            header = next(csv.reader(io.StringIO(text)))
            self.assertEqual(header, [c["name"] for c in table["tableSchema"]["columns"]])
            self.assertNotIn(",None,", text)
        self.assertIn(self.snap["release"]["release_id"], zf.read(folder + "README.md").decode())

    def test_route_serves_public_releases_and_hides_private_ones(self):
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {"MODEL_GATEWAY_TOKEN": TOKEN}))
            stack.enter_context(patch.object(inquiries, "get_store", return_value=self.store))
            app = FastAPI()
            app.include_router(inquiries.router, prefix="/api/v1")
            client = stack.enter_context(TestClient(app))
            r = client.get("/api/v1/inquiries/turmeric-integrated/releases/latest/cldf")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.headers["content-type"], "application/zip")
            self.assertIn("cldf.zip", r.headers["content-disposition"])
            self.assertEqual(r.content, dataset_zip(self.snap))
            self.assertEqual(client.get("/api/v1/inquiries/turmeric-findings/releases/latest/cldf").status_code, 404)
            ok = client.get("/api/v1/inquiries/turmeric-findings/releases/latest/cldf", headers={"X-Workbench-Admin-Token": TOKEN})
            self.assertEqual(ok.status_code, 200)

    def test_keys_follow_the_table5_bibliography(self):
        self.assertEqual(bib_key("Tryon and Hackman 1983"), "TryonHackman1983")
        self.assertEqual(bib_key("Müller 1917"), "Mueller1917")
        self.assertEqual(bib_key("Harrison and Adbert 1977"), "HarrisonAlbert1977")
        self.assertEqual(bib_key("Sohn and Tawerilmang 1976 Woleaian-English Dictionary"), "SohnTawerilmang1976")
        self.assertEqual(load_reference({}, ())["languages"], {})


if __name__ == "__main__":
    unittest.main()
