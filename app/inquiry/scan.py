"""Consistency scan: compare two versions of the same work (check `version_discrepancy` in the contract).

Records carry the document they were read from in `provenance.anchor.document_label`. The scan pairs the
records of one type from document A with those from document B by key fields (e.g. language) and lists
values that differ, plus keys found in only one of them. It is read-only: the researcher decides which
differences to record as `discrepancy` records and resolves them, or asks the author.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Iterable

MAX_ROWS = 300


def _norm(value: Any) -> str:
    return unicodedata.normalize("NFC", " ".join(str(value or "").split())).casefold()


def doc_of(record: dict) -> str:
    return ((record.get("provenance") or {}).get("anchor") or {}).get("document_label") or ""


def in_doc(label: str, selector: str) -> bool:
    """'K2010' selects 'K2010', 'K2010 T1', 'K2010 Table 5'; 'K2010 T1' selects only that table."""
    return bool(selector) and (label == selector or label.startswith(selector + " "))


def where(record: dict) -> str:
    anchor = (record.get("provenance") or {}).get("anchor") or {}
    parts = [anchor.get("document_label") or "", anchor.get("page") or record.get("fields", {}).get("page", ""),
             anchor.get("locator") or ""]
    return ", ".join(p for p in parts if p)


def options(records: Iterable[dict]) -> dict[str, Any]:
    """Document labels (and their first word, e.g. the paper) per record type, with the field names in use."""
    out: dict[str, dict[str, Any]] = {}
    for r in records:
        label = doc_of(r)
        if not label or r.get("type") in ("discrepancy", "language_ref"):
            continue
        entry = out.setdefault(r["type"], {"documents": {}, "fields": set()})
        entry["documents"][label] = entry["documents"].get(label, 0) + 1
        prefix = label.split(" ", 1)[0]
        if prefix != label:
            entry["documents"][prefix] = entry["documents"].get(prefix, 0) + 1
        entry["fields"].update(k for k, v in r.get("fields", {}).items() if v not in (None, "", []))
    return {t: {"documents": dict(sorted(e["documents"].items())), "fields": sorted(e["fields"])}
            for t, e in sorted(out.items())}


def scan(records: Iterable[dict], record_type: str, doc_a: str, doc_b: str,
         key_fields: list[str], compare_fields: list[str]) -> dict[str, Any]:
    if not doc_a or not doc_b or doc_a == doc_b:
        raise ValueError("Choose two different documents to compare")
    if not key_fields or not compare_fields:
        raise ValueError("Choose at least one field to match on and one to compare")
    sides: dict[str, dict[tuple, list[dict]]] = {"a": {}, "b": {}}
    for r in records:
        if r.get("type") != record_type or r.get("review", {}).get("status") == "rejected":
            continue
        label = doc_of(r)
        side = "a" if in_doc(label, doc_a) else "b" if in_doc(label, doc_b) else None
        if side is None:
            continue
        key = tuple(_norm(r.get("fields", {}).get(f)) for f in key_fields)
        if all(k == "" for k in key):
            continue
        sides[side].setdefault(key, []).append(r)

    def shown(key: tuple, rs: list[dict]) -> str:
        return " · ".join(str(rs[0].get("fields", {}).get(f) or "") for f in key_fields) or " · ".join(key)

    def values(rs: list[dict], field: str) -> list[str]:
        seen: dict[str, str] = {}
        for r in rs:
            v = r.get("fields", {}).get(field)
            if v not in (None, ""):
                seen.setdefault(_norm(v), str(v))
        return [seen[k] for k in sorted(seen)]

    differing, same = [], 0
    for key in sorted(set(sides["a"]) & set(sides["b"])):
        ra, rb = sides["a"][key], sides["b"][key]
        row_differs = False
        for field in compare_fields:
            va, vb = values(ra, field), values(rb, field)
            if {_norm(v) for v in va} != {_norm(v) for v in vb}:
                row_differs = True
                differing.append({"key": shown(key, ra), "field": field, "value_a": "; ".join(va) or "(blank)",
                                  "value_b": "; ".join(vb) or "(blank)",
                                  "where_a": "; ".join(where(r) for r in ra), "where_b": "; ".join(where(r) for r in rb),
                                  "records_a": [r["label"] for r in ra], "records_b": [r["label"] for r in rb]})
        same += not row_differs

    def only(side: str, other: str) -> list[dict]:
        return [{"key": shown(k, rs), "where": "; ".join(where(r) for r in rs), "records": [r["label"] for r in rs]}
                for k, rs in sorted(sides[side].items()) if k not in sides[other]]

    only_a, only_b = only("a", "b"), only("b", "a")
    return {"record_type": record_type, "doc_a": doc_a, "doc_b": doc_b, "key_fields": key_fields,
            "compare_fields": compare_fields,
            "counts": {"a": sum(map(len, sides["a"].values())), "b": sum(map(len, sides["b"].values())),
                       "matched_keys": len(set(sides["a"]) & set(sides["b"])), "same": same,
                       "differing": len(differing), "only_a": len(only_a), "only_b": len(only_b)},
            "differing": differing[:MAX_ROWS], "only_a": only_a[:MAX_ROWS], "only_b": only_b[:MAX_ROWS],
            "truncated": max(len(differing), len(only_a), len(only_b)) > MAX_ROWS}
