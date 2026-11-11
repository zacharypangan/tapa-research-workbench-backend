"""Synthetic sense retrieval and hypothesis evidence checks; no model or network."""

import asyncio
import unittest

from app.repository.turmeric_pilot.connection import evaluate_rankings, related_records
from app.repository.turmeric_pilot.inference import analyze, compare


def years(start, end):
    return {"start_year": start, "end_year": end}


def attestation(record_id, sense_class, description, **fields):
    return {
        "id": record_id, "original_form": "sáno", "language_variety": "Synthetic variety",
        "place_id": "fixture-island", "date": years(1900, 1905),
        "sense_class": sense_class, "sense_description": description,
        "source_family": "study", "evidence": {"id": f"cite:{record_id}"},
        **fields,
    }


def context(record_id, kind, **fields):
    return {
        "id": record_id, "kind": kind, "place_ids": ["fixture-island"],
        "date": years(1905, 1910), "source_family": "survey",
        "evidence": {"id": f"cite:{record_id}"},
        **fields,
    }


class RelatedRecordsTests(unittest.IsolatedAsyncioTestCase):
    async def test_same_gloss_does_not_merge_and_rankings_have_auditable_evidence(self):
        records = [
            attestation("anchor", "plant", "living rhizome", english_gloss="turmeric"),
            attestation("cake", "processed_product", "dried cake", english_gloss="turmeric"),
            attestation("herb", "plant", "growing herb", original_form="wɛ́"),
            attestation("dye", "other_referent", "red color from a vine"),
        ]
        calls = []

        async def embed(text, *, task_type):
            calls.append((text, task_type))
            return [1.0, 0.0] if "rhizome" in text or "herb" in text else [0.0, 1.0]

        result = await related_records(records, "anchor", embed=embed, model="synthetic")
        self.assertEqual(result["semantic_status"], "ready")
        self.assertEqual(result["query"]["evidence"]["id"], "cite:anchor")
        self.assertEqual([hit["record"]["id"] for hit in result["keyword"]], ["cake"])
        self.assertEqual(result["semantic"][0]["record"]["evidence"]["id"], "cite:herb")
        self.assertEqual({task for _, task in calls}, {"RETRIEVAL_QUERY", "RETRIEVAL_DOCUMENT"})
        self.assertFalse(any("sáno" in value for value, _ in calls))
        self.assertEqual({hit["record"]["id"] for hit in result["semantic"]}, {"cake", "dye", "herb"})
        scored = evaluate_rankings(result, {"herb": "same_sense", "cake": "unrelated"})
        self.assertEqual(scored["keyword"]["plant_product_false_matches"], 1)
        self.assertEqual(scored["semantic"]["useful"], 1)
        self.assertEqual(scored["semantic"]["unreviewed"], 1)

    async def test_top_five_ties_stable_and_semantic_failure_preserves_lexical_baseline(self):
        records = [attestation(str(i), "plant", "living plant") for i in range(8)]
        with self.assertRaises(FileNotFoundError):
            await related_records(records, "unknown")
        lexical = await related_records(records[::-1], "0")
        self.assertEqual([hit["record"]["id"] for hit in lexical["keyword"]], list("12345"))
        self.assertEqual(lexical["semantic_status"], "unavailable")
        self.assertEqual(lexical["semantic_reason"], "disabled")

        async def bad_dimension(text, *, task_type):
            return [1.0, 1.0] if task_type == "RETRIEVAL_QUERY" else [1.0]

        malformed = await related_records(records, "0", embed=bad_dimension)
        self.assertEqual(malformed["keyword"], lexical["keyword"])
        self.assertEqual(malformed["semantic"], [])
        self.assertEqual(malformed["semantic_status"], "unavailable")
        self.assertEqual(malformed["semantic_reason"], "invalid_response")

        active = high_water = 0

        async def embed(text, *, task_type):
            nonlocal active, high_water
            active += 1
            high_water = max(high_water, active)
            await asyncio.sleep(0)
            active -= 1
            return [1.0, 1.0]

        distinct = [{**row, "use": row["id"]} for row in records]
        ranked = await related_records(distinct, "0", embed=embed)
        self.assertLessEqual(high_water, 3)
        self.assertEqual([hit["record"]["id"] for hit in ranked["semantic"]], list("12345"))


