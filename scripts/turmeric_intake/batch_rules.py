"""Replay small declared exact-quote rules without a model or cross-source inference."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import batch_graph as graph


def rule_response(snap, rules):
    pending = set(snap["info"]["missing_batch_ids"])
    combined = defaultdict(lambda: {"entities": [], "assertions": []})
    for rule in rules:
        offered = []
        for batch in snap["batches"]:
            if batch["batch_id"] not in pending:
                continue
            for unit in batch["units"]:
                try:
                    start, end, quote, _ = graph.resolve_original(unit["text"], rule["quote"])
                except ValueError:
                    continue
                if unit["text"][start:end] == quote:
                    offered.append((batch["batch_id"], unit, start, end, quote))
        if len(offered) != 1:
            raise ValueError(f"Rule must resolve once in missing batches: {rule['id']}")
        bid, unit, start, end, quote = offered[0]
        selection = {"unit_id": unit["unit_id"], "start_char": start, "end_char": end}
        rows = []
        for side in ("subject", "object"):
            kind, label = rule[side]
            a, b, original, _ = graph.resolve_original(quote, label)
            local_id = rule["id"] + "-" + side
            evidence = {"unit_id": unit["unit_id"], "start_char": start + a, "end_char": start + b}
            rows.append({"entity_type": kind, "label_original": original, "local_id": local_id, "scope": {},
                         "evidence": [evidence]})
        combined[bid]["entities"].extend(rows)
        combined[bid]["assertions"].append({
            "local_id": rule["id"], "subject": rows[0]["local_id"], "predicate": rule["predicate"],
            "object": rows[1]["local_id"], "scope": {}, "polarity": "positive",
            "epistemic_kind": rule.get("epistemic_kind", "source_report"), "evidence": [selection],
            "rationale": rule["rationale"] + " Narrow operator-specified source passage; still a candidate for review.",
        })
    for bid, response in combined.items():
        batch = next(b for b in snap["batches"] if b["batch_id"] == bid)
        validation = graph.process_response(response, batch["units"], snap["ontology"])
        if validation["rejections"] or not validation["assertions"]:
            raise ValueError(f"Rule failed native evidence validation for {bid}")
    return dict(combined)


def apply_rules(manifest: Path, apply: bool):
    current = []
    for item in graph.read(manifest)["runs"]:
        from uuid import UUID
        rid = str(UUID(item["run_id"]))
        snap = graph.cached_run(rid)
        if rid == "bc30a2ee-3c29-4091-a1e8-1b7e84fba5ed":
            raise ValueError("Cannot write to the manual study baseline")
        route = "/research-runs/" + rid
        state = graph.req(route)
        if state["status"] != "awaiting_annotations" or state.get("has_saved_candidates"):
            current.append({"run_id": rid, "status": "held_existing_work"})
            continue
        prefix = "workbench:material/" + str(UUID(item["material_id"])) + "/"
        if not snap["documents"] or not all(d["original_locator"].startswith(prefix) for d in snap["documents"]):
            raise ValueError("Run is not pinned to the nominated source")
        material = graph.req("/repository/materials/" + item["material_id"])
        if not graph.collection(material["collection"]):
            raise ValueError("Outside the turmeric collection")
        payload = {"responses": rule_response({**snap, "info": state}, item["rules"])}
        row = {"run_id": rid, "material_id": item["material_id"], "status": "would_stage",
               "assertions": sum(len(r["assertions"]) for r in payload["responses"].values())}
        if apply:
            graph.req(route + "/annotations", payload, attempts=1)
            graph.req(route + "/resume", {}, attempts=1)
            row["status"] = "queued_for_draft"
        current.append(row)
        print(row, flush=True)
    graph.save(graph.root / ("rule-drafts-applied.json" if apply else "rule-drafts-plan.json"), current)
