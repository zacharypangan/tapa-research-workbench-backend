"""Catalog export of a turmeric edition; synthetic data only, no server or network."""

import contextlib
import csv
import io
import json
import os
import random
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from app.repository.turmeric_pilot.export import build_catalog_dataset
from app.repository.turmeric_pilot.gis import build_layers
from scripts import export_turmeric_catalog as script

POINT = {"geometry": {"type": "Point", "coordinates": [150.1, 7.2]}, "precision": "island",
         "source": "Synthetic gazetteer", "reviewed_by": "fixture"}
POLYGON = {"geometry": {"type": "Polygon", "coordinates": [[[160.0, 5.0], [162.0, 5.0], [162.0, 7.0], [160.0, 7.0],
                                                              [160.0, 5.0]]]},
           "precision": "language_point", "source": "Synthetic gazetteer", "reviewed_by": "fixture"}
ROUTE = {"geometry": {"type": "LineString", "coordinates": [[150.1, 7.2], [160.0, 6.0]]},
         "precision": "documented_route", "source": "Synthetic route", "reviewed_by": "fixture"}
UNCHECKED = {"status": "not_checked", "reference": None, "checked_by": None, "locator": None, "note": None}
CONFIRMED = {"status": "confirmed", "reference": "survey-1999", "checked_by": "fixture", "locator": "p. 7", "note": None}
HEADERS = {
    "languages.csv": "ID,Name,Glottocode,Glottolog_Name,ISO639P3code,Macroarea,Latitude,Longitude,Family,SubGroup,"
                     "Place_ID,Place_Kind,Island_Type,Geometry_Precision,Geometry_Basis,Language_Variety",
    "parameters.csv": "ID,Name,Concepticon_ID,Concepticon_Gloss,Comment",
    "forms.csv": "ID,Local_ID,Language_ID,Parameter_ID,Value,Form,Segments,Comment,Source,Cognacy,Loan,"
                 "Etymological_Set,Verification_Status,Start_Year,End_Year,Citation_Evidence_ID,Citation_Title",
    "cognates.csv": "ID,Form_ID,Form,Cognateset_ID,Doubt,Cognate_Detection_Method,Source,Alignment,Alignment_Method,"
                    "Alignment_Source,Segment_Slice,Comment",
    "cognatesets.csv": "ID,Description,Source,Comment",
    "reconstructions.csv": "ID,Proto_Language,Form,Gloss,Cognateset_ID,Source"}
ARCH_HEADER = ("ID,Name,Latitude,Longitude,Description,Media_URL,Date,Kind,Place_IDs,Start_Year,End_Year,Source,"
               "Verification_Status")


def place(key, name, location, **fields):
    return {"key": key, "name": name, "kind": "island", "island_type": "atoll", "island_type_source": "Survey 1999",
            "location": location, "match_status": "reviewed", "reviewed_by": "fixture", "glottocode": None,
            "geonames_id": None, **fields}


PLACES = [place("example-island", "Example Island", POINT, glottocode="exam1234"),
          place("area-one", "Area One", POLYGON, kind="language_area"),
          place("other-atoll", "Other Atoll", POINT)]


def record(identifier, form, place_id, **fields):
    return {"id": identifier, "place_id": place_id, "location": None, "gis_cleared": True, "original_form": form,
            "language_variety": None, "sense_class": "plant", "english_gloss": None, "reported_place": None,
            "cited_references": ["survey-1999"], "verification": CONFIRMED, "etymological_set": "set-a",
            "date": {"start_year": 1997, "end_year": 1998},
            "evidence": {"id": "ev-" + identifier, "run_id": "run-1", "title": "Synthetic survey",
                         "source_version_id": "v1", "locator": {"kind": "page", "page": "7"}, "source_locator": None},
            **fields}


