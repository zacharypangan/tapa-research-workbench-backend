"""Draft edition generation and spreadsheet review round trip; synthetic data, no server or network."""

import copy
import csv
import io
import random
import unittest

from app.repository.turmeric_pilot.contracts import EditionInput
from app.repository.turmeric_pilot.draft import CSV_COLUMNS, apply_review_csv, draft_edition, draft_to_csv
from app.repository.turmeric_pilot.editions import _bind_records

QUOTE = "In the Example Island survey, wela is the root and sano the dye; dye cakes went from Example Island to Other Atoll."
OK = {"inclusion_review_status": "accepted_for_inclusion", "polarity": "positive", "epistemic_kind": "source_report"}


def claim(identifier, subject, predicate, *, evidence=("ev-1",), version="v1", **fields):
    return {"assertion_id": identifier, "source_version_id": version, "subject_id": subject, "predicate": predicate,
            "evidence_ids": list(evidence), **OK, **fields}


def make_graph():
    entities = [
        {"entity_id": "w-sano", "entity_type": "WordForm", "label_original": "sano"},
        {"entity_id": "w-wela", "entity_type": "WordForm", "label_original": "wela"},
        {"entity_id": "s-dye", "entity_type": "Sense", "label_original": "dye"},
        {"entity_id": "s-root", "entity_type": "Sense", "label_original": "root"},
        {"entity_id": "s-food", "entity_type": "Sense", "label_original": "food"},
        {"entity_id": "ref-dye", "entity_type": "Referent", "label_original": "dye cake"},
        {"entity_id": "p-ex", "entity_type": "Place", "label_original": "Example Island"},
        {"entity_id": "p-oa", "entity_type": "Place", "label_original": "Other Atoll"},
        {"entity_id": "v-ex", "entity_type": "Variety", "label_original": "Example language"},
        {"entity_id": "trade", "entity_type": "TradeObservation", "label_original": "Dye exchange"},
        {"entity_id": "crop", "entity_type": "CultivationObservation", "label_original": "Root garden"},
    ]
    assertions = [
        claim("a-sano-sense", "w-sano", "has_sense", object_id="s-dye"),
        claim("a-sano-sense2", "w-sano", "has_sense", object_id="s-food"),
        claim("a-sano-var", "w-sano", "attested_in_variety", object_id="v-ex"),
        claim("a-dye-ref", "s-dye", "sense_refers_to", object_id="ref-dye"),
        claim("a-dye-at", "s-dye", "sense_reported_at", object_id="p-ex"),
        claim("a-wela-lit", "w-wela", "records_word_form", value="wela"),
        claim("a-trade-from", "trade", "trade_from", object_id="p-ex"),
        claim("a-trade-to", "trade", "trade_to", object_id="p-oa"),
        claim("a-crop-at", "crop", "reported_at", object_id="p-ex"),
    ]
    return {
        "evidence": [{"evidence_id": "ev-1", "unit_id": "u1", "source_id": "s1", "source_version_id": "v1",
                      "verification": "exact_substring_checked", "text": QUOTE, "locator": {"kind": "page", "page": "3"}}],
        "sources": [{"source_id": "s1", "origin": "primary", "title": "Synthetic survey",
                     "source_locator": "workbench:material/m/file/f", "raw_sha256": "c" * 64}],
        "entities": entities, "assertions": assertions,
    }


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text, newline="")))