class EvidenceComparisonTests(unittest.TestCase):
    def test_overlap_uses_dates_and_canonical_islands_and_counts_source_families(self):
        attested = [
            attestation("plant", "plant", "living plant"),
            attestation("restated", "plant", "living plant", date=years(1905, 1905)),
            attestation("processed", "processed_product", "cake"),
            attestation("unknown", "unclear", "uncertain sense", place_id=None, date=None),
        ]
        compared = [
            context("cultivation", "cultivation"),
            context("trade", "trade", source_family="study", place_ids=["fixture-island", "another-island"]),
            context("late-trade", "trade", date=years(1990, 2000)),
            context("archaeology", "archaeology", date=years(None, 1905)),
        ]
        result = analyze(attested, compared)
        self.assertEqual(result["by_sense"]["plant"]["attestation_count"], 2)
        self.assertEqual(result["by_sense"]["plant"]["source_family_count"], 1)
        self.assertEqual(result["by_sense"]["plant"]["island_ids"], ["fixture-island"])
        self.assertEqual(result["coverage"]["source_family_count"], 2)
        self.assertEqual(result["coverage"]["unresolved_place_ids"], ["unknown"])
        self.assertEqual(result["coverage"]["unresolved_date_ids"], ["unknown"])
        self.assertEqual(result["coverage"]["open_ended_date_ids"], ["archaeology"])
        plant = [row for row in result["overlaps"] if row["attestation_id"] == "plant"]
        self.assertEqual({row["context_id"]: row["temporal_status"] for row in plant}, {
            "archaeology": "unknown", "cultivation": "overlap", "late-trade": "disjoint", "trade": "overlap",
        })
        family_pairs = result["by_sense"]["plant"]["independent_contemporaneous_family_pairs"]
        self.assertEqual(family_pairs["cultivation"], [["study", "survey"]])
        self.assertEqual(family_pairs["trade"], [])
        self.assertEqual(result["conflicts"][0]["premise_ids"], ["plant", "processed", "restated"])
        # No registered hypothesis: describe the evidence, run no tension checks.
        self.assertEqual(result["counterexamples"], [])
        self.assertIn("No hypothesis predictions are registered, so no tension checks were run.", result["limitations"])
        self.assertEqual(analyze(attested[::-1], compared[::-1]), result)

    def test_baseline_comparison_retains_changed_referent_and_missing_date(self):
        records = [attestation("anchor", "plant", "living plant")]
        contexts = [context("trade", "trade")]
        baseline = analyze(records, contexts)
        augmented = analyze(records + [
            attestation("changed-referent", "other_referent", "different dye plant",
                        place_id="new-island", date=None, source_family="augmentation"),
        ], contexts)
        diff = compare(baseline, augmented)
        self.assertEqual(diff["by_sense"]["other_referent"]["added_island_ids"], ["new-island"])
        self.assertEqual(diff["by_sense"]["other_referent"]["attestation_count_delta"], 1)
        self.assertEqual(diff["by_sense"]["plant"]["island_count_delta"], 0)
        self.assertEqual(diff["added_overlap_ids"], [])
        self.assertEqual(augmented["coverage"]["unresolved_date_ids"], ["changed-referent"])
        self.assertFalse(augmented["conflicts"])


def hypothesis(*rules):
    return {"statement": "Synthetic prediction", "agreed_by": "fixture",
            "tension_rules": [{"sense_class": sense, "place_role": role, "note": "synthetic"} for sense, role in rules]}


