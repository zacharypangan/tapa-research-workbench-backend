"""Contract rules and documented trade-route binding; no server, model or network."""

import unittest

from pydantic import ValidationError

from app.repository.turmeric_pilot import CONTRACT_VERSION
from app.repository.turmeric_pilot.contracts import (
    MAX_EDITION_RECORDS, AttestationInput, ContextInput, EditionInput, PlaceInput, ReconstructionInput,
)
from app.repository.turmeric_pilot.editions import _bind_records, bind_registries, merge_registries
from app.repository.turmeric_pilot.gis import build_layers


def trade(**fields):
    return {"evidence_id": "ev-1", "assertion_ids": ["from", "to"], "source_family": "survey",
            "kind": "trade", "label": "Dye exchange", "place_ids": ["atoll", "high-island"], **fields}


ROUTE = {"geometry": {"type": "LineString", "coordinates": [[138.1, 9.5], [140.0, 9.8]]},
         "precision": "documented_route", "source": "Synthetic route", "reviewed_by": "fixture"}


def graph(*, predicates=("trade_from", "trade_to")):
    quote = "Dye cakes were carried from the high island to the atoll."
    assertions = [{
        "assertion_id": predicate.split("_")[1], "source_version_id": "v1", "subject_id": "exchange",
        "predicate": predicate, "inclusion_review_status": "accepted_for_inclusion", "evidence_ids": ["ev-1"],
        "polarity": "positive", "epistemic_kind": "source_report",
    } for predicate in predicates]
    return {
        "evidence": [{"evidence_id": "ev-1", "unit_id": "u1", "source_id": "s1", "source_version_id": "v1",
                      "verification": "exact_substring_checked", "text": quote, "locator": {"kind": "page", "page": "4"}}],
        "sources": [{"source_id": "s1", "origin": "primary", "title": "Synthetic survey",
                     "source_locator": "workbench:material/m/file/f", "raw_sha256": "a" * 64}],
        "entities": [{"entity_id": "exchange", "entity_type": "TradeObservation", "label_original": "exchange"}],
        "assertions": assertions,
    }


class TradeContractTests(unittest.TestCase):
    def test_roles_must_be_listed_disjoint_and_trade_only(self):
        ContextInput(**trade(origin_place_ids=["high-island"], destination_place_ids=["atoll"]))
        for fields, message in [
            ({"origin_place_ids": ["elsewhere"]}, "also be listed"),
            ({"origin_place_ids": ["atoll"], "destination_place_ids": ["atoll"]}, "both the documented origin"),
            ({"kind": "cultivation", "origin_place_ids": ["atoll"]}, "only to trade"),
            ({"route_documented": True, "origin_place_ids": ["high-island"]}, "one origin and one destination"),
        ]:
            with self.subTest(fields=fields), self.assertRaisesRegex(ValidationError, message):
                ContextInput(**trade(**fields))

    def test_edition_limit_matches_ingest_rows(self):
        self.assertEqual(MAX_EDITION_RECORDS, 500)
        row = trade()
        EditionInput(reviewed_by="fixture", attestations=[], contexts=[row] * MAX_EDITION_RECORDS)
        with self.assertRaises(ValidationError):
            EditionInput(reviewed_by="fixture", attestations=[], contexts=[row] * (MAX_EDITION_RECORDS + 1))

    def test_hypothesis_rules_use_known_roles(self):
        rule = {"sense_class": "plant", "place_role": "trade_destination", "note": "Plant term where only imported"}
        EditionInput(reviewed_by="fixture", attestations=[], contexts=[],
                     hypothesis={"statement": "S", "agreed_by": "lead", "tension_rules": [rule]})
        with self.assertRaises(ValidationError):
            EditionInput(reviewed_by="fixture", attestations=[], contexts=[], hypothesis={
                "statement": "S", "agreed_by": "lead", "tension_rules": [{**rule, "place_role": "trade"}]})


