"""Synthetic Workbench → reviewed turmeric edition → HTTP GIS contract."""

import asyncio
import csv
import io
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from test.library_owner import act_as_owner

from app.api import repository, research_runs
from app.repository.knowledge_pipeline.adapters import _unit
from app.repository.knowledge_pipeline.jobs import GraphScheduler, SHARED_WORKSPACE
from app.repository.knowledge_pipeline.service import ResearchPipeline
from app.repository.knowledge_pipeline.store import RunStore
from app.repository.turmeric_pilot.ingest import (COLLECTION, build_table_proposals, prepare_table,
                                                   transcribed_locator)

FIXTURE = Path(__file__).with_name("fixtures") / "turmeric" / "synthetic_table.csv"


class TurmericPilotTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for key, value in {"STORAGE_ROOT": self.root, "FILES_ROOT": self.root / "files",
                           "IMAGES_ROOT": self.root / "images", "DB_PATH": self.root / "repository.sqlite"}.items():
            stack.enter_context(patch.object(repository, key, str(value)))
        repository.init_repository_db()
        self.scheduler = GraphScheduler(RunStore(self.root / "runs", SHARED_WORKSPACE),
                                        pipeline_factory=lambda store: ResearchPipeline(store, collector=self.collect))
        stack.enter_context(patch.object(research_runs, "get_scheduler", return_value=self.scheduler))
        app = FastAPI()
        app.include_router(repository.router, prefix="/api/v1")
        app.include_router(research_runs.router, prefix="/api/v1")
        act_as_owner(app)
        self.client = stack.enter_context(TestClient(app))
        self.fetched = []

    def collect(self, frontier, path, options):
        self.fetched.extend(row["url"] for row in frontier)
        good = next(row for row in frontier if row["url"].endswith("/study"))
        blocked = next(row for row in frontier if row["url"].endswith("/blocked"))
        quote = "Local survey describes planted roots on Other Island."
        source_hash = sha256(quote.encode()).hexdigest()
        version = "WEB_SYNTHETIC:" + source_hash
        unit = _unit("WEB_SYNTHETIC", version,
                     {"kind": "web_dom_block", "css_selector": "p:first-child", "source_url": good["url"]},
                     quote, good["seed_ids"])
        return {"sources": [{"source_id": "WEB_SYNTHETIC", "source_version_id": version, "title": "Synthetic survey",
                             "origin": "web", "source_locator": good["url"], "requested_url": good["url"],
                             "snapshot_sha256": source_hash, "seed_ids": good["seed_ids"],
                             "captured_at": "2026-11-09T00:00:00Z"}], "units": [unit], "attempts": [
                                 {"url": good["url"], "status": "collected"},
                                 {"url": blocked["url"], "status": "skipped", "reason": "robots_disallowed"},
                             ]}

    def post(self, url, data=None, status=200):
        response = self.client.post(url, json=data)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def upload(self, material, name, payload):
        result = self.client.post(f"/api/v1/repository/materials/{material}/files",
                                  params={"filename": name}, content=payload)
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["id"]

    def process(self, run_id, status):
        self.assertTrue(asyncio.run(self.scheduler.process(run_id)))
        self.assertEqual(self.scheduler.store.summary(run_id)["status"], status)

    @staticmethod
    def annotation(batch):
        entities, assertions = [], []
        for i, unit in enumerate(batch["units"]):
            quote = unit["text"]
            evidence = [{"unit_id": unit["unit_id"], "quote": quote}]
            context = "Record: cultivation" in quote or quote.startswith("Local survey")
            word = "local growing" if "Record: cultivation" in quote else "planted roots" if context else (
                quote.split("Form: ", 1)[1].split(";", 1)[0])
            a, b = f"a{i}", f"b{i}"
            entities.append({"local_id": a, "entity_type": "CultivationObservation" if context else "WordForm",
                             "label_original": word, "evidence": evidence})
            assertion = {"local_id": f"r{i}", "subject": a,
                         "predicate": "reported_at" if context else "has_sense",
                         "polarity": "positive", "epistemic_kind": "source_report",
                         "scope": {}, "evidence": evidence, "rationale": "Synthetic original row or passage"}
            if context:
                place = "Other Island" if quote.startswith("Local survey") else "Example Island"
                entities.append({"local_id": b, "entity_type": "Place", "label_original": place, "evidence": evidence})
                assertion["object"] = b
            else:
                meaning = quote.split("Use: ", 1)[1]
                entities.append({"local_id": b, "entity_type": "Sense", "label_original": meaning, "evidence": evidence})
                assertion["object"] = b
            assertions.append(assertion)
        return {"entities": entities, "assertions": assertions}

    def annotate(self, run_id, artifact, expected_status):
        run = f"/api/v1/research-runs/{run_id}"
        batches = self.client.get(run + "/artifacts/" + artifact).json()
        self.post(run + "/annotations", {"responses": {row["batch_id"]: self.annotation(row) for row in batches}})
        self.post(run + "/resume", status=202)
        self.process(run_id, expected_status)

    def release(self, run):
        graph = self.client.get(run + "/artifacts/graph_input.json").json()
        decisions = [{"candidate_id": row[key], "decision": "accept", "rationale": "Checked against synthetic evidence"}
                     for collection, key in (("entities", "entity_id"), ("assertions", "assertion_id"))
                     for row in graph[collection]]
        self.post(run + "/review", {"decisions": decisions})
        self.post(run + "/release", {}, 201)
        return graph

    def test_table_proposals_to_reviewed_edition(self):
        # This fixture is intentionally separate from the shared six-module table.
        table = self.root / "proposal.csv"
        with table.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["source_row", "source_cells", "FORM", "MEANING", "LANGUAGE", "CITATION TEXT"])
            writer.writerows([
                ["p. 1; Set A; data row 1", "A1:D1", "[māko, mākō], navi", "plant dye; fine powder", "Example Island", "Synthetic Author 1900"],
                ["p. 1; Set A; data row 2", "A2:D2", "kalo", "", "Example Island", "Synthetic Author 1901"],
                ["p. 1; Set A; data row 3", "A3:D3", "welo", "dye", "", "Synthetic Author 1902"],
            ])
        material = self.post("/api/v1/repository/materials", {"title": "Synthetic table", "collection": COLLECTION})["id"]
        original = self.upload(material, "synthetic.csv", table.read_bytes())
        out = self.root / "prepared"
        prepare_table(table, table, out, source_locator=f"workbench:material/{material}/file/{original}",
                      table_locator="Synthetic page 1", reviewed_by="fixture")
        file_id = self.upload(material, "table.json", (out / "table.json").read_bytes())
        base = "/api/v1/research-runs"
        ontology = self.client.get(base + "/ontologies/turmeric").json()
        run_id = self.post(base, {"documents": [{"material_id": material, "file_id": file_id}],
                                  "config": {"ontology": ontology}}, 201)["run_id"]
        run, api = base + "/" + run_id, base + "/" + run_id + "/turmeric/v1"
        self.process(run_id, "awaiting_annotations")
        batches = self.client.get(run + "/artifacts/primary_batches.json").json()
        submission, coverage = build_table_proposals(
            batches, {"form": "FORM", "gloss": "MEANING", "place": "LANGUAGE", "source": "CITATION TEXT"})
        self.assertEqual(len(coverage["unusable_rows"]), 2)
        reasons = " ".join(row["reason"].lower() for row in coverage["unusable_rows"])
        self.assertIn("gloss", reasons)
        self.assertIn("place", reasons)
        entities = [entity for response in submission["responses"].values() for entity in response["entities"]]
        self.assertEqual({row["label_original"] for row in entities if row["entity_type"] == "WordForm"},
                         {"[māko, mākō]", "navi"})
        self.post(run + "/annotations", submission)
        self.post(run + "/resume", status=202)
        self.process(run_id, "awaiting_review")
        self.post(run + "/release", {"allow_pending": True}, 201)
        self.assertNotEqual(self.client.get(api + "/draft").status_code, 200)
        self.assertNotEqual(self.client.get(api + "/draft.csv").status_code, 200)
        preview = self.post(api + "/draft/apply", {"csv_text": "row,original_form\n", "reviewed_by": "fixture",
                                                  "synthetic": True}, 422)
        self.assertIn("Publish the reviewed Workbench graph", preview["detail"])
        self.release(run)

        draft_response = self.client.get(api + "/draft")
        self.assertEqual(draft_response.status_code, 200, draft_response.text)
        draft = draft_response.json()
        self.assertEqual({row["original_form"] for row in draft["attestations"]}, {"[māko, mākō]", "navi"})
        csv_response = self.client.get(api + "/draft.csv")
        self.assertEqual(csv_response.status_code, 200, csv_response.text)
        self.assertTrue(csv_response.headers["content-type"].startswith("text/csv"))
        self.assertIn("attachment", csv_response.headers["content-disposition"])
        reader = csv.DictReader(io.StringIO(csv_response.text, newline=""))
        rows, columns = list(reader), reader.fieldnames
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["etymological_set"] == "set-a" for row in rows))
        self.assertTrue(all(row["cited_source_printed"] == "Synthetic Author 1900" for row in rows))
        for row in rows:
            row.update({"etymological_set": "set-reviewed", "cited_references": "ref-1",
                        "source_family": "synthetic-study", "sense_class": "plant",
                        "place_id": "example-island"})

        def review_csv(include_helper=True):
            output = io.StringIO(newline="")
            names = [name for name in columns if include_helper or name != "cited_source_printed"]
            writer = csv.DictWriter(output, fieldnames=names, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            return output.getvalue()

        registries = {"sets": [{"key": "set-reviewed", "label": "Reviewed set", "assigned_by": "fixture"}],
                      "references": [{"key": "ref-1", "citation": "Synthetic Author 1900"}],
                      "places": [{"key": "example-island", "name": "Example Island", "kind": "island"}]}
        request = {"csv_text": review_csv(), "reviewed_by": "fixture", **registries}
        self.post(api + "/draft/apply", request, 422)
        request["synthetic"] = True
        self.post(api + "/draft/apply", {**request, "reviewed_by": " "}, 422)
        self.post(api + "/draft/apply", {**request, "csv_text": "é" * 1_000_001}, 422)
        applied = self.post(api + "/draft/apply", request)
        self.assertEqual(self.post(api + "/draft/apply", {**request, "csv_text": review_csv(False)}), applied)
        self.assertEqual(applied["sets"][0]["key"], "set-reviewed")
        self.assertEqual(applied["sets"][0]["label"], "Reviewed set")
        self.assertEqual(applied["references"][0]["key"], "ref-1")
        self.assertEqual(applied["references"][0]["citation"], "Synthetic Author 1900")
        self.assertTrue(all("cited_source_printed" not in row for row in applied["attestations"]))
        edition = self.post(api + "/editions", applied, 201)
        self.assertTrue(edition["synthetic"])
        expected_quote = ("FORM: [māko, mākō], navi; MEANING: plant dye; fine powder; "
                          "LANGUAGE: Example Island; CITATION TEXT: Synthetic Author 1900")
        for row in edition["attestations"]:
            self.assertEqual(row["evidence"]["quote"], expected_quote)
            self.assertEqual(row["sense_description"], "plant dye; fine powder")
            self.assertEqual(row["etymological_set"], "set-reviewed")
            self.assertEqual(row["cited_references"], ["ref-1"])

    def test_synthetic_all_six_modules(self):
        material = self.post("/api/v1/repository/materials", {"title": "Synthetic turmeric test", "collection": COLLECTION}, 200)["id"]
        original = self.upload(material, "original.txt", FIXTURE.read_bytes())
        locator = f"workbench:material/{material}/file/{original}"
        out = self.root / "table"
        prepare_table(FIXTURE, FIXTURE, out, source_locator=locator, table_locator="Synthetic sheet 1", reviewed_by="fixture")
        file_id = self.upload(material, "table.json", (out / "table.json").read_bytes())
        base = "/api/v1/research-runs"
        ontology = self.client.get(base + "/ontologies/turmeric").json()
        new = {"documents": [{"material_id": material, "file_id": file_id}], "config": {"ontology": ontology}}
        self.post(base, {**new, "config": {**new["config"], "augmentation": {"enabled": True}}}, 422)
        run_id = self.post(base, new, 201)["run_id"]
        run = base + "/" + run_id
        api = run + "/turmeric/v1"
        self.assertEqual(self.client.get(run).json()["ontology_id"], ontology["ontology_id"])
        self.process(run_id, "awaiting_annotations")
        self.annotate(run_id, "primary_batches.json", "awaiting_review")
        self.post(run + "/release", {"allow_pending": True}, 201)
        self.post(api + "/editions", {"reviewed_by": "fixture", "attestations": [], "contexts": []}, 422)
        graph = self.release(run)

        csv_text = self.client.get(api + "/draft.csv").text
        review = csv.DictReader(io.StringIO(csv_text, newline=""))
        review_output = io.StringIO(newline="")
        writer = csv.DictWriter(review_output, fieldnames=review.fieldnames)
        writer.writeheader()
        for row in review:
            writer.writerow({**row, "source_family": "synthetic-study"})
        request = {"csv_text": review_output.getvalue(), "reviewed_by": "fixture", "synthetic": True}
        rejected = self.post(api + "/draft/apply", request, 422)
        self.assertIn("Review contexts separately", rejected["detail"])
        self.assertEqual(self.post(api + "/draft/apply", {**request, "context_policy": "omit"})["contexts"], [])

        evidence = {row["evidence_id"]: row for row in graph["evidence"]}
        entities = {row["entity_id"]: row for row in graph["entities"]}
        rows, contexts = [], []
        sense = {"row 2": "plant", "row 3": "processed_product", "row 4": "other_referent", "row 5": "processed_product"}
        for claim in graph["assertions"]:
            ev = evidence[claim["evidence_ids"][0]]
            row = transcribed_locator(ev["locator"])["row"]
            item = {"evidence_id": ev["evidence_id"], "assertion_ids": [claim["assertion_id"]],
                    "source_family": "synthetic-study", "gis_cleared": True}
            if row != "row 4":
                item["location"] = {"geometry": {"type": "Point", "coordinates": [139.5, 8.2]},
                                    "precision": "island", "reviewed_by": "fixture", "source": "Synthetic coordinates"}
                item["date"] = {"start_year": 1900, "end_year": 1910}
            if row == "row 6":
                contexts.append({**item, "kind": "cultivation", "label": "Local growing", "place_ids": ["example-island"]})
            else:
                rows.append({**item, "original_form": entities[claim["subject_id"]]["label_original"],
                             "language_variety": "Example Variety",
                             "sense_class": sense[row], "sense_description": ev["text"].split("Use: ", 1)[1],
                             "english_gloss": "turmeric", "reported_place": ("Ambiguous Island" if row == "row 4"
                                 else "Other Island" if row == "row 5" else "Example Island"),
                             "place_id": None if row == "row 4" else "other-island" if row == "row 5" else "example-island"})
        prediction = {"statement": "Synthetic: product terms spread by trade, not local growing", "agreed_by": "fixture",
                      "tension_rules": [{"sense_class": "processed_product", "place_role": "cultivation",
                                         "note": "Synthetic tension rule"}]}
        request = {"reviewed_by": "fixture", "synthetic": True, "embedding_allowed": True, "attestations": rows,
                   "contexts": contexts, "hypothesis": prediction}
        prediction = {**prediction, "extent_claims": [], "set_claims": [],
                      "tension_rules": [{**prediction["tension_rules"][0], "etymological_set": None}]}
        self.post(api + "/editions", {**request, "attestations": [{**rows[0], "original_form": "Example"}]}, 422)
        mapped = next(row for row in rows if row.get("location"))
        for geometry in ({"type": "Point", "coordinates": [8.2, 139.5]},
                         {"type": "LineString", "coordinates": [[139.5, 8.2], [141.5, 7.3]]}):
            invalid = {**mapped, "location": {**mapped["location"], "geometry": geometry}}
            self.post(api + "/editions", {**request, "attestations": [invalid]}, 422)
        baseline = self.post(api + "/editions", request, 201)
        repeated = self.post(api + "/editions", {**request, "attestations": rows[::-1]}, 201)
        self.assertEqual(baseline["edition_id"], repeated["edition_id"])
        self.assertEqual(baseline["analysis"]["hypothesis"], prediction)
        self.assertEqual(len(baseline["analysis"]["counterexamples"]), 1)
        self.assertEqual(baseline["analysis"]["distribution"]["plant_and_processed_product_island_ids"], ["example-island"])
        self.assertEqual(baseline["analysis"]["distribution"]["processed_product_only_island_ids"], ["other-island"])
        self.assertTrue(all(row["evidence"]["source_locator"] == locator for row in baseline["attestations"]))
        endpoint = api + "/editions/" + baseline["edition_id"]
        self.assertEqual(self.client.get(endpoint + "/related/missing").status_code, 404)
        anchor = next(row for row in baseline["attestations"] if row["sense_class"] == "plant")
        product = next(row for row in baseline["attestations"] if row["sense_class"] == "processed_product")
        self.post(endpoint + "/match-reviews", {"left_id": anchor["id"], "right_id": product["id"], "label": "unrelated",
                                              "reviewed_by": "fixture", "rationale": "Different source sense"}, 201)
        with patch.object(repository, "request_embedding", AsyncMock(return_value=[0.8, 0.6])):
            ranking = self.client.get(endpoint + "/related/" + anchor["id"]).json()
        self.assertEqual(ranking["semantic_status"], "ready")
        self.assertEqual(ranking["evaluation"]["semantic"]["plant_product_false_matches"], 1)
        self.post(endpoint + "/assessments", {"decision": "unresolved", "reviewed_by": "fixture",
                                             "premise_ids": [anchor["id"]], "rationale": "Sparse synthetic coverage"}, 201)
        manifest = self.client.get(baseline["gis"]["manifest_url"]).json()
        layer = next(item for item in manifest["layers"] if item["id"] == "attestations")
        geo = self.client.get(layer["url"])
        self.assertEqual(geo.headers["content-type"], "application/geo+json")
        self.assertEqual(sha256(geo.content).hexdigest(), layer["sha256"])
        self.assertEqual(len(geo.json()["features"]), 3)
        self.assertEqual(layer["excluded"], {"unresolved_place": 1})
        self.assertNotIn("quote", geo.json()["features"][0]["properties"]["citation"])
        self.assertEqual(self.client.get(layer["url"], headers={"If-None-Match": geo.headers["etag"]}).status_code, 304)
        self.assertEqual(self.client.get(endpoint + "/gis/edition.json").status_code, 404)

        bridge = endpoint + "/interop"
        manifest_response = self.client.get(bridge + "/manifest.json")
        self.assertEqual(manifest_response.status_code, 200)
        self.assertEqual(manifest_response.headers["cache-control"], "private, no-cache")
        interop = manifest_response.json()
        self.assertEqual(interop["edition_id"], baseline["edition_id"])
        self.assertEqual(interop["dataset_id"], f"urn:workbench:turmeric:{run_id}")
        self.assertTrue(interop["synthetic"])
        self.assertIsNone(interop["baseline"])
        geography = self.client.get(interop["geographic"]["url"])
        self.assertEqual(geography.json(), manifest)
        self.assertEqual(sha256(geography.content).hexdigest(), interop["geographic"]["sha256"])
        geographic_ids = set()
        for item in manifest["layers"]:
            geographic_ids.update(feature["id"] for feature in self.client.get(item["url"]).json()["features"])
        self.assertEqual(len(geographic_ids), 4)
        for name in ("semantic", "temporal"):
            asset = interop[name]
            response = self.client.get(asset["url"])
            self.assertEqual(response.headers["content-type"], "application/json")
            self.assertEqual(sha256(response.content).hexdigest(), asset["sha256"])
            self.assertEqual(set(response.json()["records"]), geographic_ids)
            self.assertEqual(asset["count"], len(geographic_ids))
            self.assertEqual(response.json()["graph_sha256"], interop["graph_sha256"])
            cached = self.client.get(asset["url"], headers={"If-None-Match": response.headers["etag"]})
            self.assertEqual((cached.status_code, cached.content), (304, b""))
        semantic = self.client.get(interop["semantic"]["url"]).json()["records"]
        self.assertEqual(semantic[anchor["id"]]["sense_class"], "plant")
        self.assertEqual(semantic[product["id"]]["sense_class"], "processed_product")
        self.assertNotIn("quote", semantic[anchor["id"]]["citation"])
        self.assertNotIn("sense_description", semantic[anchor["id"]])
        temporal = self.client.get(interop["temporal"]["url"]).json()["records"]
        self.assertEqual(temporal[anchor["id"]], {"record_id": anchor["id"], "start_year": 1900,
                                                "end_year": 1910, "date_status": "bounded", "date_basis": "record"})
        self.assertEqual(self.client.get(bridge + "/edition.json").status_code, 404)
        self.assertEqual(self.client.get(api + "/editions/" + "0" * 32 + "/interop/manifest.json").status_code, 404)
        self.assertEqual(self.client.get(bridge + "/manifest.json").content, manifest_response.content)


        child_id = self.post(endpoint + "/augmentation", status=201)["run_id"]
        self.assertEqual(child_id, self.post(endpoint + "/augmentation", status=201)["run_id"])
        child = base + "/" + child_id
        child_api = child + "/turmeric/v1"
        self.process(child_id, "awaiting_frontier")
        seeds = self.client.get(child + "/artifacts/seeds.json").json()
        frontier = [{"url": "https://example.org/" + part, "seed_ids": [seeds[0]["seed_id"]],
                     "question": "Synthetic source question", "reuse_status": "citation_only"} for part in ("study", "blocked")]
        self.post(child + "/discover", status=422)
        with patch("app.repository.turmeric_pilot.augmentation.discover_frontier",
                   AsyncMock(return_value={"frontier": frontier, "attempts": []})):
            leads = self.post(child_api + "/leads")
        self.assertEqual(leads["frontier"], [{**row, "seed_ids": []} for row in frontier])
        self.assertFalse(self.fetched)
        self.post(child + "/frontier", {"frontier": [{**frontier[0], "url": "http://example.org/study"}]}, 422)
        self.post(child + "/frontier", {"frontier": frontier})
        self.post(child + "/resume", status=202)
        self.process(child_id, "awaiting_annotations")
        self.annotate(child_id, "augmented_batches.json", "awaiting_review")
        augmented_graph = self.release(child)
        web_claim = next(row for row in augmented_graph["assertions"] if row["source_id"] == "WEB_SYNTHETIC")
        web_context = {
            "evidence_id": web_claim["evidence_ids"][0], "assertion_ids": [web_claim["assertion_id"]],
            "source_family": "synthetic-study", "kind": "cultivation", "label": "Reported cultivation",
            "place_ids": ["other-island"], "date": {"start_year": 1902, "end_year": 1908}
        }
        changed = {**prediction, "tension_rules": []}
        self.post(child_api + "/editions", {"reviewed_by": "fixture", "attestations": [], "contexts": [web_context],
                                            "hypothesis": changed}, 422)
        augmented = self.post(child_api + "/editions", {"reviewed_by": "fixture", "attestations": [],
                                                        "contexts": [web_context]}, 201)
        self.assertEqual(augmented["hypothesis"], prediction)
        self.assertEqual(augmented["comparison"]["added_counterexample_count"], 1)
        self.assertTrue(augmented["synthetic"])
        child_interop = self.client.get(child_api + "/editions/" + augmented["edition_id"] + "/interop/manifest.json").json()
        self.assertEqual(child_interop["dataset_id"], interop["dataset_id"])
        self.assertEqual(child_interop["run_id"], child_id)
        self.assertEqual(child_interop["baseline"], {"run_id": run_id, "edition_id": baseline["edition_id"]})

        self.assertEqual(augmented["attestations"], baseline["attestations"])
        self.assertEqual(len(augmented["comparison"]["added_overlap_ids"]), 1)
        attempts = {row["url"]: row for row in augmented["collection"]["sources"]}
        self.assertEqual(attempts[frontier[1]["url"]]["reason"], "robots_disallowed")
        self.assertTrue(attempts[frontier[0]["url"]]["snapshot_sha256"])
        self.assertEqual(self.client.get(endpoint).json()["analysis"], baseline["analysis"])
