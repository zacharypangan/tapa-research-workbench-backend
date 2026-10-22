#!/usr/bin/env python3
"""Summarize why a saved candidate extraction has few visible entity links.

Reads a local provider audit JSON. Prints counts and rejection categories only;
source text, prompts, model responses, and credentials are never printed.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path


def audit(data: dict) -> dict:
    metadata = data.get("provider_metadata", {})
    attempts = data.get("provider_attempts", [])
    relation_shapes = Counter()
    stage_failures = Counter()
    predicate_menu_sizes = []
    for attempt in attempts:
        stage = attempt.get("stage")
        if attempt.get("failure_category"):
            stage_failures[f"{stage}:{attempt['failure_category']}"] += 1
        if stage not in {"relations", "recall"}:
            continue
        request = attempt.get("request", {})
        messages = request.get("messages", []) if isinstance(request, dict) else []
        if len(messages) > 1:
            try:
                prompt = json.loads(messages[1]["content"])
                predicate_menu_sizes.append(len(prompt["input"]["predicates"]))
            except (ValueError, KeyError, TypeError):
                pass
        for row in attempt.get("stage_response", {}).get("relations", []):
            if not isinstance(row, dict):
                relation_shapes["non_object"] += 1
            elif "object" in row and "value" in row:
                relation_shapes["both_object_and_value"] += 1
            elif "object" in row:
                relation_shapes["entity_link"] += 1
            elif "value" in row:
                relation_shapes["literal_attribute"] += 1
            else:
                relation_shapes["missing_object_and_value"] += 1
    mention_reach = []
    for coverage in metadata.get("coverage", []):
        number = coverage.get("window")
        ranges = coverage.get("original_ranges", [])
        selected = [row for attempt in attempts if attempt.get("stage") == "mentions"
                    and attempt.get("window") == number
                    for row in attempt.get("stage_response", {}).get("mentions", [])]
        register = {row.get("span_id"): row.get("original_token_ranges", [])
                    for row in coverage.get("mention_token_register", [])}
        last = max((register[row["span_id"]][row["end_token"] - 1][1]
                    for row in selected if isinstance(row, dict)
                    and row.get("span_id") in register
                    and type(row.get("end_token")) is int
                    and 1 <= row["end_token"] <= len(register[row["span_id"]])), default=None)
        mention_reach.append({"window": number, "selected_mentions": len(selected),
                              "latest_selected_source_char": last,
                              "latest_window_source_char": max((row.get("end_char", 0) for row in ranges), default=None)})
    assertions = data.get("assertions", [])
    return {
        "adapter_version": metadata.get("adapter_version"),
        "model": metadata.get("model"),
        "source_unit_hashes": metadata.get("source_unit_hashes", {}),
        "retained_entities": len(data.get("entities", [])),
        "retained_assertions": len(assertions),
        "retained_entity_links": sum(bool(row.get("object_id") or row.get("object")) for row in assertions),
        "retained_literal_attributes": sum("value" in row for row in assertions),
        "relation_proposal_shapes": dict(sorted(relation_shapes.items())),
        "predicate_menu_sizes": predicate_menu_sizes,
        "stage_failures": dict(sorted(stage_failures.items())),
        "rejection_reasons": dict(sorted(Counter(row.get("reason", "unknown")
                                                 for row in data.get("rejections", [])).items())),
        "mention_reach": mention_reach,
        "complete": metadata.get("complete"),
        "interpretation": "Structural diagnostics only; retained counts do not measure semantic accuracy.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit_json", type=Path, help="Saved v1/v2 provider output JSON")
    args = parser.parse_args()
    if args.audit_json.stat().st_size > 20_000_000:
        parser.error("Provider audit exceeds 20 MB")
    data = json.loads(args.audit_json.read_text(encoding="utf-8"))
    print(json.dumps(audit(data), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
