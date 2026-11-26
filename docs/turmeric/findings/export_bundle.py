"""Export the findings package as one JSON bundle for the Workbench Findings view.

Reads the generated evidence_links_*.csv and checks_*.json (run the build_*_links.py scripts first),
the hand tables, the transcriptions and the Table 5 dataset, and resolves every link into a
self-contained record. Everything stays draft_awaiting_review.

Usage (stdlib only), from the GIS root:
    python3 -I docs/turmeric/findings/export_bundle.py [--out <path>]
The default output is findings_bundle.json in this folder; copy it to the frontend's public/findings/ if needed.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I drops the script folder from sys.path
from findings_lib import HERE, STATUS, finding_order, load_hand_tables, read_csv

TM_DS = HERE / "table5_dataset"  # copy of the 16 Nov catalog release dataset
DEFAULT_OUT = HERE / "findings_bundle.json"
GROUPS = ("tm", "ku", "al", "cy")
SECTIONS = [
    {"id": "method", "title": "Method", "document": "K2010", "prefix": "M"},
    {"id": "Alocasia", "title": "Alocasia taro: inherited, then renamed", "document": "K2010", "prefix": "AL"},
    {"id": "Cyrtosperma", "title": "Cyrtosperma taro: domesticated after settlement", "document": "K2010", "prefix": "CY"},
    {"id": "turmeric-Micronesia", "title": "Turmeric in Micronesia: trade networks", "document": "K2010", "prefix": "TM"},
    {"id": "kunij", "title": "*kúnij: who used turmeric, and how", "document": "KR2007", "prefix": "KU"},
]
DOCUMENTS = {
    "K2010": "Kikusawa (2010), The Movement of People and Plants in the Pacific (manuscript)",
    "K2009s": "Kikusawa (2009), Taiwan Symposium slides",
    "KR2007": "Kikusawa & Reid (2007), Proto who utilized turmeric, and how?",
}


def tm_page(v: str) -> str:
    """'page:13.1' (page 13, first extraction block) -> 'p. 13'."""
    return f"p. {v.removeprefix('page:').split('.')[0]}"


def split(v: str) -> list[str]:
    return [x.strip() for x in v.replace(";", ",").split(",") if x.strip()] if v else []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    t = load_hand_tables()
    coord_rows = read_csv(HERE / "reference_data/languages_and_regions.csv")
    coords_by_label = {r["Original label"]: r for r in coord_rows}
    places: dict[str, dict] = {}

    def n_place(label: str) -> str:
        r = coords_by_label[label]
        places.setdefault(r["ID"], {"name": label, "matched": r["Matched name"], "lat": r["Latitude"] or None,
                                    "lon": r["Longitude"] or None, "note": r["Identification status"]})
        return r["ID"]

    # ---- forms from the three transcriptions, in one shape ---------------------------
    forms: dict[tuple[str, str], dict] = {}
    tm_langs = {r["ID"]: r for r in read_csv(TM_DS / "cldf/languages.csv")}
    for f in read_csv(TM_DS / "cldf/forms.csv"):
        lang = tm_langs[f["Language_ID"]]
        pid = f"tm:{f['Language_ID']}"
        places.setdefault(pid, {"name": lang["Place_Name"], "matched": lang["Name"], "lat": lang["Latitude"] or None,
                                "lon": lang["Longitude"] or None, "note": lang["Flag"] or lang["Precision"]})
        forms[("kikusawa2010turmeric", f["ID"])] = {
            "id": f["ID"], "dataset": "K2010 Table 5", "language": f["Language_Printed"], "form": f["Form"],
            "value_printed": f["Value"], "gloss": f["Comment"], "group": f"Set {f['Set']}",
            "status": "as printed", "source": f["Source_Printed"], "page": tm_page(f["Page"]),
            "place": pid}
    for ds, folder, table in (("kr2007", "kr2007", "KR2007"), ("k2010", "k2010", "K2010")):
        for f in read_csv(HERE / folder / "forms.csv"):
            forms[(ds, f["ID"])] = {
                "id": f["ID"], "dataset": f"{table} {f['Source_Table']}", "language": f["Language_Printed"],
                "form": f["Form"], "value_printed": f["Value"], "gloss": f["Gloss_Printed"],
                "group": f"*{f['Etymon']}" if f["Etymon"] not in ("other", "") else "other",
                "status": f["Etymon_Status"].replace("_", " "), "source": f["Source_Printed"], "page": f"p. {f['Page']}",
                "place": n_place(f["Coord_Label"]), "comment": f["Comment"]}

    protos: dict[tuple[str, str], dict] = {}
    for p in read_csv(HERE / "kr2007/protoforms.csv"):
        protos[("kr2007", p["ID"])] = {"id": p["ID"], "protolanguage": p["Protolanguage"] or p["Protolanguage_Printed"],
                                       "form": p["Form"], "meaning": p["Meaning"], "source": p["Source_Printed"],
                                       "page": f"p. {p['Page']}", "comment": p["Comment"]}
    for p in read_csv(HERE / "k2010/protoforms.csv"):
        cols = " ".join(x for x in (p["Corr_Initial"], p["Corr_Medial"], p["Corr_Final"]) if x)
        protos[("k2010", p["ID"])] = {"id": p["ID"], "protolanguage": p["Protolanguage"], "form": p["Form"],
                                      "meaning": p["Meaning"], "source": p["Source_Printed"], "page": f"p. {p['Page']}",
                                      "comment": (f"Correspondences: {cols}. " if cols else "") + p["Comment"]}
    for p in read_csv(HERE / "k2010/cy_protoforms.csv"):
        protos[("k2010", p["ID"])] = {"id": p["ID"], "protolanguage": p["Protolanguage"], "form": p["Form"],
                                      "meaning": p["Meaning"], "source": p["Source_Printed"], "page": f"p. {p['Page']}",
                                      "comment": f"{p['Status'].replace('_', ' ')}. {p['Comment']}".strip()}
    for p in read_csv(TM_DS / "cldf/protoforms.csv"):
        protos[("kikusawa2010turmeric", p["ID"])] = {"id": p["ID"], "protolanguage": p["Protolanguage"], "form": p["Form"],
                                                    "meaning": p["Meaning"], "source": p["Source_Printed"],
                                                    "page": tm_page(p["Page"]),
                                                    "comment": f"Set {p['Cognateset_ID']}"}

    corrs = {("kr2007", c["rule_id"]): {"id": c["rule_id"], "text": f"{c['proto_segment']} → {c['reflex']} ({c['languages']})",
                                         "status": c["status"], "note": c["basis"], "page": f"p. {c['page']}"}
             for c in read_csv(HERE / "kr2007/correspondences.csv")}
    corrs |= {("k2010", c["rule_id"]): {"id": c["rule_id"], "text": f"{c['subgroup']} {c['subgroup_initial']} ← POc {c['poc_source']}",
                                         "status": c["confidence"].replace("_", " "), "note": c["note"], "page": c["read_from"]}
              for c in read_csv(HERE / "k2010/cy_correspondences.csv")}
    discs = {d["disc_id"]: d for d in read_csv(HERE / "k2010/discrepancies.csv")}
    slide_labels = {s["label"]: s for s in read_csv(HERE / "k2010/slide_map_labels.csv")}
    map_labels = {m["label"]: m for m in read_csv(HERE / "k2010/cy_map_labels.csv")}
    cognatesets = {c["ID"]: c for c in read_csv(TM_DS / "cldf/cognatesets.csv")}

    checks: dict[str, dict] = {}
    links = []
    for g in GROUPS:
        for c in json.loads((HERE / f"checks_{g}.json").read_text(encoding="utf-8"))["checks"]:
            checks[c["check_id"]] = {k: c[k] for k in ("check_id", "question", "reading", "caveats")}
        links += read_csv(HERE / f"evidence_links_{g}.csv")

    def ds_key(row):
        d = row["target_dataset"]
        return "kikusawa2010turmeric" if d == "kikusawa2010turmeric" else d

    # ---- assemble findings -----------------------------------------------------------
    by_finding = defaultdict(list)
    for r in links:
        by_finding[r["finding_id"]].append(r)

    findings = []
    missing = []
    for fid, reg in sorted(t["register"].items(), key=lambda kv: finding_order(kv[0])):
        ev = defaultdict(list)
        keys = []
        for r in by_finding.get(fid, []):
            typ, tid, d = r["target_type"], r["target_id"], ds_key(r)
            if typ in ("form", "tm_form"):
                rec = forms.get(("kikusawa2010turmeric" if typ == "tm_form" else d, tid))
                bucket = "forms"
            elif typ == "protoform":
                rec, bucket = protos.get((d, tid)), "protoforms"
            elif typ == "correspondence":
                rec, bucket = corrs.get((d, tid)), "correspondences"
            elif typ == "context_fact":
                c = t["context_fact"].get(tid)
                rec = c and {"id": tid, "kind": c["kind"].replace("_", " "), "text": c["statement"],
                             "where": f"{c['document']}, {c['pages']}", "sources": c["cited_sources"], "note": c["note"]}
                bucket = "facts"
            elif typ == "route":
                c = t["route"].get(tid)
                rec = c and {"id": tid, "kind": c["kind"].replace("_", " "), "item": c["item"], "from": c["from_place"],
                             "to": c["to_places"], "basis": c["basis"], "where": f"{c['document']}, {c['pages']}"}
                bucket = "routes"
            elif typ == "semantic_shift":
                c = t["semantic_shift"].get(tid)
                rec = c and {"id": tid, "kind": c["kind"].replace("_", " "), "from": f"{c['from_item']} '{c['from_sense']}'",
                             "to": f"{c['to_item']} '{c['to_sense']}'", "places": c["places"], "where": f"{c['document']}, {c['pages']}"}
                bucket = "shifts"
            elif typ == "figure":
                c = t["figure"].get(tid)
                rec = c and {"id": tid, "caption": c["caption"], "where": f"{c['document']}, {c['page_or_slide']}",
                             "shows": c["shows"], "rebuild_status": c["rebuild_status"]}
                bucket = "figures"
            elif typ == "check":
                rec, bucket = checks.get(tid), "checks"
            elif typ == "discrepancy":
                c = discs.get(tid)
                rec = c and {"id": tid, "item": c["item"], "paper": c["in_k2010"], "other": c["in_slides"],
                             "where": c["where"], "note": c["note"]}
                bucket = "discrepancies"
            elif typ == "slide_label":
                c = slide_labels.get(tid)
                rec = c and {"label": c["label"], "count": c["count_on_slide"], "note": c["note"]}
                bucket = "map_labels"
            elif typ == "map_label":
                c = map_labels.get(tid)
                rec = c and {"label": c["label"], "area": c["approx_area"], "pulaka_like": c["pulaka_like"], "note": c["note"]}
                bucket = "map_labels"
            elif typ == "cognateset":
                c = cognatesets.get(tid)
                rec = c and {"id": f"Set {tid}", "text": c["Description"]}
                bucket = "sets"
            elif typ == "place":
                continue  # places come with their forms
            else:
                rec, bucket = None, typ
            if rec is None:
                missing.append((fid, typ, tid))
                continue
            ev[bucket].append({**rec, "role": r["role"], "link_note": r["note"]})
            if r["role"] == "key_example":
                keys.append(tid)
        findings.append({
            "id": fid, "section": reg["topic"], "document": reg["document"], "pages": reg["pages"], "claim": reg["claim"],
            "reasoning": reg["reasoning_type"], "evidence_summary": reg["evidence_in_document"],
            "cited_sources": reg["cited_sources"], "figure_to_rebuild": reg["figure_to_rebuild"],
            "depends_on": split(reg["depends_on"]), "status": reg["status"], "evidence": ev, "linked": fid in by_finding})

    if missing:
        raise SystemExit(f"Unresolved links: {missing[:10]} (+{max(0, len(missing) - 10)})")

    bundle = {
        "bundle_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "status": STATUS,
        "notice": ("Draft for the owner's review. Transcriptions include an unpublished manuscript (Kikusawa 2010); "
                   "do not share this page publicly until the author has been told."),
        "documents": DOCUMENTS,
        "sections": [{k: v for k, v in s.items() if k != "prefix"} for s in SECTIONS],
        "findings": findings,
        "places": places,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n_ev = sum(len(v) for f in findings for v in f["evidence"].values())
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB): {len(findings)} findings, {n_ev} evidence items, {len(places)} places")


if __name__ == "__main__":
    main()
