"""Computed checks for the K2010 claim audit (no model, no network).

Usage (from the backend repository root):
    python3 -I docs/turmeric/k2010-audit/checks.py          # print and rewrite checks.json
    python3 -I docs/turmeric/k2010-audit/checks.py --check  # exit 1 if checks.json is stale

Inputs are the existing findings package (K2010 transcriptions, the Table 5 CLDF dataset, the
TUR-13 figure checks) and this package's references.csv. Each check names the inventory items it
bears on; verdicts.csv cites a check as `check:<id>`.
"""
from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
FINDINGS = HERE.parent / "findings"
T5 = FINDINGS / "table5_dataset" / "cldf"


def rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = (map(math.radians, a)), (map(math.radians, b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return round(2 * 6371 * math.asin(math.sqrt(h)))


def check_table1_vs_acd() -> dict:
    data = rows(FINDINGS / "k2010" / "k2010_t1_vs_acd.csv")
    t1 = [r for r in data if r["k2010_row"].startswith("K10-T1-")]
    verdicts = Counter(r["verdict"] for r in t1)
    return {
        "id": "C1", "bears_on": ["K10-T1", "K10-p02-08", "K10-p04-01"],
        "what": "Table 1 forms against the ACD *biRaq₁ entry (k2010/k2010_t1_vs_acd.csv)",
        "result": {"rows": len(t1), "by_verdict": dict(sorted(verdicts.items())),
                   "differs": [f'{r["k2010_row"]} {r["language_printed"]} {r["form_printed"]} (ACD {r["acd_forms"]})'
                               for r in t1 if r["verdict"] != "same"]},
        "note": "All 20 Table 1 languages are under the ACD *biRaq₁ set, which supports the "
                "cognate judgement; regularity itself is the ACD compilers' judgement, not recomputed here.",
    }


def check_text_reflexes_vs_acd() -> dict:
    data = rows(FINDINGS / "k2010" / "k2010_t1_vs_acd.csv")
    tx = [r for r in data if r["k2010_row"].startswith("K10-TX-")]
    return {
        "id": "C2", "bears_on": ["K10-p06-05", "K10-p07-06", "K10-p07-07"],
        "what": "Reflexes named in the text (Amis, Paiwan, Malagasy) against the ACD",
        "result": {r["k2010_row"]: f'{r["language_printed"]} {r["form_printed"]}: {r["verdict"]}' for r in tx},
        "note": "vihana is not in the ACD entry; viha is only in the ACD note.",
    }


def check_table3_shapes() -> dict:
    forms = [r for r in rows(FINDINGS / "k2010" / "forms.csv") if r["Source_Table"] == "T3"]
    poly = [r for r in forms if not r["Language_Printed"].startswith("cf.") and r["Form"] != "via"]
    ok = [r["Form"] for r in poly if re.fullmatch(r"[kʔ]ape", r["Form"])]
    return {
        "id": "C3", "bears_on": ["K10-T3", "K10-p04-07", "K10-p04-05"],
        "what": "Polynesian Table 3 forms have the shape [k|ʔ]ape (PPn *k > ʔ in Tahitian, Hawaiian, south Marquesan)",
        "result": {"polynesian_forms": len(poly), "matching": len(ok),
                   "other": [f'{r["Language_Printed"]} {r["Form"]}' for r in forms if r not in poly]},
        "note": "Shape check only; the *k > ʔ shift in these languages is standard and also shown by POLLEX KAPE.1.",
    }


def check_table4_compounds() -> dict:
    forms = [r for r in rows(FINDINGS / "k2010" / "forms.csv") if r["Source_Table"] == "T4"]
    compounds = [r for r in forms if r["Formation"] == "compound"]
    taro = re.compile(r"^(saonjo|sôña|sô|sa[oô])", re.I)
    hits = [r["Form"] for r in compounds if taro.match(r["Form"])]
    return {
        "id": "C4", "bears_on": ["K10-T4", "K10-p08-01", "K10-p08-02"],
        "what": "Each Table 4 Alocasia word begins with a Colocasia word (saonjo, sôña) from the table note",
        "result": {"compounds": len(compounds), "begin_with_taro_word": len(hits),
                   "forms": [r["Form"] for r in compounds]},
        "note": "saombia and sômbè are fused compounds (n + v > mb; sôña + bè).",
    }


def check_sets() -> dict:
    langs = {r["ID"]: r for r in rows(T5 / "languages.csv")}
    forms = rows(T5 / "forms.csv")
    by_set: dict[str, list[dict]] = defaultdict(list)
    for r in forms:
        by_set[r["Set"]].append(r)
    chuuk = (float(langs["chuuk"]["Latitude"]), float(langs["chuuk"]["Longitude"]))
    out = {}
    for s, members in sorted(by_set.items()):
        places = sorted({r["Language_ID"] for r in members})
        types = Counter(langs[p]["Island_Type"] for p in places)
        dist = {p: km(chuuk, (float(langs[p]["Latitude"]), float(langs[p]["Longitude"]))) for p in places}
        out[s] = {"rows": len({r["Row_ID"] for r in members}), "forms": len(members), "places": len(places),
                  "island_types": dict(sorted(types.items())),
                  "atoll_places": sorted(p for p in places if langs[p]["Island_Type"] == "atoll"),
                  "max_km_from_chuuk": max(dist.values()), "farthest": max(dist, key=dist.get),
                  "meanings": dict(Counter(r["Parameter_ID"] for r in members))}
    return {
        "id": "C5", "bears_on": ["K10-p12-11", "K10-p15-02", "K10-p15-08", "K10-p15-09", "K10-p16-03",
                                 "K10-p17-01", "K10-p15-10a"],
        "what": "Sets A-E in the Table 5 dataset: counts, island types, distance from Chuuk, meanings",
        "result": {"sets": len(out), **out},
        "note": "Island types are from table5_dataset/cldf/languages.csv; 'unknown' and 'mixed_region' are not atolls.",
    }


def check_figures() -> dict:
    diffs = rows(FINDINGS / "figure_checks" / "differences.csv")
    comp = rows(FINDINGS / "figure_checks" / "set_figures_comparison.csv")
    status = Counter((r["figure"], r["status"]) for r in comp)
    return {
        "id": "C6", "bears_on": ["K10-F12", "K10-F13", "K10-F14", "K10-F15", "K10-F16", "K10-T5"],
        "what": "Figures 12-16 against Table 5 (TUR-13, figure_checks/)",
        "result": {"circle_status": {f"{f} {s}": n for (f, s), n in sorted(status.items())},
                   "differences": [f'{r["diff_id"]} {r["figure"]}: {r["item"]}' for r in diffs]},
        "note": "Re-uses TUR-13; nothing recomputed from images here.",
    }


def check_references() -> dict:
    refs = rows(HERE / "references.csv")
    missing = [r["ref_id"] for r in refs if r["in_reference_list"] == "no"]
    uncited = [r["ref_id"] for r in refs if r["in_reference_list"] == "yes" and not r["cited_by"].strip()]
    holding = Counter(r["holding"] for r in refs)
    return {
        "id": "C7", "bears_on": ["K10-fn02", "K10-fn05", "K10-fn07", "K10-p08-08b", "K10-p16-02"],
        "what": "Citations in the text against the reference list, and what the system holds",
        "result": {"works": len(refs), "cited_but_not_listed": missing, "listed_but_not_cited": uncited,
                   "holding": dict(sorted(holding.items()))},
        "note": "From references.csv, which was compiled by reading the paper's reference list.",
    }


def build() -> dict:
    checks = [check_table1_vs_acd(), check_text_reflexes_vs_acd(), check_table3_shapes(),
              check_table4_compounds(), check_sets(), check_figures(), check_references()]
    return {"schema": "k2010-audit-checks/1", "checks": checks}


def main() -> int:
    result = build()
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    target = HERE / "checks.json"
    if "--check" in sys.argv:
        same = target.exists() and target.read_text(encoding="utf-8") == text
        print("checks.json is current" if same else "checks.json is stale: re-run checks.py")
        return 0 if same else 1
    target.write_text(text, encoding="utf-8")
    for c in result["checks"]:
        print(c["id"], c["what"])
        print("   ", json.dumps(c["result"], ensure_ascii=False)[:600])
    return 0


if __name__ == "__main__":
    sys.exit(main())
