"""Summarize positive reviewed evidence; leave the hypothesis verdict to researchers."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import defaultdict
from itertools import combinations

SENSE_CLASSES = ("plant", "processed_product", "other_referent", "unclear")
CONTEXT_KINDS = ("cultivation", "trade", "archaeology")
VERIFICATION_STATUSES = ("not_checked", "confirmed", "differs", "not_found")
COVERAGE_STATUSES = ("form_recorded", "asked_none_recorded", "not_covered", "unknown")
ABSENCE_BASES = ("other_term_recorded", "asked_none_recorded", "not_covered", "unknown")
UNASSIGNED = "unassigned"
# /2: trade places carry origin/destination roles, tension checks come only
# from an explicit hypothesis, and open-ended dates can prove disjointness.
# /3: independence by cited references, per-set summaries, verification,
# source coverage, set and extent claims, reconstructions (CONTRACT-v2).
METHOD = "turmeric-evidence-comparison/3"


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


def _families(record: dict) -> list[str]:
    """Cited references when recorded; otherwise the record's source family."""
    return sorted(set(record.get("cited_references") or [])) or [record["source_family"]]


def _status(record: dict) -> str:
    return (record.get("verification") or {}).get("status") or "not_checked"


def _set(record: dict) -> str:
    return record.get("etymological_set") or UNASSIGNED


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


def _group(pairs) -> dict[str, list[str]]:
    groups = defaultdict(set)
    for key, value in pairs:
        groups[key].add(value)
    return {key: sorted(values) for key, values in sorted(groups.items())}


def _by_set(attestations: list[dict], set_keys: list[str], island_type, reconstructions: list[dict]) -> dict:
    report = {}
    for key in set_keys:
        records = [row for row in attestations if _set(row) == key]
        places = sorted({place for row in records for place in _place_ids(row)})
        report[key] = {
            "attestation_ids": [row["id"] for row in records],
            "attestation_count": len(records),
            "sense_class_counts": {sense: sum(row["sense_class"] == sense for row in records) for sense in SENSE_CLASSES},
            "place_ids": places,
            "place_count": len(places),
            "place_ids_by_sense": {sense: sorted({place for row in records if row["sense_class"] == sense
                                                  for place in _place_ids(row)}) for sense in SENSE_CLASSES},
            "island_type_place_ids": _group((island_type(place), place) for place in places),
            "verification_counts": {status: sum(_status(row) == status for row in records)
                                    for status in VERIFICATION_STATUSES},
            "cited_references": sorted({ref for row in records for ref in row.get("cited_references") or []}),
            "reconstruction_ids": sorted(row["id"] for row in reconstructions if _set(row) == key),
        }
    return report


def _expected_sense(narrow: str, records: list[dict], claims: list[dict]) -> str | None:
    """The narrow set's claimed sense, else its most frequent clear sense."""
    for claim in claims:
        if claim["etymological_set"] == narrow:
            return claim["expected_sense"]
    counts = {sense: sum(row["sense_class"] == sense for row in records) for sense in SENSE_CLASSES[:-1]}
    best = max(counts.values(), default=0)
    return next((sense for sense, n in counts.items() if n and n == best), None)


def _extent_checks(attestations: list[dict], hypothesis: dict, island_type, coverage: list[dict]) -> list[dict]:
    """Where the wide set occurs without the narrow set, and why that absence is (not) informative."""
    claims = hypothesis.get("set_claims") or []
    checks = []
    for claim in hypothesis.get("extent_claims") or []:
        narrow, wide = claim["narrow_set"], claim["wide_set"]
        narrow_rows = [row for row in attestations if row.get("etymological_set") == narrow]
        narrow_places = {place for row in narrow_rows for place in _place_ids(row)}
        wide_places = {place for row in attestations if row.get("etymological_set") == wide
                       for place in _place_ids(row)}
        sense = _expected_sense(narrow, narrow_rows, claims)
        rows = []
        for place in sorted(wide_places - narrow_places):
            # A term outside the narrow set with the same sense, including one
            # with no set assigned, shows the place has another word for it.
            others = sorted({_set(row) for row in attestations
                             if row.get("etymological_set") != narrow
                             and row["sense_class"] == sense and place in _place_ids(row)})
            entries = sorted(({"reference": entry["reference"], "status": entry["status"]} for entry in coverage
                              if entry["place_id"] == place and entry["sense_class"] == sense),
                             key=lambda entry: (entry["reference"], entry["status"]))
            statuses = {entry["status"] for entry in entries}
            basis = ("other_term_recorded" if others else
                     "asked_none_recorded" if "asked_none_recorded" in statuses else
                     "not_covered" if statuses == {"not_covered"} else "unknown")
            rows.append({"place_id": place, "island_type": island_type(place), "sense_class": sense,
                         "other_sets_with_sense": others, "coverage": entries, "absence_basis": basis})
        checks.append({
            "narrow_set": narrow, "wide_set": wide, "note": claim["note"],
            "narrow_place_ids": sorted(narrow_places),
            "wide_place_ids": sorted(wide_places),
            "shared_place_ids": sorted(narrow_places & wide_places),
            "narrow_only_place_ids": sorted(narrow_places - wide_places),
            "wide_only": rows,
            "absence_basis_counts": {basis: sum(row["absence_basis"] == basis for row in rows)
                                     for basis in ABSENCE_BASES},
            "holds": bool(narrow_places) and not narrow_places - wide_places
                     and len(narrow_places) < len(wide_places),
        })
    return sorted(checks, key=lambda check: (check["narrow_set"], check["wide_set"], check["note"]))


