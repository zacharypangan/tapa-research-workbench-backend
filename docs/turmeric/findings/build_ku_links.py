"""Build evidence links and computed checks for findings KU1-KU13 (*kúnij, Kikusawa & Reid 2007).

Reads the KR2007 transcription in kr2007/, the converted coordinate workbook in reference_data/,
the hand tables in this folder, and (read-only) the 16 Nov Table 5 dataset for the Oceanic cross-checks.
Writes evidence_links_ku.csv, checks_ku.json and ku_evidence_report.md here.
Every record is a draft awaiting the owner's review.

Usage (stdlib only):
    python3 -I docs/turmeric/findings/build_ku_links.py [--tm-dataset <dataset dir>]
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script folder from sys.path
from findings_lib import counts, HERE, build_link_rows, load_hand_tables, read_csv, render_report, validate, write_outputs

KR = HERE / "kr2007"
DEFAULT_TM_DATASET = HERE / "table5_dataset"  # copy of the 16 Nov catalog release dataset
TM_DATASET_ID = "kikusawa2010turmeric"
PHILIPPINE_GROUPS = {"Northern Luzon", "Central Philippine", "Central/Southern Philippine", "Kapampangan",
                     "Philippines (group not stated)"}


def norm(form: str) -> str:
    """First word of a form, accents and length marks removed, schwa variants unified."""
    w = re.split(r"[ ,]", form.strip())[0].split("-")[0]
    w = w.replace("ә", "ə").replace("ǝ", "ə")
    w = "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
    return w.lower()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tm-dataset", type=Path, default=DEFAULT_TM_DATASET)
    args = ap.parse_args()

    tables = load_hand_tables()
    register = tables["register"]
    forms = read_csv(KR / "forms.csv")
    fmap = {f["ID"]: f for f in forms}
    protos = {p["ID"]: p for p in read_csv(KR / "protoforms.csv")}
    corr = {c["rule_id"]: c for c in read_csv(KR / "correspondences.csv")}
    groups = {g["Coord_Label"]: g["Group"] for g in read_csv(KR / "language_groups.csv")}
    coord_rows = read_csv(HERE / "reference_data/languages_and_regions.csv")
    coords = {r["Original label"]: r for r in coord_rows}
    coords_by_id = {r["ID"]: r for r in coord_rows}
    tm_forms = read_csv(args.tm_dataset / "cldf/forms.csv")

    def group(f):
        return groups.get(f["Coord_Label"], groups["*"] if f["Source_Table"] == "T3" else "unassigned")

    def place_id(f):
        return coords[f["Coord_Label"]]["ID"]

    def has_coords(f):
        return bool(coords[f["Coord_Label"]]["Latitude"])

    def sel(**kw):
        out = []
        for f in forms:
            if all((f[k] in v) if isinstance(v, (set, list, tuple)) else f[k] == v for k, v in kw.items()):
                out.append(f)
        return out

    T2, T3, T4, T5, EX3 = (sel(Source_Table=t) for t in ("T2", "T3", "T4", "T5", "EX3"))
    fn15 = [f for f in forms if f["Row"] == "fn15"]

    # ---- link specification --------------------------------------------------
    spec: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)

    def add(fid, ttype, ids, role, note=""):
        for i in ids:
            spec[fid].append((ttype, i, role, note))

    def add_forms(fid, fs, role="data", note=""):
        add(fid, "form", [f["ID"] for f in fs], role, note)

    add("KU1", "protoform", ["KR-P1-01", "KR-P1-02", "KR-P1-03", "KR-PK-01"], "data")
    add_forms("KU1", T2)
    add("KU1", "context_fact", ["CF-12", "CF-13", "CF-15"], "premise")
    add("KU1", "check", ["CHK-KU1"], "check")

    add_forms("KU2", T2 + T3)
    add_forms("KU2", fn15, "counterpoint", "What Central/Southern Philippine languages have instead (temu-like forms)")
    add("KU2", "context_fact", ["CF-16", "CF-17"], "premise")
    add("KU2", "route", ["R-KU2"], "route")
    add("KU2", "figure", ["NEW-KU2"], "figure")
    add("KU2", "check", ["CHK-KU2"], "check")

    add_forms("KU3", T2)
    add("KU3", "form", ["KR-T2-09"], "key_example", "Bontok kúnәg: the one irregular vowel")
    add("KU3", "correspondence", list(corr), "data")
    add("KU3", "context_fact", ["CF-14", "CF-15", "CF-16"], "premise")
    add("KU3", "check", ["CHK-KU3"], "check")

    add_forms("KU4", T2)
    add("KU4", "form", ["KR-TX-03", "KR-TX-04", "KR-TX-05"], "key_example", "Ifugao (Beyer–Merrill): ʔúnig 'C. zeodaris' vs kúnig 'yellow dye'")
    add("KU4", "form", ["KR-T2-13"], "key_example", "Tagbanwa reduplication kunit-kunit 'Curcuma sp.'")
    add("KU4", "form", ["KR-TX-08", "KR-TX-09"], "data", "Hanunóo keeps the two species apart (CF-19)")
    add("KU4", "context_fact", ["CF-14", "CF-18", "CF-19"], "premise")
    add("KU4", "route", ["R-KU4"], "route")
    add("KU4", "semantic_shift", ["SH-KU-02"], "data")
    add("KU4", "figure", ["KR2007-T1"], "figure")
    add("KU4", "check", ["CHK-KU4"], "check")

    add_forms("KU5", T4)
    add("KU5", "form", ["KR-T4-01", "KR-T4-04"], "key_example", "kunyit (turmeric, dye) vs temu kuning (white turmeric, 'yellow' modifier)")
    add("KU5", "context_fact", ["CF-20"], "premise")
    add("KU5", "figure", ["KR2007-T1"], "figure")
    add("KU5", "check", ["CHK-KU5"], "check")

    add_forms("KU6", [f for f in T4 if f["Etymon"] == "temu"] + fn15)
    add("KU6", "protoform", ["KR-PT-01"], "data")
    add("KU6", "route", ["R-KU6"], "route")
    add("KU6", "semantic_shift", ["SH-KU-05", "SH-KU-06"], "data")
    add("KU6", "figure", ["NEW-KU2"], "figure")
    add("KU6", "check", ["CHK-KU6"], "check")

    add_forms("KU7", T5)
    add("KU7", "form", ["KR-T5-01", "KR-T5-02"], "key_example", "húnitra: regular reflex, now a red-dye plant")
    add("KU7", "context_fact", ["CF-21", "CF-22", "CF-23", "CF-24"], "premise")
    add("KU7", "route", ["R-KU7"], "route")
    add("KU7", "semantic_shift", ["SH-KU-03", "SH-KU-07", "SH-KU-08"], "data")
    add("KU7", "check", ["CHK-KU7"], "check")

    yellow_text = [fmap[i] for i in ("KR-TX-02", "KR-TX-05", "KR-TX-06", "KR-TX-07")]
    add_forms("KU8", EX3 + yellow_text)
    add("KU8", "form", ["KR-TX-02", "KR-T4-01"], "key_example", "Malay doublet: kuñit/kunyit 'turmeric' vs kuning 'yellow'")
    add_forms("KU8", [f for f in T3 if norm(f["Form"]).endswith(("ng", "ŋ"))], "data", "Table 3 forms with a final velar nasal")
    add("KU8", "protoform", ["KR-P2-01", "KR-P2-02", "KR-P2-03"], "data")
    add("KU8", "context_fact", ["CF-25"], "premise")
    add("KU8", "route", ["R-KU8a", "R-KU8b"], "route")
    add("KU8", "semantic_shift", ["SH-KU-04"], "data")
    add("KU8", "figure", ["NEW-KU8"], "figure")
    add("KU8", "check", ["CHK-KU8"], "check")

    add("KU9", "semantic_shift", [s for s in tables["semantic_shift"] if s.startswith("SH-KU")], "data")
    add("KU9", "figure", ["KR2007-F1"], "figure")
    add("KU9", "check", ["CHK-KU9"], "check")

    add("KU10", "form", ["KR-T4-01"], "key_example", "Malay kunyit keeps the dye use")
    add("KU10", "semantic_shift", ["SH-KU-04"], "data")
    add("KU10", "context_fact", ["CF-26"], "premise")

    add("KU11", "protoform", [p for p in protos if p.startswith(("KR-P4", "KR-P5"))], "data")
    add("KU11", "tm_form", [f["ID"] for f in tm_forms if f["Set"] in ("D", "E")], "data", "K2010 Table 5 Sets D and E")
    add("KU11", "context_fact", ["CF-11", "CF-27", "CF-28"], "premise")
    add("KU11", "check", ["CHK-KU11"], "check")

    add("KU12", "form", ["KR-TX-19", "KR-TX-20"], "key_example", "Fijian damudamu, Tongan tamutamu 'red'")
    add("KU12", "protoform", ["KR-PT-01", "KR-PT-02"], "data")
    add("KU12", "check", ["CHK-KU12"], "check")

    add("KU13", "tm_form", [f["ID"] for f in tm_forms if f["Language_ID"] == "ifaluk"], "data", "Ifaluk forms in K2010 Table 5")
    add("KU13", "context_fact", ["CF-29", "CF-05"], "premise")
    add("KU13", "check", ["CHK-KU13"], "check")

    # ---- computed checks -----------------------------------------------------
    checks: list[dict] = []

    # CHK-KU1
    kun = [protos[i] for i in ("KR-P1-01", "KR-P1-02", "KR-P1-03")]
    checks.append({
        "check_id": "CHK-KU1", "finding_id": "KU1",
        "question": "Which earlier reconstructions of *kúnij exist, and do they agree on the meaning?",
        "result": {p["ID"]: {"form": p["Form"], "meaning": p["Meaning"], "source": p["Source_Printed"]} for p in kun},
        "reading": ("Three earlier reconstructions agree on the form but not on the meaning: "
                    + "; ".join(f"{p['Form']} '{p['Meaning']}' ({p['Source_Printed']})" for p in kun)
                    + ". KU4 settles the species and KU8 the 'yellow' sense. The package holds no Formosan forms; "
                      "the 'no Formosan cognates' premise (CF-12) is the authors' statement, not tested here."),
        "caveats": ["Zorc marks the level with a question mark (PMP?)."],
    })

    # CHK-KU2
    t2_groups = Counter(group(f) for f in T2)
    t3_labels = sorted({f["Coord_Label"] for f in T3})
    t3_with = [l for l in t3_labels if coords[l]["Latitude"]]
    ph_kunij = sorted({f["Coord_Label"] for f in forms if f["Etymon"] == "kunij" and group(f) in PHILIPPINE_GROUPS})
    ph_temu = sorted({f["Coord_Label"] for f in forms if f["Etymon"] == "temu" and group(f) in PHILIPPINE_GROUPS})
    checks.append({
        "check_id": "CHK-KU2", "finding_id": "KU2",
        "question": "Where do reflexes of *kúnij occur: only Northern Luzon and Tagbanwa in the Philippines, many in Indonesia?",
        "result": {"table2_rows_by_group": dict(t2_groups), "table3_labels": len(t3_labels),
                   "table3_labels_with_coordinates": len(t3_with), "table3_rows": len(T3),
                   "philippine_languages_with_kunij": ph_kunij, "philippine_languages_with_temu": ph_temu,
                   "overlap": sorted(set(ph_kunij) & set(ph_temu))},
        "reading": (f"Table 2 rows by group: {counts(t2_groups)}. Table 3: {len(T3)} language entries under {len(t3_labels)} labels, "
                    f"{len(t3_with)} of which have coordinates. Philippine language labels with a *kúnij reflex (any meaning): "
                    f"{len(ph_kunij)}, all Northern Luzon or Tagbanwa; with a temu-like form: {len(ph_temu)} ({'; '.join(ph_temu)}). "
                    f"Labels with both: {'; '.join(sorted(set(ph_kunij) & set(ph_temu))) or 'none'}."),
        "caveats": ["Table 3 forms are Verheijen's; he warns some must be inaccurate (CF-17).",
                    "Tagbanwa is grouped as Central Philippine following fn. 5 (probably Aborlan Tagbanwa)."],
    })

    # CHK-KU3 correspondence check
    def langs_of(rule):
        return {x.strip() for x in corr[rule]["languages"].split(";")}

    initial = {}
    final = {}
    for lang in {f["Coord_Label"] for f in T2}:
        initial[lang] = {"k"} if lang in langs_of("KC-01") else {"", "ʔ"} if lang in langs_of("KC-02") else set()
        final[lang] = ({"g"} if lang in langs_of("KC-07") else {"k"} if lang in langs_of("KC-08")
                       else {"d", "t"} if lang in langs_of("KC-09") else set())
    results = []
    for f in T2:
        lang, w = f["Coord_Label"], norm(f["Form"])
        m = re.fullmatch(r"(k|ʔ)?u n(.)(.)".replace(" ", ""), w)
        dev = []
        if not m:
            dev.append("shape")
        else:
            ini, v2, fin = m.group(1) or "", m.group(2), m.group(3)
            if ini not in initial[lang]:
                dev.append(f"initial {ini or '∅'}")
            if v2 != "i":
                dev.append(f"second vowel {v2}")
            if fin not in final[lang]:
                dev.append(f"final {fin}")
        results.append({"form_id": f["ID"], "language": lang, "normalised": w, "deviations": dev,
                        "printed_status": f["Etymon_Status"]})
    flagged = [r for r in results if r["deviations"]]
    agree = all((bool(r["deviations"]) == (r["printed_status"] == "reflex_irregular")) for r in results)
    checks.append({
        "check_id": "CHK-KU3", "finding_id": "KU3",
        "question": "Applying the correspondences stated on p. 344 (KC-01 to KC-09), which Table 2 forms deviate?",
        "result": {"forms": results, "flagged": [r["form_id"] for r in flagged]},
        "reading": (f"{len(results) - len(flagged)} of {len(results)} forms fit the stated regular correspondences. Flagged: "
                    + "; ".join(f"{fmap[r['form_id']]['Language_Printed']} {fmap[r['form_id']]['Form']} ({', '.join(r['deviations'])})" for r in flagged)
                    + f". This matches the paper's own regular/irregular labels: {agree}."),
        "caveats": ["Accents and length marks are ignored (Madulid removed diacritics, CF-14); only the first word of a phrase or reduplication is tested.",
                    "The rules encode what the paper states; the system does not derive correspondences itself."],
    })

    # CHK-KU4 gloss x source
    xt = defaultdict(Counter)
    for f in T2:
        xt[f["Source_Printed"]][f["Parameter_ID"]] += 1
    printed_rows = {f["Row"]: f for f in T2}  # one per printed row (Ifugao has two variants)
    dom = Counter(f["Source_Printed"] for f in printed_rows.values() if f["Parameter_ID"] == "c_domestica")
    zed = Counter(f["Source_Printed"] for f in printed_rows.values() if f["Parameter_ID"] == "c_zedoaria")
    checks.append({
        "check_id": "CHK-KU4", "finding_id": "KU4",
        "question": "How do the C. domestica and C. zedoaria glosses in Table 2 spread across languages and sources?",
        "result": {"by_source": {k: dict(v) for k, v in xt.items()},
                   "domestica_languages": sorted({f["Language_Printed"] for f in T2 if f["Parameter_ID"] == "c_domestica"}),
                   "zedoaria_languages": sorted({f["Language_Printed"] for f in T2 if f["Parameter_ID"] == "c_zedoaria"})},
        "reading": (f"C. domestica: {sum(dom.values())} rows, all from {', '.join(dom)}; "
                    f"C. zedoaria: {sum(zed.values())} rows, from {', '.join(sorted(zed))}. "
                    "The gloss split follows the source, which fits the authors' warning that glosses are copied between dictionaries (CF-18). "
                    "The language-internal evidence is Ifugao (Beyer–Merrill): kúnig 'yellow dye' keeps *k, ʔúnig 'C. zeodaris' does not."),
        "caveats": ["Counts are printed rows; the 'by_source' result counts form variants (Ifugao has two).",
                    "Tagbanwa kunit-kunit 'Curcuma sp.' is neither gloss and is not counted."],
    })

    # CHK-KU5
    dye = [f["ID"] for f in T4 if re.search(r"\bdye\b", f["Gloss_Printed"])]
    checks.append({
        "check_id": "CHK-KU5", "finding_id": "KU5",
        "question": "In Malay (Table 4), which Curcuma words list dye among their uses?",
        "result": {"rows_with_dye": dye, "rows": len(T4), "temu_rows": sum(f["Etymon"] == "temu" for f in T4)},
        "reading": f"{len(dye)} of {len(T4)} rows list dye: {', '.join(fmap[i]['Form'] for i in dye)} (the *kúnij reflex). The other {len(T4) - len(dye)} are temu words.",
        "caveats": ["Corner & Watanabe also report dye use for C. mangga (temu pauh); the authors prefer Hotta et al. (table note #)."],
    })

    # CHK-KU6
    temu_ph = [f for f in fn15]
    checks.append({
        "check_id": "CHK-KU6", "finding_id": "KU6",
        "question": "Where in the Philippines are temu-like forms found, and what do they name?",
        "result": {"groups": dict(Counter(group(f) for f in temu_ph)), "glosses": dict(Counter(f["Parameter_ID"] for f in temu_ph)),
                   "northern_luzon": sum(group(f) == "Northern Luzon" for f in temu_ph)},
        "reading": (f"{len(temu_ph)} temu-like forms (fn. 15): groups: {counts(Counter(group(f) for f in temu_ph))}; "
                    f"glosses: {counts(Counter(f['Parameter_ID'] for f in temu_ph))}. None is from Northern Luzon, and one names ginger "
                    "(the extension to Zingiber)."),
        "caveats": ["All fn. 15 forms come from one source (Madulid 2001)."],
    })

    # CHK-KU7
    mg = defaultdict(list)
    for f in T5:
        mg[f["Etymon"]].append(f"{f['Language_Printed']} {f['Form']} '{f['Parameter_ID']}'")
    checks.append({
        "check_id": "CHK-KU7", "finding_id": "KU7",
        "question": "In Malagasy (Table 5), what do the *kúnij and *temu reflexes mean now?",
        "result": dict(mg),
        "reading": ("*kúnij reflexes: " + "; ".join(mg["kunij"]) + ". *temu reflexes: " + "; ".join(mg["temu"])
                    + ". No *kúnij reflex still means turmeric; *temu took over 'turmeric' (Hova) and 'yellow' (elsewhere)."),
        "caveats": ["Comoros, Taimoro, Antambahoaka and Antankarana come from Swadesh 'yellow' lists, which do not say what turmeric is called (fn. 12).",
                    "Several Malagasy labels have no coordinates in the reference workbook (parent-language points or unresolved)."],
    })

    # CHK-KU8
    yellow = [f for f in forms if f["Parameter_ID"] == "yellow" and f["Etymon"] == "kunij"]
    by_form = Counter(f["Formation"] for f in yellow)
    ma = [f"{f['Language_Printed']}" for f in yellow if f["Formation"] == "prefix_ma"]
    t3_ng = [f"{f['Language_Printed']} {f['Form']}" for f in T3 if norm(f["Form"]).endswith(("ng", "ŋ"))]
    checks.append({
        "check_id": "CHK-KU8", "finding_id": "KU8",
        "question": "How are the 'yellow' words built from *kúnij, and is a *ma- form widely attested?",
        "result": {"by_formation": dict(by_form), "ma_prefix": ma, "by_group": dict(Counter(group(f) for f in yellow)),
                   "table3_final_velar_nasal": t3_ng},
        "reading": (f"{len(yellow)} 'yellow' forms: {counts(by_form)}. ma- forms: {', '.join(ma)}, too few for PEF *ma-kunij. "
                    f"Table 3 forms with final -ng: {', '.join(t3_ng)}."),
        "caveats": ["The paper does not list the Indonesian 'yellow' forms behind 'the great majority have a final velar nasal'; "
                    "that claim cannot be tested from the transcribed data (evidence gap).",
                    "Malay kuning is counted under Indonesia and Malaysia."],
    })

    # CHK-KU9
    edge_forms = {
        "SH-KU-01": [f["ID"] for f in forms if f["Etymon"] == "kunij" and f["Parameter_ID"] in ("c_domestica", "turmeric")],
        "SH-KU-02": [f["ID"] for f in forms if f["Etymon"] == "kunij" and f["Parameter_ID"] == "c_zedoaria"],
        "SH-KU-03": [f["ID"] for f in forms if f["Etymon"] == "kunij" and f["Parameter_ID"] == "red_dye_plant"],
        "SH-KU-04": [f["ID"] for f in forms if f["Etymon"] == "kunij" and f["Parameter_ID"] in ("yellow", "yellow_dye")],
        "SH-KU-05": [f["ID"] for f in T4 if f["Etymon"] == "temu"],
        "SH-KU-06": [f["ID"] for f in fn15 if f["Parameter_ID"] in ("ginger", "c_zedoaria", "turmeric")],
        "SH-KU-07": [f["ID"] for f in T5 if f["Etymon"] == "temu" and f["Parameter_ID"] == "turmeric"],
        "SH-KU-08": [f["ID"] for f in T5 if f["Etymon"] == "temu" and f["Parameter_ID"] == "yellow"],
    }
    empty = [k for k, v in edge_forms.items() if not v]
    checks.append({
        "check_id": "CHK-KU9", "finding_id": "KU9",
        "question": "Does every arrow in Figure 1 have attested forms behind it?",
        "result": {k: len(v) for k, v in edge_forms.items()},
        "reading": ("Forms per arrow: " + ", ".join(f"{k} {len(v)}" for k, v in edge_forms.items())
                    + (f". Arrows without forms: {', '.join(empty)}." if empty else ". Every arrow has at least one form.")),
        "caveats": ["SH-KU-08 is labelled 'yellow, red' in the figure; no Malagasy form in the paper means 'red' (only Fijian/Tongan, treated as chance resemblances)."],
    })

    # CHK-KU11
    oc_kunij = [f["ID"] for f in forms if f["Etymon"] == "kunij" and group(f).startswith("Oceanic")]
    tm_sense = {s: dict(Counter(f["Parameter_ID"] for f in tm_forms if f["Set"] == s)) for s in "DE"}
    checks.append({
        "check_id": "CHK-KU11", "finding_id": "KU11",
        "question": "Is there any Oceanic reflex of *kúnij, and do the two POc etyma split into plant vs powder?",
        "result": {"oceanic_kunij_forms": oc_kunij, "tm_set_D_concepts": tm_sense["D"], "tm_set_E_concepts": tm_sense["E"]},
        "reading": (f"Oceanic forms from *kúnij in the package: {len(oc_kunij)}. In K2010 Table 5, *yaŋo reflexes (Set D) name: "
                    f"{counts(tm_sense['D'])}; *deŋ(w)a reflexes (Set E) name: {counts(tm_sense['E'])}. This fits French-Wright's plant vs powder split (CF-11)."),
        "caveats": ["The one Set D product reading is Pohnpei ong, glossed both plant and powdered dye.",
                    "Four bare 'turmeric' glosses in Set E were assigned to the product concept in the 16 Nov dataset."],
    })

    # CHK-KU12
    oc_temu = [f for f in forms if f["Etymon"] == "temu" and group(f).startswith("Oceanic")]
    checks.append({
        "check_id": "CHK-KU12", "finding_id": "KU12",
        "question": "How many Oceanic forms resemble *temu / *tamu, and how are they classed?",
        "result": {f["ID"]: f["Etymon_Status"] for f in oc_temu},
        "reading": f"{len(oc_temu)} forms ({', '.join(f['Language_Printed'] + ' ' + f['Form'] for f in oc_temu)}), both 'red', both classed as chance resemblances; no other Oceanic relatives are recorded.",
        "caveats": [],
    })

    # CHK-KU13
    if_forms = [f for f in tm_forms if f["Language_ID"] == "ifaluk"]
    checks.append({
        "check_id": "CHK-KU13", "finding_id": "KU13",
        "question": "On Ifaluk (an atoll where only the leaves are used), what turmeric words does K2010 Table 5 record?",
        "result": {f["ID"]: {"form": f["Form"], "set": f["Set"], "concept": f["Parameter_ID"]} for f in if_forms},
        "reading": (f"Ifaluk has {len(if_forms)} forms, all for the plant: "
                    + ", ".join(f"{f['Form']} (Set {f['Set']})" for f in if_forms)
                    + ". It has no product or powder word. This fits, but does not prove, the statement that only the leaves are used there."),
        "caveats": ["Absence of a word in Table 5 is not proof of absence in the language."],
    })

    # ---- places, validate, write ----------------------------------------------
    for fid, items in spec.items():
        fs = [fmap[i] for t, i, *_ in items if t == "form"]
        for pid in sorted({place_id(f) for f in fs}):
            items.append(("place", pid, "location", "" if coords_by_id[pid]["Latitude"] else "no coordinates in the reference workbook"))
    known = {"form": set(fmap), "protoform": set(protos), "correspondence": set(corr),
             "place": set(coords_by_id), "tm_form": {f["ID"] for f in tm_forms},
             "context_fact": set(tables["context_fact"]), "figure": set(tables["figure"]), "route": set(tables["route"]),
             "semantic_shift": set(tables["semantic_shift"]), "check": {c["check_id"] for c in checks}}
    validate(spec, known, register)

    def dataset_of(t, i):
        return {"place": "reference_data/languages_and_regions", "tm_form": TM_DATASET_ID}.get(t, "kr2007")

    rows = build_link_rows(spec, dataset_of)
    write_outputs("ku", rows, checks, ["kr2007", "reference_data/languages_and_regions", TM_DATASET_ID])

    def describe_key(r):
        f = fmap[r["target_id"]]
        return f"{f['Language_Printed']} *{f['Form']}* '{f['Gloss_Printed'].split(';')[0]}' ({f['ID']})"

    def source_line(fid, mine):
        fs = [fmap[r["target_id"]] for r in mine if r["target_type"] == "form"]
        if not fs:
            return None
        mapped = sum(has_coords(f) for f in fs)
        return (f"Forms linked: {len(fs)} ({mapped} with map coordinates). Cited-source check: none of these rows "
                "has been checked against its cited source yet.")

    render_report("ku", "Evidence for findings KU1–KU13 (*kúnij, Kikusawa & Reid 2007)",
                  "Generated by `build_ku_links.py` from the KR2007 transcription in `kr2007/`, the coordinate workbook "
                  "in `reference_data/`, and the 16 Nov Table 5 dataset (for KU11 and KU13). "
                  "Every link and check is a draft for the owner's review.",
                  rows, checks, tables, describe_key, source_line)

    print(f"links: {len(rows)}  checks: {len(checks)}  findings: {len(spec)}")
    print(Counter(r["finding_id"] for r in rows))


if __name__ == "__main__":
    main()
