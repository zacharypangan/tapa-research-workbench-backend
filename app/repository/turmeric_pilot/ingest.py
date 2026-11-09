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