def context(identifier, kind, **fields):
    return {"id": identifier, "kind": kind, "label": f"{kind} {identifier}", "place_ids": ["example-island"],
            "gis_cleared": True, "location": None, "cited_references": [], "verification": UNCHECKED, "date": None,
            "evidence": {"id": "ev-" + identifier, "run_id": "run-1", "title": "Synthetic context",
                         "source_version_id": "v1", "locator": {"kind": "page", "page": "2"}, "source_locator": None},
            **fields}


def attestations():
    return [record("attestations-1", "sano", "example-island", english_gloss="plant, fresh", date=None),
            record("attestations-2", "sanu", "example-island", language_variety="North Dialect!", etymological_set=None,
                   sense_class="processed_product", verification=UNCHECKED),
            record("attestations-3", "sana", "area-one", etymological_set="set-b"),
            record("attestations-4", "sane", None, place_ids=["example-island", "other-atoll"], location=POINT)]


def contexts():
    return [context("cultivation-1", "cultivation"),
            context("trade-1", "trade", place_ids=["example-island"], location=ROUTE, route_documented=True,
                    origin_place_ids=["example-island"], destination_place_ids=["other-atoll"]),
            context("trade-2", "trade", place_ids=["other-atoll"], origin_place_ids=["other-atoll"],
                    destination_place_ids=["example-island"], date={"start_year": 1990, "end_year": 1990})]


EDITION = {
    "edition_id": "ab" * 16, "graph_sha256": "c" * 64, "contract_version": "turmeric-pilot/2", "synthetic": False,
    "sets": [{"key": "set-a", "label": "Set A", "assigned_by": "Synthetic study, table 1", "note": "Invented"},
             {"key": "set-b", "label": "Set B", "assigned_by": "Synthetic study, table 1", "note": None},
             {"key": "set-c", "label": "Set C", "assigned_by": "Synthetic study, table 2"}],
    "references": [{"key": "survey-1999", "citation": "Survey {1999}, Example Press"},
                   {"key": "notes-2001", "citation": "Notes 2001"}],
    "places": PLACES,
    "reconstructions": [{"id": "reconstructions-1", "original_form": "*sanu", "proto_language": "Proto-Example",
                         "gloss": "turmeric", "etymological_set": "set-a", "cited_references": ["survey-1999"]}]}


def make_layers(synthetic=False, records=None):
    _, files = build_layers(records or attestations(), contexts(), places=PLACES, root_url="/gis/",
                            edition_id=EDITION["edition_id"], graph_sha256="c" * 64, baseline=None, synthetic=synthetic)
    return {name: json.loads(files[name + ".geojson"]) for name in
            ("attestations", "cultivation", "trade", "archaeology")}


def table(files, path):
    return list(csv.DictReader(io.StringIO(files[path].decode("utf-8"))))


