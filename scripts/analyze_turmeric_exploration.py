#!/usr/bin/env python3
"""Audit the draft Turmeric evidence package without altering research records.

Uses only the standard library. Counts describe this selected package, not the
languages, plants or historical events beyond it. Outputs are draft audit leads.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def audit(package: Path) -> dict:
    inputs: dict[str, str] = {}
    issues: list[dict] = []

    def read_bytes(relative: str) -> bytes:
        content = (package / relative).read_bytes()
        inputs[relative] = hashlib.sha256(content).hexdigest()
        return content

    def read_csv(relative: str) -> list[dict]:
        text = read_bytes(relative).decode("utf-8-sig")
        parsed = list(csv.reader(io.StringIO(text, newline="")))
        header = parsed[0]
        valid = []
        for record_index, values in enumerate(parsed[1:], 1):
            if len(values) != len(header):
                issues.append({
                    "kind": "csv_column_count", "file": relative,
                    "record_index": record_index,
                    "record_id": values[0] if values else None,
                    "expected_columns": len(header), "actual_columns": len(values),
                    "action": "Excluded from parsed-record statistics; source unchanged.",
                })
                continue
            valid.append(dict(zip(header, values)))
        return valid

    def read_json(relative: str):
        return json.loads(read_bytes(relative))

    def frequency(values) -> dict:
        return dict(sorted(Counter(values).items()))

    def ids_by(rows: list[dict], key: str, id_key: str) -> dict:
        result = defaultdict(set)
        for row in rows:
            result[row[key]].add(row[id_key])
        return {key: sorted(value) for key, value in sorted(result.items())}

    forms = read_csv("table5_dataset/cldf/forms.csv")
    languages = read_csv("table5_dataset/cldf/languages.csv")
    language_by_id = {row["ID"]: row for row in languages}
    by_printed_row = defaultdict(list)
    for form in forms:
        by_printed_row[form["Row_ID"]].append(form)
    assumed = [row for row in forms if row["Concept_Basis"] != "printed"]
    by_set = {}
    for set_id in sorted({row["Set"] for row in forms}):
        mine = [row for row in forms if row["Set"] == set_id]
        printed_only = [row for row in mine if row["Concept_Basis"] == "printed"]
        place_ids = sorted({row["Language_ID"] for row in mine})
        source_rows = {}
        for row in mine:
            source_rows[row["Row_ID"]] = row["Source_Printed"]
        source_ids = defaultdict(set)
        for row_id, citations in source_rows.items():
            for citation in citations.split(";"):
                source_ids[citation.strip()].add(row_id)
        by_set[set_id] = {
            "printed_rows": len({row["Row_ID"] for row in mine}),
            "lexical_readings": len({(row["Row_ID"], row["Form"]) for row in mine}),
            "sense_records": len(mine),
            "senses_all_row_ids": ids_by(mine, "Parameter_ID", "Row_ID"),
            "senses_printed_only_row_ids": ids_by(printed_only, "Parameter_ID", "Row_ID"),
            "excluded_from_printed_only_record_ids": [row["ID"] for row in mine if row["Concept_Basis"] != "printed"],
            "places": len(place_ids), "place_ids": place_ids,
            "island_type_place_counts": frequency(language_by_id[key]["Island_Type"] for key in place_ids),
            "source_cited_row_ids": {key: sorted(value) for key, value in sorted(source_ids.items())},
        }

    coordinates = defaultdict(list)
    for row in languages:
        if row["Latitude"] and row["Longitude"]:
            coordinates[(float(row["Latitude"]), float(row["Longitude"]))].append(row["ID"])
    date_rows = read_csv("reference_data/proto_dates_and_homelands.csv")
    context = {row["fact_id"]: row for row in read_csv("context_facts.csv")}
    corroboration = read_json("table5_dataset/corroboration.json")
    cor_by_row = defaultdict(list)
    for check in corroboration:
        if check.get("row_id"):
            cor_by_row[check["row_id"]].append(check)
    connections = read_csv("graph_connections/connections.csv")
    quackenbush = read_csv("graph_connections/quackenbush_table5_check.csv")
    graph_report = read_bytes("graph_connections/REPORT.md").decode("utf-8")
    bundle = read_json("findings_bundle.json")
    kr_forms = read_csv("kr2007/forms.csv")
    al_forms = read_csv("k2010/forms.csv")

    set_places = {key: set(value["place_ids"]) for key, value in by_set.items()}
    dual_rows = [{
        "row_id": row_id, "record_ids": [row["ID"] for row in rows],
        "form_readings": sorted({row["Form"] for row in rows}),
        "senses": sorted({row["Parameter_ID"] for row in rows}),
        "printed_gloss": rows[0]["Comment"],
    } for row_id, rows in sorted(by_printed_row.items())
        if len({row["Parameter_ID"] for row in rows}) > 1]

    cf11 = context.get("CF-11", {})
    d_row27 = [row for row in by_printed_row.get("T5-27", [])
               if row["Set"] == "D" and row["Concept_Basis"] == "printed"]
    # Recognise the package's explicit exclusion, not arbitrary prose semantics.
    # Qualified/reworded claims require reading rather than an automated verdict.
    cf11_statement = cf11.get("statement", "").strip()
    if ({row["Parameter_ID"] for row in d_row27} >= {"turmeric_plant", "turmeric_product"}
            and "powdered dye" in cf11_statement
            and cf11_statement.endswith("and no reflex of *yaŋo does.")):
        row27_names = sorted({row["Language_Printed"] for row in d_row27})
        row27_forms = sorted({row["Form"] for row in d_row27})
        issues.append({
            "kind": "interpretation_vs_record", "context_fact_id": "CF-11",
            "statement": cf11["statement"], "record_ids": [row["ID"] for row in d_row27],
            "observation": f"The printed {' / '.join(row27_names)} {' / '.join(row27_forms)} row includes both plant and powdered dye, although the context fact says no *yaŋo reflex names powdered dye.",
            "next_step": "Compare original Table 5, Glassman and the cited source argument; preserve both readings pending specialist review.",
        })
    cf05 = context.get("CF-05", {})
    if cf05.get("statement", "").strip() == "Turmeric grows only on high islands." and cf05.get("note", "").strip():
        issues.append({
            "kind": "qualified_ecological_premise", "context_fact_id": "CF-05",
            "statement": cf05["statement"], "existing_qualification": cf05["note"],
            "next_step": "Separate plant survival, cultivation, rhizome productivity and powder production; do not code an atoll plant word as an ecological contradiction.",
        })
    q_frequency = frequency(row["verdict"] for row in quackenbush)
    if "**8 rows match by dialect:**" in graph_report and q_frequency.get("supports") != 8:
        issues.append({
            "kind": "report_csv_count_difference", "file": "graph_connections/REPORT.md",
            "report_wording": "8 rows match by dialect", "csv_verdict_counts": q_frequency,
            "note": "The report groups verdicts differently from the CSV. Use explicit CSV categories rather than an unqualified eight confirmed rows.",
        })

    return {
        "audit_version": 1,
        "status": "draft_awaiting_review",
        "scope": "Read-only descriptive audit of the canonical findings file package; no source verification or scientific acceptance is implied.",
        "units": {
            "printed_row": "Unique Row_ID in Table 5; each row counts once in the denominator.",
            "lexical_reading": "Unique (Row_ID, Form); printed alternatives count separately.",
            "sense_record": "One CSV record; a lexical reading with two senses can occur twice.",
            "place": "Package Language_ID label; area labels may share coordinates with another label.",
            "source": "Cited publication string, not an independent observation or verified field event.",
        },
        "table5": {
            "printed_rows": len(by_printed_row),
            "lexical_readings": len({(row["Row_ID"], row["Form"]) for row in forms}),
            "sense_records": len(forms),
            "places": len({row["Language_ID"] for row in forms}),
            "by_set": by_set,
            "rows_with_multiple_lexical_readings": {
                row_id: sorted({row["Form"] for row in rows})
                for row_id, rows in sorted(by_printed_row.items())
                if len({row["Form"] for row in rows}) > 1
            },
            "rows_with_multiple_senses": dual_rows,
            "assumed_sense_records": [{key: row[key] for key in ["ID", "Row_ID", "Form", "Set", "Parameter_ID", "Concept_Basis", "Comment"]} for row in assumed],
            "set_cooccurrence": {
                "B_and_C": sorted(set_places["B"] & set_places["C"]),
                "C_without_B_in_table": sorted(set_places["C"] - set_places["B"]),
                "B_without_C_in_table": sorted(set_places["B"] - set_places["C"]),
                "B_and_D": sorted(set_places["B"] & set_places["D"]),
                "C_and_E": sorted(set_places["C"] & set_places["E"]),
                "caveat": "Missing rows are unsampled or unreported, not demonstrated lexical absence, replacement, contemporaneity or borrowing direction.",
            },
        },
        "place_coverage": {
            "denominator_place_labels": len(languages),
            "island_type_counts": frequency(row["Island_Type"] for row in languages),
            "precision_counts": frequency(row["Precision"] for row in languages),
            "missing_coordinate_place_ids": sorted(row["ID"] for row in languages if not row["Latitude"] or not row["Longitude"]),
            "unknown_island_type_place_ids": sorted(row["ID"] for row in languages if row["Island_Type"] == "unknown"),
            "flagged_places": [{key: row[key] for key in ["ID", "Precision", "Island_Type", "Flag", "Coord_Source"]} for row in languages if row["Flag"]],
            "shared_coordinate_groups": [sorted(ids) for _, ids in sorted(coordinates.items()) if len(ids) > 1],
            "caveat": "Coordinates and island classes belong to heterogeneous point/area labels. Great-circle proximity alone cannot identify historical routes or distinguish phylogeny from exchange.",
        },
        "source_coverage": {
            "table5_denominator_rows": len(by_printed_row),
            "historical_corroboration_entries": len(corroboration),
            "entries_with_row_ids": sum(bool(row.get("row_id")) for row in corroboration),
            "row_ids_with_any_check_record": len(cor_by_row),
            "row_ids_without_check_record": sorted(set(by_printed_row) - set(cor_by_row)),
            "row_ids_by_recorded_verdict": {
                verdict: sorted(row_id for row_id, checks in cor_by_row.items() if any(check["verdict"] == verdict for check in checks))
                for verdict in sorted({row["verdict"] for checks in cor_by_row.values() for row in checks})
            },
            "quackenbush_newer_draft_audit": {
                "denominator_rows": len(quackenbush), "verdict_counts": q_frequency,
                "row_ids_by_verdict": ids_by(quackenbush, "verdict", "row_id"),
                "caveat": "These draft checks are a separate artifact and do not revise corroboration.json or constitute human review. PDF page indexes differ from printed page numbers.",
            },
            "kr2007_form_record_denominator": len(kr_forms),
            "kr2007_source_string_counts": frequency(row["Source_Printed"] for row in kr_forms),
            "k2010_alocasia_record_denominator": len(al_forms),
            "k2010_alocasia_source_string_counts": frequency(row["Source_Printed"] for row in al_forms),
            "caveat": "A source-check record marked not_checked does not mean verified. Verdict groups can overlap per row. Multiple citations and extracted graph edges can reproduce the same underlying source; count independent source lineages only after tracing them.",
        },
        "time_and_botanical_limits": {
            "proto_date_record_denominator": len(date_rows),
            "proto_date_records": [{key: row[key] for key in ["ID", "Proto-language", "Estimated date", "Dating target and method", "Contextual date (not a direct proto-language date)", "Cautions"]} for row in date_rows],
            "notes": [
                "No dates were converted to numeric bounds. Source BP, years-ago, BCE and undated statements retain their original reference frames and cautions.",
                "Proto-language dates do not directly date a crop's arrival, a word's borrowing, or the historical use of a plant. Publication dates are also not observation dates.",
                "Modern herbarium attestations can support current species/name/place associations but do not establish prehistoric presence or transport direction.",
                "An inherited lexical root can change referent; regularity alone does not demonstrate transport of the same botanical taxon.",
                "Botanical names and identifications must remain as printed until checked against current taxonomic authority and, where possible, specimen vouchers.",
            ],
        },
        "graph_leads": {
            "valid_connection_records": len(connections),
            "connection_record_ids": [row["connection_id"] for row in connections],
            "status_counts": frequency(row["status"] for row in connections),
            "relation_counts": frequency(row["relation"] for row in connections),
            "new_or_qualified_leads": [row for row in connections if row["relation"] in {"gap", "extends", "check", "context"}],
            "scope": "Machine graph candidates and text-search connections are discovery aids. Only existing package artifacts were read; original page images and external sources were not reverified by this audit.",
            "caveats": [
                "Graph node/edge counts are not evidence counts or independent corroborations.",
                "Cognate-looking strings, OCR matches and paths through shared plant/sense nodes do not establish cognacy, inheritance or contact.",
                "A Proto-Chuukic reconstruction permits testing inheritance within Chuukic alongside borrowing outside it; the geographic origin of a product or crop requires separate evidence.",
            ],
        },
        "bundle_inventory": {
            "bundle_version": bundle["bundle_version"], "generated_at": bundle["generated_at"],
            "status": bundle["status"], "finding_count": len(bundle["findings"]),
            "finding_status_counts": frequency(row["status"] for row in bundle["findings"]),
            "place_count": len(bundle["places"]),
        },
        "issues_and_review_leads": issues,
        "input_sha256": dict(sorted(inputs.items())),
        "reproduce": "python3 scripts/analyze_turmeric_exploration.py --package docs/turmeric/findings --output docs/turmeric/exploration/baseline_audit.json",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=ROOT / "docs/turmeric/findings")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/turmeric/exploration/baseline_audit.json")
    args = parser.parse_args()
    result = audit(args.package.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}: {result['table5']['printed_rows']} printed rows, "
          f"{result['table5']['lexical_readings']} lexical readings, "
          f"{result['table5']['sense_records']} sense records; "
          f"{len(result['issues_and_review_leads'])} audit issues/leads.")


if __name__ == "__main__":
    main()
