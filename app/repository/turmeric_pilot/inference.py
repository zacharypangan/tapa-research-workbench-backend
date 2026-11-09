"""Summarize positive reviewed evidence; leave the hypothesis verdict to researchers."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import defaultdict
from itertools import combinations

SENSE_CLASSES = ("plant", "processed_product", "other_referent", "unclear")
CONTEXT_KINDS = ("cultivation", "trade", "archaeology")
# /2: trade places carry origin/destination roles, tension checks come only
# from an explicit hypothesis, and open-ended dates can prove disjointness.
METHOD = "turmeric-evidence-comparison/2"


def _bounds(record: dict) -> tuple[int | None, int | None] | None:
    """Documented (start, end) years; one side may be open. None when undated."""
    date = record.get("date") or {}
    start, end = date.get("start_year"), date.get("end_year")
    start = start if type(start) is int else None
    end = end if type(end) is int else None
    if start is None and end is None:
        return None
    if start is not None and end is not None and start > end:
        return None
    return start, end


def _period(record: dict) -> tuple[int, int] | None:
    bounds = _bounds(record)
    if bounds is None or None in bounds:
        return None
    return bounds


def _temporal(left: dict, right: dict) -> str:
    """Overlap needs both ranges fully documented; disjointness can be proven by one known edge."""
    first, second = _bounds(left), _bounds(right)
    if first is None or second is None:
        return "unknown"
    (start_a, end_a), (start_b, end_b) = first, second
    if (end_a is not None and start_b is not None and end_a < start_b) or (
            end_b is not None and start_a is not None and end_b < start_a):
        return "disjoint"
    if None in first or None in second:
        return "unknown"
    return "overlap"


def _place_ids(record: dict) -> list[str]:
    if "kind" in record:
        return sorted(set(record.get("place_ids") or []))
    return [record["place_id"]] if record.get("place_id") else []


def _place_roles(context: dict) -> dict[str, str]:
    """The documented role of each place in a context record."""
    kind = context["kind"]
    if kind != "trade":
        return {place_id: kind for place_id in _place_ids(context)}
    origins = set(context.get("origin_place_ids") or [])
    destinations = set(context.get("destination_place_ids") or [])
    return {place_id: "trade_origin" if place_id in origins else
            "trade_destination" if place_id in destinations else "trade_unspecified"
            for place_id in _place_ids(context)}


def _id(*values: str) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:24]


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _check_differing_readings(attestations: list[dict]) -> list[dict]:
    """Flag potentially different senses under one local form, without merging them."""
    groups = defaultdict(list)
    for record in attestations:
        place_id, variety = record.get("place_id"), record.get("language_variety")
        if place_id and variety and record["sense_class"] != "unclear":
            groups[(place_id, _normalize(variety), _normalize(record["original_form"]))].append(record)
    checks = []
    for key, rows in sorted(groups.items()):
        readings = {row["id"]: row for first, second in combinations(rows, 2)
                    if first["sense_class"] != second["sense_class"] and _temporal(first, second) != "disjoint"
                    for row in (first, second)}
        if readings:
            first = readings[min(readings)]
            checks.append({
                "place_id": key[0],
                "original_form": first["original_form"],
                "language_variety": first["language_variety"],
                "sense_classes": sorted({row["sense_class"] for row in readings.values()}),
                "premise_ids": sorted(readings),
                "interpretation": "Check whether these readings reflect polysemy, a changed referent, or conflicting accounts.",
            })
    return checks


def _distribution(attestations: list[dict], contexts: list[dict]) -> dict:
    """Which reviewed islands have plant terms, product terms, or both."""
    senses, roles = defaultdict(set), defaultdict(set)
    for record in attestations:
        for place_id in _place_ids(record):
            senses[place_id].add(record["sense_class"])
    for record in contexts:
        for place_id, role in _place_roles(record).items():
            roles[place_id].add(role)
    plant = {place for place, found in senses.items() if "plant" in found}
    product = {place for place, found in senses.items() if "processed_product" in found}
    return {
        "plant_only_island_ids": sorted(plant - product),
        "processed_product_only_island_ids": sorted(product - plant),
        "plant_and_processed_product_island_ids": sorted(plant & product),
        "other_or_unclear_only_island_ids": sorted(set(senses) - plant - product),
        "senses_by_island": {place: sorted(found) for place, found in sorted(senses.items())},
        "documented_roles_by_island": {place: sorted(found) for place, found in sorted(roles.items())},
    }


def analyze(attestations: list[dict], contexts: list[dict], hypothesis: dict | None = None) -> dict:
    """Report distinct islands and independently sourced temporal overlap by sense.

    Tension checks run only against rules in an explicit, study-agreed
    hypothesis. Without one, the report describes the evidence and draws no
    contrast with any prediction.
    """
    attestations = sorted(attestations, key=lambda record: record["id"])
    contexts = sorted(contexts, key=lambda record: record["id"])
    all_records = attestations + contexts
    by_place = defaultdict(list)
    for record in contexts:
        for place_id, role in _place_roles(record).items():
            by_place[place_id].append((record, role))
    rules = (hypothesis or {}).get("tension_rules") or []

    overlaps, counterexamples, undated_matches = [], [], []
    for record in attestations:
        for place_id in _place_ids(record):
            for context, role in by_place[place_id]:
                temporal_status = _temporal(record, context)
                pair = sorted({record["source_family"], context["source_family"]})
                finding = {
                    "id": _id(record["id"], context["id"], place_id),
                    "attestation_id": record["id"],
                    "context_id": context["id"],
                    "kind": context["kind"],
                    "place_id": place_id,
                    "place_role": role,
                    "temporal_status": temporal_status,
                    "source_families": pair,
                    "independent_sources": len(pair) == 2,
                    "premise_ids": [record["id"], context["id"]],
                }
                overlaps.append(finding)
                for index, rule in enumerate(rules):
                    if rule["sense_class"] != record["sense_class"] or rule["place_role"] != role:
                        continue
                    match = {
                        "kind": f"{record['sense_class']}_at_{role}",
                        "rule_index": index,
                        "note": rule["note"],
                        "place_id": place_id,
                        "temporal_status": temporal_status,
                        "premise_ids": finding["premise_ids"],
                    }
                    if temporal_status == "overlap":
                        counterexamples.append(match)
                    elif temporal_status == "unknown":
                        undated_matches.append(match)

    by_sense = {}
    for sense in SENSE_CLASSES:
        records = [row for row in attestations if row["sense_class"] == sense]
        ids = {row["id"] for row in records}
        islands = sorted({place for row in records for place in _place_ids(row)})
        families = sorted({row["source_family"] for row in records})
        findings = [finding for finding in overlaps if finding["attestation_id"] in ids]
        by_sense[sense] = {
            "attestation_ids": sorted(ids),
            "attestation_count": len(ids),
            "island_ids": islands,
            "island_count": len(islands),
            "source_families": families,
            "source_family_count": len(families),
            "documented_overlap_island_ids": {
                kind: sorted({item["place_id"] for item in findings if item["kind"] == kind})
                for kind in CONTEXT_KINDS
            },
            "contemporaneous_overlap_island_ids": {
                kind: sorted({item["place_id"] for item in findings
                              if item["kind"] == kind and item["temporal_status"] == "overlap"})
                for kind in CONTEXT_KINDS
            },
            "independent_contemporaneous_family_pairs": {
                kind: [list(pair) for pair in sorted({tuple(item["source_families"]) for item in findings
                      if item["kind"] == kind and item["temporal_status"] == "overlap"
                      and item["independent_sources"]})]
                for kind in CONTEXT_KINDS
            },
        }
    families = sorted({row["source_family"] for row in all_records})
    limitations = [
        "Counts reflect the reviewed corpus. Missing evidence does not establish absence.",
        "Place overlap does not establish movement or causation. Temporal overlap requires both documented bounds.",
        "Different source families do not guarantee independent evidence; check their citations.",
        "Tension matches and differing readings require specialist interpretation.",
    ]
    if not hypothesis:
        limitations.append("No hypothesis predictions are registered, so no tension checks were run.")
    return {
        "method": METHOD,
        "hypothesis": hypothesis,
        "by_sense": by_sense,
        "distribution": _distribution(attestations, contexts),
        "overlaps": overlaps,
        "coverage": {
            "attestation_count": len(attestations),
            "context_count": len(contexts),
            "source_families": families,
            "source_family_count": len(families),
            "unresolved_place_ids": sorted(row["id"] for row in all_records if not _place_ids(row)),
            "unresolved_date_ids": sorted(row["id"] for row in all_records if _bounds(row) is None),
            "open_ended_date_ids": sorted(row["id"] for row in all_records
                                          if _bounds(row) is not None and _period(row) is None),
        },
        "counterexamples": counterexamples,
        "undated_rule_matches": undated_matches,
        "conflicts": _check_differing_readings(attestations),
        "limitations": limitations,
    }


def compare(baseline_report: dict, augmented_report: dict) -> dict:
    """Compare two reports with the same inference method and stable record IDs."""
    if baseline_report["method"] != METHOD or augmented_report["method"] != METHOD:
        raise ValueError("Reports must use the same turmeric inference method; "
                         "register the baseline edition again with the current method")
    if baseline_report.get("hypothesis") != augmented_report.get("hypothesis"):
        raise ValueError("Reports must test the same registered hypothesis")
    by_sense = {}
    for sense in SENSE_CLASSES:
        before = baseline_report["by_sense"][sense]
        after = augmented_report["by_sense"][sense]
        old_islands, new_islands = set(before["island_ids"]), set(after["island_ids"])
        by_sense[sense] = {
            "attestation_count_delta": after["attestation_count"] - before["attestation_count"],
            "island_count_delta": len(new_islands) - len(old_islands),
            "added_island_ids": sorted(new_islands - old_islands),
            "removed_island_ids": sorted(old_islands - new_islands),
        }
    before = {item["id"]: item for item in baseline_report["overlaps"]}
    after = {item["id"]: item for item in augmented_report["overlaps"]}
    distribution = {}
    for key, values in augmented_report["distribution"].items():
        if key.endswith("_island_ids"):
            old, new = set(baseline_report["distribution"][key]), set(values)
            distribution[key] = {"added": sorted(new - old), "removed": sorted(old - new)}
    return {
        "method": METHOD,
        "by_sense": by_sense,
        "distribution": distribution,
        "added_counterexample_count": len(augmented_report["counterexamples"]) - len(baseline_report["counterexamples"]),
        "added_overlap_ids": sorted(after.keys() - before.keys()),
        "removed_overlap_ids": sorted(before.keys() - after.keys()),
        "changed_overlap_ids": sorted(key for key in before.keys() & after.keys() if before[key] != after[key]),
    }
