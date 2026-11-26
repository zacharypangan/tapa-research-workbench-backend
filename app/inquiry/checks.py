"""Check library (contract research-inquiry/1, section 5): pure functions over the records linked to a claim.

Each check takes the input records and parameters and returns a structured result, a plain-language
reading that states only what the data shows, and caveats. Caveats about the inputs themselves (values read
from images, unchecked transcriptions, places without coordinates) are added automatically.

These generalise the 33 checks written by hand for the turmeric pilot, e.g. CHK-TM4c is `cooccurrence`
and CHK-TM4a is `distance_from_place`.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Callable

Records = list[dict]
Places = dict[str, dict]   # language_ref label -> fields (name, lat, lon, ...)


def _f(rec: dict, field: str) -> str:
    return str(rec.get("fields", {}).get(field, "") or "")


def _counts(c: Counter) -> str:
    return ", ".join(f"{k or '(blank)'} {v}" for k, v in c.most_common())


def _place_name(places: Places, key: str) -> str:
    return places.get(key, {}).get("name") or key


def _coords(places: Places, key: str) -> tuple[float, float] | None:
    p = places.get(key)
    try:
        return float(p["lat"]), float(p["lon"])
    except (TypeError, KeyError, ValueError):
        return None


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


# ---- checks ------------------------------------------------------------------------------------------

def count_by(records: Records, params: dict, places: Places) -> dict:
    field = params["field"]
    c = Counter(_f(r, field) for r in records)
    return {"result": dict(c), "reading": f"{len(records)} records by {field}: {_counts(c)}.", "caveats": []}


def crosstab(records: Records, params: dict, places: Places) -> dict:
    rows, cols = params["row_field"], params["col_field"]
    table: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        table[_f(r, rows)][_f(r, cols)] += 1
    parts = [f"{k or '(blank)'}: {_counts(v)}" for k, v in sorted(table.items())]
    return {"result": {k: dict(v) for k, v in table.items()},
            "reading": f"{rows} by {cols}. " + "; ".join(parts) + ".", "caveats": []}


def cooccurrence(records: Records, params: dict, places: Places) -> dict:
    field, a, b = params.get("field", "group"), params["a"], params["b"]
    at = params.get("place_field", "place")
    with_a = {_f(r, at) for r in records if _f(r, field) == a}
    with_b = {_f(r, at) for r in records if _f(r, field) == b}
    names = lambda ks: sorted(_place_name(places, k) for k in ks if k)  # noqa: E731
    both, only_a, only_b = names(with_a & with_b), names(with_a - with_b), names(with_b - with_a)
    return {"result": {"both": both, "only_" + a: only_a, "only_" + b: only_b},
            "reading": (f"Both {a} and {b}: {', '.join(both) or 'none'}. {a} without {b}: {', '.join(only_a) or 'none'}. "
                        f"{b} without {a}: {', '.join(only_b) or 'none'}."), "caveats": []}


def distance_from_place(records: Records, params: dict, places: Places) -> dict:
    center, field = params["center"], params.get("field", "group")
    at = params.get("place_field", "place")
    origin = _coords(places, center)
    if origin is None:
        raise ValueError(f"place {center} has no coordinates")
    groups: dict[str, set[str]] = defaultdict(set)
    for r in records:
        groups[_f(r, field)].add(_f(r, at))
    result, parts, missing = {}, [], set()
    for g, keys in sorted(groups.items()):
        dists = {}
        for k in keys:
            c = _coords(places, k)
            if c is None:
                missing.add(_place_name(places, k))
            else:
                dists[_place_name(places, k)] = round(_km(origin, c))
        if not dists:
            continue
        far = max(dists, key=dists.get)
        result[g] = {"places": len(dists), "max_km": dists[far], "median_km": round(median(dists.values())), "farthest": far}
        parts.append(f"{g}: {len(dists)} places, up to {dists[far]} km ({far}), median {result[g]['median_km']} km")
    caveats = [f"No coordinates: {', '.join(sorted(missing))}."] if missing else []
    return {"result": result, "reading": f"Distance from {_place_name(places, center)}. " + "; ".join(parts) + ".",
            "caveats": caveats}


def pattern_fit(records: Records, params: dict, places: Places) -> dict:
    """One regex for all records, or one per group (params.by + params.patterns), e.g. stated sound correspondences."""
    field = params.get("field", "form")
    by, patterns = params.get("by"), params.get("patterns") or {}
    default = params.get("pattern")
    fits, misses, untested = [], [], []
    for r in records:
        pat = patterns.get(_f(r, by)) if by else default
        if pat is None:
            untested.append(r)
            continue
        value = _f(r, field)
        (fits if re.fullmatch(pat, value) else misses).append(f"{_f(r, 'language') or r.get('label')} {value}")
    caveats = [f"{len(untested)} records have no pattern and were not tested."] if untested else []
    return {"result": {"fit": len(fits), "misfit": misses, "untested": len(untested)},
            "reading": f"{len(fits)} of {len(fits) + len(misses)} fit. Not fitting: {', '.join(misses) or 'none'}.",
            "caveats": caveats}


def missing_values(records: Records, params: dict, places: Places) -> dict:
    field, expected = params["field"], params["expected"]
    present = Counter(_f(r, field) for r in records)
    gaps = [v for v in expected if present[v] == 0]
    return {"result": {"present": {v: present[v] for v in expected}, "missing": gaps},
            "reading": f"Of {len(expected)} expected values of {field}, missing: {', '.join(gaps) or 'none'}.", "caveats": []}


def label_coverage(records: Records, params: dict, places: Places) -> dict:
    labels = [r for r in records if r["type"] == "map_label"]
    forms = {_f(r, "form").replace("'", "") for r in records if r["type"] == "form"}
    hit = [_f(r, "label") for r in labels if _f(r, "label").replace("Ɂ", "ʔ").replace("'", "") in forms]
    miss = [_f(r, "label") for r in labels if _f(r, "label") not in hit]
    return {"result": {"labels": len(labels), "matched": hit, "not_in_forms": miss},
            "reading": f"{len(hit)} of {len(labels)} map labels match a linked form (ignoring stress marks). Not matched: {', '.join(miss) or 'none'}.",
            "caveats": ["Matching is by spelling only; a match does not confirm the same language."]}


CHECKS: dict[str, dict[str, Any]] = {
    "count_by": {"fn": count_by, "title": "Count by a field", "params": {"field": "field to count by (e.g. group, gloss, status)"}},
    "crosstab": {"fn": crosstab, "title": "Cross-tabulate two fields",
                 "params": {"row_field": "e.g. source", "col_field": "e.g. gloss"}},
    "cooccurrence": {"fn": cooccurrence, "title": "Places with both A and B",
                     "params": {"field": "default group", "a": "e.g. Set B", "b": "e.g. Set C", "place_field": "default place"}},
    "distance_from_place": {"fn": distance_from_place, "title": "Spread from a centre place",
                            "params": {"center": "place label, e.g. tm:chuuk", "field": "default group", "place_field": "default place"}},
    "pattern_fit": {"fn": pattern_fit, "title": "Forms fit a stated pattern or correspondence",
                    "params": {"field": "default form", "pattern": "regex for all", "by": "optional group field",
                               "patterns": "optional {group: regex}"}},
    "missing_values": {"fn": missing_values, "title": "Expected values that have no records",
                       "params": {"field": "field", "expected": "list of values"}},
    "label_coverage": {"fn": label_coverage, "title": "Map labels found among the forms", "params": {}},
}


def input_caveats(records: Records, places: Places) -> list[str]:
    out = []
    v = Counter(r.get("provenance", {}).get("verification", {}).get("status", "not_checked") for r in records)
    if v.get("read_by_eye"):
        out.append(f"{v['read_by_eye']} input values were read from images and need confirmation.")
    if v.get("not_checked"):
        out.append(f"{v['not_checked']} input values have not been checked against the document text.")
    drafts = sum(1 for r in records if r.get("review", {}).get("status", "draft") == "draft")
    if drafts:
        out.append(f"{drafts} of {len(records)} inputs are still drafts.")
    return out


def run_check(check_id: str, records: Records, params: dict, places: Places) -> dict:
    spec = CHECKS.get(check_id)
    if spec is None:
        raise ValueError(f"unknown check {check_id}")
    fn: Callable = spec["fn"]
    try:
        out = fn(records, params, places)
    except KeyError as exc:
        raise ValueError(f"check {check_id} needs parameter {exc}") from exc
    out["caveats"] = list(out.get("caveats", [])) + input_caveats(records, places)
    return out


def catalog() -> dict[str, dict]:
    return {k: {"title": v["title"], "params": v["params"]} for k, v in CHECKS.items()}
