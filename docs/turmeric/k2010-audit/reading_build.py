"""Build reading.json: the data behind the paper reader's menu of reading instructions (Alocasia section, K2010).

    python docs/turmeric/k2010-audit/reading_build.py            # writes reading.json next to this file
    python -m app.inquiry attach-reading k2010-claim-audit docs/turmeric/k2010-audit/reading.json

Request (Ohya-sensei by email, 7 Dec 2026; owner's choice "Alocasia end to end"): a reader selects a range of the
paper and picks an instruction: extract the Fig. 1 tree, map each table, combine the maps with tree depth as
elevation, diagram the argument, trace each point to its source, fill in what the paper leaves out.

Inputs: the audit package (tables, figures, claims, references) and the findings files it already rests on
(fig1_tree.csv, forms.csv, protoforms.csv, language_regions.csv, k2010_t1_vs_acd.csv, discrepancies.csv, the
coordinate workbook). Open databases, read through the cached Fetcher (robots and pauses respected): Glottolog
(classification, points, subgroups), the ACD *biRaq entry and its language pages (groups and points), and the
POLLEX *kape entry. No model is used, and nothing of the paper's text is written.
"""
from __future__ import annotations

import csv
import html
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2]
sys.path.insert(0, str(BACKEND))
from app.inquiry.reading import (METHOD, acd_groups, acd_language_links, acd_point, newick_children,  # noqa: E402
                                 place_on_tree, tree_depths)
from app.inquiry.sources import Fetcher, SourceUnavailable  # noqa: E402
from app.inquiry.store import now  # noqa: E402

FINDINGS = HERE.parent / "findings"
K10 = FINDINGS / "k2010"
GLOTTOLOG = "https://glottolog.org/resource/languoid/id/"
ACD_BIRAQ = "https://acd.clld.org/cognatesets/25504"
POLLEX_KAPE = "https://pollex.org.nz/entry/kape1/"

# Fig. 1 nodes and the Glottolog group each one names. The others are not Glottolog groups: (Western MP) and
# its 'Philippines' are geographic labels, Central–Eastern and Central MP are not in Glottolog, the root and
# Extra-Formosan are too shallow to place a language, and the unlabelled lines name nothing.
NODE_GROUPS = {"AN-RUK": "Rukai", "AN-PAI": "Paiwan", "EF": "East Formosan", "EF-AMI": "Amis",
               "WMP-GB": "Greater Barito linkage", "WMP-MLY": "Malayic", "WMP-CHA": "Chamorro",
               "EMP": "Eastern Malayo-Polynesian", "SHWNG": "South Halmahera-West New Guinea", "OC": "Oceanic"}
NODE_LINKS = {"AN": ("Austronesian", "aust1307"), "EXF": ("Malayo-Polynesian", "mala1545"), "AN-PAI": ("Paiwan", "paiw1248"),
              "EF": ("East Formosan", "east2493"), "EF-AMI": ("Amis", "amis1246")}
NAMES = {"EXF": ("Extra-Formosan", ""), "WMP": ("Western Malayo–Polynesian", "printed grey, in brackets"),
         "SHWNG": ("South Halmahera–West New Guinea", "printed 'South H West New Guinea'; the label looks truncated")}
