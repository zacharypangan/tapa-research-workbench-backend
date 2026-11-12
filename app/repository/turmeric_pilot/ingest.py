"""Prepare reviewed table transcriptions for the existing registered JSON ingest."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
from pathlib import Path

from ..knowledge_pipeline.store import file_hash

COLLECTION = "TAPA / Micronesian Turmeric"
TABLE_FORMAT = "reviewed_table_v1"
TABLE5_COLUMNS = {"form": "FORM", "gloss": "MEANING", "place": "LANGUAGE", "source": "SOURCE"}
MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ROWS = 500
# The atomic comparison requests 1,000-character batches. A row must fit whole.
MAX_ROW_CHARS = 1_000


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _label(value: str, name: str, limit: int = 500) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(
        ord(char) < 32 or ord(char) == 127 for char in value
    ):
        raise ValueError(f"{name} must contain 1–{limit} characters without control characters")
    return value.strip()


def _pointer(parts: list[str]) -> str:
    return "/" + "/".join(part.replace("~", "~0").replace("/", "~1") for part in parts)


def transcribed_locator(locator: str | dict) -> dict[str, str] | None:
    """Resolve a released JSON unit's locator back to its reviewed source row."""
    for _ in range(8):
        if not isinstance(locator, dict):
            return None
        if locator.get("kind") == "json_leaf":
            pointer = locator.get("json_pointer")
            if not isinstance(pointer, str) or not pointer.startswith(f"/{TABLE_FORMAT}/"):
                return None
            parts = [part.replace("~1", "/").replace("~0", "~") for part in pointer[1:].split("/")]
            if len(parts) != 7 or _pointer(parts) != pointer or any(
                not re.fullmatch(r"[0-9a-f]{64}", part) for part in parts[1:3]
            ) or any(not part.strip() for part in parts[3:]):
                return None
            return dict(zip(("source_sha256", "csv_sha256", "source_locator", "table_locator", "row", "cells"), parts[1:]))
        locator = locator.get("parent_locator", locator.get("source_locator"))
    return None


def extract_table_cells(text: str, column_mapping: dict[str, str]) -> dict[str, str]:
    """Extract mapped cells only when the prepared row has an unambiguous shape.

    The preparation format does not escape its separators. Require the four
    mapped headers exactly once and reject any additional header-like segment.
    A semicolon without a header is part of the current cell's printed text.
    """
    fields = {"form", "gloss", "place", "source"}
    if (not isinstance(column_mapping, dict) or set(column_mapping) != fields
            or any(not isinstance(name, str) or not name.strip() or name != name.strip()
                   or ":" in name or ";" in name or any(ord(c) < 32 for c in name)
                   for name in column_mapping.values())
            or len(set(column_mapping.values())) != len(fields)):
        raise ValueError("Column mapping must specify four distinct, unambiguous header names")
    if not isinstance(text, str):
        raise ValueError("Prepared row text is missing")
    names = {name: field for field, name in column_mapping.items()}
    result = {}
    field = None
    for segment in text.split("; "):
        header, sep, value = segment.partition(": ")
        if sep and header in names and names[header] not in result:
            field = names[header]
            result[field] = value
        elif not sep and field is not None:
            result[field] += "; " + segment
        else:
            raise ValueError("Row has a missing or ambiguous mapped column or separator")
    if set(result) != fields:
        raise ValueError("Row is missing a mapped column")
    return result


def _form_variants(cell: str) -> list[str]:
    """Split printed commas outside balanced square brackets, preserving brackets."""
    parts, start, depth = [], 0, 0
    for index, char in enumerate(cell):
        if char == "[":
            if depth:
                raise ValueError("Nested square brackets in form cell are ambiguous")
            depth = 1
        elif char == "]":
            if not depth:
                raise ValueError("Unbalanced square brackets in form cell")
            depth = 0
        elif char == "," and not depth:
            parts.append(cell[start:index].strip())
            start = index + 1
    if depth:
        raise ValueError("Unbalanced square brackets in form cell")
    parts.append(cell[start:].strip())
    if any(not part for part in parts):
        raise ValueError("Empty or ambiguous form variant")
    return parts


