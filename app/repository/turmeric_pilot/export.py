"""Turn one approved edition and its GIS layers into CLDF tables for a map catalog (pure, standard library)."""

import csv
from hashlib import sha256
import io
import json
import re

_DATASET = re.compile(r"^[a-z0-9_]{1,64}$")
_CLDF = "http://cldf.clld.org/v1.0/terms.rdf#"
SENSE_NAMES = {"plant": "turmeric (plant)", "processed_product": "turmeric (processed product)",
               "other_referent": "turmeric term (other referent)", "unclear": "turmeric (sense unclear)"}
LANGUAGE_COLUMNS = ["ID", "Name", "Glottocode", "Glottolog_Name", "ISO639P3code", "Macroarea", "Latitude", "Longitude",
                    "Family", "SubGroup", "Place_ID", "Place_Kind", "Island_Type", "Geometry_Precision",
                    "Geometry_Basis", "Language_Variety"]
PARAMETER_COLUMNS = ["ID", "Name", "Concepticon_ID", "Concepticon_Gloss", "Comment"]
FORM_COLUMNS = ["ID", "Local_ID", "Language_ID", "Parameter_ID", "Value", "Form", "Segments", "Comment", "Source",
                "Cognacy", "Loan", "Etymological_Set", "Verification_Status", "Start_Year", "End_Year",
                "Citation_Evidence_ID", "Citation_Title"]
COGNATE_COLUMNS = ["ID", "Form_ID", "Form", "Cognateset_ID", "Doubt", "Cognate_Detection_Method", "Source",
                   "Alignment", "Alignment_Method", "Alignment_Source", "Segment_Slice", "Comment"]
COGNATESET_COLUMNS = ["ID", "Description", "Source", "Comment"]
RECONSTRUCTION_COLUMNS = ["ID", "Proto_Language", "Form", "Gloss", "Cognateset_ID", "Source"]
ARCHAEOLOGY_COLUMNS = ["ID", "Name", "Latitude", "Longitude", "Description", "Media_URL", "Date", "Kind", "Place_IDs",
                       "Start_Year", "End_Year", "Source", "Verification_Status"]
_PROPERTY_URLS = {"ID": "id", "Name": "name", "Glottocode": "glottocode", "Latitude": "latitude",
                  "Longitude": "longitude", "Language_ID": "languageReference", "Parameter_ID": "parameterReference",
                  "Value": "value", "Form": "form", "Source": "source", "Form_ID": "formReference",
                  "Cognateset_ID": "cognatesetReference", "Comment": "comment", "Description": "description"}