class HypothesisAndDistributionTests(unittest.TestCase):
    def test_exporting_island_is_not_a_tension_for_plant_terms(self):
        """A plant term where turmeric is grown and exported fits a trade-diffusion reading."""
        records = [
            attestation("plant-high", "plant", "living plant", place_id="high-island"),
            attestation("product-atoll", "processed_product", "dye cake", place_id="atoll"),
        ]
        contexts = [
            context("trade", "trade", place_ids=["atoll", "high-island"],
                    origin_place_ids=["high-island"], destination_place_ids=["atoll"]),
            context("grown", "cultivation", place_ids=["high-island"]),
        ]
        spec = hypothesis(("plant", "trade_destination"), ("processed_product", "cultivation"))
        result = analyze(records, contexts, spec)
        self.assertEqual(result["counterexamples"], [])
        roles = {(row["attestation_id"], row["place_role"]) for row in result["overlaps"]}
        self.assertEqual(roles, {("plant-high", "trade_origin"), ("plant-high", "cultivation"),
                                 ("product-atoll", "trade_destination")})
        # The same plant term on the importing atoll is a tension under this rule.
        flagged = analyze(records + [attestation("plant-atoll", "plant", "living plant", place_id="atoll")],
                          contexts, spec)
        self.assertEqual([(row["kind"], row["place_id"], row["premise_ids"]) for row in flagged["counterexamples"]],
                         [("plant_at_trade_destination", "atoll", ["plant-atoll", "trade"])])
        self.assertEqual(flagged["hypothesis"], spec)

    def test_unspecified_trade_role_matches_only_its_own_rule(self):
        records = [attestation("plant", "plant", "living plant")]
        contexts = [context("trade", "trade")]
        self.assertEqual(analyze(records, contexts, hypothesis(("plant", "trade_destination")))["counterexamples"], [])
        matched = analyze(records, contexts, hypothesis(("plant", "trade_unspecified")))["counterexamples"]
        self.assertEqual([row["kind"] for row in matched], ["plant_at_trade_unspecified"])

    def test_undated_rule_matches_are_reported_separately(self):
        records = [attestation("plant", "plant", "living plant", date=None)]
        result = analyze(records, [context("grown", "cultivation")], hypothesis(("plant", "cultivation")))
        self.assertEqual(result["counterexamples"], [])
        self.assertEqual([row["temporal_status"] for row in result["undated_rule_matches"]], ["unknown"])

    def test_distribution_separates_plant_product_and_both(self):
        records = [
            attestation("p1", "plant", "living plant", place_id="a"),
            attestation("p2", "plant", "living plant", place_id="b"),
            attestation("d2", "processed_product", "dye", place_id="b"),
            attestation("d3", "processed_product", "dye", place_id="c"),
            attestation("u4", "unclear", "turmeric", place_id="d"),
            attestation("none", "plant", "living plant", place_id=None),
        ]
        contexts = [context("trade", "trade", place_ids=["b", "c"], origin_place_ids=["b"], destination_place_ids=["c"])]
        result = analyze(records, contexts)["distribution"]
        self.assertEqual(result["plant_only_island_ids"], ["a"])
        self.assertEqual(result["processed_product_only_island_ids"], ["c"])
        self.assertEqual(result["plant_and_processed_product_island_ids"], ["b"])
        self.assertEqual(result["other_or_unclear_only_island_ids"], ["d"])
        self.assertEqual(result["documented_roles_by_island"], {"b": ["trade_origin"], "c": ["trade_destination"]})

    def test_open_ended_dates_prove_disjointness_but_not_overlap(self):
        late = attestation("late", "plant", "living plant", date=years(1960, None))
        early = attestation("early", "plant", "living plant", date=years(None, 1880))
        maybe = attestation("maybe", "plant", "living plant", date=years(1900, None))
        result = analyze([late, early, maybe], [context("grown", "cultivation", date=years(1890, 1950))])
        status = {row["attestation_id"]: row["temporal_status"] for row in result["overlaps"]}
        self.assertEqual(status, {"late": "disjoint", "early": "disjoint", "maybe": "unknown"})
        self.assertEqual(result["coverage"]["open_ended_date_ids"], ["early", "late", "maybe"])

    def test_comparison_reports_distribution_change_and_rejects_changed_hypothesis(self):
        spec = hypothesis(("plant", "trade_destination"))
        records = [attestation("p", "plant", "living plant", place_id="a")]
        baseline = analyze(records, [], spec)
        augmented = analyze(records + [attestation("d", "processed_product", "dye", place_id="a")], [], spec)
        diff = compare(baseline, augmented)
        self.assertEqual(diff["distribution"]["plant_only_island_ids"], {"added": [], "removed": ["a"]})
        self.assertEqual(diff["distribution"]["plant_and_processed_product_island_ids"], {"added": ["a"], "removed": []})
        with self.assertRaisesRegex(ValueError, "same registered hypothesis"):
            compare(baseline, analyze(records, [], None))
        with self.assertRaisesRegex(ValueError, "same turmeric inference method"):
            compare({**baseline, "method": "turmeric-evidence-comparison/1"}, augmented)


