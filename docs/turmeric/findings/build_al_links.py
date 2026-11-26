"""Build evidence links and computed checks for findings AL1-AL6 (Alocasia taro, Kikusawa 2010).

Reads the K2010 Alocasia transcription in k2010/, the converted coordinate workbook in reference_data/
and the hand tables in this folder. Writes evidence_links_al.csv, checks_al.json and al_evidence_report.md.
Every record is a draft awaiting the owner's review.

Usage (stdlib only):
    python3 -I docs/turmeric/findings/build_al_links.py
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script folder from sys.path
from findings_lib import counts, HERE, build_link_rows, load_hand_tables, read_csv, render_report, validate, write_outputs

K10 = HERE / "k2010"


def bare(form: str) -> str:
    return form.strip().strip("()").lstrip("*")


def fits_columns(form: str, initial: str, medial: str, final: str) -> list[str] | None:
    """Compare a reconstructed form with its Table 2 correspondence columns. None = not testable."""
    w = bare(form)
    if w in ("", "-") or not initial:
        return None

    def options(col):
        return {"" if o.strip() in ("Ø", "") else o.strip().lstrip("*-") for o in col.split("/")}

    dev = []
    ini_opts = options(initial)
    if not any(w.startswith(o) for o in ini_opts if o) and not ("" in ini_opts and w[0] in "aeiou"):
        dev.append(f"initial {w[0]} (columns: {initial})")
    med_opts = options(medial)
    has = {c for c in "Rrl" if c in w[1:]}
    if med_opts == {""}:
        if has:
            dev.append(f"medial {''.join(sorted(has))} (columns: Ø)")
    elif not (has & med_opts) and "" not in med_opts:
        dev.append(f"medial missing (columns: {medial})")
    fin_opts = options(final)
    if "q" in fin_opts and not w.endswith("q"):
        dev.append(f"final (columns: {final})")
    if fin_opts == {""} and w.endswith("q"):
        dev.append("final q (columns: Ø)")
    return dev


def main() -> None:
    tables = load_hand_tables()
    register = tables["register"]
    forms = read_csv(K10 / "forms.csv")
    fmap = {f["ID"]: f for f in forms}
    protos = {p["ID"]: p for p in read_csv(K10 / "protoforms.csv")}
    regions = {r["Coord_Label"]: r for r in read_csv(K10 / "language_regions.csv")}
    discs = {d["disc_id"]: d for d in read_csv(K10 / "discrepancies.csv")}
    slide = read_csv(K10 / "slide_map_labels.csv")
    coord_rows = read_csv(HERE / "reference_data/languages_and_regions.csv")
    coords = {r["Original label"]: r for r in coord_rows}
    coords_by_id = {r["ID"]: r for r in coord_rows}

    def area(f):
        return regions[f["Coord_Label"]]["Area"]

    def tab(t):
        return [f for f in forms if f["Source_Table"] == t]

    T1, T3, T4 = tab("T1"), tab("T3"), tab("T4")
    text = tab("text")
    T4_compounds = [f for f in T4 if f["Row"] != "note1"]
    T4_taro = [f for f in T4 if f["Row"] == "note1"]
    malagasy_reflexes = [f for f in text if f["Parameter_ID"] == "typhonodorum"]
    formosan_leaf = [f for f in text if f["Parameter_ID"].startswith("leaf")]

    spec: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)

    def add(fid, ttype, ids, role, note=""):
        for i in ids:
            spec[fid].append((ttype, i, role, note))

    def add_forms(fid, fs, role="data", note=""):
        add(fid, "form", [f["ID"] for f in fs], role, note)

    add_forms("AL1", T1)
    add("AL1", "protoform", [p for p in protos if p != "K10-P-10"], "data")
    add("AL1", "slide_label", [s["label"] for s in slide], "data", "Reflex map labels (slide 3), not yet placed")
    add("AL1", "context_fact", ["CF-30"], "premise")
    add("AL1", "discrepancy", ["DX-05"], "caveat")
    add("AL1", "figure", ["K2009s-S03", "NEW-AL1", "NEW-AL-T2", "K2010-F3"], "figure")
    add("AL1", "check", ["CHK-AL1a", "CHK-AL1b", "CHK-AL1c"], "check")

    add_forms("AL2", T3)
    add("AL2", "protoform", ["K10-P-09", "K10-P-10", "K10-P-08"], "data")
    add("AL2", "form", ["K10-T1-05", "K10-T1-14", "K10-T1-19", "K10-T1-20"], "key_example", "T1 meanings that are not plainly 'Alocasia' (wild taro, native tuber)")
    add("AL2", "context_fact", ["CF-30", "CF-31", "CF-37"], "premise")
    add("AL2", "semantic_shift", ["SH-AL-04"], "data")
    add("AL2", "discrepancy", ["DX-04"], "caveat")
    add("AL2", "figure", ["K2009s-S12", "NEW-AL1", "NEW-AL-T2"], "figure")
    add("AL2", "check", ["CHK-AL2a", "CHK-AL2b"], "check")

    add("AL3", "form", ["K10-T3-08-v1", "K10-T3-08-v2", "K10-T3-02"], "key_example", "Kiribati kapi/kabe; Tongan via")
    add_forms("AL3", [f for f in T3 if f["Etymon"] == "kape"])
    add("AL3", "context_fact", ["CF-36"], "premise")
    add("AL3", "route", ["R-AL3a", "R-AL3b"], "route")
    add("AL3", "figure", ["K2009s-S12"], "figure")
    add("AL3", "check", ["CHK-AL3"], "check")

    add("AL4", "form", [f["ID"] for f in formosan_leaf], "key_example", "Amis filaʔ, Paiwan viaq: leaf meanings")
    add_forms("AL4", [f for f in T1 if area(f) == "Taiwan"])
    add("AL4", "context_fact", ["CF-32", "CF-35"], "premise")
    add("AL4", "semantic_shift", ["SH-AL-01", "SH-AL-02"], "data")
    add("AL4", "check", ["CHK-AL4"], "check")

    add("AL5", "form", [f["ID"] for f in malagasy_reflexes], "key_example", "via / viha / vihana name Typhonodorum")
    add("AL5", "protoform", ["K10-P-01"], "data")
    add("AL5", "context_fact", ["CF-33", "CF-34", "CF-35", "CF-38"], "premise")
    add("AL5", "semantic_shift", ["SH-AL-03"], "data")
    add("AL5", "route", ["R-AL5"], "route")
    add("AL5", "figure", ["K2009s-S13", "K2010-F4"], "figure")
    add("AL5", "check", ["CHK-AL5"], "check")

    add_forms("AL6", T4_compounds)
    add("AL6", "form", ["K10-T4-02", "K10-T4-03"], "key_example", "saonjobia, saombia: 'via-like taro'")
    add_forms("AL6", T4_taro, "data", "Colocasia words the compounds are built on")
    add("AL6", "context_fact", ["CF-34", "CF-38"], "premise")
    add("AL6", "semantic_shift", ["SH-AL-05"], "data")
    add("AL6", "route", ["R-AL6"], "route")
    add("AL6", "discrepancy", ["DX-01", "DX-02", "DX-03"], "caveat")
    add("AL6", "figure", ["K2009s-S15"], "figure")
    add("AL6", "check", ["CHK-AL6"], "check")

    # ---- checks ------------------------------------------------------------------
    checks: list[dict] = []
    inherited = [f for f in forms if f["Etymon"] == "biRaq" and f["Etymon_Status"] != "borrowed"]
    by_area = Counter(area(f) for f in inherited)
    checks.append({
        "check_id": "CHK-AL1a", "finding_id": "AL1",
        "question": "In which areas are inherited reflexes of *biRaq attested?",
        "result": {"by_area": dict(by_area), "with_coordinates": sum(bool(coords[f["Coord_Label"]]["Latitude"]) for f in inherited)},
        "reading": (f"{len(inherited)} inherited reflexes: " + ", ".join(f"{a} {n}" for a, n in by_area.most_common())
                    + ". Polynesia has none (see CHK-AL2a). Table 1 is a selection ('examples'), not a full list."),
        "caveats": ["Areas are geographic (k2010/language_regions.csv), not subgroups.",
                    "Dumagat and Roti are unresolved in the coordinate workbook; Malay has no registered point."],
    })

    chain = []
    for pid, p in protos.items():
        if p["Source_Table"] != "T2":
            continue
        dev = fits_columns(p["Form"], p["Corr_Initial"], p["Corr_Medial"], p["Corr_Final"])
        chain.append({"id": pid, "protolanguage": p["Protolanguage"], "form": p["Form"],
                      "status_in_table": p["Etymon_Status"],
                      "result": "not testable" if dev is None else ("fits" if not dev else "; ".join(dev))})
    misfits = [c for c in chain if c["result"] not in ("fits", "not testable")]
    checks.append({
        "check_id": "CHK-AL1b", "finding_id": "AL1",
        "question": "Does each reconstruction in Table 2 fit its own correspondence columns?",
        "result": chain,
        "reading": ("; ".join(f"{c['protolanguage']} {c['form']}: {c['result']}" for c in chain)
                    + ". Only " + ", ".join(f"{c['protolanguage']} {c['form']}" for c in misfits)
                    + " breaks its columns. The table itself marks it as a new form, not a reflex of *piRaq (AL2)."),
        "caveats": ["The columns give the regular reflexes as printed; the check only compares letters.",
                    "PChk (*finee) fits the columns, but the table marks it as probably borrowed for other reasons."],
    })

    known_forms = {f["Form"] for f in forms} | {bare(p["Form"]) for p in protos.values()}
    no_stress = {k.replace("'", "") for k in known_forms}
    matched = [s for s in slide if s["label_normalised"] in known_forms]
    stress_only = [s for s in slide if s not in matched and s["label_normalised"] in no_stress]
    unmatched = [s for s in slide if s not in matched and s not in stress_only]
    checks.append({
        "check_id": "CHK-AL1c", "finding_id": "AL1",
        "question": "How many reflex labels on the slide 3 map are in the transcribed tables?",
        "result": {"labels": len(slide), "matched": [s["label"] for s in matched],
                   "match_without_stress_mark": [s["label"] for s in stress_only],
                   "not_in_tables": [s["label"] for s in unmatched]},
        "reading": (f"{len(matched)} of {len(slide)} distinct labels match a transcribed form exactly, and "
                    f"{len(stress_only)} more match if the stress mark is ignored ({', '.join(s['label'] for s in stress_only)}). "
                    f"Not in the tables ({len(unmatched)}): " + ", ".join(s["label"] for s in unmatched)
                    + ". These reflexes appear only on the map; their languages and places must be read from it."),
        "caveats": ["Matching is on spelling only; a match does not confirm the same language.",
                    "The slide uses Ɂ (U+0241) for the glottal stop; it is compared as ʔ."],
    })

    poly = [f for f in forms if area(f) == "Polynesia"]
    checks.append({
        "check_id": "CHK-AL2a", "finding_id": "AL2",
        "question": "In Polynesia, which etymon names Alocasia?",
        "result": {"by_etymon_status": dict(Counter(f"{f['Etymon']}:{f['Etymon_Status']}" for f in poly))},
        "reading": (f"Polynesian forms: {len(poly)}. " + ", ".join(f"{k} {v}" for k, v in Counter(f"{f['Etymon']} ({f['Etymon_Status']})" for f in poly).items())
                    + ". The only *biRaq-type form is Tongan via, marked as borrowed from Fijian."),
        "caveats": [],
    })

    nonplain = [f for f in T1 if f["Parameter_ID"] != "alocasia"]
    checks.append({
        "check_id": "CHK-AL2b", "finding_id": "AL2",
        "question": "Do Table 1 meanings support the idea that *biRaq was a general term for large (possibly wild) aroids?",
        "result": {f["ID"]: f["Gloss_Printed"] for f in nonplain},
        "reading": (f"{len(nonplain)} of {len(T1)} Table 1 forms carry a meaning other than plain 'Alocasia taro': "
                    + "; ".join(f"{f['Language_Printed']} '{f['Gloss_Printed'].rstrip('.')}'" for f in nonplain)
                    + ". This is consistent with Kikusawa's speculation (CF-37) but does not test it."),
        "caveats": ["Blank meanings in Table 1 mean 'Alocasia taro' (Table 1 note 1)."],
    })

    al3 = []
    for f in T3:
        if f["Etymon"] != "kape":
            continue
        ok = re.fullmatch(r"(k|ʔ)ape", f["Form"]) is not None
        al3.append({"id": f["ID"], "language": f["Language_Printed"], "form": f["Form"], "fits_kape": ok, "status": f["Etymon_Status"]})
    bad = [x for x in al3 if not x["fits_kape"]]
    checks.append({
        "check_id": "CHK-AL3", "finding_id": "AL3",
        "question": "Which kape-type forms fit PPn *kape with the Table 3 correspondences (k or ʔ; p)?",
        "result": al3,
        "reading": (f"{len(al3) - len(bad)} of {len(al3)} fit. Not fitting: "
                    + ", ".join(f"{x['language']} {x['form']}" for x in bad)
                    + f". These are exactly the forms the paper calls borrowed: {all(x['status'] == 'borrowed' for x in bad) and all(x['status'] != 'borrowed' for x in al3 if x['fits_kape'])}."),
        "caveats": ["Tongan via is a different etymon (from Fiji) and is not part of this test."],
    })

    tw = [f for f in forms if area(f) == "Taiwan"]
    checks.append({
        "check_id": "CHK-AL4", "finding_id": "AL4",
        "question": "What do the *biRaq reflexes in Taiwan mean?",
        "result": {f["ID"]: f"{f['Language_Printed']} {f['Form']}: {f['Gloss_Printed'] or 'Alocasia taro'}" for f in tw},
        "reading": "; ".join(f"{f['Language_Printed']} {f['Form']} '{f['Gloss_Printed'] or 'Alocasia taro'}'" for f in tw)
                   + ". Rukai keeps the plant meaning; Amis and Paiwan name a leaf for a specific use.",
        "caveats": [],
    })

    mad_biraq = [f for f in forms if area(f) == "Madagascar" and f["Etymon"] == "biRaq"]
    checks.append({
        "check_id": "CHK-AL5", "finding_id": "AL5",
        "question": "What do the Malagasy reflexes of *biRaq name?",
        "result": {"meanings": dict(Counter(f["Parameter_ID"] for f in mad_biraq))},
        "reading": (f"{len(mad_biraq)} Malagasy reflexes, meanings: {counts(Counter(f['Parameter_ID'] for f in mad_biraq))}. "
                    "None names Alocasia."),
        "caveats": ["The text does not say which dialect has which form; slide 13 places them on a map (not yet read)."],
    })

    with_taro = [f for f in T4_compounds if "taro" in f["Gloss_Printed"]]
    with_via = [f for f in T4_compounds if re.search(r"(via|bia)", f["Form"] + f["Gloss_Printed"])]
    checks.append({
        "check_id": "CHK-AL6", "finding_id": "AL6",
        "question": "Are all Malagasy names for Alocasia compounds built on the word for (Colocasia) taro?",
        "result": {"compounds": len(T4_compounds), "built_on_taro": [f["ID"] for f in with_taro],
                   "contain_via": [f["ID"] for f in with_via], "citation_discrepancies": list(discs)[:3]},
        "reading": (f"{len(with_taro)} of {len(T4_compounds)} are 'X-like taro' or 'X taro' compounds. "
                    f"{len(with_via)} of them use via (the Typhonodorum word): " + ", ".join(f["Form"] for f in with_via)
                    + ". Slide 15 differs from Table 4 in three details (DX-01 to DX-03)."),
        "caveats": ["Table 4 lists Merina and Betsimisaraka only."],
    })

    # ---- places, validate, write --------------------------------------------------
    for fid, items in spec.items():
        for pid in sorted({coords[fmap[i]["Coord_Label"]]["ID"] for t, i, *_ in items if t == "form"}):
            items.append(("place", pid, "location", "" if coords_by_id[pid]["Latitude"] else "no coordinates in the reference workbook"))
    known = {"form": set(fmap), "protoform": set(protos), "place": set(coords_by_id), "discrepancy": set(discs),
             "slide_label": {s["label"] for s in slide},
             "context_fact": set(tables["context_fact"]), "figure": set(tables["figure"]), "route": set(tables["route"]),
             "semantic_shift": set(tables["semantic_shift"]), "check": {c["check_id"] for c in checks}}
    validate(spec, known, register)
    rows = build_link_rows(spec, lambda t, i: "reference_data/languages_and_regions" if t == "place" else "k2010")
    write_outputs("al", rows, checks, ["k2010", "reference_data/languages_and_regions"])

    def describe_key(r):
        f = fmap[r["target_id"]]
        return f"{f['Language_Printed']} *{f['Form']}* '{f['Gloss_Printed'] or 'Alocasia taro'}' ({f['ID']})"

    def source_line(fid, mine):
        fs = [fmap[r["target_id"]] for r in mine if r["target_type"] == "form"]
        if not fs:
            return None
        mapped = sum(bool(coords[f["Coord_Label"]]["Latitude"]) for f in fs)
        return f"Forms linked: {len(fs)} ({mapped} with map coordinates). Cited-source check: not done yet."

    render_report("al", "Evidence for findings AL1–AL6 (Alocasia taro, Kikusawa 2010)",
                  "Generated by `build_al_links.py` from the K2010 transcription in `k2010/` and the coordinate workbook in "
                  "`reference_data/`. Every link and check is a draft for the owner's review.",
                  rows, checks, tables, describe_key, source_line)
    print(f"links: {len(rows)}  checks: {len(checks)}  findings: {len(spec)}")
    print(Counter(r["finding_id"] for r in rows))


if __name__ == "__main__":
    main()