BASE, CONTEXT = "spoken_language/turmeric_abababababab/", "archaeology/turmeric_abababababab_context/"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.layers = make_layers()
        self.files = build_catalog_dataset(EDITION, self.layers)

    def test_paths_and_headers(self):
        self.assertEqual(sorted(self.files), sorted(
            [BASE + name for name in (*HEADERS, "sources.bib", "Wordlist-metadata.json")]
            + [CONTEXT + "archaeology.csv", "export-manifest.json"]))
        for name, header in HEADERS.items():
            self.assertEqual(self.files[BASE + name].decode().split("\n")[0], header)
            self.assertNotIn(b"\r", self.files[BASE + name])
        self.assertEqual(self.files[CONTEXT + "archaeology.csv"].decode().split("\n")[0], ARCH_HEADER)

    def test_languages_points_polygons_and_varieties(self):
        rows = {r["ID"]: r for r in table(self.files, BASE + "languages.csv")}
        self.assertEqual(sorted(rows), ["area-one", "example-island", "example-island--north-dialect"])
        point = rows["example-island"]
        self.assertEqual((point["Latitude"], point["Longitude"], point["Name"], point["Glottocode"]),
                         ("7.2", "150.1", "Example Island", "exam1234"))
        self.assertEqual((point["Place_Kind"], point["Island_Type"], point["Geometry_Basis"], point["Language_Variety"]),
                         ("island", "atoll", "place", ""))
        # mean of the four distinct vertices: longitude 161, latitude 6
        self.assertEqual((rows["area-one"]["Latitude"], rows["area-one"]["Longitude"]), ("6.0", "161.0"))
        self.assertEqual(rows["area-one"]["Geometry_Precision"], "language_point")
        variety = rows["example-island--north-dialect"]
        self.assertEqual((variety["Name"], variety["Language_Variety"], variety["Place_ID"]),
                         ("Example Island", "North Dialect!", "example-island"))
        self.assertEqual((variety["Macroarea"], variety["Family"]), ("", ""))

    def test_undeclared_place_uses_feature_label(self):
        edition = {**EDITION, "places": []}
        rows = table(build_catalog_dataset(edition, self.layers), BASE + "languages.csv")
        row = next(r for r in rows if r["ID"] == "example-island")
        self.assertEqual((row["Name"], row["Glottocode"]), ("example-island", ""))
        manifest = json.loads(build_catalog_dataset(edition, self.layers)["export-manifest.json"])
        self.assertIn("rows", manifest)

    def test_feature_without_one_place_is_skipped(self):
        manifest = json.loads(self.files["export-manifest.json"])
        self.assertEqual(manifest["skipped"]["attestations_without_single_place"], 1)
        self.assertTrue(any("attestations-4" in w and "2 places" in w for w in manifest["warnings"]))
        self.assertNotIn("attestations-4", [r["ID"] for r in table(self.files, BASE + "forms.csv")])

    def test_forms_join_to_their_own_reviewed_points_and_geometry_basis(self):
        precise_point = {"type": "Point", "coordinates": [150.1000001, 7.2]}
        layers = make_layers(records=attestations() + [
            record("attestations-5", "sani", "example-island", location=POINT),
            record("attestations-6", "sanu", "example-island", location={**POINT, "precision": "language_point"}),
            record("attestations-7", "sanu", "example-island", location={**POINT, "geometry": precise_point}),
            record("attestations-8", "sano", "example-island", location=POINT),
        ])
        files = build_catalog_dataset(EDITION, layers)
        languages = {row["ID"]: row for row in table(files, BASE + "languages.csv")}
        forms = {row["ID"]: row["Language_ID"] for row in table(files, BASE + "forms.csv")}
        expected = {
            "attestations-1": ("150.1", "place", "island"),
            "attestations-5": ("150.1", "record", "island"),
            "attestations-6": ("150.1", "record", "language_point"),
            "attestations-7": ("150.1000001", "record", "island"),
        }
        self.assertEqual(len({forms[form_id] for form_id in expected}), 4)
        for form_id, geometry in expected.items():
            row = languages[forms[form_id]]
            self.assertEqual((row["Longitude"], row["Geometry_Basis"], row["Geometry_Precision"]), geometry)
            self.assertEqual((row["Latitude"], row["Place_ID"]), ("7.2", "example-island"))
        self.assertEqual(forms["attestations-8"], forms["attestations-5"])
        self.assertEqual(forms["attestations-2"], "example-island--north-dialect")
        self.assertIn("Language example-island: preserved 4 distinct reviewed locations",
                      json.loads(files["export-manifest.json"])["warnings"])
        layers["attestations"]["features"].reverse()
        self.assertEqual(build_catalog_dataset(EDITION, layers), files)

    def test_parameters_default_and_override(self):
        rows = {r["ID"]: r for r in table(self.files, BASE + "parameters.csv")}
        self.assertEqual(sorted(rows), ["plant", "processed_product"])
        self.assertEqual((rows["plant"]["Name"], rows["plant"]["Concepticon_Gloss"], rows["plant"]["Concepticon_ID"],
                          rows["plant"]["Comment"]),
                         ("turmeric (plant)", "TURMERIC (PLANT)", "", "Local label; not a Concepticon concept set."))
        files = build_catalog_dataset(EDITION, self.layers, parameter_labels={"plant": "Curcuma plant"})
        rows = {r["ID"]: r for r in table(files, BASE + "parameters.csv")}
        self.assertEqual((rows["plant"]["Name"], rows["plant"]["Concepticon_Gloss"]), ("Curcuma plant", "CURCUMA PLANT"))
        self.assertEqual(rows["processed_product"]["Name"], "turmeric (processed product)")

    def test_forms_carry_set_verification_and_citation(self):
        forms = {r["ID"]: r for r in table(self.files, BASE + "forms.csv")}
        self.assertEqual(sorted(forms), ["attestations-1", "attestations-2", "attestations-3"])
        one = forms["attestations-1"]
        self.assertEqual((one["Value"], one["Form"], one["Comment"], one["Source"], one["Cognacy"],
                          one["Etymological_Set"], one["Verification_Status"], one["Language_ID"],
                          one["Parameter_ID"]),
                         ("sano", "sano", "plant, fresh", "survey-1999", "set-a", "set-a", "confirmed",
                          "example-island", "plant"))
        self.assertEqual((one["Citation_Evidence_ID"], one["Citation_Title"], one["Start_Year"]),
                         ("ev-attestations-1", "Synthetic survey", ""))
        two = forms["attestations-2"]
        self.assertEqual((two["Etymological_Set"], two["Verification_Status"], two["Language_ID"], two["Start_Year"]),
                         ("", "not_checked", "example-island--north-dialect", "1997"))

    def test_cognates_and_cognatesets(self):
        cognates = table(self.files, BASE + "cognates.csv")
        self.assertEqual([(r["ID"], r["Form_ID"], r["Cognateset_ID"]) for r in cognates],
                         [("attestations-1-set-a", "attestations-1", "set-a"),
                          ("attestations-3-set-b", "attestations-3", "set-b")])
        self.assertEqual((cognates[0]["Doubt"], cognates[0]["Cognate_Detection_Method"], cognates[0]["Comment"]),
                         ("false", "expert", "Set assigned by: Synthetic study, table 1"))
        sets = {r["ID"]: r for r in table(self.files, BASE + "cognatesets.csv")}
        self.assertEqual(sorted(sets), ["set-a", "set-b", "set-c"])
        self.assertEqual((sets["set-a"]["Description"], sets["set-a"]["Comment"]),
                         ("Set A", "Synthetic study, table 1; Invented"))
        self.assertEqual(sets["set-b"]["Comment"], "Synthetic study, table 1")

    def test_reconstructions_are_separate(self):
        [row] = table(self.files, BASE + "reconstructions.csv")
        self.assertEqual((row["ID"], row["Proto_Language"], row["Form"], row["Cognateset_ID"], row["Source"]),
                         ("reconstructions-1", "Proto-Example", "*sanu", "set-a", "survey-1999"))
        self.assertNotIn(b"*sanu", self.files[BASE + "forms.csv"])
        self.assertNotIn("reconstructions-1", self.files[BASE + "cognates.csv"].decode())

    def test_archaeology_skips_lines_and_keeps_points(self):
        rows = {r["ID"]: r for r in table(self.files, CONTEXT + "archaeology.csv")}
        self.assertEqual(sorted(rows), ["cultivation-1", "trade-2"])
        self.assertEqual((rows["cultivation-1"]["Latitude"], rows["cultivation-1"]["Longitude"],
                          rows["cultivation-1"]["Kind"], rows["cultivation-1"]["Name"], rows["cultivation-1"]["Date"]),
                         ("7.2", "150.1", "cultivation", "cultivation cultivation-1", ""))
        self.assertEqual((rows["trade-2"]["Date"], rows["trade-2"]["Place_IDs"]), ("1990", "other-atoll"))
        self.assertIn("origin: other-atoll", rows["trade-2"]["Description"])
        self.assertIn("destination: example-island", rows["trade-2"]["Description"])
        manifest = json.loads(self.files["export-manifest.json"])
        self.assertEqual(manifest["skipped"]["trade_lines"], 1)
        self.assertEqual(manifest["rows"][CONTEXT + "archaeology.csv"], 2)

    def test_date_range(self):
        layers = json.loads(json.dumps(self.layers))
        layers["cultivation"]["features"][0]["properties"].update(start_year=1990, end_year=1995)
        rows = table(build_catalog_dataset(EDITION, layers), CONTEXT + "archaeology.csv")
        self.assertEqual(next(r for r in rows if r["ID"] == "cultivation-1")["Date"], "1990–1995")

    def test_sources_bib_escapes_braces(self):
        bib = self.files[BASE + "sources.bib"].decode()
        self.assertIn("@misc{survey-1999,\n  note = {Survey \\{1999\\}, Example Press}\n}", bib)
        self.assertIn("@misc{notes-2001", bib)

    def test_metadata(self):
        meta = json.loads(self.files[BASE + "Wordlist-metadata.json"])
        self.assertEqual(meta["dc:conformsTo"], "http://cldf.clld.org/v1.0/terms.rdf#Wordlist")
        self.assertEqual(meta["dc:source"], "sources.bib")
        self.assertEqual([t["url"] for t in meta["tables"]], list(HEADERS))
        for t in meta["tables"]:
            self.assertEqual([c["name"] for c in t["tableSchema"]["columns"]],
                             HEADERS[t["url"]].split(","))
        forms = {c["name"]: c for c in meta["tables"][2]["tableSchema"]["columns"]}
        self.assertTrue(forms["Language_ID"]["propertyUrl"].endswith("#languageReference"))
        self.assertNotIn("propertyUrl", forms["Etymological_Set"])

    def test_synthetic_and_dataset_names(self):
        synthetic = {**EDITION, "synthetic": True}
        with self.assertRaises(ValueError):
            build_catalog_dataset(synthetic, self.layers)
        files = build_catalog_dataset(synthetic, self.layers, allow_synthetic=True)
        self.assertIn("spoken_language/synthetic_turmeric_abababababab/forms.csv", files)
        self.assertIn("archaeology/synthetic_turmeric_abababababab_context/archaeology.csv", files)
        self.assertTrue(json.loads(files["export-manifest.json"])["synthetic"])
        with self.assertRaises(ValueError):
            build_catalog_dataset(synthetic, self.layers, dataset="plain_name", allow_synthetic=True)
        self.assertIn("spoken_language/synthetic_demo/forms.csv",
                      build_catalog_dataset(synthetic, self.layers, dataset="synthetic_demo", allow_synthetic=True))
        for bad in ("Upper", "has-dash", "", "x" * 65):
            with self.assertRaises(ValueError):
                build_catalog_dataset(EDITION, self.layers, dataset=bad)

    def test_deterministic_under_shuffle(self):
        shuffled = json.loads(json.dumps(self.layers))
        for layer in shuffled.values():
            random.Random(7).shuffle(layer["features"])
        edition = {**EDITION, "sets": EDITION["sets"][::-1], "references": EDITION["references"][::-1]}
        self.assertEqual(build_catalog_dataset(edition, shuffled), self.files)
        self.assertEqual(build_catalog_dataset(EDITION, self.layers), self.files)

    def test_manifest_counts_and_hashes(self):
        manifest = json.loads(self.files["export-manifest.json"])
        self.assertEqual((manifest["edition_id"], manifest["graph_sha256"], manifest["contract_version"],
                          manifest["dataset"], manifest["context_dataset"]),
                         (EDITION["edition_id"], "c" * 64, "turmeric-pilot/2", "turmeric_abababababab",
                          "turmeric_abababababab_context"))
        self.assertEqual(manifest["warnings"], sorted(manifest["warnings"]))
        self.assertEqual(sorted(manifest["sha256"]), sorted(p for p in self.files if p != "export-manifest.json"))
        for path, digest in manifest["sha256"].items():
            self.assertEqual(sha256(self.files[path]).hexdigest(), digest)
        for path, count in manifest["rows"].items():
            self.assertEqual(len(table(self.files, path)), count)
        self.assertEqual(manifest["rows"][BASE + "forms.csv"], 3)

    def test_matches_geojson_feed_only(self):
        layers = json.loads(json.dumps(self.layers))
        layers["attestations"]["features"] = [f for f in layers["attestations"]["features"] if f["id"] != "attestations-3"]
        ids = [r["ID"] for r in table(build_catalog_dataset(EDITION, layers), BASE + "forms.csv")]
        self.assertEqual(ids, ["attestations-1", "attestations-2"])


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "edition"
        (self.source / "gis").mkdir(parents=True)
        (self.source / "edition.json").write_text(json.dumps(EDITION), encoding="utf-8")
        for name, layer in make_layers().items():
            (self.source / "gis" / f"{name}.geojson").write_text(json.dumps(layer), encoding="utf-8")

    def run_script(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = script.main([str(a) for a in args])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_round_trip_and_refusal(self):
        target = self.root / "out"
        code, out, _ = self.run_script(self.source, target)
        self.assertEqual(code, 0)
        self.assertIn("3 forms", out)
        expected = build_catalog_dataset(EDITION, make_layers())
        written = {p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()}
        self.assertEqual(written, expected)
        code, _, err = self.run_script(self.source, target)
        self.assertEqual(code, 1)
        self.assertIn("already exist", err)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".turmeric")], [])

    def test_dataset_option_and_synthetic_refusal(self):
        code, _, _ = self.run_script(self.source, self.root / "named", "--dataset", "my_set")
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "named" / "spoken_language" / "my_set" / "forms.csv").is_file())
        (self.source / "edition.json").write_text(json.dumps({**EDITION, "synthetic": True}), encoding="utf-8")
        code, _, err = self.run_script(self.source, self.root / "syn")
        self.assertEqual(code, 1)
        self.assertIn("synthetic", err)
        self.assertFalse((self.root / "syn").exists())
        code, _, _ = self.run_script(self.source, self.root / "syn", "--allow-synthetic")
        self.assertEqual(code, 0)

    def test_parquet_without_pyarrow(self):
        with mock.patch.dict("sys.modules", {"pyarrow": None}):
            code, _, err = self.run_script(self.source, self.root / "pq", "--parquet")
        self.assertEqual(code, 1)
        self.assertIn("pyarrow", err)
        self.assertFalse((self.root / "pq").exists())

    def test_parquet_uses_catalog_names_and_coordinates_are_numeric(self):
        try:
            import pyarrow.parquet as parquet
        except ImportError:
            self.skipTest("Optional PyArrow dependency is unavailable")
        target = self.root / "catalog"
        code, _, err = self.run_script(self.source, target, "--parquet")
        self.assertEqual(code, 0, err)
        catalog = target / "parquet"
        expected = {Path(path).with_suffix(".parquet").as_posix()
                    for path in [BASE + name for name in HEADERS] + [CONTEXT + "archaeology.csv"]}
        self.assertEqual({file.relative_to(catalog).as_posix() for file in catalog.rglob("*.parquet")}, expected)
        languages = parquet.read_table(catalog / BASE / "languages.parquet")
        forms = parquet.read_table(catalog / BASE / "forms.parquet")
        self.assertEqual(str(languages.schema.field("Longitude").type), "double")
        self.assertEqual(set(forms.column("Language_ID").to_pylist()), set(languages.column("ID").to_pylist()))


if __name__ == "__main__":
    unittest.main()
