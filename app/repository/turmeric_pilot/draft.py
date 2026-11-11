"""Pre-filled specialist edition draft from an accepted graph, and its spreadsheet review round trip.

The draft copies ids and quoted values only. Judgments (sense class, place, set, references, checks) are left for
the reviewer; the server still validates everything through EditionInput and _bind_records.
"""

import csv
import io
import re

_LEXICAL_PREDICATES = {"has_sense", "attested_in_variety", "records_word_form"}
_CONTEXT_TYPES = {"CultivationObservation": "cultivation", "TradeObservation": "trade",
                  "ArchaeologicalObservation": "archaeology"}
_ACCEPTED = "accepted_for_inclusion"
_HELPERS = ("_quote", "_locator", "_trade_from", "_trade_to")
CSV_COLUMNS = ["row", "original_form", "quote", "sense_description", "sense_class", "use", "english_gloss", "referent",
               "language_variety", "reported_place", "place_id", "etymological_set", "cited_references",
               "source_family", "start_year", "end_year", "gis_cleared", "verification_status",
               "verification_reference", "checked_by", "verification_locator", "verification_note"]
_BOOLEANS = {"yes": True, "true": True, "1": True, "no": False, "false": False, "0": False}


def _label(entities, claim):
    if claim.get("object_id") is not None:
        entity = entities.get(claim["object_id"])
        return entity["label_original"] if entity else claim["object_id"]
    value = claim.get("value")
    return None if value is None else str(value)


def _joined(labels):
    unique = sorted({label for label in labels if label})
    return "; ".join(unique) or None


def draft_edition(graph: dict) -> dict:
    evidence = sorted(graph["evidence"], key=lambda row: row["evidence_id"])
    entities = {row["entity_id"]: row for row in graph["entities"]}
    assertions = sorted(graph["assertions"], key=lambda row: row["assertion_id"])
    usable = [row for row in evidence if row.get("unit_id") and row.get("verification") == "exact_substring_checked"]
    attestations, contexts, placed = [], [], set()

    for anchor in usable:
        text = anchor["text"]
        # Positive claims of the same source version that cite this evidence; _bind_records accepts these.
        cited = [claim for claim in assertions
                 if claim["inclusion_review_status"] == _ACCEPTED and claim["polarity"] == "positive"
                 and claim["source_version_id"] == anchor["source_version_id"]
                 and anchor["evidence_id"] in claim["evidence_ids"]]
        anchored = [claim for claim in cited if claim["epistemic_kind"] == "source_report"
                    and claim["subject_id"] in entities]
        by_subject = {}
        for claim in cited:
            by_subject.setdefault(claim["subject_id"], []).append(claim)

        forms = {}
        for claim in anchored:
            entity = entities[claim["subject_id"]]
            if (entity["entity_type"] == "WordForm" and claim["predicate"] in _LEXICAL_PREDICATES
                    and entity["label_original"] in text
                    and (claim["predicate"] != "records_word_form"
                         or ("object_id" not in claim and claim.get("value") == entity["label_original"]))):
                forms[entity["entity_id"]] = entity
        slot = 0
        for entity in sorted(forms.values(), key=lambda e: (text.find(e["label_original"]), e["entity_id"])):
            own = by_subject.get(entity["entity_id"], [])
            senses = sorted({claim["object_id"] for claim in own
                             if claim["predicate"] == "has_sense" and claim.get("object_id") in entities})
            variety = _joined(_label(entities, c) for c in own if c["predicate"] == "attested_in_variety")
            for sense_id in senses or [None]:
                sense_claims = by_subject.get(sense_id, []) if sense_id else []
                attestations.append({
                    "evidence_id": anchor["evidence_id"],
                    "assertion_ids": sorted({c["assertion_id"] for c in [*own, *sense_claims]
                                         if not (c["predicate"] == "has_sense" and c.get("object_id") not in (sense_id, None)
                                                 and c["subject_id"] == entity["entity_id"])}),
                    "row_slot": slot, "original_form": entity["label_original"],
                    "sense_description": entities[sense_id]["label_original"] if sense_id else "",
                    "language_variety": variety,
                    "reported_place": _joined(_label(entities, c) for c in sense_claims if c["predicate"] == "sense_reported_at"),
                    "referent": _joined(_label(entities, c) for c in sense_claims if c["predicate"] == "sense_refers_to"),
                    "sense_class": "unclear", "source_family": None, "place_id": None, "etymological_set": None,
                    "use": None, "english_gloss": None, "cited_references": [], "gis_cleared": False,
                    "date": None, "verification": None,
                    "_quote": text, "_locator": anchor["locator"],
                })
                placed.update(attestations[-1]["assertion_ids"])
                slot += 1

        observations = {claim["subject_id"] for claim in anchored
                        if entities[claim["subject_id"]]["entity_type"] in _CONTEXT_TYPES}
        for slot, subject_id in enumerate(sorted(observations)):
            entity, own = entities[subject_id], by_subject[subject_id]
            def places(*predicates):
                return sorted({_label(entities, c) for c in own if c["predicate"] in predicates} - {None})
            kind = _CONTEXT_TYPES[entity["entity_type"]]
            row = {"evidence_id": anchor["evidence_id"], "assertion_ids": sorted(c["assertion_id"] for c in own),
                   "row_slot": slot, "kind": kind, "label": entity["label_original"],
                   "place_label": _joined(places("reported_at", "trade_from", "trade_to")),
                   "place_ids": [], "origin_place_ids": [], "destination_place_ids": [], "route_documented": False,
                   "source_family": None, "cited_references": [], "gis_cleared": False, "date": None,
                   "verification": None, "_quote": text, "_locator": anchor["locator"]}
            if kind == "trade":
                row["_trade_from"], row["_trade_to"] = places("trade_from"), places("trade_to")
            contexts.append(row)
            placed.update(row["assertion_ids"])

    skipped = [{"assertion_id": claim["assertion_id"], "reason": _skip_reason(claim, graph, entities)}
               for claim in assertions if claim["assertion_id"] not in placed]
    order = lambda row: (row["evidence_id"], row["row_slot"])
    return {"attestations": sorted(attestations, key=order), "contexts": sorted(contexts, key=order), "skipped": skipped}