class DocumentedRouteBindingTests(unittest.TestCase):
    def bind(self, row, data=None):
        return _bind_records([ContextInput(**row)], data or graph(), "run-1", role="primary")

    def test_documented_route_keeps_roles_and_line_geometry(self):
        [bound] = self.bind(trade(origin_place_ids=["high-island"], destination_place_ids=["atoll"],
                                  route_documented=True, location=ROUTE))
        self.assertEqual(bound["origin_place_ids"], ["high-island"])
        self.assertEqual(bound["destination_place_ids"], ["atoll"])
        self.assertEqual(bound["location"]["geometry"]["type"], "LineString")
        self.assertTrue(bound["id"].startswith("trade-"))
        self.assertEqual(bound["evidence"]["locator"], {"kind": "page", "page": "4"})

    def test_route_needs_both_accepted_endpoint_claims(self):
        with self.assertRaisesRegex(ValueError, "origin and destination claims"):
            self.bind(trade(assertion_ids=["from"], origin_place_ids=["high-island"], destination_place_ids=["atoll"],
                            route_documented=True, location=ROUTE), graph(predicates=("trade_from",)))

    def test_line_requires_documented_route(self):
        with self.assertRaisesRegex(ValueError, "documented trade route"):
            self.bind(trade(location=ROUTE))


# --- contract v2 (synthetic data only) ---

POINT = {"geometry": {"type": "Point", "coordinates": [150.1, 7.2]}, "precision": "island",
         "source": "Synthetic gazetteer", "reviewed_by": "fixture"}
UNCHECKED = {"status": "not_checked", "reference": None, "checked_by": None, "locator": None, "note": None}


def attestation(**fields):
    return {"evidence_id": "ev-lex", "assertion_ids": ["sense"], "source_family": "survey-1999",
            "original_form": "sano", "sense_class": "plant", "sense_description": "Synthetic plant sense",
            "reported_place": "Example Island", "place_id": "example-island", **fields}


def reconstruction(**fields):
    return {"evidence_id": "ev-lex", "assertion_ids": ["proto"], "source_family": "survey-1999",
            "original_form": "*sanu", "proto_language": "Proto-Example", "gloss": "yellow root", **fields}


def edition(**fields):
    return EditionInput(**{"reviewed_by": "fixture", "attestations": [], "contexts": [], **fields})


SETS = [{"key": "set-a", "label": "Set A", "assigned_by": "Synthetic study, table 1"},
        {"key": "set-b", "label": "Set B", "assigned_by": "Synthetic study, table 1"}]
REFERENCES = [{"key": "survey-1999", "citation": "Survey 1999", "fieldwork": {"start_year": 1997, "end_year": 1998}},
              {"key": "notes-2001", "citation": "Notes 2001"}]
PLACES = [{"key": "example-island", "name": "Example Island", "kind": "island"},
          {"key": "other-atoll", "name": "Other Atoll", "kind": "island"}]


def lexical_graph():
    quote = "Synthetic survey: sano names the plant; reconstructed as *sanu."
    def claim(identifier, subject):
        return {"assertion_id": identifier, "source_version_id": "v1", "subject_id": subject, "predicate": "has_sense",
                "inclusion_review_status": "accepted_for_inclusion", "evidence_ids": ["ev-lex"],
                "polarity": "positive", "epistemic_kind": "source_report"}
    return {
        "evidence": [{"evidence_id": "ev-lex", "unit_id": "u1", "source_id": "s1", "source_version_id": "v1",
                      "verification": "exact_substring_checked", "text": quote, "locator": {"kind": "page", "page": "7"}}],
        "sources": [{"source_id": "s1", "origin": "primary", "title": "Synthetic survey",
                     "source_locator": "workbench:material/m/file/f", "raw_sha256": "b" * 64}],
        "entities": [{"entity_id": "w1", "entity_type": "WordForm", "label_original": "sano"},
                     {"entity_id": "w2", "entity_type": "WordForm", "label_original": "*sanu"}],
        "assertions": [claim("sense", "w1"), claim("proto", "w2")],
    }


