"""Summarize positive reviewed evidence; leave the hypothesis verdict to researchers."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import defaultdict
from itertools import combinations

SENSE_CLASSES = ("plant", "processed_product", "other_referent", "unclear")
CONTEXT_KINDS = ("cultivation", "trade", "archaeology")
METHOD = "turmeric-evidence-comparison/1"


def _period(record: dict) -> tuple[int, int] | None:
    date = record.get("date") or {}
    start, end = date.get("start_year"), date.get("end_year")
    if type(start) is int and type(end) is int and start <= end:
        return start, end
    return None


def _temporal(left: dict, right: dict) -> str:
    first, second = _period(left), _period(right)
    if first is None or second is None:
        return "unknown"
    return "overlap" if max(first[0], second[0]) <= min(first[1], second[1]) else "disjoint"


def _place_ids(record: dict) -> list[str]:
    if "kind" in record:
        return sorted(set(record.get("place_ids") or []))
    return [record["place_id"]] if record.get("place_id") else []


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


def analyze(attestations: list[dict], contexts: list[dict]) -> dict:
    """Report distinct islands and independently sourced temporal overlap by sense."""
    attestations = sorted(attestations, key=lambda record: record["id"])
    contexts = sorted(contexts, key=lambda record: record["id"])
    all_records = attestations + contexts
    by_place = defaultdict(list)
    for record in contexts:
        for place_id in _place_ids(record):
            by_place[place_id].append(record)

    overlaps, counterexamples = [], []
    for record in attestations:
        for place_id in _place_ids(record):
            for context in by_place[place_id]:
                temporal_status = _temporal(record, context)
                pair = sorted({record["source_family"], context["source_family"]})
                finding = {
                    "id": _id(record["id"], context["id"], place_id),
                    "attestation_id": record["id"],
                    "context_id": context["id"],
                    "kind": context["kind"],
                    "place_id": place_id,
                    "temporal_status": temporal_status,
                    "source_families": pair,
                    "independent_sources": len(pair) == 2,
                    "premise_ids": [record["id"], context["id"]],
                }
                overlaps.append(finding)
                # A cross-context observation can qualify a simple geographic
                # separation. It does not establish a counterexample to the
                # study's distributional hypothesis on its own.
                if temporal_status == "overlap" and (record["sense_class"], context["kind"]) in {
                    ("plant", "trade"), ("processed_product", "cultivation")
                }:
                    counterexamples.append({
                        "kind": f"{record['sense_class']}_at_documented_{context['kind']}_location",
                        "place_id": place_id,
                        "premise_ids": finding["premise_ids"],
                    })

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
    return {
        "method": METHOD,
        "by_sense": by_sense,
        "overlaps": overlaps,
        "coverage": {
            "attestation_count": len(attestations),
            "context_count": len(contexts),
            "source_families": families,
            "source_family_count": len(families),
            "unresolved_place_ids": sorted(row["id"] for row in all_records if not _place_ids(row)),
            "unresolved_date_ids": sorted(row["id"] for row in all_records if _period(row) is None),
        },
        "counterexamples": counterexamples,
        "conflicts": _check_differing_readings(attestations),
        "limitations": [
            "Counts reflect the reviewed corpus. Missing evidence does not establish absence.",
            "Place overlap does not establish movement or causation. Temporal overlap requires both documented bounds.",
            "Different source families do not guarantee independent evidence; check their citations.",
            "Cross-context observations and differing readings require specialist interpretation.",
        ],
    }


def compare(baseline_report: dict, augmented_report: dict) -> dict:
    """Compare two reports with the same inference method and stable record IDs."""
    if baseline_report["method"] != METHOD or augmented_report["method"] != METHOD:
        raise ValueError("Reports must use the same turmeric inference method")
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
    return {
        "method": METHOD,
        "by_sense": by_sense,
        "added_overlap_ids": sorted(after.keys() - before.keys()),
        "removed_overlap_ids": sorted(before.keys() - after.keys()),
        "changed_overlap_ids": sorted(key for key in before.keys() & after.keys() if before[key] != after[key]),
    }
