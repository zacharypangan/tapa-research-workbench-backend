"""Contract rules and documented trade-route binding; no server, model or network."""

import unittest

from pydantic import ValidationError

from app.repository.turmeric_pilot.contracts import MAX_EDITION_RECORDS, ContextInput, EditionInput
from app.repository.turmeric_pilot.editions import _bind_records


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


if __name__ == "__main__":
    unittest.main()