class InputContractV2Tests(unittest.TestCase):
    def test_version_and_v1_payload_still_validates(self):
        self.assertEqual(CONTRACT_VERSION, "turmeric-pilot/2")
        body = edition(attestations=[attestation()], contexts=[trade()], hypothesis={
            "statement": "S", "agreed_by": "lead",
            "tension_rules": [{"sense_class": "plant", "place_role": "trade_destination", "note": "N"}]})
        self.assertEqual((body.sets, body.references, body.places, body.coverage, body.reconstructions),
                         ([], [], [], [], []))

    def test_reserved_set_key_is_rejected_everywhere(self):
        reserved = {"key": "unassigned", "label": "Reserved", "assigned_by": "fixture"}
        claim = {"statement": "S", "agreed_by": "fixture",
                 "extent_claims": [{"narrow_set": "set-a", "wide_set": "unassigned", "note": "n"}]}
        for fields in ({"sets": [reserved]}, {"sets": SETS, "attestations": [attestation(etymological_set="unassigned")]},
                       {"sets": SETS, "reconstructions": [reconstruction(etymological_set="unassigned")]},
                       {"sets": SETS, "hypothesis": claim}):
            with self.subTest(fields=list(fields)), self.assertRaisesRegex(ValidationError, "reserved"):
                edition(**fields)

    def test_registry_keys_unique(self):
        for name, rows in [("sets", SETS), ("references", REFERENCES), ("places", PLACES)]:
            with self.subTest(name=name), self.assertRaisesRegex(ValidationError, f"Keys in {name} must be unique"):
                edition(**{name: [rows[0], rows[0]]})

    def test_coverage_unique(self):
        entry = {"reference": "survey-1999", "place_id": "example-island", "sense_class": "plant",
                 "status": "asked_none_recorded", "checked_by": "fixture"}
        edition(references=REFERENCES, places=PLACES, coverage=[entry, {**entry, "sense_class": "processed_product"}])
        with self.assertRaisesRegex(ValidationError, "Coverage entries must be unique"):
            edition(references=REFERENCES, places=PLACES, coverage=[entry, {**entry, "status": "not_covered"}])

    def test_cross_references_must_be_declared(self):
        cited = {"cited_references": ["survey-1999"]}
        edition(sets=SETS, references=REFERENCES, places=PLACES,
                attestations=[attestation(etymological_set="set-a", **cited)],
                reconstructions=[reconstruction(etymological_set="set-b", **cited)])
        cases = [
            ({"attestations": [attestation(etymological_set="set-z")]}, "sets"),
            ({"reconstructions": [reconstruction(etymological_set="set-z")]}, "sets"),
            ({"attestations": [attestation(cited_references=["missing"])]}, "references"),
            ({"contexts": [trade(cited_references=["missing"])]}, "references"),
            ({"coverage": [{"reference": "missing", "place_id": "example-island", "sense_class": "plant",
                            "status": "unknown", "checked_by": "fixture"}]}, "references"),
            ({"attestations": [attestation(place_id="nowhere")]}, "places"),
            ({"contexts": [trade()]}, "places"),
            ({"coverage": [{"reference": "survey-1999", "place_id": "nowhere", "sense_class": "plant",
                            "status": "unknown", "checked_by": "fixture"}]}, "places"),
        ]
        for fields, registry in cases:
            with self.subTest(fields=fields), self.assertRaisesRegex(ValidationError, f"declared in {registry}"):
                edition(**{"sets": SETS, "references": REFERENCES, "places": PLACES, **fields})

    def test_empty_places_keeps_v1_place_keys(self):
        edition(attestations=[attestation(place_id="anywhere")], contexts=[trade()])

    def test_hypothesis_claims_reference_declared_sets(self):
        hypothesis = {"statement": "S", "agreed_by": "lead",
                      "set_claims": [{"etymological_set": "set-a", "expected_sense": "plant", "note": "N"}],
                      "extent_claims": [{"narrow_set": "set-a", "wide_set": "set-b", "note": "N"}],
                      "tension_rules": [{"sense_class": "plant", "place_role": "cultivation", "note": "N",
                                         "etymological_set": "set-b"}]}
        edition(sets=SETS, hypothesis=hypothesis)
        for key, claim in [("set_claims", {"etymological_set": "set-z", "expected_sense": "plant", "note": "N"}),
                           ("extent_claims", {"narrow_set": "set-a", "wide_set": "set-z", "note": "N"}),
                           ("tension_rules", {"sense_class": "plant", "place_role": "cultivation", "note": "N",
                                              "etymological_set": "set-z"})]:
            with self.subTest(key=key), self.assertRaisesRegex(ValidationError, "declared in sets"):
                edition(sets=SETS, hypothesis={**hypothesis, key: [claim]})
        with self.assertRaisesRegex(ValidationError, "two different sets"):
            edition(sets=SETS, hypothesis={**hypothesis, "extent_claims": [
                {"narrow_set": "set-a", "wide_set": "set-a", "note": "N"}]})

    def test_verification_rules(self):
        cited = {"cited_references": ["survey-1999"]}
        AttestationInput(**attestation(verification={"status": "confirmed", "reference": "survey-1999",
                                                     "checked_by": "fixture"}, **cited))
        AttestationInput(**attestation(verification={"status": "not_checked"}))
        for verification, message in [
            ({"status": "confirmed", "reference": "survey-1999"}, "requires checked_by"),
            ({"status": "not_found", "checked_by": "fixture"}, "requires checked_by"),
            ({"status": "differs", "reference": "survey-1999", "checked_by": "fixture"}, "requires a note"),
            ({"status": "confirmed", "reference": "notes-2001", "checked_by": "fixture"}, "one of the record's"),
        ]:
            with self.subTest(verification=verification), self.assertRaisesRegex(ValidationError, message):
                AttestationInput(**attestation(verification=verification, **cited))

    def test_place_rules(self):
        PlaceInput(key="p", name="P", kind="island", island_type="atoll", island_type_source="Survey 1999",
                   match_status="reviewed", reviewed_by="fixture",
                   location={**POINT, "precision": "language_point"}, glottocode="exam1234", geonames_id=1)
        for fields, message in [
            ({"island_type": "high_island"}, "island_type_source"),
            ({"match_status": "reviewed"}, "reviewed_by"),
            ({"location": ROUTE}, "cannot be a line"),
            ({"location": {**POINT, "precision": "documented_route"}}, "cannot be a line"),
            ({"location": {**ROUTE, "precision": "region"}}, "cannot be a line"),
            ({"glottocode": "Exam12"}, "glottocode"),
            ({"geonames_id": 0}, "geonames_id"),
        ]:
            with self.subTest(fields=fields), self.assertRaisesRegex(ValidationError, message):
                PlaceInput(**{"key": "p", "name": "P", "kind": "island", **fields})

    def test_reconstruction_has_no_place_or_date(self):
        for key, value in [("date", {"start_year": 1900}), ("place_id", "example-island"), ("location", POINT)]:
            with self.subTest(key=key), self.assertRaises(ValidationError):
                ReconstructionInput(**reconstruction(**{key: value}))