def build_table_proposals(batches: list[dict], column_mapping: dict[str, str]) -> tuple[dict, dict]:
    """Build manual annotations and separate coverage without touching a run.

    Mixed batches are omitted entirely: their responses need a manual merge
    with annotations for the other units before immutable submission.
    """
    # Validate mapping independently of the presence of table rows.
    if not isinstance(column_mapping, dict):
        raise ValueError("Column mapping must be an object")
    dummy = "; ".join(f"{name}: x" for name in column_mapping.values())
    extract_table_cells(dummy, column_mapping)
    if not isinstance(batches, list):
        raise ValueError("Batches must be a list")
    submission = {"responses": {}}
    coverage = {"table_batches": [], "non_table_batches": [], "mixed_batches": [], "unusable_rows": []}
    seen = set()
    for batch in batches:
        if (not isinstance(batch, dict) or not isinstance(batch.get("batch_id"), str)
                or not batch["batch_id"] or not isinstance(batch.get("units"), list)
                or batch["batch_id"] in seen):
            raise ValueError("Each batch requires a unique batch_id and units list")
        batch_id, units = batch["batch_id"], batch["units"]
        seen.add(batch_id)
        if any(not isinstance(unit, dict) or not isinstance(unit.get("unit_id"), str)
               or not unit["unit_id"] for unit in units):
            raise ValueError("Each unit requires a unit_id")
        table = [unit for unit in units if transcribed_locator(unit.get("locator")) is not None]
        if not table:
            coverage["non_table_batches"].append(batch_id)
            continue
        if len(table) != len(units):
            coverage["mixed_batches"].append(batch_id)
            continue
        coverage["table_batches"].append(batch_id)
        entities, assertions = [], []
        for index, unit in enumerate(table):
            try:
                cells = extract_table_cells(unit.get("text"), column_mapping)
                missing = [name for name, value in cells.items() if not value.strip()]
                if missing:
                    raise ValueError("Blank mapped cell: " + ", ".join(sorted(missing)))
                variants = _form_variants(cells["form"])
            except ValueError as exc:
                coverage["unusable_rows"].append({"batch_id": batch_id, "unit_id": unit["unit_id"], "reason": str(exc)})
                continue
            evidence = [{"unit_id": unit["unit_id"], "quote": unit["text"]}]
            sense, place = f"r{index}_sense", f"r{index}_place"
            entities.extend([
                {"local_id": sense, "entity_type": "Sense", "label_original": cells["gloss"].strip(), "evidence": evidence},
                {"local_id": place, "entity_type": "Place", "label_original": cells["place"].strip(), "evidence": evidence},
            ])
            scope = {"table_columns": dict(column_mapping)}
            def claim(local_id: str, subject: str, predicate: str, obj: str) -> dict:
                return {"local_id": local_id, "subject": subject, "predicate": predicate, "object": obj,
                        "scope": scope, "polarity": "positive", "epistemic_kind": "source_report",
                        "rationale": "Proposed from the reviewed table row; specialist review required.",
                        "evidence": evidence}
            assertions.append(claim(f"r{index}_place_claim", sense, "sense_reported_at", place))
            for number, variant in enumerate(variants):
                form = f"r{index}_form{number}"
                entities.append({"local_id": form, "entity_type": "WordForm", "label_original": variant, "evidence": evidence})
                assertions.append(claim(f"r{index}_sense_claim{number}", form, "has_sense", sense))
        if entities:
            submission["responses"][batch_id] = {"entities": entities, "assertions": assertions}
    return submission, coverage


def _json(data: dict) -> bytes:
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")