def write_rows(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def public(row):
    return {key: value for key, value in row.items() if not key.startswith("_")}


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.graph = make_graph()
        self.draft = draft_edition(self.graph)

    def test_rows_follow_text_order_and_sense_split(self):
        forms = [(r["row_slot"], r["original_form"], r["sense_description"]) for r in self.draft["attestations"]]
        self.assertEqual(forms, [(0, "wela", ""), (1, "sano", "dye"), (2, "sano", "food")])

    def test_word_form_with_only_literal_claim(self):
        wela = self.draft["attestations"][0]
        self.assertEqual(wela["assertion_ids"], ["a-wela-lit"])
        self.assertEqual((wela["referent"], wela["reported_place"], wela["language_variety"]), (None, None, None))

    def test_prefilled_values_and_unguessed_judgments(self):
        dye = self.draft["attestations"][1]
        self.assertEqual(dye["assertion_ids"], ["a-dye-at", "a-dye-ref", "a-sano-sense", "a-sano-var"])
        self.assertEqual((dye["language_variety"], dye["reported_place"], dye["referent"]),
                         ("Example language", "Example Island", "dye cake"))
        self.assertEqual((dye["sense_class"], dye["source_family"], dye["place_id"], dye["etymological_set"]),
                         ("unclear", None, None, None))
        self.assertEqual((dye["cited_references"], dye["gis_cleared"], dye["date"], dye["verification"]), ([], False, None, None))
        self.assertEqual((dye["_quote"], dye["_locator"]), (QUOTE, {"kind": "page", "page": "3"}))
        food = self.draft["attestations"][2]
        self.assertEqual(food["assertion_ids"], ["a-sano-sense2", "a-sano-var"])
        self.assertIsNone(food["reported_place"])

    def test_contexts(self):
        crop, trade = self.draft["contexts"]
        self.assertEqual((crop["kind"], crop["label"], crop["place_label"], crop["row_slot"]),
                         ("cultivation", "Root garden", "Example Island", 0))
        self.assertEqual((trade["kind"], trade["label"], trade["place_label"], trade["row_slot"]),
                         ("trade", "Dye exchange", "Example Island; Other Atoll", 1))
        self.assertEqual((trade["_trade_from"], trade["_trade_to"]), (["Example Island"], ["Other Atoll"]))
        self.assertEqual(trade["assertion_ids"], ["a-trade-from", "a-trade-to"])
        self.assertEqual((trade["place_ids"], trade["route_documented"], trade["gis_cleared"]), ([], False, False))
        self.assertNotIn("_trade_from", crop)
        self.assertEqual(self.draft["skipped"], [])

    def test_unplaceable_assertions_are_skipped_with_reasons(self):
        graph = make_graph()
        graph["evidence"].append({"evidence_id": "ev-2", "unit_id": "u2", "source_id": "s1", "source_version_id": "v1",
                                  "verification": "not_checked", "text": "sano again", "locator": {}})
        graph["entities"].append({"entity_id": "place-form", "entity_type": "Place", "label_original": "Example Island"})
        graph["assertions"] += [
            claim("x-pending", "w-sano", "has_sense", inclusion_review_status="pending_review"),
            claim("x-rejected", "w-sano", "has_sense", inclusion_review_status="rejected"),
            claim("x-negative", "w-sano", "has_sense", polarity="negative"),
            claim("x-unchecked", "w-sano", "has_sense", evidence=("ev-2",)),
            claim("x-subject", "p-ex", "has_sense"),
            claim("x-version", "w-sano", "has_sense", version="v2"),
        ]
        draft = draft_edition(graph)
        reasons = {row["assertion_id"]: row["reason"] for row in draft["skipped"]}
        self.assertEqual(sorted(reasons), ["x-negative", "x-pending", "x-rejected", "x-subject", "x-unchecked", "x-version"])
        self.assertIn("pending_review", reasons["x-pending"])
        self.assertIn("rejected", reasons["x-rejected"])
        self.assertIn("negative", reasons["x-negative"])
        self.assertIn("exact-checked", reasons["x-unchecked"])
        self.assertIn("not a word form or observation", reasons["x-subject"])
        self.assertIn("source version", reasons["x-version"])
        self.assertEqual(draft["attestations"], self.draft["attestations"])

    def test_form_missing_from_text_is_not_a_row(self):
        graph = make_graph()
        graph["entities"].append({"entity_id": "w-ghost", "entity_type": "WordForm", "label_original": "zzz"})
        graph["assertions"].append(claim("a-ghost", "w-ghost", "has_sense"))
        draft = draft_edition(graph)
        self.assertEqual([r["original_form"] for r in draft["attestations"]], ["wela", "sano", "sano"])
        self.assertEqual([row["assertion_id"] for row in draft["skipped"]], ["a-ghost"])

    def test_interpretations_do_not_prefill_source_facts(self):
        graph = make_graph()
        graph["assertions"] += [
            claim("guess-sense", "w-wela", "has_sense", object_id="s-food", epistemic_kind="project_hypothesis"),
            claim("guess-place", "s-dye", "sense_reported_at", object_id="p-oa", epistemic_kind="author_interpretation"),
        ]
        result = draft_edition(graph)
        self.assertEqual(result["attestations"], self.draft["attestations"])
        self.assertEqual(result["skipped"], [
            {"assertion_id": "guess-place", "reason": "not a source report"},
            {"assertion_id": "guess-sense", "reason": "not a source report"},
        ])

    def test_distinct_quotes_on_same_locator_allocate_unique_slots(self):
        graph = make_graph()
        graph["evidence"].append({**graph["evidence"][0], "evidence_id": "ev-2", "text": "wela and a root garden"})
        graph["assertions"] += [
            claim("a-wela-second", "w-wela", "has_sense", object_id="s-root", evidence=("ev-2",)),
            claim("a-crop-second", "crop", "reported_at", object_id="p-ex", evidence=("ev-2",)),
        ]
        result = draft_edition(graph)
        rows = [{**public(row), "source_family": "survey"} for row in result["attestations"] if row["sense_description"]]
        contexts = [{**public(row), "source_family": "survey"} for row in result["contexts"]]
        body = EditionInput(reviewed_by="fixture", attestations=rows, contexts=contexts)
        bound = _bind_records(body.attestations, graph, "run-1", role="primary", kind="attestations")
        bound += _bind_records(body.contexts, graph, "run-1", role="primary")
        self.assertEqual(len(bound), len({row["id"] for row in bound}))
        self.assertEqual([row["row_slot"] for row in bound if row.get("kind") == "cultivation"], [0, 2])

    def test_order_independence(self):
        for seed in range(5):
            graph, rng = copy.deepcopy(self.graph), random.Random(seed)
            for key in graph:
                rng.shuffle(graph[key])
            self.assertEqual(draft_edition(graph), self.draft)


class CsvTests(unittest.TestCase):
    def setUp(self):
        self.graph = make_graph()
        self.draft = draft_edition(self.graph)
        self.text = draft_to_csv(self.draft)

    def test_header_and_identifiers(self):
        self.assertEqual(self.text.splitlines()[0], "row,original_form,quote,sense_description,sense_class,use,"
                         "english_gloss,referent,language_variety,reported_place,place_id,etymological_set,"
                         "cited_source_printed,cited_references,source_family,start_year,end_year,gis_cleared,verification_status,"
                         "verification_reference,checked_by,verification_locator,verification_note")
        self.assertNotIn("\r", self.text)
        self.assertEqual([r["row"] for r in rows_of(self.text)], ["ev-1#0", "ev-1#1", "ev-1#2"])

    def test_round_trip_without_edits(self):
        result = apply_review_csv(self.draft, self.text, reviewed_by="tester")
        self.assertEqual(result["reviewed_by"], "tester")
        self.assertEqual(result["attestations"], [public(r) for r in self.draft["attestations"]])
        self.assertEqual(result["contexts"], [public(r) for r in self.draft["contexts"]])
        self.assertTrue(all(not k.startswith("_") for r in [*result["attestations"], *result["contexts"]] for k in r))

    def test_edits_are_applied(self):
        rows = rows_of(self.text)
        rows[1].update({"sense_class": "processed_product", "etymological_set": "set-a", "cited_references": " ref-1; ref-2 ;",
                        "source_family": "survey", "start_year": "1950", "gis_cleared": "YES", "place_id": "example-island",
                        "verification_status": "confirmed", "verification_reference": "ref-1", "checked_by": "tester",
                        "verification_locator": "p. 3", "use": "dyeing", "english_gloss": "dye"})
        rows[2]["verification_status"] = "not_checked"
        result = apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
        row = result["attestations"][1]
        self.assertEqual((row["sense_class"], row["etymological_set"], row["cited_references"], row["source_family"]),
                         ("processed_product", "set-a", ["ref-1", "ref-2"], "survey"))
        self.assertEqual((row["date"], row["gis_cleared"], row["place_id"], row["use"]),
                         ({"start_year": 1950, "end_year": None}, True, "example-island", "dyeing"))
        self.assertEqual(row["verification"], {"status": "confirmed", "reference": "ref-1", "checked_by": "tester",
                                               "locator": "p. 3", "note": None})
        self.assertIsNone(result["attestations"][2]["verification"])
        rows[2]["verification_note"] = "see page"
        again = apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
        self.assertEqual(again["attestations"][2]["verification"]["status"], "not_checked")
        self.assertEqual(again["attestations"][2]["verification"]["note"], "see page")

    def test_errors_name_the_row(self):
        def failing(edit, fragment):
            rows = rows_of(self.text)
            edit(rows)
            with self.assertRaises(ValueError) as caught:
                apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
            self.assertIn(fragment, str(caught.exception))
        failing(lambda r: r[0].update(row="ev-9#0"), "ev-9#0")
        failing(lambda r: r.append(dict(r[1])), "ev-1#1")
        failing(lambda r: r[2].update(original_form="sanoo"), "ev-1#2")
        failing(lambda r: r[1].update(start_year="19x0"), "ev-1#1")
        failing(lambda r: r[0].update(end_year="1950.5"), "ev-1#0")
        failing(lambda r: r[1].update(gis_cleared="maybe"), "ev-1#1")
        with self.assertRaises(ValueError):
            apply_review_csv(self.draft, "row,original_form\n", reviewed_by="tester")

    def test_old_review_csv_without_optional_helper(self):
        rows = rows_of(self.text)
        columns = [name for name in CSV_COLUMNS if name != "cited_source_printed"]
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        result = apply_review_csv(self.draft, out.getvalue(), reviewed_by="tester")
        self.assertEqual(result["attestations"], [public(row) for row in self.draft["attestations"]])
        self.assertTrue(all("cited_source_printed" not in row for row in result["attestations"]))

    def test_malformed_csv_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "malformed"):
            apply_review_csv(self.draft, self.text + '"unterminated', reviewed_by="tester")
        with self.assertRaisesRegex(ValueError, "duplicate columns"):
            apply_review_csv(self.draft, self.text.replace("row,original_form", "row,row", 1), reviewed_by="tester")

    def test_boolean_spellings(self):
        for text, expected in [("yes", True), ("True", True), ("1", True), ("NO", False), ("false", False), ("0", False), ("", False)]:
            rows = rows_of(self.text)
            rows[0]["gis_cleared"] = text
            result = apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
            self.assertIs(result["attestations"][0]["gis_cleared"], expected)

    def test_deleted_row_is_omitted(self):
        rows = rows_of(self.text)
        del rows[1]
        result = apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
        self.assertEqual([(r["original_form"], r["row_slot"]) for r in result["attestations"]], [("wela", 0), ("sano", 2)])
        self.assertEqual(len(result["contexts"]), 2)

    def test_reviewed_draft_validates_and_binds(self):
        rows = rows_of(self.text)
        for row in rows:
            row.update(source_family="survey", sense_class="plant", cited_references="ref-1")
            if not row["sense_description"]:
                row["sense_description"] = "root"
        rows[1].update(etymological_set="set-a", reported_place="Example Island", place_id="example-island")
        result = apply_review_csv(self.draft, write_rows(rows), reviewed_by="tester")
        for context in result["contexts"]:
            context["source_family"] = "survey"
        registries = {"sets": [{"key": "set-a", "label": "Set A", "assigned_by": "Synthetic study"}],
                      "references": [{"key": "ref-1", "citation": "Synthetic survey"}]}
        body = EditionInput(**{**result, **registries})
        references = [dict(r) for r in registries["references"]]
        bound = _bind_records(body.attestations, self.graph, "run-1", role="primary", kind="attestations",
                              references=references)
        self.assertEqual([r["original_form"] for r in bound], ["wela", "sano", "sano"])
        self.assertEqual(bound[1]["etymological_set"], "set-a")
        bound_contexts = _bind_records(body.contexts, self.graph, "run-1", role="primary", references=references)
        self.assertEqual(sorted(r["kind"] for r in bound_contexts), ["cultivation", "trade"])


if __name__ == "__main__":
    unittest.main()