class BindingV2Tests(unittest.TestCase):
    def bind(self, row, references=REFERENCES):
        return _bind_records([AttestationInput(**row)], lexical_graph(), "run-1", role="primary",
                             kind="attestations", references=references)[0]

    def test_bound_attestation_defaults(self):
        bound = self.bind(attestation(cited_references=["survey-1999", "notes-2001", "survey-1999"],
                                      etymological_set="set-a", date={"start_year": 1950}))
        self.assertEqual(bound["cited_references"], ["notes-2001", "survey-1999"])
        self.assertEqual(bound["verification"], UNCHECKED)
        self.assertEqual(bound["etymological_set"], "set-a")
        self.assertEqual((bound["date_basis"], bound["date"]), ("record", {"start_year": 1950, "end_year": None}))
        self.assertIsNone(self.bind(attestation())["etymological_set"])

    def test_date_basis_inherits_single_reference_fieldwork(self):
        bound = self.bind(attestation(cited_references=["survey-1999"]))
        self.assertEqual(bound["date_basis"], "reference_fieldwork")
        self.assertEqual(bound["date"], {"start_year": 1997, "end_year": 1998})
        for cited in ([], ["notes-2001"], ["survey-1999", "notes-2001"]):
            with self.subTest(cited=cited):
                bound = self.bind(attestation(cited_references=cited))
                self.assertIsNone(bound["date_basis"])
                self.assertIsNone(bound["date"])

    def test_context_carries_verification_and_basis(self):
        [bound] = _bind_records([ContextInput(**trade(cited_references=["survey-1999"]))], graph(), "run-1",
                                role="primary", references=REFERENCES)
        self.assertEqual(bound["verification"], UNCHECKED)
        self.assertEqual(bound["date_basis"], "reference_fieldwork")
        self.assertNotIn("etymological_set", bound)

    def test_reconstruction_binding(self):
        [bound] = _bind_records([ReconstructionInput(**reconstruction(etymological_set="set-a",
                                                                      cited_references=["survey-1999"]))],
                                lexical_graph(), "run-1", role="primary", kind="reconstructions")
        self.assertTrue(bound["id"].startswith("reconstructions-"))
        self.assertEqual(set(bound), {"id", "original_form", "proto_language", "gloss", "etymological_set",
                                      "cited_references", "source_family", "assertion_ids", "row_slot", "evidence"})
        for row in (reconstruction(original_form="*sana"), reconstruction(assertion_ids=["sense"])):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "A reconstruction requires"):
                _bind_records([ReconstructionInput(**row)], lexical_graph(), "run-1", role="primary",
                              kind="reconstructions")

    def test_registries_sorted_and_place_geometry_validated(self):
        body = edition(sets=list(reversed(SETS)), places=[
            {"key": "zz", "name": "Z", "kind": "region", "location": {**POINT, "geometry": {
                "type": "Polygon", "coordinates": [[[150, 7], [150, 8], [151, 8], [150, 7]]]}}}, PLACES[0]])
        registries = bind_registries(body)
        self.assertEqual([row["key"] for row in registries["sets"]], ["set-a", "set-b"])
        self.assertEqual([row["key"] for row in registries["places"]], ["example-island", "zz"])
        ring = registries["places"][1]["location"]["geometry"]["coordinates"][0]
        self.assertEqual(ring, [[150, 7], [151, 8], [150, 8], [150, 7]])  # exterior ring made counter-clockwise
        with self.assertRaisesRegex(ValueError, "WGS 84"):
            bind_registries(edition(places=[{"key": "p", "name": "P", "kind": "island",
                                             "location": {**POINT, "geometry": {"type": "Point", "coordinates": [200, 0]}}}]))

    def test_merge_registries(self):
        baseline = {"sets": SETS[:1], "references": REFERENCES, "places": PLACES[:1], "coverage": [],
                    "reconstructions": [{"id": "reconstructions-1", "original_form": "*sanu"}]}
        merged = merge_registries(baseline, {"sets": SETS, "places": [PLACES[1], PLACES[0]], "references": [],
                                             "coverage": []})
        self.assertEqual(merged["sets"], SETS)
        self.assertEqual([row["key"] for row in merged["places"]], ["example-island", "other-atoll"])
        self.assertEqual(merged["references"], sorted(REFERENCES, key=lambda row: row["key"]))
        self.assertEqual(merged["reconstructions"], baseline["reconstructions"])
        self.assertEqual(merge_registries({}, {"sets": SETS})["places"], [])  # v1 baseline has no registries
        with self.assertRaisesRegex(ValueError, "sets entry 'set-a' differs"):
            merge_registries(baseline, {"sets": [{**SETS[0], "label": "Renamed"}]})


