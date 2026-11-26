"""Build evidence links and computed checks for findings TM1-TM8 (turmeric in Micronesia).

Reads the 16 Nov Table 5 dataset (read-only) and the hand-made tables in this folder.
Writes evidence_links_tm.csv, checks_tm.json and tm_evidence_report.md here.
Every record is a draft awaiting the owner's review.

Usage (stdlib only):
    python3 -I docs/turmeric/findings/build_tm_links.py [--dataset <dataset dir>]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script folder from sys.path
from findings_lib import counts, HERE, build_link_rows, load_hand_tables, read_csv, render_report, validate, write_outputs

DEFAULT_DATASET = HERE / "table5_dataset"  # copy of the 16 Nov catalog release dataset
DATASET_ID = "kikusawa2010turmeric"
MICRONESIA = {"Western Micronesia", "Central Carolines", "Eastern Micronesia"}
LOW_PRECISION = {"region_centroid"}


def haversine_km(a: dict, b: dict) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (float(a["Latitude"]), float(a["Longitude"]),
                                                float(b["Latitude"]), float(b["Longitude"])))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    args = ap.parse_args()
    ds = args.dataset

    forms = read_csv(ds / "cldf/forms.csv")
    langs = {r["ID"]: r for r in read_csv(ds / "cldf/languages.csv")}
    protoforms = read_csv(ds / "cldf/protoforms.csv")
    corro = json.loads((ds / "corroboration.json").read_text(encoding="utf-8"))
    tables = load_hand_tables()
    register = tables["register"]

    by_set: dict[str, list[dict]] = defaultdict(list)
    for f in forms:
        by_set[f["Set"]].append(f)
    form_ids = {f["ID"] for f in forms}

    def micronesian(fs):
        return [f for f in fs if langs[f["Language_ID"]]["Region"] in MICRONESIA]

    def places_of(fs):
        return sorted({f["Language_ID"] for f in fs})

    # ---- link specification --------------------------------------------------
    # (target_type, target_id, role, note)
    spec: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)

    def add_forms(fid, fs, role="data", note=""):
        for f in fs:
            spec[fid].append(("form", f["ID"], role, note))

    def add(fid, ttype, ids, role, note=""):
        for i in ids:
            spec[fid].append((ttype, i, role, note))

    # TM1 framing
    add("TM1", "context_fact", ["CF-01", "CF-02", "CF-03", "CF-04"], "premise")
    add("TM1", "figure", ["K2010-F11", "K2009s-S26"], "figure")

    # TM2 five sets
    add_forms("TM2", forms)
    add("TM2", "cognateset", list("ABCDE"), "data")

    # TM3 Set A, Palau -> Yap
    add_forms("TM3", by_set["A"])
    add("TM3", "form", ["T5-03", "T5-04"], "key_example", "Yapese guchol vs Palauan kesol: the borrowing pair (CF-09)")
    add("TM3", "cognateset", ["A"], "data")
    add("TM3", "context_fact", ["CF-09"], "premise")
    add("TM3", "route", ["R-TM3a"], "route")
    add("TM3", "figure", ["K2010-F12"], "figure")
    add("TM3", "check", ["CHK-TM3"], "check")

    # TM4 Sets B and C, sawei
    add_forms("TM4", by_set["B"] + by_set["C"])
    add("TM4", "form", ["T5-11-v1", "T5-11-v2", "T5-22"], "key_example", "Chuuk has both the plant word (B) and the product word (C)")
    add("TM4", "cognateset", ["B", "C"], "data")
    add("TM4", "context_fact", ["CF-05", "CF-06", "CF-07", "CF-08"], "premise")
    add("TM4", "route", ["R-TM4a"], "route")
    add("TM4", "figure", ["K2010-F13", "K2010-F14", "K2009s-S27"], "figure")
    add("TM4", "check", ["CHK-TM4a", "CHK-TM4b", "CHK-TM4c"], "check")

    # TM5 Sets D and E with POc parents
    add_forms("TM5", by_set["D"] + by_set["E"])
    add("TM5", "protoform", [p["ID"] for p in protoforms], "data")
    add("TM5", "cognateset", ["D", "E"], "data")
    add("TM5", "context_fact", ["CF-11"], "premise")
    add("TM5", "semantic_shift", ["SH-TM5a"], "data")
    add("TM5", "figure", ["K2010-F15", "K2010-F16"], "figure")
    add("TM5", "check", ["CHK-TM5"], "check")

    # TM6 scenario (A, B, D within Micronesia)
    add_forms("TM6", micronesian(by_set["A"] + by_set["B"] + by_set["D"]))
    add("TM6", "context_fact", ["CF-05"], "premise")
    add("TM6", "route", ["R-TM3b", "R-TM6a", "R-TM6b"], "route")
    add("TM6", "figure", ["K2009s-S40", "K2009s-S41", "K2010-F15"], "figure")
    add("TM6", "check", ["CHK-TM6"], "check")

    # TM7 lenga survives beside teik
    add_forms("TM7", micronesian(by_set["C"] + by_set["E"]))
    add("TM7", "form", ["T5-39", "T5-40"], "key_example", "reng: turmeric powder used by women (Palau, Yap)")
    add("TM7", "semantic_shift", ["SH-TM7a"], "data")
    add("TM7", "context_fact", ["CF-11"], "premise")
    add("TM7", "figure", ["K2009s-S42", "K2009s-S43", "K2010-F16"], "figure")
    add("TM7", "check", ["CHK-TM7"], "check")

    # TM8 Yap from both directions
    add("TM8", "form", ["T5-03", "T5-13", "T5-40"], "key_example", "Yap forms: guchol (A), [yunu]tsig (C), reng (E)")
    add("TM8", "form", ["T5-04"], "data", "Palauan kesol, source side of the western route")
    add("TM8", "context_fact", ["CF-09", "CF-10"], "premise")
    add("TM8", "route", ["R-TM3a"], "route")
    add("TM8", "check", ["CHK-TM8"], "check")

    # ---- computed checks -----------------------------------------------------
    chuuk = langs["chuuk"]
    checks: list[dict] = []

    def caveats_for(place_ids):
        out = []
        for p in place_ids:
            L = langs[p]
            if L["Precision"] in LOW_PRECISION:
                out.append(f"{p}: point is a region centroid")
            if L["Island_Type"] in ("unknown", "mixed_region"):
                out.append(f"{p}: island type {L['Island_Type']}")
            if L.get("Flag"):
                out.append(f"{p}: {L['Flag']}")
        return sorted(set(out))

    # CHK-TM3
    a_places = places_of(by_set["A"])
    a_regions = Counter(langs[p]["Region"] for p in a_places)
    checks.append({
        "check_id": "CHK-TM3", "finding_id": "TM3",
        "question": "Is Set A limited to western Micronesia?",
        "result": {"places": a_places, "regions": dict(a_regions)},
        "reading": (f"{a_regions.get('Western Micronesia', 0)} of {len(a_places)} Set A places are in Western Micronesia; "
                    f"the others: {', '.join(p for p in a_places if langs[p]['Region'] != 'Western Micronesia') or 'none'} "
                    "(Ifaluk lies at the western end of the Central Carolines)."),
        "caveats": caveats_for(a_places),
    })

    # CHK-TM4a spread from Chuuk and island types
    res = {}
    for s in "BC":
        ps = places_of(by_set[s])
        d = sorted((round(haversine_km(chuuk, langs[p])), p) for p in ps)
        res[s] = {
            "places": ps,
            "island_types": dict(Counter(langs[p]["Island_Type"] for p in ps)),
            "km_from_chuuk": {p: km for km, p in d},
            "max_km": d[-1][0], "median_km": d[len(d) // 2][0],
        }
    checks.append({
        "check_id": "CHK-TM4a", "finding_id": "TM4",
        "question": "Is Set B confined near Chuuk while Set C reaches much farther (to Yap and beyond)?",
        "result": res,
        "reading": (f"Set B: {len(res['B']['places'])} places, all within {res['B']['max_km']} km of Chuuk. "
                    f"Set C: {len(res['C']['places'])} places, up to {res['C']['max_km']} km from Chuuk "
                    f"(farthest: {max(res['C']['km_from_chuuk'], key=res['C']['km_from_chuuk'].get)}). "
                    f"High islands: B {res['B']['island_types'].get('high', 0)}, C {res['C']['island_types'].get('high', 0)}."),
        "caveats": caveats_for(res["B"]["places"] + res["C"]["places"]),
    })

    # CHK-TM4b sense class per set
    sense = {s: dict(Counter(f["Parameter_ID"] for f in by_set[s])) for s in "BC"}
    checks.append({
        "check_id": "CHK-TM4b", "finding_id": "TM4",
        "question": "Does Set B name the plant and Set C the product?",
        "result": sense,
        "reading": f"Set B forms by concept: {counts(sense['B'])}. Set C forms by concept: {counts(sense['C'])}.",
        "caveats": ["Concepts follow the printed glosses in Table 5 (Concept_Basis = printed for all B and C rows)."],
    })

    # CHK-TM4c overlap of B and C
    b, c = set(res["B"]["places"]), set(res["C"]["places"])
    checks.append({
        "check_id": "CHK-TM4c", "finding_id": "TM4",
        "question": "Where do the plant word (B) and the product word (C) co-occur, and where does C occur without B?",
        "result": {"both": sorted(b & c), "C_only": sorted(c - b), "B_only": sorted(b - c)},
        "reading": (f"Both B and C: {', '.join(sorted(b & c))}. C without B: {', '.join(sorted(c - b))}. "
                    f"B without C: {', '.join(sorted(b - c)) or 'none'}."),
        "caveats": [],
    })

    # CHK-TM5 D limited vs E widespread in Micronesia
    res5 = {}
    for s in "DE":
        ps = places_of(by_set[s])
        mic = [p for p in ps if langs[p]["Region"] in MICRONESIA]
        res5[s] = {"all_places": len(ps), "micronesian_places": mic, "outside_micronesia": len(ps) - len(mic),
                   "micronesian_distinct_points": len({(langs[p]["Latitude"], langs[p]["Longitude"]) for p in mic}),
                   "micronesian_regions": dict(Counter(langs[p]["Region"] for p in mic))}
    checks.append({
        "check_id": "CHK-TM5", "finding_id": "TM5",
        "question": "Within Micronesia, is Set D limited and Set E more widespread?",
        "result": res5,
        "reading": (f"Micronesian places: D {len(res5['D']['micronesian_places'])} "
                    f"({', '.join(res5['D']['micronesian_places'])}); E {len(res5['E']['micronesian_places'])} "
                    f"({', '.join(res5['E']['micronesian_places'])}). Outside Micronesia: D {res5['D']['outside_micronesia']}, "
                    f"E {res5['E']['outside_micronesia']}. Distinct Micronesian points: D {res5['D']['micronesian_distinct_points']}, "
                    f"E {res5['E']['micronesian_distinct_points']} ('ulithi_area' and 'woleai_area' share points with Ulithi and Woleai)."),
        "caveats": caveats_for(res5["D"]["micronesian_places"] + res5["E"]["micronesian_places"]),
    })

    # CHK-TM6 scenario consistency
    sets_at = defaultdict(set)
    for f in forms:
        sets_at[f["Language_ID"]].add(f["Set"])
    d_mic = [p for p in places_of(by_set["D"]) if langs[p]["Region"] in MICRONESIA]
    checks.append({
        "check_id": "CHK-TM6", "finding_id": "TM6",
        "question": "Is the scenario consistent with the distributions: D absent where B is used; D co-existing with A in the west; westernmost D in the Central Carolines?",
        "result": {
            "places_with_B_and_D": sorted(p for p, s in sets_at.items() if {"B", "D"} <= s),
            "places_with_A_and_D": sorted(p for p, s in sets_at.items() if {"A", "D"} <= s),
            "D_micronesian_places_west_to_east": sorted(d_mic, key=lambda p: float(langs[p]["Longitude"])),
            "B_island_types": res["B"]["island_types"],
        },
        "reading": (f"No place has both B and D: {not any({'B', 'D'} <= s for s in sets_at.values())}. "
                    f"A and D co-occur at: {', '.join(sorted(p for p, s in sets_at.items() if {'A', 'D'} <= s)) or 'none'}. "
                    f"Westernmost Caroline D place: {min((p for p in d_mic if langs[p]['Region'] == 'Central Carolines'), key=lambda p: float(langs[p]['Longitude']))}."),
        "caveats": ["Mariana Is. is a region centroid; its D form is outside the Carolines and not part of the 'western end' test."],
    })

    # CHK-TM7 E beside C; women's powder
    ce = sorted(p for p, s in sets_at.items() if {"C", "E"} <= s)
    women = [f["ID"] for f in by_set["E"] if "women" in f["Comment"].lower()]
    checks.append({
        "check_id": "CHK-TM7", "finding_id": "TM7",
        "question": "Do lenga-like (E) forms survive where teik (C) is used, and is there a specialised sense?",
        "result": {"places_with_C_and_E": ce, "E_forms_with_women_sense": women},
        "reading": f"C and E co-occur at: {', '.join(ce)}. E glosses naming women: {', '.join(women)}.",
        "caveats": ["The Comment column holds the printed gloss; only Palau and Yap glosses mention women."],
    })

    # CHK-TM8 Yap
    yap_sets = sorted(sets_at["yap"])
    checks.append({
        "check_id": "CHK-TM8", "finding_id": "TM8",
        "question": "Which sets are attested at Yap?",
        "result": {"yap_sets": yap_sets, "yap_forms": [f["ID"] for f in forms if f["Language_ID"] == "yap"]},
        "reading": f"Yap has forms from Sets {', '.join(yap_sets)}: a western plant term (A), the Chuuk product term (C) and a POc product term (E).",
        "caveats": [],
    })

    # ---- validate, add places, write -----------------------------------------
    known = {"form": form_ids, "context_fact": set(tables["context_fact"]), "figure": set(tables["figure"]),
             "route": set(tables["route"]), "semantic_shift": set(tables["semantic_shift"]),
             "protoform": {p["ID"] for p in protoforms}, "cognateset": set("ABCDE"),
             "check": {c["check_id"] for c in checks}}
    validate(spec, known, register)
    fmap = {f["ID"]: f for f in forms}
    for fid, items in spec.items():
        items += [("place", p, "location", "") for p in sorted({fmap[i]["Language_ID"] for t, i, *_ in items if t == "form"})]
    rows = build_link_rows(spec, lambda t, i: DATASET_ID)
    write_outputs("tm", rows, checks, [DATASET_ID])

    # ---- source-check status per finding -------------------------------------
    verdicts = defaultdict(list)
    for c in corro:
        if c.get("row_id"):
            verdicts[c["row_id"]].append(c["verdict"])

    def source_line(fid, mine):
        row_ids = sorted({fmap[r["target_id"]]["Row_ID"] for r in mine if r["target_type"] == "form"})
        cnt = Counter()
        for rid in row_ids:
            v = verdicts.get(rid, ["not_checked"])
            cnt["differs" if "differs" in v else "supports" if "supports" in v else "not_found" if "not_found" in v else "not_checked"] += 1
        if not row_ids:
            return None
        return f"Source check of the {len(row_ids)} Table 5 rows linked: " + ", ".join(f"{k} {v}" for k, v in sorted(cnt.items())) + "."

    def describe_key(r):
        f = fmap[r["target_id"]]
        return f"{f['Language_Printed']} *{f['Form']}* ({f['Row_ID']})"

    render_report("tm", "Evidence for findings TM1–TM8 (turmeric in Micronesia)",
                  "Generated by `build_tm_links.py` from the 16 Nov Table 5 dataset and the tables in this folder. "
                  "Every link and check is a draft for the owner's review.",
                  rows, checks, tables, describe_key, source_line)

    print(f"links: {len(rows)}  checks: {len(checks)}  findings: {len(spec)}")
    print(Counter(r["finding_id"] for r in rows))


if __name__ == "__main__":
    main()