def _skip_reason(claim, graph, entities):
    evidence = {row["evidence_id"]: row for row in graph["evidence"]}
    if claim["inclusion_review_status"] != _ACCEPTED:
        return f"not accepted for inclusion (status: {claim['inclusion_review_status']})"
    if claim["polarity"] != "positive":
        return f"{claim['polarity']} polarity cannot support a row"
    cited = [evidence[key] for key in claim["evidence_ids"] if key in evidence]
    if not cited:
        return "cites no evidence in the graph"
    cited = [row for row in cited if row.get("verification") == "exact_substring_checked" and row.get("unit_id")]
    if not cited:
        return "evidence is not exact-checked or has no unit id"
    if not any(row["source_version_id"] == claim["source_version_id"] for row in cited):
        return "source version differs from its evidence"
    entity = entities.get(claim["subject_id"])
    if not entity or entity["entity_type"] not in {"WordForm", "Sense", *_CONTEXT_TYPES}:
        return "subject is not a word form or observation"
    return "no anchored word form or observation row on this evidence"


def draft_to_csv(draft: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    blank = lambda value: "" if value is None else value
    for row in draft["attestations"]:
        date, check = row.get("date") or {}, row.get("verification") or {}
        writer.writerow([
            f"{row['evidence_id']}#{row['row_slot']}", row["original_form"], row.get("_quote", ""),
            blank(row["sense_description"]), row["sense_class"], blank(row.get("use")), blank(row.get("english_gloss")),
            blank(row.get("referent")), blank(row.get("language_variety")), blank(row.get("reported_place")),
            blank(row.get("place_id")), blank(row.get("etymological_set")), ";".join(row.get("cited_references") or []),
            blank(row.get("source_family")), blank(date.get("start_year")), blank(date.get("end_year")),
            "yes" if row.get("gis_cleared") else "no", blank(check.get("status")), blank(check.get("reference")),
            blank(check.get("checked_by")), blank(check.get("locator")), blank(check.get("note")),
        ])
    return out.getvalue()


def _public(row):
    return {key: value for key, value in row.items() if not key.startswith("_")}


def apply_review_csv(draft: dict, csv_text: str, *, reviewed_by: str) -> dict:
    drafted = {f"{row['evidence_id']}#{row['row_slot']}": row for row in draft["attestations"]}
    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    if missing := [name for name in CSV_COLUMNS if name not in (reader.fieldnames or [])]:
        raise ValueError(f"Review CSV is missing columns: {', '.join(missing)}")
    cells = lambda record, name: (record.get(name) or "").strip() or None
    reviewed = {}
    for record in reader:
        key = (record["row"] or "").strip()
        if key not in drafted:
            raise ValueError(f"Row {key!r} is not in the draft")
        if key in reviewed:
            raise ValueError(f"Row {key!r} appears more than once")
        base = drafted[key]
        if (record["original_form"] or "") != base["original_form"]:
            raise ValueError(f"Row {key!r}: original_form was changed")
        years = {}
        for name in ("start_year", "end_year"):
            text = cells(record, name)
            if text is not None and not re.fullmatch(r"-?\d+", text):
                raise ValueError(f"Row {key!r}: {name} must be a whole year, got {text!r}")
            years[name] = None if text is None else int(text)
        flag = cells(record, "gis_cleared")
        if flag is not None and flag.lower() not in _BOOLEANS:
            raise ValueError(f"Row {key!r}: gis_cleared must be yes or no, got {flag!r}")
        status = cells(record, "verification_status")
        check = {"status": status or "not_checked", "reference": cells(record, "verification_reference"),
                 "checked_by": cells(record, "checked_by"), "locator": cells(record, "verification_locator"),
                 "note": cells(record, "verification_note")}
        unchecked = status in (None, "not_checked") and not any(check[name] for name in ("reference", "checked_by", "locator", "note"))
        row = _public(base)
        row.update({
            # required fields keep a draft/empty value when blank so that EditionInput reports them
            "sense_description": cells(record, "sense_description") or "",
            "sense_class": cells(record, "sense_class") or base["sense_class"],
            "use": cells(record, "use"), "english_gloss": cells(record, "english_gloss"),
            "referent": cells(record, "referent"), "language_variety": cells(record, "language_variety"),
            "reported_place": cells(record, "reported_place"), "place_id": cells(record, "place_id"),
            "etymological_set": cells(record, "etymological_set"),
            "cited_references": [part.strip() for part in (record["cited_references"] or "").split(";") if part.strip()],
            "source_family": cells(record, "source_family"),
            "date": years if any(value is not None for value in years.values()) else None,
            "gis_cleared": bool(flag) and _BOOLEANS[flag.lower()],
            "verification": None if unchecked else check,
        })
        reviewed[key] = row
    return {"reviewed_by": reviewed_by,
            "attestations": [reviewed[key] for key in drafted if key in reviewed],
            "contexts": [_public(row) for row in draft["contexts"]]}