class GisV2Tests(unittest.TestCase):
    def record(self, **fields):
        return {"id": "attestations-1", "place_id": "example-island", "location": None, "gis_cleared": True,
                "original_form": "sano", "language_variety": None, "sense_class": "plant",
                "reported_place": "Example Island", "cited_references": ["survey-1999"],
                "verification": UNCHECKED, "etymological_set": "set-a", "date": None,
                "evidence": {"id": "ev-lex", "run_id": "run-1", "title": "Synthetic survey", "source_version_id": "v1",
                             "locator": {"kind": "page", "page": "7"}, "source_locator": None}, **fields}

    def layers(self, attestations, contexts=(), places=None):
        manifest, files = build_layers(attestations, list(contexts), places=places, root_url="/gis/", edition_id="e",
                                       graph_sha256="g", baseline=None, synthetic=True)
        self.assertEqual([layer["id"] for layer in manifest["layers"]],
                         ["attestations", "cultivation", "trade", "archaeology"])
        return {layer["id"]: layer["excluded"] for layer in manifest["layers"]}, {
            name: __import__("json").loads(files[name + ".geojson"])["features"] for name in
            ("attestations", "cultivation", "trade", "archaeology")}

    def place(self, **fields):
        return {"key": "example-island", "name": "Example Island", "kind": "island", "island_type": "atoll",
                "island_type_source": "Survey 1999", "location": POINT, "match_status": "reviewed",
                "reviewed_by": "fixture", "glottocode": None, "geonames_id": None, **fields}

    def test_place_geometry_and_properties(self):
        _, features = self.layers([self.record()], places=[self.place()])
        [feature] = features["attestations"]
        self.assertEqual(feature["geometry"], POINT["geometry"])
        properties = feature["properties"]
        self.assertEqual((properties["geometry_basis"], properties["island_type"], properties["place_kind"]),
                         ("place", "atoll", "island"))
        self.assertEqual((properties["verification_status"], properties["cited_references"],
                          properties["etymological_set"]), ("not_checked", ["survey-1999"], "set-a"))

    def test_record_geometry_wins(self):
        own = {**POINT, "geometry": {"type": "Point", "coordinates": [151.0, 7.0]}, "precision": "site"}
        _, features = self.layers([self.record(location=own)], places=[self.place(match_status="proposed")])
        properties = features["attestations"][0]["properties"]
        self.assertEqual((properties["geometry_basis"], properties["geometry_precision"]), ("record", "site"))
        self.assertEqual(properties["island_type"], "atoll")

    def test_exclusions(self):
        excluded, features = self.layers([self.record()], places=[self.place(match_status="proposed")])
        self.assertEqual(excluded["attestations"], {"place_not_reviewed": 1})
        excluded, _ = self.layers([self.record(gis_cleared=False)], places=[self.place()])
        self.assertEqual(excluded["attestations"], {"not_cleared_for_gis": 1})
        excluded, _ = self.layers([self.record()], places=[self.place(location=None)])
        self.assertEqual(excluded["attestations"], {"no_reviewed_geometry": 1})
        excluded, _ = self.layers([self.record()])
        self.assertEqual(excluded["attestations"], {"no_reviewed_geometry": 1})

    def test_multi_place_context_does_not_borrow_place_geometry(self):
        context = {**self.record(id="cultivation-1", kind="cultivation", label="Growing",
                                 place_ids=["example-island", "other-atoll"]), "place_id": None}
        excluded, _ = self.layers([], [context], places=[self.place(), self.place(key="other-atoll")])
        self.assertEqual(excluded["cultivation"], {"no_reviewed_geometry": 1})
        _, features = self.layers([], [{**context, "place_ids": ["example-island"]}], places=[self.place()])
        properties = features["cultivation"][0]["properties"]
        self.assertEqual(properties["geometry_basis"], "place")
        self.assertNotIn("etymological_set", properties)

    def test_v1_record_without_new_keys(self):
        record = self.record(location=POINT)
        for key in ("cited_references", "verification", "etymological_set"):
            record.pop(key)
        _, features = self.layers([record])
        properties = features["attestations"][0]["properties"]
        self.assertEqual((properties["verification_status"], properties["cited_references"],
                          properties["geometry_basis"]), ("not_checked", [], "record"))
        self.assertNotIn("island_type", properties)


