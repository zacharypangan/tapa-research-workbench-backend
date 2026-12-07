"""Reading tools for a paper: the data a reader's menu of instructions works on.

Request (via Ohya-sensei, 7 Dec 2026): select a range of the paper and pick an instruction from a menu: extract
the family tree, map each table, combine the maps with tree depth as elevation, diagram the argument, trace each
point to its source, and fill in what the paper leaves out. This module holds the pieces those instructions
need, as a layer in the inquiry's presentation (`presentation.reading`), apart from the evidence and verdicts:

- trees: a figure's family tree, each node with its depth (and any protoforms printed at it), what Glottolog lists
  where the figure elides, and arrows the figure draws between nodes (borrowing);
- tables: each row's form, a representative point and a tree node for its language, and its source trail
  (citations, our holding, the open database, and the source checks made for it). A figure or table with nothing
  that has a place (protoforms, word areas read by eye) is listed with its rows unmapped and the reason.

The layer is built offline from the audit package and open databases (docs/turmeric/k2010-audit/reading_build.py).
No model is involved: every point and every placement carries the rule or source it rests on.
"""
from __future__ import annotations

import re
from typing import Any

from .store import InquiryStore, now

METHOD = "paper-reading-tools/1"
NOTE = ("Reading data for the menu of reading instructions. Points are representative language points, and tree "
        "placements follow stated rules; each carries its basis. They support reading the paper and are not evidence "
        "or verdicts. Nothing here was written by a model.")
ELIDED = {"", "…", "..."}