def checked(status, reference="survey-a", note=None):
    return {"status": status, "reference": reference, "checked_by": "fixture-reviewer", "locator": None, "note": note}


def place(key, island_type):
    return {"key": key, "name": key, "kind": "island", "island_type": island_type,
            "island_type_source": "fixture", "location": None, "match_status": "proposed"}


def covered(reference, place_id, sense_class, status):
    return {"reference": reference, "place_id": place_id, "sense_class": sense_class,
            "status": status, "checked_by": "fixture-reviewer", "locator": None, "note": None}


def reconstruction(record_id, proto_language, etymological_set=None):
    return {"id": record_id, "original_form": "*sano", "proto_language": proto_language, "gloss": "synthetic",
            "etymological_set": etymological_set, "cited_references": ["survey-a"], "source_family": "study"}


def in_set(record_id, set_key, sense_class, place_id, **fields):
    return attestation(record_id, sense_class, "synthetic", place_id=place_id, etymological_set=set_key,
                       cited_references=["survey-a"], **fields)


SETS = [{"key": key, "label": key, "assigned_by": "fixture", "note": None} for key in ("set-a", "set-b", "set-c")]
PLACES = [place("high-island", "high_island")] + [place(f"atoll-{n}", "atoll") for n in range(1, 5)]
RECORDS = [
    in_set("a1", "set-a", "plant", "high-island", verification=checked("confirmed")),
    in_set("a2", "set-a", "unclear", "atoll-1", verification=checked("differs", note="other sense")),
    in_set("a3", "set-a", "processed_product", "atoll-1"),
    in_set("b1", "set-b", "processed_product", "high-island", verification=checked("confirmed")),
    in_set("b2", "set-b", "processed_product", "atoll-1"),
    in_set("b3", "set-b", "processed_product", "atoll-2"),
    in_set("b4", "set-b", "processed_product", "atoll-3"),
    in_set("b5", "set-b", "processed_product", "atoll-4", verification=checked("not_found")),
    in_set("b6", "set-b", "processed_product", "region-x"),
    in_set("c1", "set-c", "plant", "atoll-2"),
    attestation("u1", "plant", "synthetic", place_id="high-island"),
]
COVERAGE = [
    covered("survey-a", "atoll-3", "plant", "not_covered"),
    covered("survey-b", "atoll-3", "plant", "asked_none_recorded"),
    covered("survey-a", "atoll-4", "plant", "not_covered"),
    covered("survey-b", "atoll-4", "processed_product", "asked_none_recorded"),
    covered("survey-a", "high-island", "plant", "form_recorded"),
]
RECONSTRUCTIONS = [reconstruction("r1", "Proto-Synthetic", "set-a"), reconstruction("r2", "Proto-Synthetic"),
                   reconstruction("r3", "Proto-Other", "set-b")]


def claims(*extents, rules=()):
    spec = hypothesis(*rules)
    spec["set_claims"] = [{"etymological_set": "set-a", "expected_sense": "plant", "note": "set-a names the plant"}]
    spec["extent_claims"] = [{"narrow_set": narrow, "wide_set": wide, "note": f"{narrow} within {wide}"}
                             for narrow, wide in extents]
    return spec


def full(records=RECORDS, contexts=(), spec=None):
    return analyze(records, list(contexts), spec, places=PLACES, coverage=COVERAGE, sets=SETS,
                   reconstructions=RECONSTRUCTIONS)