RULES = {
    "glottolog": NODE_GROUPS,
    "acd": {"CMP": "CMP"},
    "area": {"Philippines": ["WMP-PHI", "Malayo-Polynesian"]},
    "fallback": [{"node": "WMP", "within": "Malayo-Polynesian",
                  "basis": "Malayo-Polynesian, but in none of the groups the figure names: it sits on the dotted "
                           "(Western Malayo–Polynesian) grouping, the deepest node that contains it."}],
}
RULE_TEXT = [
    "1. If Glottolog classifies the language under a group the figure names (Rukai, Paiwan, East Formosan, Amis, "
    "Greater Barito, Malayic, Chamorro, Eastern Malayo-Polynesian, Oceanic), it goes to the deepest such node.",
    "2. Otherwise, if the ACD lists the form under CMP, it goes to Central Malayo–Polynesian (Glottolog has no CMP group).",
    "3. Otherwise, a Malayo-Polynesian language spoken in the Philippines goes to 'Philippines', which the figure "
    "hangs from (Western Malayo–Polynesian) as a geographic label.",
    "4. Otherwise a Malayo-Polynesian language goes to the dotted (Western Malayo–Polynesian) grouping itself.",
]
# Glottolog languoids for the classification, where the coordinate workbook gives none or a bookkeeping one.
LINEAGE_CODE = {
    "Dumagat": ("casi1235", "The ACD lists this form under Casiguran Dumagat; Glottolog's Casiguran-Nagtipunan Agta is at the same point."),
    "Roti": ("term1237", "The ACD lists this form under Rotinese; Glottolog's Termanu is the Rote variety nearest its point."),
    "Malay": ("stan1306", "Classified as Standard Malay; the workbook's 'Malay (individual language)' has no classification."),
    "Society Islands": ("tahi1242", "K2010 names the islands; classified as Tahitian."),
    "Marquesas": ("nort2845", "K2010 names the islands; classified as North Marquesan (South Marquesan is in the same group)."),
    "Betsimisaraka": ("nort2890", "Table 4 does not say Northern or Southern Betsimisaraka; Northern Betsimisaraka Malagasy is used."),
}
# Points from Glottolog where neither the ACD (Table 1) nor the coordinate workbook gives one.
POINT_CODE = {
    "Rarotongan": ("raro1241", "Glottolog's Southern Cook Island Maori point (Rarotonga); the Rarotongan languoid has none."),
    "Merina": ("plat1254", "Merina is a dialect of Plateau Malagasy; Glottolog's Plateau Malagasy point."),
    "Betsimisaraka": ("nort2890", "Glottolog's Northern Betsimisaraka Malagasy point (Table 4 does not say Northern or Southern)."),
}
POLLEX_NAMES = {"Society Islands": "Tahitian", "East Futunan": "East Futuna", "Kiribati": "Gilbertese"}
# Notes a reader needs beside a point (from comparing K2010, the ACD and Glottolog).
LANGUAGE_NOTES = {"Sangil": "K2010 prints Sangil, but the ACD gives this form under Sangir (Sangihe Islands, Indonesia), and its point is used. "
                            "Glottolog's Sangil is spoken in the southern Philippines: if Sangil is meant, the point moves there and the "
                            "language goes to 'Philippines' (one level lower)."}
REF_ALIASES = {"BB&AB": "Boiteau"}
NOT_SECTIONS = {"Footnotes", "Table notes"}
PARTS = [("first-part", "Start to the end of Alocasia", ["Abstract", "Introduction", "Alocasia"])]
TABLES = ("K10-T1", "K10-T2", "K10-T3", "K10-T4")


def read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class Sources:
    def __init__(self) -> None:
        self.fetcher = Fetcher(BACKEND / "storage" / "source-cache", min_interval=1.5)
        self.retrieved: dict[str, str] = {}

    def glottolog(self, code: str) -> dict:
        data, at, _ = self.fetcher.get_json(f"{GLOTTOLOG}{code}.json")
        self.retrieved["Glottolog"] = max(self.retrieved.get("Glottolog", ""), at[:10])
        return data

    def text(self, name: str, url: str) -> str:
        page, at, _ = self.fetcher.get_text(url)
        self.retrieved[name] = max(self.retrieved.get(name, ""), at[:10])
        return page


def lineage_of(src: Sources, code: str) -> tuple[list[str], dict[str, str], dict]:
    data = src.glottolog(code)
    names = [c["name"] for c in data.get("classification", [])] + [data["name"]]
    codes = {c["name"]: c["id"] for c in data.get("classification", [])} | {data["name"]: data["id"]}
    return names, codes, data


