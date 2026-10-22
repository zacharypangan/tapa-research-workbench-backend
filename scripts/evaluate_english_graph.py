#!/usr/bin/env python3
"""Evaluate English-first extraction locally without changing Workbench data."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.repository.document_graph_english import provider
from app.repository.knowledge_pipeline.ontologies import ontology_template
from app.repository.knowledge_pipeline.processing import extraction_prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ontology", choices=("general", "tapa"), default="tapa")
    args = parser.parse_args()
    url = urlsplit(args.base_url)
    if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or url.username or url.password or url.query or url.fragment:
        parser.error("Use an existing loopback Ollama endpoint without credentials")
    if args.input.stat().st_size > 2_000_000:
        parser.error("Input exceeds 2 MB")
    data = json.loads(args.input.read_text())
    units = data.get("units") or data.get("source_bundle", {}).get("units")
    if not isinstance(units, list) or len(units) != 1 or not isinstance(units[0], dict) or len(units[0].get("text", "")) > 1000:
        parser.error("Provide one complete source-addressed unit of at most 1000 characters")
    ontology = ontology_template(args.ontology)
    extraction_prompt(units, ontology)
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        parser.error("Output directory must be new or empty")
    args.output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.output_dir.chmod(0o700)
    started = time.monotonic()
    result = asyncio.run(provider(units, ontology, args.base_url, args.model, cache_dir=args.output_dir / "translation_cache"))
    (args.output_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    summary = {"elapsed_seconds": round(time.monotonic()-started, 2),
               "entities": len(result["entities"]), "assertions": len(result["assertions"]),
               "entity_links": sum("object_id" in row for row in result["assertions"]),
               "literal_attributes": sum("value" in row for row in result["assertions"]),
               "rejections": [row["reason"] for row in result["rejections"]],
               "method": result.get("provider_metadata", {}),
               "scope": "One local passage; counts are not accuracy estimates or scientific acceptance."}
    (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: summary[key] for key in ("elapsed_seconds", "entities", "assertions", "entity_links", "literal_attributes")}), flush=True)


if __name__ == "__main__":
    main()
