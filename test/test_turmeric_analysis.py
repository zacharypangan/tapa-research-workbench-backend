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