def build_tree(src: Sources, group_codes: dict[str, str]) -> dict:
    rows = tree_depths(read(K10 / "fig1_tree.csv"))
    fig = next(r for r in read(HERE / "figures.csv") if r["item_id"] == "K10-F1")
    unlabelled = 0
    nodes = []
    for r in rows:
        printed = r["label_as_printed"]
        if printed.strip() in ("", "…"):
            unlabelled += 1
            kind, name = ("ellipsis" if printed.strip() == "…" else "unlabelled"), f"unlabeled-{unlabelled}"
        else:
            kind, name = ("geographic" if r["node_id"] in ("WMP", "WMP-PHI") else "printed"), NAMES.get(r["node_id"], (printed,))[0]
        group = NODE_GROUPS.get(r["node_id"]) or NODE_LINKS.get(r["node_id"], ("",))[0]
        code = group_codes.get(group) or NODE_LINKS.get(r["node_id"], ("", ""))[1]
        nodes.append({"id": r["node_id"], "name": name, "printed": printed, "parent": r["parent_id"] or None,
                      "depth": r["depth"], "drawn": r["edge_as_drawn"], "style": r["label_style"], "kind": kind,
                      "note": "; ".join(x for x in (r["note"], NAMES.get(r["node_id"], ("", ""))[1]) if x),
                      "glottolog": {"name": group, "code": code, "url": GLOTTOLOG + code} if code else None})
    printed_children = lambda node: [n for n in nodes if n["parent"] == node]  # noqa: E731

    def fill(node: str, code: str, covered: dict[str, str], note: str, differences: list[str]) -> dict:
        data = src.glottolog(code)
        kids = newick_children(data.get("newick", ""))
        shown = printed_children(node)
        return {"node": node, "printed": [n["printed"] or "(unlabelled line)" for n in shown],
                "elided": [n["id"] for n in shown if n["kind"] in ("ellipsis", "unlabelled")], "note": note,
                "source": {"name": "Glottolog", "group": data["name"], "code": code, "url": GLOTTOLOG + code,
                           "retrieved": src.retrieved.get("Glottolog", "")},
                "added": [{"name": n, "code": c, "url": GLOTTOLOG + c, "drawn_as": covered.get(n, "")} for n, c in kids],
                "differences": differences}

    fills = [
        fill("AN", "aust1307", {"Rukai": "Rukai", "Paiwan": "Paiwan", "East Formosan": "East-Formosan",
                                "Malayo-Polynesian": "Extra-Formosan (Malayo–Polynesian), under East-Formosan"},
             "Fig. 1 draws five lines from Austronesian: Rukai, Paiwan, two unlabelled lines ending at '…', and East-Formosan.",
             ["Glottolog puts Malayo-Polynesian directly under Austronesian; Fig. 1 draws Extra-Formosan "
              "(Malayo–Polynesian) under East-Formosan."]),
        fill("EF", "east2493", {"Central East Formosan": "Amis (Glottolog's Amis is in Central East Formosan)"},
             "Fig. 1 shows only Amis and Extra-Formosan under East-Formosan.",
             ["Glottolog's East Formosan does not contain Malayo-Polynesian."]),
        fill("OC", group_codes.get("Oceanic", "ocea1241"), {},
             "Fig. 1 draws two unlabelled lines under Oceanic.", []),
    ]
    return {"item": "K10-F1", "caption": fig["caption"], "page": int(fig["page"]), "transcribed_from": "findings/k2010/fig1_tree.csv",
            "max_depth": max(n["depth"] for n in nodes), "nodes": nodes, "fill_ins": fills,
            "placement_rules": RULE_TEXT}


def pollex_reflexes(src: Sources) -> dict[str, list[str]]:
    page = src.text("POLLEX", POLLEX_KAPE)
    tables = re.findall(r"<table.*?</table>", page, re.S)
    out: dict[str, list[str]] = {}
    if len(tables) > 1:
        for row in re.findall(r"<tr.*?</tr>", tables[1], re.S):
            cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                     for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
            if len(cells) >= 2 and cells[0] != "Language":
                out.setdefault(cells[0], []).append(cells[1])
    return out


def norm(form: str) -> str:
    return re.sub(r"[ʔ'’ʼ()\s]", "", form).lower()


def pollex_forms(values: list[str]) -> list[str]:
    """'Kape (MQN), ʔape (MQS)' and 'Kape/ngatara' as single forms."""
    return [re.sub(r"\s*\([^)]*\)", "", x).strip() for v in values for x in re.split(r"[,/]", v) if x.strip()]


