#!/usr/bin/env python3
"""Compare pinned v1 and v2 candidate graphs on one source-addressed local passage.

This writes local evaluation artifacts only. It never creates Workbench runs or
changes a production graph. Use the same input, ontology and model for both.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.repository import document_graph_candidates as v1
from app.repository import document_graph_candidates_v2 as v2
from app.repository.knowledge_pipeline.ontologies import ontology_template
from app.repository.knowledge_pipeline.processing import extraction_prompt


def _key(entity):
    return (entity.get("entity_type"), entity.get("label_original"),
            json.dumps(entity.get("scope", {}), sort_keys=True, ensure_ascii=False))


def _graph(result):
    entities = {(row.get("entity_id") or row["local_id"]): _key(row) for row in result["entities"]}
    nodes = sorted({value for value in entities.values()})
    edges = sorted({(entities.get(row.get("subject_id", row.get("subject")), ()), row.get("predicate"),
                     entities.get(row.get("object_id", row.get("object")), ()), str(row.get("value")),
                     row.get("polarity"), row.get("epistemic_kind"))
                    for row in result["assertions"]})
    return nodes, edges


def _summarize(module, result, units):
    spans, windows = module._windows(units)
    nodes, edges = _graph(result)
    return {"method": module.profile_identity(),
                         "source_ranges": [[row["start_char"], row["end_char"]] for row in spans],
                         "window_count": len(windows), "entity_count": len(result["entities"]),
                         "assertion_count": len(result["assertions"]),
                         "rejection_count": len(result["rejections"]),
                         "rejection_reasons": [row.get("reason") for row in result["rejections"]],
                         "attempt_count": len(result["provider_attempts"]),
                         "model_digest_status": result["provider_metadata"].get("model_digest_status"),
                         "model_digest": result["provider_metadata"].get("model_digest"),
                         "complete": result["provider_metadata"].get("complete"),
                         "nodes": nodes, "edges": edges}


async def _run(args, units, ontology, output):
    reports = {}
    if args.reuse_v1:
        reports["v1"] = _summarize(v1, json.loads((output / "v1.json").read_text()), units)
    for name, module in (("v2", v2),) if args.reuse_v1 else (("v1", v1), ("v2", v2)):
        print(f"Running {name} on one source-addressed unit with {args.model}", flush=True)
        started = time.monotonic()
        result = await module.provider(units, ontology, args.base_url, args.model)
        reports[name] = _summarize(module, result, units)
        reports[name]["elapsed_seconds"] = round(time.monotonic() - started, 2)
        (output / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(f"Completed {name}: {reports[name]['entity_count']} entities, "
              f"{reports[name]['assertion_count']} assertions, "
              f"{reports[name]['rejection_count']} rejections", flush=True)
    left_nodes, left_edges = _graph(json.loads((output / "v1.json").read_text()))
    right_nodes, right_edges = _graph(json.loads((output / "v2.json").read_text()))
    reports["difference"] = {
        "added_nodes": sorted(set(right_nodes) - set(left_nodes)),
        "removed_nodes": sorted(set(left_nodes) - set(right_nodes)),
        "added_edges": sorted(set(right_edges) - set(left_edges)),
        "removed_edges": sorted(set(left_edges) - set(right_edges)),
    }
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Source-addressed bundle or prior local evaluation containing source_bundle")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", required=True)
    parser.add_argument("--ontology", choices=("general", "tapa"), default="tapa")
    parser.add_argument("--reuse-v1", action="store_true", help="Reuse a completed v1.json in output-dir and run only v2")
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1")
            or url.username or url.password or url.query or url.fragment
            or url.path.rstrip("/") not in ("", "/api")):
        parser.error("Use an existing loopback Ollama endpoint without credentials")
    if args.input.stat().st_size > 2_000_000:
        parser.error("Evaluation input exceeds 2 MB")
    if args.reuse_v1:
        if not (args.output_dir / "v1.json").is_file() or (args.output_dir / "v2.json").exists():
            parser.error("Reuse requires an existing v1.json and no v2.json")
    elif args.output_dir.exists() and any(args.output_dir.iterdir()):
        parser.error("Output directory must be new or empty")
    source_bytes = args.input.read_bytes()
    bundle = json.loads(source_bytes)
    units = bundle.get("units") or bundle.get("source_bundle", {}).get("units")
    if not isinstance(units, list) or len(units) != 1 or len(units[0].get("text", "")) > 1500:
        parser.error("Provide exactly one complete source-addressed unit, at most 1500 characters")
    ontology = ontology_template(args.ontology)
    extraction_prompt(units, ontology)
    if args.reuse_v1:
        previous = json.loads((args.output_dir / "v1.json").read_text())
        metadata = previous.get("provider_metadata", {})
        if (metadata.get("model") != args.model or metadata.get("ontology_sha256") != v1._hash(ontology)
                or metadata.get("code_sha256") != v1.profile_identity()["code_sha256"]
                or metadata.get("source_unit_hashes") != {units[0]["unit_id"]: units[0]["text_sha256"]}):
            parser.error("Saved v1 graph does not match the requested source, ontology and model")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = {"input_sha256": hashlib.sha256(source_bytes).hexdigest(),
               "source_unit_id": units[0]["unit_id"], "source_text_sha256": units[0]["text_sha256"],
               "model": args.model, "ontology": args.ontology,
               "comparison_limit": "One run per method; candidate differences are not accuracy estimates or scientific acceptance."}
    try:
        summary.update(asyncio.run(_run(args, units, ontology, args.output_dir)))
    finally:
        (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({name: {key: value for key, value in summary[name].items()
                             if key in {"entity_count", "assertion_count", "rejection_count", "attempt_count", "complete"}}
                      for name in ("v1", "v2")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