def _set_sense_exceptions(attestations: list[dict], hypothesis: dict) -> list[dict]:
    exceptions = [{
        "etymological_set": claim["etymological_set"],
        "expected_sense": claim["expected_sense"],
        "attestation_id": row["id"],
        "sense_class": row["sense_class"],
        "kind": "unclear" if row["sense_class"] == "unclear" else "differs",
        "note": claim["note"],
        "premise_ids": [row["id"]],
    } for claim in hypothesis.get("set_claims") or [] for row in attestations
        if row.get("etymological_set") == claim["etymological_set"] and row["sense_class"] != claim["expected_sense"]]
    return sorted(exceptions, key=lambda item: (item["etymological_set"], item["attestation_id"],
                                                 item["expected_sense"], item["note"]))


def analyze(attestations: list[dict], contexts: list[dict], hypothesis: dict | None = None, *,
            places: list[dict] | None = None, coverage: list[dict] | None = None,
            sets: list[dict] | None = None, reconstructions: list[dict] | None = None) -> dict:
    """Report distinct islands and independently sourced temporal overlap by sense.

    Tension checks run only against rules in an explicit, study-agreed
    hypothesis. Without one, the report describes the evidence and draws no
    contrast with any prediction.
    """
    attestations = sorted(attestations, key=lambda record: record["id"])
    contexts = sorted(contexts, key=lambda record: record["id"])
    reconstructions = sorted(reconstructions or [], key=lambda record: record["id"])
    coverage = coverage or []
    types = {place["key"]: place.get("island_type") or "unknown" for place in places or []}

    def island_type(place_id: str) -> str:
        return types.get(place_id, "undeclared")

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
                left, right = set(_families(record)), set(_families(context))
                pair = sorted(left | right)
                finding = {
                    "id": _id(record["id"], context["id"], place_id),
                    "attestation_id": record["id"],
                    "context_id": context["id"],
                    "kind": context["kind"],
                    "place_id": place_id,
                    "place_role": role,
                    "temporal_status": temporal_status,
                    "source_families": pair,
                    "independent_sources": not left & right,
                    "premise_ids": [record["id"], context["id"]],
                }
                overlaps.append(finding)
                for index, rule in enumerate(rules):
                    if rule["sense_class"] != record["sense_class"] or rule["place_role"] != role:
                        continue
                    if rule.get("etymological_set") and rule["etymological_set"] != record.get("etymological_set"):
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
    unconfirmed = sum(_status(row) != "confirmed" for row in attestations)
    if unconfirmed:
        limitations.append(f"{unconfirmed} of {len(attestations)} attestations are not confirmed "
                           "against their cited source.")
    set_keys = {entry["key"] for entry in sets or []} | {row["etymological_set"] for row in attestations + reconstructions
                                                          if row.get("etymological_set")}
    if UNASSIGNED in set_keys:
        raise ValueError(f"'{UNASSIGNED}' is reserved for records without an etymological set")
    if any(not row.get("etymological_set") for row in attestations):
        set_keys.add(UNASSIGNED)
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
        "by_set": _by_set(attestations, sorted(set_keys), island_type, reconstructions),
        "island_types": {"by_sense": {
            sense: _group((island_type(place), place) for row in attestations if row["sense_class"] == sense
                          for place in _place_ids(row)) for sense in SENSE_CLASSES}},
        "verification": {
            "counts": {status: sum(_status(row) == status for row in all_records) for status in VERIFICATION_STATUSES},
            "unverified_ids": sorted(row["id"] for row in all_records if _status(row) != "confirmed"),
        },
        "source_coverage": {
            "entry_count": len(coverage),
            "by_status": {status: sum(entry["status"] == status for entry in coverage) for status in COVERAGE_STATUSES},
        },
        "set_sense_exceptions": _set_sense_exceptions(attestations, hypothesis or {}),
        "extent_checks": _extent_checks(attestations, hypothesis or {}, island_type, coverage),
        "reconstructions": {
            "count": len(reconstructions),
            "by_set": _group((_set(row), row["id"]) for row in reconstructions),
            "by_proto_language": _group((row["proto_language"], row["id"]) for row in reconstructions),
        },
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
    by_set = {}
    for key in sorted(baseline_report["by_set"].keys() | augmented_report["by_set"].keys()):
        old_set = baseline_report["by_set"].get(key, {})
        new_set = augmented_report["by_set"].get(key, {})
        old_places, new_places = set(old_set.get("place_ids", [])), set(new_set.get("place_ids", []))
        by_set[key] = {
            "attestation_count_delta": new_set.get("attestation_count", 0) - old_set.get("attestation_count", 0),
            "added_place_ids": sorted(new_places - old_places),
            "removed_place_ids": sorted(old_places - new_places),
        }
    old_counts = baseline_report["verification"]["counts"]
    new_counts = augmented_report["verification"]["counts"]
    return {
        "method": METHOD,
        "by_sense": by_sense,
        "distribution": distribution,
        "added_counterexample_count": len(augmented_report["counterexamples"]) - len(baseline_report["counterexamples"]),
        "added_overlap_ids": sorted(after.keys() - before.keys()),
        "removed_overlap_ids": sorted(before.keys() - after.keys()),
        "changed_overlap_ids": sorted(key for key in before.keys() & after.keys() if before[key] != after[key]),
        "by_set": by_set,
        "verification_counts_delta": {status: new_counts.get(status, 0) - old_counts.get(status, 0)
                                      for status in sorted(old_counts.keys() | new_counts.keys())},
    }