def find_ref(refs: list[dict[str, str]], cited: str) -> dict[str, str] | None:
    author = re.match(r"[^\W\d]+(?:&[^\W\d]+)?", cited.strip())
    year = re.search(r"\d{4}|n\.d\.", cited)
    if not author or not year:
        return None
    name = REF_ALIASES.get(author.group(0), author.group(0))
    return next((r for r in refs if r["citation"].startswith(name) and year.group(0) in r["citation"]), None)


def disc_text(d: dict[str, str]) -> str:
    return f"{d['item']}: K2010 has {d['in_k2010']}; elsewhere {d['in_slides']} ({d['where']}). {d['note']}"


def notes_for_rows(discrepancies: list[dict[str, str]], key: str, rows: list[dict[str, str]]) -> dict[str, list[str]]:
    """A discrepancy goes to the table rows whose language and (longest) form it names; others stay with the table."""
    out: dict[str, list[str]] = {}
    for d in discrepancies:
        table_no = re.search(r"Table (\d)", d["where"])
        if not table_no or f"T{table_no.group(1)}" != key:
            continue
        text = f"{d['item']} {d['in_k2010']}"
        hits = [r for r in rows if r["Coord_Label"].split(" (")[0] in text
                and re.search(rf"(^|[^\w']){re.escape(r['Form'])}([^\w]|$)", text, re.I)]
        longest = max((len(r["Form"]) for r in hits), default=0)
        out[d["disc_id"]] = [r["ID"] for r in hits if len(r["Form"]) == longest]
    return out


def build_sections(claims: list[dict], figures_tables: list[dict]) -> list[dict]:
    """The paper's sections, each with exactly the items it holds, so choosing a section never takes in the
    start of the next one on a shared page. Statements carry their section; a figure or table goes with the
    statements that rest on it; a table note with its table; a footnote with the statement it is attached to
    (the audit's note), else with the section that holds most of its page."""
    section_of = {c["id"]: c["section"] for c in claims if c["section"] not in NOT_SECTIONS}
    by_page: dict[int, Counter] = {}
    for c in claims:
        if c["id"] in section_of:
            by_page.setdefault(int(c["page"]), Counter())[c["section"]] += 1
    for ft in figures_tables:
        users = Counter(section_of[c["id"]] for c in claims if c["id"] in section_of and ft["item_id"] in re.split(r"[;,\s]+", c["rests_on"]))
        section_of[ft["item_id"]] = (users or by_page[int(ft["page"])]).most_common(1)[0][0]
    attached = {f"K10-fn{int(n):02d}": section_of[c["id"]] for c in claims if c["id"] in section_of
                for n in re.findall(r"[Ff]ootnotes? (\d+)", c["note"])}
    for c in claims:
        if c["section"] == "Table notes":
            section_of[c["id"]] = section_of[c["id"].rsplit("-", 1)[0]]
        elif c["section"] == "Footnotes":
            section_of[c["id"]] = attached.get(c["id"]) or by_page[int(c["page"])].most_common(1)[0][0]
    page_of = {c["id"]: int(c["page"]) for c in claims} | {ft["item_id"]: int(ft["page"]) for ft in figures_tables}
    sections: list[dict] = []
    for c in claims:
        label = c["section"]
        if label in NOT_SECTIONS or any(s["label"] == label for s in sections):
            continue
        items = [i for i in page_of if section_of.get(i) == label]
        pages = [page_of[i] for i in items]
        sections.append({"id": re.sub(r"\W+", "-", label.lower()).strip("-"), "label": label, "pages": [min(pages), max(pages)], "items": items})
    # Ohya-sensei reads the first part as one unit (pp. 1–8): the opening, Fig. 1 and the Alocasia section.
    for part_id, label, members in PARTS:
        parts = [s for s in sections if s["label"] in members]
        if len(parts) == len(members):
            sections.append({"id": part_id, "label": label, "pages": [parts[0]["pages"][0], parts[-1]["pages"][1]],
                             "items": [i for s in parts for i in s["items"]]})
    return sections


