"""CLDF Wordlist export of an inquiry release, with its provenance.

The dataset is built from one saved release snapshot (findings bundle v2 plus the fields view_extras.py adds) and,
when they are present, the package's reference files: the Glottolog-matched language list of the owner's
workbook, the Table 5 dataset's languages and its bibliography. The same release and reference files always give
the same bytes. The metadata records the release id and digest and the SHA-256 of each reference file used.

Standard CLDF components: LanguageTable, ParameterTable, FormTable (attested forms and reconstructions),
CognatesetTable, CognateTable and sources.bib. Provenance is kept in custom tables: findings, finding_forms,
checks, differences, source_readings and evidence_needs.

Nothing is inferred. Values are as transcribed; cognate sets are the documents' own groupings; a Glottocode is
given only where the reference data matched the language itself (a geographical match is not language identity);
parameters are the glosses as printed, with no Concepticon mapping.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

from .view_extras import cited_sources, source_key

BUILDER = "inquiry-cldf/1"
TERMS = "http://cldf.clld.org/v1.0/terms.rdf#"
PACKAGE = Path(__file__).resolve().parents[2] / "docs" / "turmeric" / "findings"
REFERENCE_FILES = {
    "languages_and_regions": PACKAGE / "reference_data" / "languages_and_regions.csv",
    "table5_languages": PACKAGE / "table5_dataset" / "cldf" / "languages.csv",
    "table5_sources": PACKAGE / "table5_dataset" / "cldf" / "sources.bib",
}
# Transcription files that list record ids, and the document each folder transcribes. Used only for a record
# whose own fields do not name its document (reconstructions).
RECORD_DOCUMENTS = tuple((PACKAGE / path, doc) for path, doc in (
    ("k2010/forms.csv", "K2010"), ("k2010/protoforms.csv", "K2010"), ("k2010/cy_protoforms.csv", "K2010"),
    ("kr2007/forms.csv", "KR2007"), ("kr2007/protoforms.csv", "KR2007"),
    ("table5_dataset/cldf/forms.csv", "K2010"), ("table5_dataset/cldf/protoforms.csv", "K2010")))
# Spellings the package itself corrects (table5_dataset/README.md; k2010/discrepancies.csv DX-03). Only the
# bibliography key changes: the printed form stays in Cited_Source.
ALIASES = {"hidikata 1984": "Hijikata 1984", "harrison and adbert 1977": "Harrison and Albert 1977",
           "sofus 1975": "Christiansen 1975", "bb and ab 1997": "Boiteau, Boiteau & Allorge-Boiteau 1997"}
NOT_COGNATE = ("chance resemblance", "unrelated", "other etymon")  # the documents' own judgements
NO_SET = ("", "other")
ID_FORMAT = r"[a-zA-Z0-9_\-]+"
YEAR = r"\d{4}[a-z]?|n\.d\."


# ---- names, keys and ids ------------------------------------------------------------------------------

def _ascii(text: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue")):
        text = text.replace(a, b)
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _ascii(text).lower()).strip("-")


def safe_id(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]+", "-", _ascii(text)).strip("-") or "x"


def author_year(name: str) -> tuple[str, str]:
    """'Glassman 1952, The Flora of Ponape' -> ('Glassman', '1952'); 'ABVD' -> ('ABVD', '')."""
    name = ALIASES.get(source_key(name), name)
    name = re.sub(r"\([^)]*\)", " ", name).strip()
    m = re.match(rf"^(.*?)[\s,]*\b({YEAR})(?:[\s,:;].*)?$", name)
    if not m:
        return name, ""
    return m.group(1).strip(" ,"), m.group(2)


def bib_key(name: str) -> str:
    """Author surnames and year, as the Table 5 dataset keys them: 'Tryon and Hackman 1983' -> TryonHackman1983."""
    authors, year = author_year(name)
    authors = re.sub(r"\bet al\b\.?", " ", authors)
    words = [w for part in re.split(r",|&|\band\b", authors) for w in re.split(r"[\s\-'’.]+", _ascii(part)) if w]
    key = "".join(w[:1].upper() + w[1:] for w in words) + year.replace("n.d.", "nd")
    return re.sub(r"[^A-Za-z0-9]", "", key) or "Unknown"


def _page(page: str) -> str:
    return re.sub(r"^\s*pp?\.\s*", "", str(page or "")).replace(";", ",").replace("[", "(").replace("]", ")").strip()


def _bib_escape(text: str) -> str:
    return re.sub(r"([&%$#_])", r"\\\1", text).replace("{", "(").replace("}", ")")


# ---- reference data -----------------------------------------------------------------------------------

def _relative(path: Path) -> str:
    root = PACKAGE.parents[2]
    return str(path.relative_to(root)) if path.is_relative_to(root) else path.name


def load_reference(files: dict[str, Path] | None = None,
                   record_documents: tuple[tuple[Path, str], ...] | None = None) -> dict[str, Any]:
    """Language codes, bibliography entries and record documents from the package, when present; empty otherwise."""
    files = REFERENCE_FILES if files is None else files
    record_documents = RECORD_DOCUMENTS if record_documents is None else record_documents
    ref: dict[str, Any] = {"languages": {}, "bib": {}, "record_documents": {}, "files": []}
    for path, document in record_documents:
        path = Path(path)
        if path.is_file():
            data = path.read_bytes()
            rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
            if not rows or rows[0][:1] != ["ID"]:
                continue
            ref["files"].append({"name": "record_documents", "path": _relative(path), "sha256": hashlib.sha256(data).hexdigest()})
            for row in rows[1:]:
                if row and row[0]:
                    ref["record_documents"].setdefault(row[0], document)
    for name, path in files.items():
        path = Path(path)
        if not path.is_file():
            continue
        data = path.read_bytes()
        ref["files"].append({"name": name, "path": _relative(path), "sha256": hashlib.sha256(data).hexdigest()})
        text = data.decode("utf-8")
        if name == "languages_and_regions":
            for row in csv.DictReader(io.StringIO(text)):
                matched = row.get("Identification status") == "Matched"
                ref["languages"][row["ID"]] = {
                    "Glottocode": row.get("Glottocode", "") if matched else "", "ISO639P3code": row.get("ISO", "") if matched else "",
                    "Name": row.get("Matched name", "") if matched else "", "Identification": row.get("Identification status", ""),
                    "Coordinate_Basis": row.get("Point type", ""), "Code_Source": "reference_data/languages_and_regions.csv"}
        elif name == "table5_languages":
            for row in csv.DictReader(io.StringIO(text)):
                ref["languages"]["tm:" + row["ID"]] = {
                    "Glottocode": row.get("Glottocode", ""), "ISO639P3code": row.get("ISO639P3code", ""),
                    "Name": row.get("Name", ""), "Identification": "Glottocode checked on Glottolog (Table 5 dataset)",
                    "Coordinate_Basis": row.get("Precision", ""), "Macroarea": row.get("Macroarea", ""),
                    "Code_Source": "table5_dataset/cldf/languages.csv"}
        elif name == "table5_sources":
            for m in re.finditer(r"@(\w+)\{([^,\s]+),(.*?)\n\}", text, flags=re.S):
                ref["bib"][m.group(2)] = m.group(0)
    return ref


# ---- the dataset --------------------------------------------------------------------------------------

def _col(name: str, prop: str | None = None, *, required: bool = False, sep: str | None = None,
         datatype: Any = "string") -> dict:
    col: dict[str, Any] = {"name": name, "required": required, "datatype": datatype}
    if prop:
        col["propertyUrl"] = TERMS + prop
    if sep:
        col["separator"] = sep
    return col


ID_COL = _col("ID", "id", required=True, datatype={"base": "string", "format": ID_FORMAT})
SCHEMA: list[tuple[str | None, str, list[dict], list[tuple[str, str]]]] = [
    ("LanguageTable", "languages.csv", [
        ID_COL, _col("Name", "name"), _col("Glottocode", "glottocode"), _col("ISO639P3code", "iso639P3code"),
        _col("Latitude", "latitude", datatype={"base": "decimal", "minimum": "-90", "maximum": "90"}),
        _col("Longitude", "longitude", datatype={"base": "decimal", "minimum": "-180", "maximum": "180"}),
        _col("Macroarea", "macroarea"), _col("Is_Proto", datatype="boolean"), _col("Printed_Names", sep="; "),
        _col("Place_ID"), _col("Place_Name"), _col("Identification"), _col("Coordinate_Basis"), _col("Code_Source")], []),
    ("ParameterTable", "parameters.csv", [
        ID_COL, _col("Name", "name"), _col("Description", "description"), _col("Concepticon_ID", "concepticonReference")], []),
    ("FormTable", "forms.csv", [
        ID_COL, _col("Language_ID", "languageReference", required=True), _col("Parameter_ID", "parameterReference", required=True),
        _col("Value", "value"), _col("Form", "form", required=True), _col("Comment", "comment"),
        _col("Source", "source", sep=";"), _col("Is_Reconstruction", datatype="boolean"), _col("Document"), _col("Dataset"),
        _col("Page"), _col("Cited_Source"), _col("Language_Printed"), _col("Document_Status"), _col("Transcription"),
        _col("Verification"), _col("Source_Readings", sep=" "), _col("Findings", sep=" ")],
     [("Language_ID", "languages.csv"), ("Parameter_ID", "parameters.csv")]),
    ("CognatesetTable", "cognatesets.csv", [
        ID_COL, _col("Name", "name"), _col("Description", "description"), _col("Source", "source", sep=";")], []),
    ("CognateTable", "cognates.csv", [
        ID_COL, _col("Form_ID", "formReference", required=True), _col("Cognateset_ID", "cognatesetReference", required=True),
        _col("Source", "source", sep=";"), _col("Cognate_Detection_Method"), _col("Document_Status")],
     [("Form_ID", "forms.csv"), ("Cognateset_ID", "cognatesets.csv")]),
    (None, "findings.csv", [
        ID_COL, _col("Kind"), _col("Statement"), _col("Section"), _col("Document"), _col("Pages"), _col("Reasoning"),
        _col("Depends_On", sep=" "), _col("Competes_With", sep=" "), _col("Taken_From", sep=" "), _col("Review_Status"),
        _col("Evidence_Summary"), _col("Cited_Sources_Printed"), _col("Source_Profile")], []),
    (None, "finding_forms.csv", [
        ID_COL, _col("Finding_ID", required=True), _col("Form_ID", required=True), _col("Role"), _col("Note")],
     [("Finding_ID", "findings.csv"), ("Form_ID", "forms.csv")]),
    (None, "checks.csv", [
        ID_COL, _col("Finding_ID", required=True), _col("Question"), _col("Reading"), _col("Caveats", sep=" | ")],
     [("Finding_ID", "findings.csv")]),
    (None, "differences.csv", [
        ID_COL, _col("Item"), _col("In_Document"), _col("Elsewhere"), _col("Compared"), _col("Note"),
        _col("Finding_IDs", sep=" ")], []),
    (None, "source_readings.csv", [
        ID_COL, _col("Form_ID", required=True), _col("Verdict"), _col("Source", "source", sep=";"), _col("Source_Printed"),
        _col("Reading_Record"), _col("Detail")], [("Form_ID", "forms.csv")]),
    (None, "evidence_needs.csv", [
        ID_COL, _col("Finding_ID", required=True), _col("Description"), _col("Status"), _col("Notes")],
     [("Finding_ID", "findings.csv")]),
]


def build_tables(view: dict[str, Any], reference: dict[str, Any] | None = None) -> dict[str, Any]:
    """Rows of every table, the bibliography and the counts; no I/O."""
    reference = load_reference() if reference is None else reference
    documents = view.get("documents") or {}
    findings = view.get("findings") or []
    places = view.get("places") or {}

    bib_printed: dict[str, list[str]] = {}
    bib_used_in: dict[str, set[str]] = {}

    def cite(name: str, where: str = "") -> str:
        key = bib_key(name)
        if name not in bib_printed.setdefault(key, []):
            bib_printed[key].append(name)
        if where:
            bib_used_in.setdefault(key, set()).add(where)
        return key

    doc_key: dict[str, str] = {}
    for code, title in documents.items():
        m = re.match(r"^(.*?)\s*\((\d{4}[a-z]?)\),\s*(.+)$", title)
        doc_key[code] = cite(f"{m.group(1)} {m.group(2)}" if m else code)

    def doc_of_finding(f: dict) -> str:
        codes = [c.strip() for c in str(f.get("document") or "").split(";") if c.strip() in documents]
        return codes[0] if len(codes) == 1 else ""

    # Rows: every attested form and reconstruction linked in the release, once, with the findings that link it.
    rows: dict[str, dict] = {}
    for f in findings:
        for bucket in ("forms", "protoforms"):
            for r in f.get("evidence", {}).get(bucket, []):
                rid = str(r.get("id") or "")
                if not rid:
                    continue
                hit = rows.setdefault(rid, {"row": r, "proto": bucket == "protoforms", "links": [], "docs": set()})
                hit["links"].append((f["id"], r.get("role") or "data", r.get("link_note") or "", bool(f.get("kind"))))
                if not f.get("kind") and doc_of_finding(f):
                    hit["docs"].add(doc_of_finding(f))

    languages: dict[str, dict] = {}
    parameters: dict[str, dict] = {}
    param_by_name: dict[str, str] = {}

    def parameter(gloss: str) -> str:
        gloss = gloss.strip()
        if gloss in param_by_name:
            return param_by_name[gloss]
        base = slug(gloss)[:60].strip("-") or "no-gloss"
        pid = base if base not in parameters else f"{base}-{hashlib.sha256(gloss.encode()).hexdigest()[:6]}"
        param_by_name[gloss] = pid
        parameters[pid] = {"ID": pid, "Name": gloss or "(no gloss printed)", "Concepticon_ID": "",
                           "Description": "" if gloss else "The document prints no gloss for these forms; see the "
                                                            "form's Comment and the table's notes."}
        return pid

    def language(r: dict, proto: bool) -> str:
        if proto:
            name = str(r.get("protolanguage") or "").strip()
            lid = "proto-" + (slug(name).removeprefix("proto-") or "unspecified")
            lang = languages.setdefault(lid, {"ID": lid, "Name": name or "(proto-language not named)", "Is_Proto": "true",
                                              "Printed_Names": [], "Identification": "Reconstructed language as named in the document"})
            if name and name not in lang["Printed_Names"]:
                lang["Printed_Names"].append(name)
            return lid
        place = str(r.get("place") or "")
        printed = str(r.get("language") or "").strip()
        lid = safe_id(place) if place else "lang-" + (slug(printed) or "unnamed")
        if lid not in languages:
            p = places.get(place, {})
            code = reference["languages"].get(place, {})
            languages[lid] = {
                "ID": lid, "Name": code.get("Name") or p.get("matched") or printed, "Glottocode": code.get("Glottocode", ""),
                "ISO639P3code": code.get("ISO639P3code", ""), "Latitude": p.get("lat", ""), "Longitude": p.get("lon", ""),
                "Macroarea": code.get("Macroarea", ""), "Is_Proto": "false", "Printed_Names": [], "Place_ID": place,
                "Place_Name": p.get("name", ""), "Identification": code.get("Identification") or p.get("note", ""),
                "Coordinate_Basis": code.get("Coordinate_Basis", ""), "Code_Source": code.get("Code_Source", "")}
        if printed and printed not in languages[lid]["Printed_Names"]:
            languages[lid]["Printed_Names"].append(printed)
        return lid

    sets_text = {str(r.get("id")): str(r.get("text") or "") for f in findings for r in f.get("evidence", {}).get("sets", [])}
    forms, cognates, readings = [], [], {}
    cognatesets: dict[str, dict] = {}
    set_id: dict[str, str] = {}

    def cognateset(name: str, source: str) -> str:
        if name not in set_id:
            base = slug(name) or "set"
            sid = base if base not in cognatesets else f"{base}-{hashlib.sha256(name.encode()).hexdigest()[:6]}"
            set_id[name] = sid
            cognatesets[sid] = {"ID": sid, "Name": name, "Source": [],
                                "Description": sets_text.get(name) or f"Forms the document groups under {name}."}
        sid = set_id[name]
        if source and source not in cognatesets[sid]["Source"]:
            cognatesets[sid]["Source"].append(source)
        return sid

    for rid in sorted(rows):
        hit = rows[rid]
        r, proto = hit["row"], hit["proto"]
        prov = r.get("provenance") or {}
        anchor = prov.get("anchor") or {}
        dataset = str(r.get("dataset") or anchor.get("document_label") or "")
        listed = reference["record_documents"].get(rid, "")
        doc = (dataset.split(" ")[0] if dataset.split(" ")[0] in documents else listed if listed in documents
               else next(iter(hit["docs"])) if len(hit["docs"]) == 1 else "")
        page = str(r.get("page") or anchor.get("page") or "")
        printed_source = str(r.get("source") or prov.get("cited_source") or "")
        sources = []
        if doc:
            sources.append(doc_key[doc] + (f"[{_page(page)}]" if _page(page) else ""))
        for name in cited_sources(printed_source):
            key = cite(name, doc or "the release")
            if key not in [s.split("[")[0] for s in sources]:
                sources.append(key)
        checks = [c for c in (r.get("source_checks") or []) if c.get("label")]
        for c in checks:
            readings.setdefault(c["label"], {
                "ID": safe_id(c["label"]), "Form_ID": rid, "Verdict": c.get("verdict", ""),
                "Source": [cite(n, "source readings") for n in cited_sources(c.get("source"))[:1]] if author_year(c.get("source") or "")[1] else [],
                "Source_Printed": c.get("source", ""), "Reading_Record": c.get("reading", ""), "Detail": c.get("detail", "")})
        form = str(r.get("form") or "").strip()
        value = str((r.get("form") if proto else r.get("value_printed")) or form).strip()
        lid = language(r, proto)
        status = "" if proto else str(r.get("status") or "")
        forms.append({
            "ID": rid, "Language_ID": lid, "Parameter_ID": parameter(str((r.get("meaning") if proto else r.get("gloss")) or "")),
            "Value": value, "Form": form or value, "Comment": str(r.get("comment") or ""), "Source": sources,
            "Is_Reconstruction": "true" if proto else "false", "Document": doc, "Dataset": dataset, "Page": page,
            "Cited_Source": printed_source, "Language_Printed": str((r.get("protolanguage") if proto else r.get("language")) or ""),
            "Document_Status": status, "Transcription": prov.get("method") or "",
            "Verification": (prov.get("verification") or {}).get("status", ""),
            "Source_Readings": [safe_id(c["label"]) for c in checks],
            "Findings": sorted({fid for fid, _, _, agenda in hit["links"] if not agenda})})
        group = "" if proto else str(r.get("group") or "").strip()
        doc_source = sources[0] if doc else ""
        if group not in NO_SET and status not in NOT_COGNATE:
            sid = cognateset(group, doc_key.get(doc, ""))
            cognates.append({"ID": safe_id(f"{rid}-{sid}"), "Form_ID": rid, "Cognateset_ID": sid,
                             "Source": [doc_source] if doc_source else [], "Cognate_Detection_Method": "expert",
                             "Document_Status": status})
    # A reconstruction whose printed form is the name of a set heads that set.
    for f in forms:
        if f["Is_Reconstruction"] == "true" and f["Form"] in set_id:
            sid = set_id[f["Form"]]
            cognates.append({"ID": safe_id(f"{f['ID']}-{sid}"), "Form_ID": f["ID"], "Cognateset_ID": sid,
                             "Source": f["Source"][:1], "Cognate_Detection_Method": "expert",
                             "Document_Status": "reconstruction named as the set"})

    finding_rows, finding_forms, checks_rows, needs_rows = [], [], [], []
    differences: dict[str, dict] = {}
    for f in findings:
        prov = f.get("provenance") or {}
        profile = ""
        if prov.get("data_points"):
            top = "; ".join(f"{n} ({c})" for n, c in (prov.get("cited_sources") or [])[:3])
            profile = (f"{prov['data_points']} forms and reconstructions; most cited: {top}; "
                       f"read against a source: {prov.get('read_against_source', 0)}")
        finding_rows.append({
            "ID": safe_id(f["id"]), "Kind": f.get("kind") or ("method" if f.get("section") == "method" else "paper"),
            "Statement": f.get("claim", ""), "Section": f.get("section", ""), "Document": f.get("document", ""),
            "Pages": f.get("pages", ""), "Reasoning": f.get("reasoning", ""),
            "Depends_On": [safe_id(d) for d in f.get("depends_on", [])], "Competes_With": [safe_id(d) for d in f.get("competes_with", [])],
            "Taken_From": [safe_id(d) for d in f.get("baseline", [])], "Review_Status": (f.get("review") or {}).get("status", "draft"),
            "Evidence_Summary": f.get("evidence_summary", ""), "Cited_Sources_Printed": f.get("cited_sources", ""),
            "Source_Profile": profile})
        for bucket in ("forms", "protoforms"):
            for r in f.get("evidence", {}).get(bucket, []):
                if r.get("id"):
                    finding_forms.append({"ID": safe_id(f"{f['id']}_{r['id']}"), "Finding_ID": safe_id(f["id"]), "Form_ID": str(r["id"]),
                                          "Role": r.get("role") or "data", "Note": r.get("link_note") or ""})
        for c in f.get("evidence", {}).get("checks", []):
            if c.get("check_id"):
                checks_rows.append({"ID": safe_id(c["check_id"]), "Finding_ID": safe_id(f["id"]), "Question": c.get("question", ""),
                                    "Reading": c.get("reading", ""), "Caveats": [str(x) for x in c.get("caveats", [])]})
        for d in f.get("evidence", {}).get("discrepancies", []):
            if d.get("id"):
                row = differences.setdefault(str(d["id"]), {
                    "ID": safe_id(d["id"]), "Item": d.get("item", ""), "In_Document": d.get("paper", ""), "Elsewhere": d.get("other", ""),
                    "Compared": d.get("where", ""), "Note": d.get("note", ""), "Finding_IDs": []})
                if safe_id(f["id"]) not in row["Finding_IDs"]:
                    row["Finding_IDs"].append(safe_id(f["id"]))
        for n in f.get("needs", []) or []:
            needs_rows.append({"ID": safe_id(n["id"]), "Finding_ID": safe_id(f["id"]), "Description": n.get("description", ""),
                               "Status": n.get("status", ""), "Notes": n.get("notes", "")})

    # Checks can be linked to several findings; keep the first, like the explorer does.
    seen: set[str] = set()
    checks_rows = [c for c in checks_rows if not (c["ID"] in seen or seen.add(c["ID"]))]
    seen = set()
    finding_forms = [c for c in finding_forms if not (c["ID"] in seen or seen.add(c["ID"]))]

    bib = []
    for key in sorted(bib_printed):
        if key in reference["bib"]:
            bib.append(reference["bib"][key])
            continue
        printed = bib_printed[key]
        # The fullest spelling gives the author list ('Boiteau, Boiteau & Allorge-Boiteau', not 'BB&AB').
        fullest = max((ALIASES.get(source_key(p), p) for p in printed), key=lambda p: (len(re.findall(r",|&|\band\b", p)), len(p)))
        authors, year = author_year(fullest)
        authors = re.sub(r"\s*\bet al\b\.?", " and others", authors)
        authors = re.sub(r"\s*(?:,|&)\s*", " and ", authors).strip()
        where = sorted(bib_used_in.get(key, set()))
        note = ("Cited as " + ", ".join(f'"{p}"' for p in printed) + (f" in {', '.join(where)}" if where else "")
                + ". The full reference has not been transcribed into the Workbench.")
        title = next((m.group(3) for code, t in documents.items() if doc_key.get(code) == key
                      for m in [re.match(r"^(.*?)\s*\((\d{4}[a-z]?)\),\s*(.+)$", t)] if m), "")
        fields = [("author", authors), ("year", year), ("title", title), ("note", note if not title else "One of the documents of this inquiry.")]
        body = "".join(f"  {k} = {{{_bib_escape(v)}}},\n" for k, v in fields if v)
        bib.append(f"@misc{{{key},\n{body}}}")

    tables = {
        "languages.csv": [languages[k] for k in sorted(languages)],
        "parameters.csv": [parameters[k] for k in sorted(parameters)],
        "forms.csv": forms,
        "cognatesets.csv": [cognatesets[k] for k in sorted(cognatesets)],
        "cognates.csv": sorted(cognates, key=lambda c: c["ID"]),
        "findings.csv": finding_rows,
        "finding_forms.csv": finding_forms,
        "checks.csv": checks_rows,
        "differences.csv": [differences[k] for k in sorted(differences)],
        "source_readings.csv": [readings[k] for k in sorted(readings)],
        "evidence_needs.csv": needs_rows,
    }
    return {"tables": tables, "bib": "\n\n".join(bib) + "\n", "reference_files": reference["files"]}


def _csv(rows: list[dict], columns: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([c["name"] for c in columns])
    text = lambda v: "" if v is None else str(v)  # noqa: E731 - a null (an unresolved coordinate) is an empty cell
    for row in rows:
        w.writerow([c["separator"].join(text(v) for v in (row.get(c["name"]) or []) if v is not None)
                    if c.get("separator") else text(row.get(c["name"])) for c in columns])
    return out.getvalue()


def build_dataset(view: dict[str, Any], *, reference: dict[str, Any] | None = None, source_url: str = "") -> dict[str, str]:
    """File name -> text of a CLDF Wordlist (cldf/ folder) with a README, for one release snapshot."""
    built = build_tables(view, reference)
    tables, release, inquiry = built["tables"], view.get("release") or {}, view.get("inquiry") or {}
    label = inquiry.get("label") or "inquiry"
    meta_tables = []
    for component, url, columns, fks in SCHEMA:
        table: dict[str, Any] = {"url": url, "tableSchema": {"columns": columns, "primaryKey": ["ID"]}}
        if component:
            table["dc:conformsTo"] = TERMS + component
        if fks:
            table["tableSchema"]["foreignKeys"] = [{"columnReference": [col], "reference": {"resource": res, "columnReference": ["ID"]}}
                                                   for col, res in fks]
        meta_tables.append(table)
    derived = [{"dc:title": f"Release {release.get('release_id', '')} of the inquiry \"{label}\"",
                "dc:created": release.get("created_at", ""), "dc:identifier": release.get("digest", ""),
                **({"rdf:about": source_url} if source_url else {})}]
    for inp in ((view.get("integration") or {}).get("inputs") or []):
        derived.append({"dc:title": f"Inquiry \"{inp.get('label')}\" at revision {inp.get('revision')} ({inp.get('role')})"})
    for ref_file in built["reference_files"]:
        derived.append({"dc:title": f"Reference file {ref_file['path']}", "dc:identifier": "sha256:" + ref_file["sha256"]})
    metadata = {
        "@context": ["http://www.w3.org/ns/csvw", {"@language": "en"}],
        "dc:conformsTo": TERMS + "Wordlist",
        "dc:identifier": safe_id(f"{label}-{release.get('release_id', 'draft')}"),
        "dc:title": inquiry.get("title") or label,
        "dc:description": (f"Forms and reconstructions from the documents of the inquiry \"{label}\", with the "
                           "findings they support, the checks, the recorded differences and the source readings. "
                           + (view.get("notice") or "")).strip(),
        "dc:source": "sources.bib",
        "prov:wasGeneratedBy": [{"dc:title": BUILDER, "dc:description": "Research Workbench, app/inquiry/cldf.py"}],
        "prov:wasDerivedFrom": derived,
        "tables": meta_tables,
    }
    files = {"cldf/Wordlist-metadata.json": json.dumps(metadata, ensure_ascii=False, indent=1) + "\n",
             "cldf/sources.bib": built["bib"]}
    for _, url, columns, _ in SCHEMA:
        files["cldf/" + url] = _csv(tables[url], columns)
    files["README.md"] = _readme(view, tables, built["reference_files"], source_url)
    return files


def _readme(view: dict, tables: dict[str, list], reference_files: list[dict], source_url: str) -> str:
    release, inquiry = view.get("release") or {}, view.get("inquiry") or {}
    forms = tables["forms.csv"]
    proto = sum(f["Is_Reconstruction"] == "true" for f in forms)
    langs = tables["languages.csv"]
    with_code = sum(bool(lang.get("Glottocode")) for lang in langs)
    excluded = sum(f["Document_Status"] in NOT_COGNATE for f in forms)
    manuscript = [k for k, v in (view.get("documents") or {}).items() if "manuscript" in v.lower()]
    lines = [
        f"# {inquiry.get('title') or inquiry.get('label') or 'Inquiry'}", "",
        f"A CLDF Wordlist made by the Research Workbench ({BUILDER}) from release `{release.get('release_id', '')}` "
        f"of the inquiry `{inquiry.get('label', '')}`, created {release.get('created_at', '')}, digest "
        f"`{str(release.get('digest', ''))[:16]}`." + (f" Source: {source_url}" if source_url else ""), "",
        "## Contents", "",
        "| File | What | Rows |", "|---|---|---|",
        f"| `cldf/languages.csv` | Languages ({len(langs) - sum(lang['Is_Proto'] == 'true' for lang in langs)} places, "
        f"{sum(lang['Is_Proto'] == 'true' for lang in langs)} proto-languages), with coordinates; {with_code} with a Glottocode | {len(langs)} |",
        f"| `cldf/parameters.csv` | Glosses as printed (no Concepticon mapping) | {len(tables['parameters.csv'])} |",
        f"| `cldf/forms.csv` | {len(forms) - proto} attested forms and {proto} reconstructions, with document, page, cited source, transcription and source readings | {len(forms)} |",
        f"| `cldf/cognatesets.csv`, `cldf/cognates.csv` | The documents' own sets ('Set A', '*kunij', ...) and their members | {len(tables['cognatesets.csv'])}, {len(tables['cognates.csv'])} |",
        f"| `cldf/findings.csv` | Every claim of the release: the documents' findings and any questions or candidate explanations | {len(tables['findings.csv'])} |",
        f"| `cldf/finding_forms.csv` | Which forms each claim is linked to, and in what role | {len(tables['finding_forms.csv'])} |",
        f"| `cldf/checks.csv` | What the rebuilt data shows for a claim, with caveats | {len(tables['checks.csv'])} |",
        f"| `cldf/differences.csv` | Differences recorded between versions of the same material | {len(tables['differences.csv'])} |",
        f"| `cldf/source_readings.csv` | Forms read against a page image of a source, with the verdict | {len(tables['source_readings.csv'])} |",
        f"| `cldf/evidence_needs.csv` | Evidence still needed to decide between candidate explanations | {len(tables['evidence_needs.csv'])} |",
        "| `cldf/sources.bib` | The documents and the sources they cite | |", "",
        "## Provenance", "",
        "- Each form keeps the document it was transcribed from (`Document`, `Dataset`, `Page`), the source that document "
        "cites for it (`Cited_Source`, as printed), how it was transcribed (`Transcription`) and whether the transcription "
        "was checked against the document (`Verification`).",
        "- A reconstruction's record does not name its document; it is taken from the package file that lists the record "
        "(`k2010/`, `kr2007/` or the Table 5 dataset), and the file is listed below.",
        "- `Source` lists the document with its page first, then the cited sources. Spelling variants of one reference share a "
        "key; corrections taken from the package: Hidikata → Hijikata 1984, Adbert → Albert 1977, Sofus → Christiansen 1975, "
        "BB&AB → Boiteau, Boiteau & Allorge-Boiteau 1997. Entries without a title have not been transcribed in full; "
        "titles reused from the Table 5 dataset's `sources.bib` are, as that file says, unverified leads.",
        "- `source_readings.csv` gives each reading of a form against a source page: `supports`, `differs`, or "
        "`not_checked` while provisional. `Reading_Record` names the record with the full observation.",
    ]
    for inp in ((view.get("integration") or {}).get("inputs") or []):
        lines.append(f"- Input: the {inp.get('role')} inquiry `{inp.get('label')}` at revision {inp.get('revision')}.")
    for ref_file in reference_files:
        lines.append(f"- Reference file `{ref_file['path']}`, SHA-256 `{ref_file['sha256'][:16]}…`.")
    lines += [
        "", "## Read with care", "",
        "- Values are as printed in the documents. Nothing in this dataset has been reviewed yet unless `findings.csv` "
        "says so (`Review_Status`).",
        f"- Cognate sets are the documents' groupings. {excluded} forms that the documents judge a chance resemblance, "
        "unrelated or another etymon are in `forms.csv` (see `Document_Status`) but not in `cognates.csv`. Borrowed forms "
        "stay in their set with `Document_Status` = borrowed.",
        "- A Glottocode is given only where the owner's reference workbook matched the language itself, or where the "
        "Table 5 dataset checked it on Glottolog. Coordinates are representative points, not language areas.",
        "- Counting citations is not counting independent observations; which cited sources share an origin has not "
        "been established.",
    ]
    if manuscript:
        lines.append(f"- {', '.join(manuscript)} {'is an unpublished manuscript' if len(manuscript) == 1 else 'are unpublished manuscripts'}. "
                     "No licence has been set; ask the owner before redistributing.")
    else:
        lines.append("- No licence has been set; ask the owner before redistributing.")
    lines += ["", "## Validate", "", "```", "pip install pycldf", "cldf validate cldf/Wordlist-metadata.json", "```", ""]
    return "\n".join(lines)


def dataset_zip(view: dict[str, Any], *, reference: dict[str, Any] | None = None, source_url: str = "") -> bytes:
    """The dataset as a zip with one top-level folder; fixed timestamps, so the same input gives the same bytes."""
    files = build_dataset(view, reference=reference, source_url=source_url)
    release, inquiry = view.get("release") or {}, view.get("inquiry") or {}
    folder = safe_id(f"{inquiry.get('label', 'inquiry')}-{release.get('release_id', 'draft')}-cldf")
    stamp = tuple(int(x) for x in re.findall(r"\d+", str(release.get("created_at") or ""))[:6]) or (1980, 1, 1, 0, 0, 0)
    stamp = stamp if len(stamp) == 6 and stamp[0] >= 1980 else (1980, 1, 1, 0, 0, 0)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{folder}/{name}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[name].encode("utf-8"))
    return out.getvalue()
