"""Domain packs: record types per field of study. Phase 1 ships `linguistics/1`.

A record type lists its required fields. Extra fields are allowed so that transcriptions keep everything
printed. Checks and exports arrive in phase 2.
"""
from __future__ import annotations

from typing import Any

PACKS: dict[str, dict[str, Any]] = {
    "linguistics/1": {
        "title": "Historical linguistics",
        "record_types": {
            "form": {"required": ["language", "form"]},
            "reconstruction": {"required": ["form"]},  # some cited forms (e.g. *tamu) name no proto-language
            "correspondence": {"required": ["text"]},
            "cognate_set": {"required": ["id"]},
            "language_ref": {"required": ["name"]},
            "fact": {"required": ["text"]},
            "route": {"required": ["item"]},
            "meaning_change": {"required": ["from", "to"]},
            "map_label": {"required": ["label"]},
            "discrepancy": {"required": ["item"]},
            "figure": {"required": ["caption"]},
            "quotation": {"required": ["text"]},
        },
    },
}


def validate_record(pack: str, record_type: str, fields: dict[str, Any]) -> None:
    spec = PACKS.get(pack)
    if spec is None:
        raise ValueError(f"unknown pack {pack}")
    rt = spec["record_types"].get(record_type)
    if rt is None:
        raise ValueError(f"record type {record_type} is not in pack {pack}")
    missing = [f for f in rt["required"] if fields.get(f) in (None, "")]
    if missing:
        raise ValueError(f"{record_type} record is missing {', '.join(missing)}")