def main() -> None:
    src = Sources()
    forms = read(K10 / "forms.csv")
    workbook = {r["Original label"]: r for r in read(FINDINGS / "reference_data/languages_and_regions.csv")}
    areas = {r["Coord_Label"]: r["Area"] for r in read(K10 / "language_regions.csv")}
    acd_rows = {r["k2010_row"]: r for r in read(K10 / "k2010_t1_vs_acd.csv")}
    refs = read(HERE / "references.csv")
    tables_meta = {r["item_id"]: r for r in read(HERE / "tables.csv")}

    biraq = src.text("ACD", ACD_BIRAQ)
    groups, links = acd_groups(biraq), acd_language_links(biraq)
    kape = pollex_reflexes(src)

    # Every language in the tables: a point, a classification and a place on the tree, each with its basis.
    group_codes: dict[str, str] = {}
    languages: dict[str, dict] = {}
    for f in forms:
        label = f["Coord_Label"]
        if f["Source_Table"] not in ("T1", "T3", "T4") or label in languages:
            continue
        wb = workbook.get(label, {})
        code, code_note = LINEAGE_CODE.get(label, (wb.get("Glottocode", ""), ""))
        lineage, codes, data = lineage_of(src, code) if code else ([], {}, {})
        group_codes |= codes
        acd = acd_rows.get(f["ID"]) if f["Source_Table"] == "T1" else None
        point = None
        if acd and acd["acd_language"] in links:
            p = acd_point(src.text("ACD", links[acd["acd_language"]]))
            if p:
                point = {"lat": p[0], "lon": p[1], "basis": f"The ACD's point for {acd['acd_language']}, the language it lists this form under.",
                         "url": links[acd["acd_language"]]}
        if not point and wb.get("Latitude"):
            what = "Glottolog point" if wb.get("Glottocode") else "point for the place name"
            point = {"lat": float(wb["Latitude"]), "lon": float(wb["Longitude"]),
                     "basis": f"Coordinate workbook ({what}: {wb.get('Matched name') or label}).", "url": wb.get("URL", "")}
        if not point and label in POINT_CODE:
            pcode, pnote = POINT_CODE[label]
            pd = src.glottolog(pcode)
            point = {"lat": float(pd["latitude"]), "lon": float(pd["longitude"]), "basis": pnote, "url": GLOTTOLOG + pcode}
        languages[label] = {"glottocode": code, "glottolog_name": data.get("name", ""), "lineage": lineage,
                            "lineage_note": code_note, "acd_language": acd["acd_language"] if acd else "",
                            "acd_group": groups.get(acd["acd_language"]) if acd else None, "area": areas.get(label, ""),
                            "point": point}

    tree = build_tree(src, group_codes)
    depth = {n["id"]: n["depth"] for n in tree["nodes"]}
    names = {n["id"]: n["name"] for n in tree["nodes"]}
    for label, lang in languages.items():
        placed = place_on_tree(lang, RULES, depth)
        lang["node"] = {"id": placed["node"], "name": names[placed["node"]], "depth": placed["depth"],
                        "rule": placed["rule"], "basis": placed["basis"]} if placed else None

    discrepancies = read(K10 / "discrepancies.csv")
    tables: dict[str, dict] = {}
    for item in TABLES:
        meta = tables_meta[item]
        key = item.replace("K10-", "")
        rows, unmapped, table_notes = [], [], []
        row_notes = notes_for_rows(discrepancies, key, [f for f in forms if f["Source_Table"] == key])
        if key == "T2":
            for p in read(K10 / "protoforms.csv"):
                if p["Source_Table"] == "T2":
                    unmapped.append({"id": p["ID"], "label": f"{p['Protolanguage']} {p['Form']}".strip(),
                                     "why": "A protoform belongs to a reconstructed language, which has no place."})
        for f in forms:
            if f["Source_Table"] != key:
                continue
            lang = languages[f["Coord_Label"]]
            cited = f["Source_Printed"] or meta["source_given"]
            ref = find_ref(refs, cited)
            database = None
            if f["ID"] in acd_rows:
                a = acd_rows[f["ID"]]
                database = {"name": "ACD", "entry": "*biRaq₁", "url": a["source"], "language": a["acd_language"],
                            "forms": a["acd_forms"], "verdict": a["verdict"], "group": lang["acd_group"],
                            "also_under": a["same_form_in_acd_under"]}
            elif key == "T3" and f["Etymon"] == "kape":
                pl = POLLEX_NAMES.get(f["Coord_Label"], f["Coord_Label"])
                found = pollex_forms(kape.get(pl, []))
                same = any(norm(x) == norm(f["Form"]) for x in found)
                database = {"name": "POLLEX", "entry": "*kape.1", "url": POLLEX_KAPE, "language": pl,
                            "forms": "; ".join(found), "verdict": "same" if same else ("differs" if found else "language_not_in_entry")}
            notes = [{"id": d["disc_id"], "text": disc_text(d)} for d in discrepancies if f["ID"] in row_notes.get(d["disc_id"], ())]
            rows.append({"id": f["ID"], "row": f["Row"], "language": f["Language_Printed"], "label": f["Coord_Label"],
                         "form": f["Form"] or f["Value"], "printed": f["Value"], "gloss": f["Gloss_Printed"], "meaning": f["Parameter_ID"],
                         "etymon": f["Etymon"], "status": f["Etymon_Status"], "formation": f["Formation"],
                         "comment": f["Comment"], "page": f["Page"],
                         "place": lang["point"], "node": lang["node"],
                         "language_info": {**{k: lang[k] for k in ("glottocode", "glottolog_name", "lineage_note", "acd_language", "area")},
                                           "note": LANGUAGE_NOTES.get(f["Coord_Label"], "")},
                         "trail": {"cited": {"source": cited, "ref_id": ref["ref_id"] if ref else "",
                                             "holding": ref["holding"] if ref else "not in the reference list",
                                             "material_id": ref["hosted_material_id"] if ref else ""},
                                   "database": database, "notes": notes}})
        noted = {n["id"] for r in rows for n in r["trail"]["notes"]}
        for d in discrepancies:
            table_no = re.search(r"Table (\d)", d["where"])
            if table_no and f"T{table_no.group(1)}" == key and d["disc_id"] not in noted:
                table_notes.append({"id": d["disc_id"], "text": disc_text(d)})
        tables[item] = {"item": item, "caption": meta["caption"], "page": int(meta["page"]), "source_given": meta["source_given"],
                        "rows": rows, "unmapped": unmapped, "notes": table_notes}

    claims = read(HERE / "claims.csv")
    sections = build_sections(claims, read(HERE / "figures.csv") + read(HERE / "tables.csv"))

    out = {"method": METHOD, "built_at": now(), "inquiry": "k2010-claim-audit", "scope": "Alocasia taro (pp. 1–8)",
           "sources": [{"name": "Glottolog", "url": "https://glottolog.org", "license": "CC BY 4.0", "retrieved": src.retrieved.get("Glottolog", "")},
                       {"name": "ACD", "url": ACD_BIRAQ, "license": "CC BY 4.0", "retrieved": src.retrieved.get("ACD", "")},
                       {"name": "POLLEX", "url": POLLEX_KAPE, "license": "CC BY-NC 4.0", "retrieved": src.retrieved.get("POLLEX", "")},
                       {"name": "Coordinate workbook", "url": "docs/turmeric/findings/reference_data/languages_and_regions.csv"}],
           "sections": sections, "trees": {"K10-F1": tree}, "elevation_tree": "K10-F1", "tables": tables}
    (HERE / "reading.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    placed = [(lab, (l["node"] or {}).get("name"), (l["node"] or {}).get("rule")) for lab, l in languages.items()]
    print(f"{len(languages)} languages, {sum(1 for l in languages.values() if l['point'])} with a point; "
          f"{sum(len(t['rows']) for t in tables.values())} rows; fill-ins {[len(f['added']) for f in tree['fill_ins']]}")
    for lab, node, rule in placed:
        print(f"  {lab:28} -> {node} ({rule})")


if __name__ == "__main__":
    try:
        main()
    except SourceUnavailable as exc:
        raise SystemExit(f"an open database could not be read: {exc}")