def _csv(columns, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    for row in sorted(rows, key=lambda r: r["ID"]):
        writer.writerow(["" if row.get(c) is None else row.get(c) for c in columns])
    return out.getvalue().encode("utf-8")


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _number(value):
    return repr(float(value) or 0.0)


def representative_point(geometry):
    """(longitude, latitude) of a Point, or the mean of a polygon's first exterior ring; None for other types."""
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "Point":
        return tuple(coordinates)
    if kind in {"Polygon", "MultiPolygon"}:
        ring = (coordinates if kind == "Polygon" else coordinates[0])[0][:-1]
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return None


def _years(properties):
    return ["" if properties.get(k) is None else str(properties[k]) for k in ("start_year", "end_year")]


def _date(properties):
    start, end = _years(properties)
    if start and end and start != end:
        return f"{start}–{end}"
    return start or end


def _features(layers, name):
    return sorted(layers.get(name, {}).get("features", []), key=lambda f: f["id"])


def _table_schema(url, columns, conforms=None):
    schema = {"columns": [{"name": c, "titles": c, **({"propertyUrl": _CLDF + _PROPERTY_URLS[c]}
                                                      if c in _PROPERTY_URLS else {}),
                           **({"datatype": "decimal"} if c in {"Latitude", "Longitude"} and url == "languages.csv"
                              else {}),
                           **({"separator": ";"} if c == "Source" and url != "cognatesets.csv" else {})}
                          for c in columns], "primaryKey": ["ID"]}
    table = {"url": url, "tableSchema": schema}
    if conforms:
        table["dc:conformsTo"] = _CLDF + conforms
    return table


def _metadata(dataset):
    tables = [("languages.csv", LANGUAGE_COLUMNS, "LanguageTable"), ("parameters.csv", PARAMETER_COLUMNS, "ParameterTable"),
              ("forms.csv", FORM_COLUMNS, "FormTable"), ("cognates.csv", COGNATE_COLUMNS, "CognateTable"),
              ("cognatesets.csv", COGNATESET_COLUMNS, None), ("reconstructions.csv", RECONSTRUCTION_COLUMNS, None)]
    return {"@context": ["http://www.w3.org/ns/csvw", {"@language": "en"}], "dc:conformsTo": _CLDF + "Wordlist",
            "dc:title": dataset, "dc:source": "sources.bib",
            "tables": [_table_schema(url, columns, conforms) for url, columns, conforms in tables]}


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _bib(references):
    escape = lambda text: text.replace("{", "\\{").replace("}", "\\}")
    return "".join(f"@misc{{{ref['key']},\n  note = {{{escape(ref['citation'])}}}\n}}\n\n"
                   for ref in sorted(references, key=lambda r: r["key"])).encode("utf-8")


def _dataset_name(edition, dataset, allow_synthetic):
    synthetic = bool(edition.get("synthetic"))
    if synthetic and not allow_synthetic:
        raise ValueError("Refusing to export a synthetic edition without allow_synthetic")
    name = dataset if dataset is not None else "turmeric_" + edition["edition_id"][:12]
    if synthetic and dataset is None:
        name = "synthetic_" + name
    if not isinstance(name, str) or not _DATASET.fullmatch(name):
        raise ValueError("The dataset name must match ^[a-z0-9_]{1,64}$")
    if synthetic and not name.startswith("synthetic_"):
        raise ValueError("The dataset name of a synthetic edition must start with synthetic_")
    return name


def build_catalog_dataset(edition, layers, *, dataset=None, parameter_labels=None, allow_synthetic=False):
    name = _dataset_name(edition, dataset, allow_synthetic)
    context = name + "_context"
    places = {p["key"]: p for p in edition.get("places") or []}
    set_keys = {s["key"] for s in edition.get("sets") or []}
    references = {r["key"] for r in edition.get("references") or []}
    sets = {s["key"]: s for s in edition.get("sets") or []}
    labels = {**SENSE_NAMES, **(parameter_labels or {})}
    warnings, skipped = set(), {"attestations_without_single_place": 0, "attestations_without_point": 0,
                                "trade_lines": 0, "context_without_point": 0}

    location_groups = {}
    for feature in _features(layers, "attestations"):
        props = feature["properties"]
        place_ids = props.get("place_ids") or []
        point = representative_point(feature["geometry"])
        if len(place_ids) != 1:
            skipped["attestations_without_single_place"] += 1
            warnings.add(f"Skipped attestation {feature['id']}: it names {len(place_ids)} places, not exactly one")
            continue
        if point is None:
            skipped["attestations_without_point"] += 1
            warnings.add(f"Skipped attestation {feature['id']}: its geometry has no representative point")
            continue
        variety = props.get("language_variety") or None
        key = (place_ids[0], variety)
        longitude, latitude = map(_number, point)
        precision, basis = props.get("geometry_precision") or "", props.get("geometry_basis") or ""
        location_key = (longitude, latitude, precision, basis)
        locations = location_groups.setdefault(key, {})
        place = places.get(place_ids[0])
        if location_key not in locations:
            locations[location_key] = ({
                "Name": place["name"] if place else props.get("place") or place_ids[0],
                "Glottocode": (place or {}).get("glottocode") or "", "Latitude": latitude,
                "Longitude": longitude, "Place_ID": place_ids[0], "Place_Kind": props.get("place_kind") or "",
                "Island_Type": props.get("island_type") or "", "Geometry_Precision": precision,
                "Geometry_Basis": basis, "Language_Variety": variety or ""}, [])
        cited = props.get("cited_references") or []
        for ref in cited:
            if ref not in references:
                warnings.add(f"Form {feature['id']} cites undeclared reference {ref}")
        citation, (start, end) = props.get("citation") or {}, _years(props)
        etymological_set = props.get("etymological_set") or ""
        if etymological_set and etymological_set not in set_keys:
            warnings.add(f"Form {feature['id']} uses undeclared set {etymological_set}")
        locations[location_key][1].append({
            "ID": feature["id"], "Parameter_ID": props["sense_class"],
            "Value": props["original_form"], "Form": props["original_form"],
            "Comment": props.get("english_gloss") or "", "Source": ";".join(cited),
            "Cognacy": etymological_set, "Etymological_Set": etymological_set,
            "Verification_Status": props.get("verification_status") or "", "Start_Year": start,
            "End_Year": end, "Citation_Evidence_ID": citation.get("id") or "",
            "Citation_Title": citation.get("title") or ""})

    languages, forms, base_ids = {}, [], set()
    for (place_id, variety), locations in location_groups.items():
        base_id = place_id + (f"--{_slug(variety) or 'variety'}" if variety else "")
        if base_id in base_ids:
            raise ValueError(f"Language ID collision for {base_id}")
        base_ids.add(base_id)
        split = len(locations) > 1
        if split:
            warnings.add(f"Language {base_id}: preserved {len(locations)} distinct reviewed locations")
        for location_key, (language, local_forms) in locations.items():
            # Keep existing IDs for single-location groups. A split identifies
            # locations by reviewed values, independent of feature order or IDs.
            language_id = base_id + "~" + sha256(_json_bytes(location_key)).hexdigest()[:16] if split else base_id
            if language_id in languages:
                raise ValueError(f"Language ID collision for {language_id}")
            languages[language_id] = {**language, "ID": language_id}
            forms.extend({**form, "Language_ID": language_id} for form in local_forms)
    language_rows = list(languages.values())

    parameters = [{"ID": sense, "Name": labels.get(sense, sense), "Concepticon_Gloss": labels.get(sense, sense).upper(),
                   "Comment": "Local label; not a Concepticon concept set."}
                  for sense in sorted({f["Parameter_ID"] for f in forms})]
    cognates = [{"ID": f"{f['ID']}-{f['Etymological_Set']}", "Form_ID": f["ID"], "Form": f["Form"],
                 "Cognateset_ID": f["Etymological_Set"], "Doubt": "false", "Cognate_Detection_Method": "expert",
                 "Source": f["Source"], "Comment": "Set assigned by: " + (sets.get(f["Etymological_Set"]) or
                                                                         {}).get("assigned_by", "")}
                for f in forms if f["Etymological_Set"]]
    cognatesets = [{"ID": s["key"], "Description": s["label"],
                    "Comment": "; ".join(t for t in (s["assigned_by"], s.get("note")) if t)}
                   for s in sets.values()]
    reconstructions = [{"ID": r["id"], "Proto_Language": r["proto_language"], "Form": r["original_form"],
                        "Gloss": r["gloss"], "Cognateset_ID": r.get("etymological_set") or "",
                        "Source": ";".join(r.get("cited_references") or [])}
                       for r in edition.get("reconstructions") or []]

    sites = []
    for layer in ("cultivation", "trade", "archaeology"):
        for feature in _features(layers, layer):
            props, point = feature["properties"], representative_point(feature["geometry"])
            if point is None:
                key = "trade_lines" if feature["geometry"].get("type") in {"LineString", "MultiLineString"} \
                    else "context_without_point"
                skipped[key] += 1
                continue
            kind, place_ids = props.get("record_type") or layer, props.get("place_ids") or []
            text = f"{kind.capitalize()} record at {props.get('place') or ', '.join(place_ids) or 'an unnamed place'}"
            if layer == "trade":
                text += (f"; origin: {', '.join(props.get('origin_place_ids') or []) or 'not stated'}"
                         f"; destination: {', '.join(props.get('destination_place_ids') or []) or 'not stated'}")
            start, end = _years(props)
            sites.append({"ID": feature["id"], "Name": props.get("label") or "", "Latitude": _number(point[1]),
                          "Longitude": _number(point[0]), "Description": text + ".", "Date": _date(props),
                          "Kind": kind, "Place_IDs": ";".join(place_ids), "Start_Year": start, "End_Year": end,
                          "Source": ";".join(props.get("cited_references") or []),
                          "Verification_Status": props.get("verification_status") or ""})
    if skipped["trade_lines"]:
        warnings.add(f"Skipped {skipped['trade_lines']} documented trade routes (line geometry)")
    if skipped["context_without_point"]:
        warnings.add(f"Skipped {skipped['context_without_point']} context features without a representative point")

    base, extra = f"spoken_language/{name}/", f"archaeology/{context}/"
    tables = {base + "languages.csv": (LANGUAGE_COLUMNS, language_rows),
              base + "parameters.csv": (PARAMETER_COLUMNS, parameters), base + "forms.csv": (FORM_COLUMNS, forms),
              base + "cognates.csv": (COGNATE_COLUMNS, cognates),
              base + "cognatesets.csv": (COGNATESET_COLUMNS, cognatesets),
              base + "reconstructions.csv": (RECONSTRUCTION_COLUMNS, reconstructions),
              extra + "archaeology.csv": (ARCHAEOLOGY_COLUMNS, sites)}
    files = {path: _csv(columns, rows) for path, (columns, rows) in tables.items()}
    files[base + "sources.bib"] = _bib(edition.get("references") or [])
    files[base + "Wordlist-metadata.json"] = _json_bytes(_metadata(name))
    manifest = {"edition_id": edition["edition_id"], "graph_sha256": edition["graph_sha256"],
                "contract_version": edition["contract_version"], "synthetic": bool(edition.get("synthetic")),
                "dataset": name, "context_dataset": context,
                "rows": {path: len(rows) for path, (_, rows) in sorted(tables.items())}, "skipped": skipped,
                "sha256": {path: sha256(data).hexdigest() for path, data in sorted(files.items())},
                "warnings": sorted(warnings)}
    files["export-manifest.json"] = _json_bytes(manifest)
    return dict(sorted(files.items()))