class ContractV2AnalysisTests(unittest.TestCase):
    def test_old_style_call_keeps_v2_values_and_adds_neutral_v3_keys(self):
        records = [attestation("plant", "plant", "living plant"),
                   attestation("processed", "processed_product", "cake", date=None)]
        contexts = [context("grown", "cultivation"), context("trade", "trade", source_family="study")]
        result = analyze(records, contexts)
        self.assertEqual(result["method"], "turmeric-evidence-comparison/3")
        self.assertEqual(result["by_sense"]["plant"]["independent_contemporaneous_family_pairs"]["cultivation"],
                         [["study", "survey"]])
        self.assertEqual({(row["attestation_id"], row["context_id"]): (row["source_families"], row["independent_sources"])
                          for row in result["overlaps"]}, {
            ("plant", "grown"): (["study", "survey"], True), ("plant", "trade"): (["study"], False),
            ("processed", "grown"): (["study", "survey"], True), ("processed", "trade"): (["study"], False)})
        self.assertEqual(result["coverage"]["unresolved_date_ids"], ["processed"])
        self.assertEqual(result["distribution"]["plant_and_processed_product_island_ids"], ["fixture-island"])
        self.assertEqual(result["limitations"][-2:], [
            "No hypothesis predictions are registered, so no tension checks were run.",
            "2 of 2 attestations are not confirmed against their cited source."])
        self.assertEqual(list(result["by_set"]), ["unassigned"])
        self.assertEqual(result["by_set"]["unassigned"]["island_type_place_ids"], {"undeclared": ["fixture-island"]})
        self.assertEqual(result["verification"], {
            "counts": {"not_checked": 4, "confirmed": 0, "differs": 0, "not_found": 0},
            "unverified_ids": ["grown", "plant", "processed", "trade"]})
        self.assertEqual(result["source_coverage"], {"entry_count": 0, "by_status": {
            "form_recorded": 0, "asked_none_recorded": 0, "not_covered": 0, "unknown": 0}})
        self.assertEqual((result["set_sense_exceptions"], result["extent_checks"]), ([], []))
        self.assertEqual(result["reconstructions"], {"count": 0, "by_set": {}, "by_proto_language": {}})

    def test_by_set_island_types_and_verification(self):
        result = full()
        self.assertEqual(list(result["by_set"]), ["set-a", "set-b", "set-c", "unassigned"])
        set_a = result["by_set"]["set-a"]
        self.assertEqual(set_a["attestation_ids"], ["a1", "a2", "a3"])
        self.assertEqual(set_a["sense_class_counts"], {"plant": 1, "processed_product": 1, "other_referent": 0, "unclear": 1})
        self.assertEqual((set_a["place_ids"], set_a["place_count"]), (["atoll-1", "high-island"], 2))
        self.assertEqual(set_a["place_ids_by_sense"]["unclear"], ["atoll-1"])
        self.assertEqual(set_a["island_type_place_ids"], {"atoll": ["atoll-1"], "high_island": ["high-island"]})
        self.assertEqual(set_a["verification_counts"], {"not_checked": 1, "confirmed": 1, "differs": 1, "not_found": 0})
        self.assertEqual((set_a["cited_references"], set_a["reconstruction_ids"]), (["survey-a"], ["r1"]))
        set_b = result["by_set"]["set-b"]
        self.assertEqual(set_b["island_type_place_ids"], {
            "atoll": ["atoll-1", "atoll-2", "atoll-3", "atoll-4"], "high_island": ["high-island"],
            "undeclared": ["region-x"]})
        unassigned = result["by_set"]["unassigned"]
        self.assertEqual((unassigned["attestation_ids"], unassigned["cited_references"], unassigned["reconstruction_ids"]),
                         (["u1"], [], ["r2"]))
        self.assertEqual(result["island_types"]["by_sense"]["plant"], {
            "atoll": ["atoll-2"], "high_island": ["high-island"]})
        self.assertEqual(result["island_types"]["by_sense"]["other_referent"], {})
        self.assertEqual(result["verification"]["counts"], {"not_checked": 7, "confirmed": 2, "differs": 1, "not_found": 1})
        self.assertNotIn("a1", result["verification"]["unverified_ids"])
        self.assertIn("a2", result["verification"]["unverified_ids"])
        self.assertIn("9 of 11 attestations are not confirmed against their cited source.", result["limitations"])
        self.assertEqual(result["source_coverage"], {"entry_count": 5, "by_status": {
            "form_recorded": 1, "asked_none_recorded": 2, "not_covered": 2, "unknown": 0}})
        # No by_set "unassigned" entry when every attestation has a set.
        self.assertNotIn("unassigned", full(RECORDS[:-1])["by_set"])
        confirmed = [in_set("a1", "set-a", "plant", "high-island", verification=checked("confirmed"))]
        self.assertFalse(any("not confirmed" in line for line in full(confirmed)["limitations"]))

    def test_tension_rule_limited_to_one_set(self):
        contexts = [context("grown", "cultivation", place_ids=["atoll-2", "high-island"])]
        unrestricted = full(contexts=contexts, spec=hypothesis(("plant", "cultivation")))
        self.assertEqual(sorted(row["premise_ids"][0] for row in unrestricted["counterexamples"]), ["a1", "c1", "u1"])
        spec = hypothesis(("plant", "cultivation"))
        spec["tension_rules"][0]["etymological_set"] = "set-c"
        restricted = full(contexts=contexts, spec=spec)
        self.assertEqual([(row["premise_ids"], row["place_id"]) for row in restricted["counterexamples"]],
                         [(["c1", "grown"], "atoll-2")])

    def test_set_sense_exceptions_differs_and_unclear(self):
        result = full(spec=claims())
        self.assertEqual(result["set_sense_exceptions"], [
            {"etymological_set": "set-a", "expected_sense": "plant", "attestation_id": "a2", "sense_class": "unclear",
             "kind": "unclear", "note": "set-a names the plant", "premise_ids": ["a2"]},
            {"etymological_set": "set-a", "expected_sense": "plant", "attestation_id": "a3",
             "sense_class": "processed_product", "kind": "differs", "note": "set-a names the plant",
             "premise_ids": ["a3"]},
        ])

    def test_extent_checks_absence_basis_and_holds(self):
        result = full(spec=claims(("set-c", "set-a"), ("set-a", "set-b")))
        holds, fails = result["extent_checks"]
        self.assertEqual((holds["narrow_set"], holds["wide_set"], holds["note"]), ("set-a", "set-b", "set-a within set-b"))
        self.assertEqual(holds["narrow_place_ids"], ["atoll-1", "high-island"])
        self.assertEqual(holds["shared_place_ids"], ["atoll-1", "high-island"])
        self.assertEqual(holds["narrow_only_place_ids"], [])
        self.assertTrue(holds["holds"])
        self.assertEqual(holds["wide_only"], [
            {"place_id": "atoll-2", "island_type": "atoll", "sense_class": "plant", "other_sets_with_sense": ["set-c"],
             "coverage": [], "absence_basis": "other_term_recorded"},
            {"place_id": "atoll-3", "island_type": "atoll", "sense_class": "plant", "other_sets_with_sense": [],
             "coverage": [{"reference": "survey-a", "status": "not_covered"},
                          {"reference": "survey-b", "status": "asked_none_recorded"}],
             "absence_basis": "asked_none_recorded"},
            {"place_id": "atoll-4", "island_type": "atoll", "sense_class": "plant", "other_sets_with_sense": [],
             "coverage": [{"reference": "survey-a", "status": "not_covered"}], "absence_basis": "not_covered"},
            {"place_id": "region-x", "island_type": "undeclared", "sense_class": "plant", "other_sets_with_sense": [],
             "coverage": [], "absence_basis": "unknown"},
        ])
        self.assertEqual(holds["absence_basis_counts"],
                         {"other_term_recorded": 1, "asked_none_recorded": 1, "not_covered": 1, "unknown": 1})
        # set-c has no set claim: its sense is its most frequent clear sense (plant).
        self.assertEqual((fails["narrow_set"], fails["narrow_only_place_ids"], fails["holds"]), ("set-c", ["atoll-2"], False))
        self.assertEqual([(row["place_id"], row["sense_class"], row["other_sets_with_sense"], row["absence_basis"])
                          for row in fails["wide_only"]],
                         [("atoll-1", "plant", [], "unknown"),
                          # The wide set's own plant term and a plant term with no set both count.
                          ("high-island", "plant", ["set-a", "unassigned"], "other_term_recorded")])
        empty = analyze([in_set("w1", "set-b", "plant", "atoll-1")], [], claims(("set-c", "set-b")))["extent_checks"][0]
        self.assertFalse(empty["holds"])  # a narrow set with no attested place supports nothing

    def test_extent_sense_tie_breaks_by_sense_order_and_unclear_only_is_none(self):
        records = [in_set("t1", "set-a", "processed_product", "atoll-1"), in_set("t2", "set-a", "plant", "atoll-1"),
                   in_set("t3", "set-b", "plant", "atoll-2"), in_set("t4", "set-c", "unclear", "atoll-1")]
        spec = claims(("set-b", "set-a"), ("set-c", "set-a"))
        spec["set_claims"] = []
        by_narrow = {check["narrow_set"]: check for check in analyze(records, [], spec, sets=SETS)["extent_checks"]}
        self.assertEqual(by_narrow["set-b"]["wide_only"][0]["sense_class"], "plant")
        self.assertEqual(by_narrow["set-c"]["wide_only"], [])
        records[0]["etymological_set"] = "set-c"  # t1 now in set-c (product); set-c ignores its unclear row
        self.assertEqual(analyze(records, [], claims(("set-c", "set-b")))["extent_checks"][0]["wide_only"][0]["sense_class"],
                         "processed_product")
        lone = analyze([in_set("t4", "set-c", "unclear", "atoll-1"), in_set("t3", "set-b", "plant", "atoll-2")], [],
                       claims(("set-c", "set-b")))["extent_checks"][0]["wide_only"][0]
        self.assertEqual((lone["sense_class"], lone["absence_basis"]), (None, "unknown"))

    def test_independence_by_cited_references(self):
        record = attestation("plant", "plant", "living plant", cited_references=["survey-a"])
        shared = context("shared", "cultivation", cited_references=["survey-b", "survey-a"])
        distinct = context("distinct", "cultivation", source_family="study", cited_references=["survey-c"])
        family = context("family", "cultivation")
        result = {row["context_id"]: (row["source_families"], row["independent_sources"])
                  for row in analyze([record], [shared, distinct, family])["overlaps"]}
        self.assertEqual(result, {"shared": (["survey-a", "survey-b"], False),
                                  "distinct": (["survey-a", "survey-c"], True),
                                  "family": (["survey", "survey-a"], True)})

    def test_reserved_set_name_cannot_collide_with_records_without_a_set(self):
        for kwargs in ({"sets": [{"key": "unassigned", "label": "x", "assigned_by": "fixture", "note": None}]},
                       {"reconstructions": [reconstruction("r9", "Proto-Synthetic", "unassigned")]}):
            with self.subTest(kwargs=list(kwargs)), self.assertRaisesRegex(ValueError, "reserved"):
                analyze(RECORDS, [], None, **kwargs)
        with self.assertRaisesRegex(ValueError, "reserved"):
            analyze([in_set("x1", "unassigned", "plant", "atoll-1")], [])

    def test_reconstructions_grouping(self):
        self.assertEqual(full()["reconstructions"], {
            "count": 3,
            "by_set": {"set-a": ["r1"], "set-b": ["r3"], "unassigned": ["r2"]},
            "by_proto_language": {"Proto-Other": ["r3"], "Proto-Synthetic": ["r1", "r2"]},
        })

    def test_compare_reports_set_and_verification_changes(self):
        baseline = full(RECORDS[:5])
        augmented = full(RECORDS)
        diff = compare(baseline, augmented)
        self.assertEqual(diff["by_set"]["set-b"], {"attestation_count_delta": 4,
                                                   "added_place_ids": ["atoll-2", "atoll-3", "atoll-4", "region-x"],
                                                   "removed_place_ids": []})
        self.assertEqual(diff["by_set"]["unassigned"], {"attestation_count_delta": 1,
                                                        "added_place_ids": ["high-island"], "removed_place_ids": []})
        self.assertEqual(diff["by_set"]["set-a"], {"attestation_count_delta": 0, "added_place_ids": [],
                                                   "removed_place_ids": []})
        self.assertEqual(diff["verification_counts_delta"],
                         {"confirmed": 0, "differs": 0, "not_checked": 5, "not_found": 1})

    def test_report_does_not_depend_on_input_order(self):
        spec = claims(("set-c", "set-a"), ("set-a", "set-b"))
        contexts = [context("grown", "cultivation", place_ids=["atoll-2", "high-island"]),
                    context("trade", "trade", place_ids=["atoll-1", "high-island"], cited_references=["survey-b"])]
        result = full(contexts=contexts, spec=spec)
        reordered = {**spec, "extent_claims": spec["extent_claims"][::-1]}
        shuffled = analyze(RECORDS[::-1], contexts[::-1], reordered, places=PLACES[::-1], coverage=COVERAGE[::-1],
                           sets=SETS[::-1], reconstructions=RECONSTRUCTIONS[::-1])
        for key in ("by_set", "island_types", "verification", "source_coverage", "set_sense_exceptions",
                    "extent_checks", "reconstructions", "overlaps", "limitations"):
            self.assertEqual(shuffled[key], result[key], key)