def tree_depths(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Nodes in the figure's order with their depth (root 0). Refuses unknown parents, cycles and two roots."""
    parent = {r["node_id"]: r.get("parent_id") or None for r in rows}
    if len(parent) != len(rows):
        raise ValueError("node ids repeat")
    roots = [k for k, p in parent.items() if p is None]
    if len(roots) != 1:
        raise ValueError(f"a tree needs one root, found {len(roots)}")
    depth: dict[str, int] = {}

    def walk(node: str, seen: tuple[str, ...] = ()) -> int:
        if node in depth:
            return depth[node]
        if node in seen:
            raise ValueError(f"cycle at {node}")
        p = parent[node]
        if p is not None and p not in parent:
            raise ValueError(f"{node} has an unknown parent {p}")
        depth[node] = 0 if p is None else walk(p, seen + (node,)) + 1
        return depth[node]
    return [{**r, "depth": walk(r["node_id"])} for r in rows]


def newick_children(newick: str) -> list[tuple[str, str]]:
    """The first-level children of a Glottolog newick tree, as (name, glottocode)."""
    body = newick.strip().rstrip(";")
    if not body.startswith("("):
        return []
    parts, cur, level = [], "", 0
    for ch in body:
        if ch == "(":
            level += 1
            if level == 1:
                continue
        elif ch == ")":
            level -= 1
            if level == 0:
                parts.append(cur)
                break
        elif ch == "," and level == 1:
            parts.append(cur)
            cur = ""
            continue
        cur += ch
    out = []
    for part in parts:
        label = re.search(r"'((?:[^']|'')*)'(?::[\d.]+)?\s*$", part)
        if not label:
            continue
        m = re.match(r"(.*?)\s*\[([a-z0-9]{4}\d{4})\]", label.group(1).replace("''", "'"))
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def acd_groups(html: str) -> dict[str, str]:
    """ACD cognate-set page: each language's group heading (Formosan before the first heading, then WMP, CMP…)."""
    groups, group = {}, "Formosan"
    for heading, language in re.findall(r'colspan="3">\s*(WMP|CMP|SHWNG|OC)\s*<|class="language Language"[^>]*title="([^"]+)"', html):
        if heading:
            group = heading
        else:
            groups.setdefault(language, group)
    return groups


def acd_language_links(html: str) -> dict[str, str]:
    return {title: href for href, title in re.findall(r'class="language Language" href="([^"]+)" title="([^"]+)"', html)}


def acd_point(html: str) -> tuple[float, float] | None:
    lat = re.search(r'latitude["\s:=]+(-?\d+(?:\.\d+)?)', html, flags=re.I)
    lon = re.search(r'longitude["\s:=]+(-?\d+(?:\.\d+)?)', html, flags=re.I)
    return (float(lat.group(1)), float(lon.group(1))) if lat and lon else None


def place_on_tree(language: dict[str, Any], rules: dict[str, Any], depth: dict[str, int]) -> dict[str, Any] | None:
    """The deepest node of the figure's tree that contains a language, by the first rule that applies.

    language: {"lineage": Glottolog names from the family down to the languoid itself, "acd_group", "area"}.
    rules: {"glottolog": {node: Glottolog name}, "acd": {group: node}, "area": {area: [node, within]},
            "fallback": [{"node", "within", "unless"}]}, where `within` names a Glottolog group the language
            must be in and `unless` lists nodes a language must not already sit under.
    """
    lineage = language.get("lineage") or []
    found = [(depth[node], node, name) for node, name in rules.get("glottolog", {}).items() if name in lineage]
    if found:
        d, node, name = max(found)
        if d > rules.get("glottolog_min_depth", 0):
            return {"node": node, "depth": d, "rule": "glottolog",
                    "basis": f"Glottolog classifies it under {name}, which the figure names."}
    group = language.get("acd_group")
    if group and group in rules.get("acd", {}):
        node = rules["acd"][group]
        return {"node": node, "depth": depth[node], "rule": "acd",
                "basis": f"The ACD lists this form under {group}, a group the figure names."}
    area = language.get("area")
    if area and area in rules.get("area", {}):
        node, within = rules["area"][area]
        if within in lineage:
            return {"node": node, "depth": depth[node], "rule": "area",
                    "basis": f"A {within} language spoken in the {area}; the figure's '{area}' is a geographic label."}
    for fb in rules.get("fallback", []):
        if fb["within"] in lineage:
            return {"node": fb["node"], "depth": depth[fb["node"]], "rule": "fallback", "basis": fb["basis"]}
    return None


def reading_layer(data: dict[str, Any], labels: set[str]) -> dict[str, Any]:
    """Check a built reading file against the inquiry and keep what the reader needs."""
    trees, tables = data.get("trees") or {}, data.get("tables") or {}
    unknown = sorted((set(trees) | set(tables)) - labels)
    if unknown:
        raise KeyError(f"items not in the inquiry: {', '.join(unknown[:5])}")
    for item, tree in trees.items():
        ids = {n["id"] for n in tree.get("nodes", [])}
        if not ids or any(n.get("parent") and n["parent"] not in ids for n in tree["nodes"]):
            raise ValueError(f"{item}: the tree's nodes do not connect")
        for fill in tree.get("fill_ins", []):
            if fill.get("node") not in ids:
                raise ValueError(f"{item}: a fill-in names an unknown node {fill.get('node')}")
        for arrow in tree.get("arrows", []):
            if arrow.get("from") not in ids or arrow.get("to") not in ids:
                raise ValueError(f"{item}: an arrow names an unknown node ({arrow.get('from')} -> {arrow.get('to')})")
        if tree.get("same_tree_as") and tree["same_tree_as"] not in trees:
            raise ValueError(f"{item}: same_tree_as names a tree that is not in the data ({tree['same_tree_as']})")
    for item, table in tables.items():
        nodes = {n["id"] for t in trees.values() for n in t["nodes"]}
        for row in table.get("rows", []):
            for key in ("id", "language", "form"):
                if not row.get(key):
                    raise ValueError(f"{item}: a row lacks {key}")
            place = row.get("place")
            if place and not (-90 <= place["lat"] <= 90 and -180 <= place["lon"] <= 180):
                raise ValueError(f"{item} {row['id']}: a point is out of range")
            if row.get("node") and row["node"]["id"] not in nodes:
                raise ValueError(f"{item} {row['id']}: unknown tree node {row['node']['id']}")
    for section in data.get("sections", []):
        if not section.get("pages") or section["pages"][0] > section["pages"][1]:
            raise ValueError(f"section {section.get('id')}: bad pages")
        stray = sorted(set(section.get("items", [])) - labels)
        if stray:
            raise KeyError(f"section {section.get('id')}: items not in the inquiry: {', '.join(stray[:5])}")
    return {"method": data.get("method", METHOD), "built_at": data.get("built_at", ""), "note": NOTE,
            "sources": data.get("sources", []), "sections": data.get("sections", []), "trees": trees,
            "tables": tables, "elevation_tree": data.get("elevation_tree") or (next(iter(trees), None))}


def attach_reading(store: InquiryStore, ref: str, data: dict[str, Any], *, actor: str = "cli-attach-reading") -> dict[str, Any]:
    """Put the reading layer into the inquiry's presentation; touches nothing else."""
    meta = store.get(ref)
    labels = {c["label"] for c in store.items(ref, "claims").values()}
    layer = reading_layer(data, labels)
    layer["attached_at"] = now()
    with store.transaction(ref, actor, meta.get("revision")) as tx:
        presentation = dict(tx.meta.get("presentation", {}))
        presentation["reading"] = layer
        tx.set_meta({"presentation": presentation})
    return {"inquiry": store.get(ref), "trees": len(layer["trees"]), "tables": len(layer["tables"]),
            "rows": sum(len(t.get("rows", [])) for t in layer["tables"].values())}