if __name__ == "__main__":
    unittest.main()


class EditionAssemblyTests(unittest.TestCase):
    """The steps of create_edition, without the store: contract -> binding -> analysis -> GIS."""

    def test_bound_records_feed_the_analysis_and_the_feed(self):
        from app.repository.turmeric_pilot.inference import METHOD, analyze

        places = [{**PLACES[0], "island_type": "high_island", "island_type_source": "Survey 1999", "location": POINT,
                   "match_status": "reviewed", "reviewed_by": "fixture"}, PLACES[1]]
        body = edition(
            sets=SETS, references=REFERENCES, places=places,
            attestations=[attestation(etymological_set="set-a", cited_references=["survey-1999"], gis_cleared=True,
                                      verification={"status": "confirmed", "reference": "survey-1999",
                                                    "checked_by": "fixture", "locator": "p. 7"})],
            reconstructions=[reconstruction(etymological_set="set-a")],
            coverage=[{"reference": "survey-1999", "place_id": "other-atoll", "sense_class": "plant",
                       "status": "asked_none_recorded", "checked_by": "fixture"}],
            hypothesis={"statement": "Synthetic", "agreed_by": "fixture",
                        "set_claims": [{"etymological_set": "set-a", "expected_sense": "plant", "note": "Synthetic"}],
                        "extent_claims": [{"narrow_set": "set-a", "wide_set": "set-b", "note": "Synthetic"}]})
        registries = bind_registries(body)
        merged = merge_registries({}, registries)  # a baseline without registries, as sealed under contract 1
        self.assertEqual({name: merged[name] for name in registries}, registries)
        attestations = _bind_records(body.attestations, lexical_graph(), "run-1", role="primary", kind="attestations",
                                     references=registries["references"])
        reconstructions = _bind_records(body.reconstructions, lexical_graph(), "run-1", role="primary",
                                        kind="reconstructions")
        report = analyze(attestations, [], body.hypothesis.model_dump(), places=registries["places"],
                         coverage=registries["coverage"], sets=registries["sets"], reconstructions=reconstructions)
        self.assertEqual(report["method"], METHOD)
        in_set = report["by_set"]["set-a"]
        self.assertEqual(in_set["attestation_ids"], [attestations[0]["id"]])
        self.assertEqual(in_set["island_type_place_ids"], {"high_island": ["example-island"]})
        self.assertEqual(in_set["verification_counts"]["confirmed"], 1)
        self.assertEqual(in_set["reconstruction_ids"], [reconstructions[0]["id"]])
        self.assertEqual(report["by_set"]["set-b"]["attestation_count"], 0)
        self.assertEqual(report["set_sense_exceptions"], [])
        self.assertFalse(report["extent_checks"][0]["holds"])  # set-a is attested where set-b is not
        self.assertEqual(report["source_coverage"]["by_status"]["asked_none_recorded"], 1)
        self.assertEqual(attestations[0]["date_basis"], "reference_fieldwork")
        manifest, files = build_layers(attestations, [], places=registries["places"], root_url="/gis/",
                                       edition_id="e", graph_sha256="g", baseline=None, synthetic=True)
        self.assertEqual(manifest["layers"][0]["count"], 1)
        feature = __import__("json").loads(files["attestations.geojson"])["features"][0]
        self.assertEqual((feature["properties"]["geometry_basis"], feature["properties"]["island_type"],
                          feature["properties"]["verification_status"], feature["properties"]["start_year"]),
                         ("place", "high_island", "confirmed", 1997))
