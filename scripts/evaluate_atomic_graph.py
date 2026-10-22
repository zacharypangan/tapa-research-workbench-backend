#!/usr/bin/env python3
"""Evaluate claim-first extraction locally without modifying Workbench storage."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.repository.document_graph_atomic import provider
from app.repository.document_graph_structure import parse_elements
from app.repository.graph_research_analysis import analyze_graph
from app.repository.research_ontology import ontology_template
from app.repository.knowledge_pipeline.processing import extraction_prompt


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_endpoint(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/", "/api", "/api/"}):
        raise ValueError("Use an existing loopback HTTP Ollama endpoint without credentials")
    try:
        parsed.port
    except ValueError as exc:
        raise ValueError("Invalid endpoint port") from exc
    return value.rstrip("/")


def source_units(path, page=None, language=None):
    if page is not None and (path.suffix.lower() != ".pdf" or page < 1):
        raise ValueError("--page requires a PDF and a positive page number")
    ingestion = parse_elements(path)
    source_hash = ingestion["source_sha256"]
    version, units = "DOC_001:" + source_hash, []
    if path.suffix.lower() == ".pdf":
        rows = ingestion["pages"]
        if page is not None:
            rows = [row for row in rows if row["page"] == page]
            if not rows:
                raise ValueError("Requested page is outside the native parser's available page range")
        ingestion["selected_pages"] = [row["page"] for row in rows]
        ingestion["unreadable_pages"] = [row["page"] for row in rows if row["unreadable"]]
        records = [(row["text"], {"kind": "pdf_page", "pdf_page": row["page"],
                    "source_file": str(path.resolve()), "source_sha256": source_hash,
                    "layout_blocks": [{"bbox": element["bbox"], "start_char": element["start_char"],
                                       "end_char": element["end_char"], "kind": element["kind"]}
                                      for element in ingestion["elements"] if element["page"] == row["page"]]}, [])
                   for row in rows if row["text"]]
    else:
        ingestion["limitations"].append("Each native element is a separate unit; cross-element relationships are not extracted.")
        records = [(row["text"], {**row["source_locator"], "source_file": str(path.resolve()),
                    "source_sha256": source_hash}, row.get("section_path", [])) for row in ingestion["elements"]]
    for text, locator, section in records:
        if not text:
            continue
        locator_hash = _digest(json.dumps(locator, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        unit = {"source_id": "DOC_001", "source_version_id": version,
                "unit_id": version + ":unit:" + locator_hash, "text": text, "text_sha256": _digest(text),
                "locator": locator, "section_path": section, "representation_method": "native_structure_v1", "seed_ids": []}
        if language:
            unit["language"] = language
        units.append(unit)
    if not units:
        raise ValueError("No readable native source text; use the existing OCR/extraction workflow first")
    ingestion["input_scope"] = "selected_pdf_page" if page else "native_document_with_explicit_parser_limits"
    return units, ingestion


def load_input(path):
    if path.stat().st_size > 2_000_000:
        raise ValueError("Input JSON exceeds 2 MB")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Input must be a source-bundle object")
    bundle = raw.get("source_bundle", raw)
    if not isinstance(bundle, dict) or not isinstance(bundle.get("units"), list):
        raise ValueError("Input must contain units or source_bundle.units")
    units = bundle["units"]
    if not units or len(units) > 2000:
        raise ValueError("Provide between 1 and 2000 source-addressed units; none are silently discarded")
    return units, {"parser": "existing_source_bundle", "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                   "input_locator": str(path.resolve()), "limitations": ["Source bundle provenance must be independently reviewed."],
                   "truncated": False}


def _save(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    path.chmod(0o600)


def run(args):
    base_url = validate_endpoint(args.base_url)
    if args.input and args.page is not None:
        raise ValueError("--page is available only with --source PDF")
    if args.output_dir.exists():
        raise ValueError("Output directory must be new")
    units, ingestion = load_input(args.input) if args.input else source_units(args.source, args.page, args.language)
    if len(units) > 2000:
        raise ValueError("Native source exceeds 2000 units; choose an explicit source subset rather than silently dropping elements")
    if args.language and args.input:
        units = [{**unit, "language": args.language} for unit in units]
    ontology = ontology_template(args.ontology)
    extraction_prompt(units, ontology)  # Validate hashes, ownership, IDs, locators and ontology before model calls.
    args.output_dir.mkdir(parents=True, mode=0o700)
    args.output_dir.chmod(0o700)
    _save(args.output_dir / "ingestion.json", ingestion)
    _save(args.output_dir / "input.json", {"units": units, "ontology": ontology,
          "model": args.model, "base_url": base_url, "declared_language": args.language})
    started = time.monotonic()
    result = asyncio.run(provider(units, ontology, base_url, args.model, cache_dir=args.output_dir / "translation_cache"))
    metadata = result.get("provider_metadata", {})
    partial = bool(result["rejections"] or metadata.get("complete") is False or ingestion.get("truncated") or ingestion.get("unreadable_pages"))
    sources = [{"source_id": units[0]["source_id"], "source_version_id": units[0]["source_version_id"],
                "source_locator": str((args.input or args.source).resolve()), "review_status": "needs_specialist_review"}]
    result["sources"] = sources
    result["partial_extraction"] = partial
    _save(args.output_dir / "result.json", result)
    analysis = analyze_graph(result)
    _save(args.output_dir / "graphanalysis.json", analysis)
    summary = {"elapsed_seconds": round(time.monotonic() - started, 2), "input_units": len(units),
               "input_characters": sum(len(unit["text"]) for unit in units), "entities": len(result["entities"]),
               "assertions": len(result["assertions"]), "entity_links": sum(bool(row.get("object_id")) for row in result["assertions"]),
               "literal_attributes": sum("value" in row for row in result["assertions"]), "partial_extraction": partial,
               "rejections": [row["reason"] for row in result["rejections"]], "method": metadata,
               "scope": "Bounded local extraction; counts do not measure accuracy or establish scientific acceptance."}
    _save(args.output_dir / "summary.json", summary)
    print(json.dumps({key: summary[key] for key in ("elapsed_seconds", "entities", "assertions", "entity_links", "partial_extraction")}))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--input", type=Path, help="Existing source-bundle JSON (at most 2 MB)")
    choice.add_argument("--source", type=Path, help="Native PDF, HTML, TeX, text or Markdown source")
    parser.add_argument("--page", type=int, help="Select one PDF page explicitly (1-based)")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ontology", choices=("tapa", "general", "research"), default="tapa")
    parser.add_argument("--language", help="Optional user-declared source language; en/eng skips translation")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
