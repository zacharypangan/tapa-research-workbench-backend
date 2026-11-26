"""Build evidence links and computed checks for findings CY1-CY4 (Cyrtosperma taro, Kikusawa 2010).

Reads k2010/cy_*.csv, k2010/discrepancies.csv and the hand tables in this folder.
Writes evidence_links_cy.csv, checks_cy.json and cy_evidence_report.md.
Every record is a draft awaiting the owner's review. The detailed evidence is in Kikusawa 2003,
which the project does not hold; all CY findings rest on the K2010 summary and the slides.

Usage (stdlib only):
    python3 -I docs/turmeric/findings/build_cy_links.py
"""
from __future__ import annotations

import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script folder from sys.path
from findings_lib import HERE, build_link_rows, load_hand_tables, read_csv, render_report, validate, write_outputs

K10 = HERE / "k2010"


def coarse(area: str) -> str:
    if area.startswith("Near Oceania"):
        return "Near Oceania"
    if "Micronesia" in area:
        return "Micronesia"
    return "Remote Oceania south of Micronesia"


def main() -> None:
    tables = load_hand_tables()
    register = tables["register"]
    protos = {p["ID"]: p for p in read_csv(K10 / "cy_protoforms.csv")}
    corr = {c["rule_id"]: c for c in read_csv(K10 / "cy_correspondences.csv")}
    labels = {m["label"]: m for m in read_csv(K10 / "cy_map_labels.csv")}
    discs = {d["disc_id"]: d for d in read_csv(K10 / "discrepancies.csv")}

    spec: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)

    def add(fid, ttype, ids, role, note=""):
        for i in ids:
            spec[fid].append((ttype, i, role, note))

    proposed = [p for p, r in protos.items() if r["Status"] == "proposed_earlier"]
    subgroup = [p for p, r in protos.items() if r["Status"] == "subgroup_reconstruction"]

    add("CY1", "protoform", proposed, "data", "Earlier POc proposals")
    add("CY1", "map_label", list(labels), "data", "Barrau 1956 word labels (areas read by eye)")
    add("CY1", "context_fact", ["CF-40", "CF-43", "CF-44", "CF-45"], "premise")
    add("CY1", "route", ["R-CY1"], "route")
    add("CY1", "discrepancy", ["DX-11"], "caveat")
    add("CY1", "figure", ["K2010-F6", "K2010-F7"], "figure")
    add("CY1", "check", ["CHK-CY1"], "check")

    add("CY2", "protoform", subgroup, "key_example", "PAdm *pulak, PMc *pʷulaka, PPn *pulaka")
    add("CY2", "correspondence", list(corr), "data")
    add("CY2", "context_fact", ["CF-44"], "premise")
    add("CY2", "discrepancy", ["DX-06", "DX-07", "DX-08", "DX-10"], "caveat")
    add("CY2", "figure", ["K2010-F8", "K2009s-S21"], "figure")
    add("CY2", "check", ["CHK-CY2"], "check")

    add("CY3", "protoform", ["CY-P-04", "CY-P-05"], "key_example", "*pulak (no final vowel) vs *pʷulaka")
    add("CY3", "protoform", ["CY-P-06"], "data")
    add("CY3", "context_fact", ["CF-41", "CF-42"], "premise")
    add("CY3", "route", ["R-CY3a", "R-CY3b"], "route")
    add("CY3", "discrepancy", ["DX-06"], "caveat")
    add("CY3", "figure", ["K2010-F9", "K2010-F10"], "figure")
    add("CY3", "check", ["CHK-CY3"], "check")

    add("CY4", "map_label", [l for l, m in labels.items() if m["pulaka_like"] != "no"], "data", "pulaka-like and uncertain labels")
    add("CY4", "context_fact", ["CF-39", "CF-43", "CF-44"], "premise")
    add("CY4", "route", ["R-CY4"], "route")
    add("CY4", "discrepancy", ["DX-09"], "caveat")
    add("CY4", "figure", ["K2010-F6", "K2010-F10"], "figure")
    add("CY4", "check", ["CHK-CY4"], "check")

    # ---- checks ------------------------------------------------------------------
    checks: list[dict] = []
    area_counts = Counter(coarse(m["approx_area"]) for m in labels.values())
    checks.append({
        "check_id": "CHK-CY1", "finding_id": "CY1",
        "question": "Do the earlier POc proposals agree, and where are Barrau's words for Cyrtosperma?",
        "result": {"proposals": {protos[p]["Source_Printed"]: protos[p]["Form"] for p in proposed},
                   "labels_by_area": dict(area_counts)},
        "reading": ("The three proposals differ: " + "; ".join(f"{protos[p]['Form']} ({protos[p]['Source_Printed']})" for p in proposed)
                    + f". Barrau's {len(labels)} word labels: " + ", ".join(f"{k} {v}" for k, v in area_counts.most_common())
                    + ". Most labels are in Remote Oceania; only two are in Near Oceania."),
        "caveats": ["Areas were read by eye from the scanned map; label positions are not digitised.",
                    "Barrau's labels are not all cognates; see pulaka_like in cy_map_labels.csv."],
    })

    sources = defaultdict(set)
    for c in corr.values():
        sources[c["subgroup"]].add(c["poc_source"])
    common_all = set.intersection(*sources.values())
    without_ppn = set.intersection(*(v for k, v in sources.items() if "Polynesian" not in k))
    checks.append({
        "check_id": "CHK-CY2", "finding_id": "CY2",
        "question": "Can one POc initial consonant give the initials of all three subgroup forms (slide 21)?",
        "result": {"possible_poc_sources": {k: sorted(v) for k, v in sources.items()},
                   "common_to_all": sorted(common_all), "common_to_PAdm_and_PMc": sorted(without_ppn)},
        "reading": ("Possible POc sources: " + "; ".join(f"{k} → {', '.join(sorted(v))}" for k, v in sources.items())
                    + f". Common to all three: {', '.join(sorted(common_all)) or 'none'}. "
                    + ("Proto-Admiralty and Proto-Micronesian alone already share no source, so the result does not depend on the Polynesian lines."
                       if not without_ppn else f"Proto-Admiralty and Proto-Micronesian share: {', '.join(sorted(without_ppn))}.")),
        "caveats": ["The lines are read from the slide image (cy_correspondences.csv) and need the author's confirmation.",
                    "K2010 says the same holds for *r and *l, but gives no table for them."],
    })

    pad, pmc = protos["CY-P-04"]["Form"], protos["CY-P-05"]["Form"]
    v = "aeiou"
    checks.append({
        "check_id": "CHK-CY3", "finding_id": "CY3",
        "question": "Which direction of borrowing between Admiralty and Micronesian fits the stated sound tendencies?",
        "result": {"PAdm": pad, "PMc": pmc, "PAdm_ends_in_vowel": pad[-1] in v, "PMc_ends_in_vowel": pmc[-1] in v},
        "reading": (f"{pad} lacks the final vowel of {pmc}. Micronesian → Admiralty needs a final-vowel loss, which Proto-Admiralty "
                    "is known to show (CF-41). Admiralty → Micronesian would need a final vowel to be added, which Micronesian is not "
                    "known to do (CF-42). So the Micronesian → Admiralty direction fits. K2010 gives no comparable argument for the "
                    "Micronesian → Polynesian direction."),
        "caveats": ["Slides 20 and 22 print Proto-Admiralty *pulaka (DX-06); with that form this argument would not apply."],
    })

    pl = [m for m in labels.values() if m["pulaka_like"] == "yes"]
    unsure = [m for m in labels.values() if m["pulaka_like"] == "unsure"]
    checks.append({
        "check_id": "CHK-CY4", "finding_id": "CY4",
        "question": "Where are the pulaka-like words on Barrau's map?",
        "result": {"pulaka_like_by_area": dict(Counter(coarse(m["approx_area"]) for m in pl)),
                   "unsure_by_area": dict(Counter(coarse(m["approx_area"]) for m in unsure))},
        "reading": (f"{len(pl)} pulaka-like labels: " + ", ".join(f"{k} {n}" for k, n in Counter(coarse(m['approx_area']) for m in pl).items())
                    + f"; none of the certain ones is in Near Oceania. {len(unsure)} more are uncertain ({', '.join(m['label'] for m in unsure)}). "
                    + "The distribution is consistent with CY4 but cannot show direction, or high islands vs atolls, by itself."),
        "caveats": ["K2010 says cultivation developed on Micronesian high islands; KR2007 says on atolls (DX-09).",
                    "The pulaka_like judgement is by spelling and needs review."],
    })

    known = {"protoform": set(protos), "correspondence": set(corr), "map_label": set(labels), "discrepancy": set(discs),
             "context_fact": set(tables["context_fact"]), "figure": set(tables["figure"]), "route": set(tables["route"]),
             "semantic_shift": set(tables["semantic_shift"]), "check": {c["check_id"] for c in checks}}
    validate(spec, known, register)
    rows = build_link_rows(spec, lambda t, i: "k2010")
    write_outputs("cy", rows, checks, ["k2010"])

    def describe_key(r):
        p = protos[r["target_id"]]
        return f"{p['Protolanguage']} {p['Form']} ({p['ID']})"

    render_report("cy", "Evidence for findings CY1–CY4 (Cyrtosperma taro, Kikusawa 2010)",
                  "Generated by `build_cy_links.py` from `k2010/cy_*.csv`. Every link and check is a draft for the owner's review. "
                  "The detailed evidence is in Kikusawa 2003, which the project does not hold, so these findings rest on the "
                  "K2010 summary and the slides ('summary evidence only').",
                  rows, checks, tables, describe_key)
    print(f"links: {len(rows)}  checks: {len(checks)}  findings: {len(spec)}")
    print(Counter(r["finding_id"] for r in rows))


if __name__ == "__main__":
    main()