def prepare_table(
    csv_path: Path, source_path: Path, output_dir: Path, *, source_locator: str,
    table_locator: str, reviewed_by: str,
) -> dict:
    """Write one JSON string leaf per reviewed CSV row, plus the review manifest.

    The original stays in Workbench Sources. Keep the untouched transcription
    and manifest with the source; register only table.json as a graph input.
    A JSON leaf is a derived representation, not a verbatim PDF passage.
    """
    source_locator = _label(source_locator, "Original source locator")
    table_locator = _label(table_locator, "Original page, table, or sheet locator")
    reviewed_by = _label(reviewed_by, "Reviewer label", 200)
    source_path, output_dir = Path(source_path), Path(output_dir)
    with Path(csv_path).open("rb") as handle:
        data = handle.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise ValueError("Reviewed CSV exceeds the 2 MiB pilot limit")
    try:
        raw = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Reviewed CSV must be UTF-8") from exc
    if "\x00" in raw:
        raise ValueError("Reviewed CSV must not contain NUL characters")
    source_hash = file_hash(source_path)
    csv_hash = _sha(data)
    rows: dict[str, dict[str, str]] = {}
    manifest_rows = []
    reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
    try:
        columns = next(reader, [])
        if columns[:2] != ["source_row", "source_cells"] or len(columns) < 3:
            raise ValueError("Reviewed CSV requires source_row,source_cells followed by the original table headers")
        original_headers = columns[2:]
        for values in reader:
            if len(manifest_rows) >= MAX_ROWS:
                raise ValueError(f"Reviewed CSV exceeds {MAX_ROWS} data rows")
            if len(values) != len(columns) or not any(cell.strip() for cell in values[2:]):
                raise ValueError(f"CSV line {reader.line_num} needs the expected columns and at least one original value")
            row = _label(values[0], f"Source row on CSV line {reader.line_num}")
            cells = _label(values[1], f"Source cell locator on CSV line {reader.line_num}")
            if row in rows:
                raise ValueError(f"Duplicate source row locator on CSV line {reader.line_num}")
            text = "; ".join(
                f"{header or f'column {number}'}: {value}"
                for number, (header, value) in enumerate(zip(original_headers, values[2:]), 1)
            )
            if len(text) > MAX_ROW_CHARS:
                raise ValueError(f"CSV line {reader.line_num} exceeds {MAX_ROW_CHARS} characters in the prepared row")
            rows[row] = {cells: text}
            manifest_rows.append({
                "json_pointer": _pointer([TABLE_FORMAT, source_hash, csv_hash, source_locator, table_locator, row, cells]),
                "row": row, "cells": cells, "csv_line_end": reader.line_num,
                "row_text_sha256": _sha(text.encode("utf-8")),
            })
    except csv.Error as exc:
        raise ValueError(f"Malformed reviewed CSV at line {reader.line_num}") from exc
    if not rows:
        raise ValueError("Reviewed CSV has no data rows")
    prepared = _json({TABLE_FORMAT: {source_hash: {csv_hash: {source_locator: {table_locator: rows}}}}})
    manifest = {
        "schema": "turmeric-table-manifest/v1", "collection": COLLECTION,
        "source": {"locator": source_locator, "table_locator": table_locator, "sha256": source_hash},
        "transcription": {"file": "transcription.csv", "sha256": csv_hash, "reviewed_by": reviewed_by,
                          "original_headers": original_headers},
        "derived": {"file": "table.json", "sha256": _sha(prepared), "method": TABLE_FORMAT,
                    "text_basis": "Reviewed table transcription with inserted header labels and separators."},
        "rows": manifest_rows,
    }
    # A fresh directory prevents a rerun or failed import from replacing evidence.
    output_dir.mkdir(mode=0o700)
    try:
        (output_dir / "transcription.csv").write_bytes(data)
        (output_dir / "table.json").write_bytes(prepared)
        (output_dir / "table-manifest.json").write_bytes(_json(manifest))
    except OSError:
        shutil.rmtree(output_dir)
        raise
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_csv", type=Path)
    parser.add_argument("original_source", type=Path)
    parser.add_argument("output_directory", type=Path)
    parser.add_argument("--source-locator", required=True, help="Original Workbench file locator or exact citation")
    parser.add_argument("--table-locator", required=True, help="Original page and table, or spreadsheet sheet")
    parser.add_argument("--reviewed-by", required=True)
    args = parser.parse_args()
    try:
        manifest = prepare_table(args.reviewed_csv, args.original_source, args.output_directory,
                                 source_locator=args.source_locator, table_locator=args.table_locator,
                                 reviewed_by=args.reviewed_by)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Prepared {len(manifest['rows'])} reviewed source rows in {args.output_directory}")


if __name__ == "__main__":
    main()
