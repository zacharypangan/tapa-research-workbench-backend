"""Build and store immutable specialist editions alongside existing graph releases."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
import shutil
from uuid import uuid4

from app.repository.knowledge_pipeline.store import digest, file_hash, now, read_json, write_json

from . import CONTRACT_VERSION, ONTOLOGY_ID
from .contracts import MAX_EDITION_RECORDS, check_references
from .gis import build_layers, validated_geometry

_EDITION = re.compile(r"^[a-f0-9]{32}$")
_ATTESTATION_PREDICATES = {"has_sense", "attested_in_variety", "records_word_form"}
_CONTEXT_TYPES = {"cultivation": "CultivationObservation", "trade": "TradeObservation", "archaeology": "ArchaeologicalObservation"}
_WORKBENCH_FILE = re.compile(r"^workbench:material/([^/]+)/file/([^/]+)$")
_UNCHECKED = {"status": "not_checked", "reference": None, "checked_by": None, "locator": None, "note": None}
_REGISTRY_KEYS = {
    "sets": lambda row: row["key"], "references": lambda row: row["key"], "places": lambda row: row["key"],
    "coverage": lambda row: (row["reference"], row["place_id"], row["sense_class"]),
    "reconstructions": lambda row: row["id"],
}


def is_turmeric(config):
    ontology = config.get("ontology")
    return isinstance(ontology, dict) and ontology.get("ontology_id") == ONTOLOGY_ID


def source_only(config, *, strict=True):
    """Opt-in profile defaults, applied only when creating new public runs."""
    if not is_turmeric(config):
        return config
    from .extraction import turmeric_ontology

    profile = turmeric_ontology()
    if any(config["ontology"].get(key) != profile[key] for key in ("version", "entity_types", "predicates")):
        raise ValueError("Use the versioned Micronesian turmeric ontology from the template endpoint")
    config = deepcopy(config)
    augmentation = config.get("augmentation", {})
    if not isinstance(augmentation, dict):
        raise ValueError("Augmentation options must be an object")
    if strict and (augmentation.get("enabled") is True or augmentation.get("discovery") == "crossref"):
        raise ValueError("Freeze a reviewed turmeric edition before starting web augmentation")
    config["augmentation"] = {**augmentation, "enabled": False, "discovery": "manual"}
    return config


def pilot_root(store, run_id):
    run = store.path(run_id)
    if not is_turmeric(read_json(run / "inputs.json")["config"]):
        raise FileNotFoundError("Turmeric pilot is not enabled for this research run")
    return run / ".turmeric-pilot"


def _edition_path(root, edition_id):
    if not _EDITION.fullmatch(edition_id):
        raise FileNotFoundError("Turmeric edition not found")
    return root / "editions" / edition_id


def get_edition(store, run_id, edition_id, *, include_reviews=True):
    target = _edition_path(pilot_root(store, run_id), edition_id)
    edition = read_json(target / "edition.json")
    if edition is None:
        raise FileNotFoundError("Turmeric edition not found")
    if include_reviews:
        edition["reviews"] = read_json(target / "reviews.json", {"matches": [], "assessments": []})
    return edition


def list_editions(store, run_id):
    root = pilot_root(store, run_id)
    entries = []
    for target in (root / "editions").glob("*/edition.json"):
        if _EDITION.fullmatch(target.parent.name):
            row = read_json(target)
            entries.append({key: row[key] for key in ("edition_id", "run_id", "baseline", "created_at", "reviewed_by", "synthetic")})
    entries.sort(key=lambda row: (row["created_at"], row["edition_id"]), reverse=True)
    baseline = read_json(root / "baseline.json")
    return {"editions": entries, "baseline": baseline, "synthetic": bool(entries and entries[0]["synthetic"])}


def _release(store, run_id):
    status = store.summary(run_id)
    if status["status"] != "released" or not status.get("release_path"):
        raise ValueError("Publish the reviewed Workbench graph before creating a turmeric edition")
    root = store.path(run_id) / status["release_path"]
    manifest_file = root / "manifest.json"
    if file_hash(manifest_file) != status["release_summary"]["manifest_sha256"]:
        raise ValueError("The graph release is not an intact accepted release")
    manifest = read_json(manifest_file)
    graph_file = root / "graph.json"
    graph_hash = file_hash(graph_file)
    if manifest["release_kind"] != "accepted_inclusion" or graph_hash != manifest["artifact_sha256"].get("graph.json"):
        raise ValueError("The graph release is not an intact accepted release")
    return read_json(graph_file), graph_hash


def _check_transcription_source(original, sources, checked):
    locator, expected = original["source_locator"], original["source_sha256"]
    match = _WORKBENCH_FILE.fullmatch(locator)
    if not match or (locator, expected) in checked:
        return
    if not any(source.get("source_locator") == locator and source.get("raw_sha256") == expected for source in sources):
        from app.api import repository

        with repository.get_connection() as conn:
            row = conn.execute("SELECT stored_path FROM files WHERE material_id=? AND id=?", match.groups()).fetchone()
        path = Path(row["stored_path"]).resolve() if row else None
        if (not path or not path.is_relative_to(Path(repository.FILES_ROOT).resolve())
                or not path.is_file() or file_hash(path) != expected):
            raise ValueError("The reviewed table's original Workbench file could not be verified")
    checked.add((locator, expected))


def bind_registries(body):
    """Plain, sorted registry dicts; place geometries are validated like record geometries."""
    registries = {name: [row.model_dump() for row in getattr(body, name)]
                  for name in ("sets", "references", "places", "coverage")}
    for place in registries["places"]:
        if place["location"]:
            place["location"]["geometry"] = validated_geometry(place["location"]["geometry"], layer="places")
    for name, rows in registries.items():
        rows.sort(key=_REGISTRY_KEYS[name])
    return registries


def merge_registries(baseline, new):
    """Inherit the baseline's registries; a repeated key must carry an identical entry."""
    merged = {}
    for name, key in _REGISTRY_KEYS.items():
        entries = {key(row): row for row in baseline.get(name) or []}
        for row in new.get(name) or []:
            if entries.setdefault(key(row), row) != row:
                raise ValueError(f"{name} entry {key(row)!r} differs from the baseline edition's entry")
        merged[name] = [entries[item] for item in sorted(entries)]
    return merged


def _date_basis(row, references):
    """Apply the spec's date rule: own date, else the single cited reference's fieldwork period."""
    def dated(bounds):
        return bool(bounds) and any(bounds.get(key) is not None for key in ("start_year", "end_year"))

    if dated(row["date"]):
        return "record"
    cited = row["cited_references"]
    fieldwork = (references.get(cited[0]) or {}).get("fieldwork") if len(cited) == 1 else None
    if dated(fieldwork):
        row["date"] = dict(fieldwork)
        return "reference_fieldwork"
    return None


def _record_binding(source, anchor):
    """Return the original row locator and the immutable portion of a record's identity."""
    from .ingest import transcribed_locator

    original = transcribed_locator(anchor["locator"])
    if original:
        locator = {key: value for key, value in original.items() if key != "csv_sha256"}
        return original, (original["source_sha256"], original["source_locator"], locator)
    version = source.get("raw_sha256") or source.get("snapshot_sha256") or anchor["source_version_id"]
    return None, (version, source.get("source_locator"), anchor["locator"])


def _bind_records(rows, graph, run_id, *, role, kind=None, references=()):
    references = {row["key"]: row for row in references}

    evidence = {row["evidence_id"]: row for row in graph["evidence"]}
    sources = {row["source_id"]: row for row in graph["sources"]}
    entities = {row["entity_id"]: row for row in graph["entities"]}
    assertions = {row["assertion_id"]: row for row in graph["assertions"]}
    output = []
    checked = set()
    for data in rows:
        row = data.model_dump()
        anchor = evidence.get(row.pop("evidence_id"))
        if not anchor or not anchor.get("unit_id") or anchor.get("verification") != "exact_substring_checked":
            raise ValueError("Each row requires exact evidence from its accepted graph release")
        source = sources[anchor["source_id"]]
        if source.get("origin") != role:
            raise ValueError("Baseline rows require primary sources; augmented rows require newly captured web sources")
        chosen = []
        for identifier in sorted(set(row["assertion_ids"])):
            assertion = assertions.get(identifier)
            if (not assertion or assertion["source_version_id"] != anchor["source_version_id"]
                    or assertion["inclusion_review_status"] != "accepted_for_inclusion"):
                raise ValueError("Row assertion IDs must resolve to accepted claims in the same source")
            chosen.append(assertion)
        row["assertion_ids"] = sorted(set(row["assertion_ids"]))
        anchored = [claim for claim in chosen if anchor["evidence_id"] in claim["evidence_ids"]
                    and claim["polarity"] == "positive" and claim["epistemic_kind"] == "source_report"]
        layer = row.get("kind", kind)
        if layer in {"attestations", "reconstructions"}:
            if row["original_form"] not in anchor["text"] or not any(
                claim["predicate"] in _ATTESTATION_PREDICATES
                and entities[claim["subject_id"]]["entity_type"] == "WordForm"
                and entities[claim["subject_id"]]["label_original"] == row["original_form"]
                and (claim["predicate"] != "records_word_form"
                     or ("object_id" not in claim and claim.get("value") == row["original_form"]))
                for claim in anchored
            ):
                raise ValueError(f"{'A reconstruction' if layer == 'reconstructions' else 'An attestation'} requires its exact original form and an anchored lexical assertion")
        elif not any(entities[claim["subject_id"]]["entity_type"] == _CONTEXT_TYPES[layer] for claim in anchored):
            raise ValueError("Context requires an anchored source report of the selected observation type")
        if row.get("route_documented"):
            route_subjects = {claim["subject_id"] for claim in anchored
                              if entities[claim["subject_id"]]["entity_type"] == _CONTEXT_TYPES["trade"]}
            ends = {}
            for claim in chosen:
                if (claim["subject_id"] in route_subjects and claim["polarity"] == "positive"
                        and claim["epistemic_kind"] == "source_report"):
                    ends.setdefault(claim["subject_id"], set()).add(claim["predicate"])
            if layer != "trade" or len(set(row["place_ids"])) < 2 or not any(
                {"trade_from", "trade_to"} <= predicates for predicates in ends.values()
            ):
                raise ValueError("A documented route requires accepted origin and destination claims for the same trade observation")
        location = row.get("location")
        if location:
            location["geometry"] = validated_geometry(location["geometry"], layer=layer,
                                                       route_documented=row.get("route_documented", False))
            is_line = location["geometry"]["type"] in {"LineString", "MultiLineString"}
            if is_line != (location["precision"] == "documented_route"):
                raise ValueError("Use documented_route precision only for documented lines")
        for key in ("place_ids", "origin_place_ids", "destination_place_ids", "cited_references"):
            if key in row:
                row[key] = sorted(set(row[key]))
        if layer != "reconstructions":
            row["verification"] = row["verification"] or dict(_UNCHECKED)
            row["date_basis"] = _date_basis(row, references)
        original, identity = _record_binding(source, anchor)
        source_locator = identity[1]
        source_url = source.get("source_locator") if role == "web" else None
        if original:
            _check_transcription_source(original, sources.values(), checked)
        row["evidence"] = {
            "id": anchor["evidence_id"], "source_version_id": anchor["source_version_id"],
            "source_id": source["source_id"], "run_id": run_id, "title": source["title"],
            "unit_id": anchor["unit_id"], "locator": original or anchor["locator"],
            "character_locator": anchor.get("character_locator"),
            "quote": anchor["text"], "source_locator": source_locator, "source_url": source_url,
            "captured_at": source.get("captured_at"), "snapshot_sha256": source.get("snapshot_sha256"),
            "original_source_sha256": original["source_sha256"] if original else source.get("raw_sha256"),
        }
        row["id"] = layer + "-" + digest([*identity, row["row_slot"]])[:32]
        output.append(row)
    return output


def create_edition(store, run_id, body):
    from .augmentation import collection_audit
    from .inference import analyze, compare

    root = pilot_root(store, run_id)
    if len(body.model_dump_json().encode()) > 2 * 1024 * 1024:
        raise ValueError("A reviewed edition is limited to 2 MiB of input")
    graph, graph_hash = _release(store, run_id)
    inputs = read_json(root.parent / "inputs.json")
    baseline_ref = read_json(root / "baseline.json")
    if body.baseline and body.baseline.model_dump() != baseline_ref:
        raise ValueError("Edition baseline does not match the run's frozen parent")
    if bool(baseline_ref) != inputs["config"]["augmentation"]["enabled"]:
        raise ValueError("Use the frozen edition's augmentation action to start a separate collection run")
    if not baseline_ref and (not body.attestations or inputs["config"]["processing"]["mode"] != "manual"):
        raise ValueError("The baseline requires at least one reviewed attestation from a manual graph run")
    baseline = get_edition(store, **baseline_ref, include_reviews=False) if baseline_ref else None
    if baseline and body.embedding_allowed and not baseline["embedding_allowed"]:
        raise ValueError("Embedding permission is missing for the frozen baseline")
    if baseline and body.synthetic and not baseline["synthetic"]:
        raise ValueError("Synthetic records cannot extend a real research edition")
    synthetic = baseline["synthetic"] if baseline else body.synthetic
    hypothesis = body.hypothesis.model_dump() if body.hypothesis else None
    if baseline:
        inherited = baseline.get("hypothesis")
        if hypothesis is not None and hypothesis != inherited:
            raise ValueError("An augmented edition keeps its baseline's hypothesis; "
                             "register a new baseline edition to change the predictions")
        hypothesis = inherited
    role = "web" if baseline else "primary"
    registries = bind_registries(body)
    if baseline:
        registries = merge_registries(baseline, registries)
        # Keys declared only in the baseline are valid here; new records are checked against the merged registries.
        check_references(**body.model_dump(include={"attestations", "contexts", "reconstructions"}),
                         hypothesis=hypothesis, sets=registries["sets"], references=registries["references"],
                         places=registries["places"], coverage=registries["coverage"])
    references = registries["references"]
    attestations = _bind_records(body.attestations, graph, run_id, role=role, kind="attestations", references=references)
    contexts = _bind_records(body.contexts, graph, run_id, role=role, references=references)
    reconstructions = _bind_records(body.reconstructions, graph, run_id, role=role, kind="reconstructions")
    if baseline:
        attestations.extend(baseline["attestations"])
        contexts.extend(baseline["contexts"])
        reconstructions = merge_registries(baseline, {"reconstructions": reconstructions})["reconstructions"]
    if max(len(attestations), len(contexts), len(reconstructions)) > MAX_EDITION_RECORDS:
        raise ValueError(f"An edition is limited to {MAX_EDITION_RECORDS} attestations, {MAX_EDITION_RECORDS} context "
                         f"records and {MAX_EDITION_RECORDS} reconstructions including its baseline")
    attestations.sort(key=lambda row: row["id"])
    contexts.sort(key=lambda row: row["id"])
    reconstructions.sort(key=lambda row: row["id"])
    sets, places, coverage = registries["sets"], registries["places"], registries["coverage"]
    all_rows = attestations + contexts + reconstructions
    if len({row["id"] for row in all_rows}) != len(all_rows):
        raise ValueError("Duplicate source locator and row slot in the edition")
    family_by_source = {}
    for row in all_rows:
        evidence = row["evidence"]
        key = (evidence["source_locator"], evidence["original_source_sha256"] or evidence["snapshot_sha256"])
        if key in family_by_source and family_by_source[key] != row["source_family"]:
            raise ValueError("All rows from one source version must use the same source family")
        family_by_source[key] = row["source_family"]
    core = {"contract_version": CONTRACT_VERSION, "run_id": run_id, "baseline": baseline_ref, "graph_sha256": graph_hash,
            "reviewed_by": body.reviewed_by, "synthetic": synthetic, "embedding_allowed": body.embedding_allowed,
            "hypothesis": hypothesis, "attestations": attestations, "contexts": contexts,
            "sets": sets, "references": references, "places": places, "coverage": coverage,
            "reconstructions": reconstructions}
    identifier = digest(core)[:32]
    target = _edition_path(root, identifier)
    with store.lock(root.parent):
        if (target / "edition.json").is_file():
            return get_edition(store, run_id, identifier)
        analysis = analyze(attestations, contexts, hypothesis,
                           places=places, coverage=coverage, sets=sets, reconstructions=reconstructions)
        manifest, layers = build_layers(
            attestations, contexts, places=places,
            edition_id=identifier, graph_sha256=graph_hash, baseline=baseline_ref, synthetic=synthetic,
            root_url=f"/api/v1/research-runs/{run_id}/turmeric/v1/editions/{identifier}/gis/",
        )
        edition = {**core, "edition_id": identifier, "created_at": now(), "analysis": analysis, "gis": manifest,
                   "comparison": compare(baseline["analysis"], analysis) if baseline else None,
                   "collection": collection_audit(root.parent) if baseline else None}
        stage = target.parent / (".stage-" + uuid4().hex)
        stage.mkdir(parents=True)
        try:
            (stage / "gis").mkdir()
            for name, data in layers.items():
                (stage / "gis" / name).write_bytes(data)
            edition["gis_manifest_sha256"] = sha256(layers["manifest.json"]).hexdigest()
            write_json(stage / "edition.json", edition)
            stage.rename(target)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    return get_edition(store, run_id, identifier)


def record_review(store, run_id, edition_id, kind, data):
    root = pilot_root(store, run_id)
    with store.lock(root.parent):
        edition = get_edition(store, run_id, edition_id)
        journal = edition["reviews"]
        if kind == "matches":
            ids = {row["id"] for row in edition["attestations"]}
            if data["left_id"] == data["right_id"] or not {data["left_id"], data["right_id"]} <= ids:
                raise ValueError("Select two distinct attestations in this edition")
        else:
            ids = {row["id"] for row in edition["attestations"] + edition["contexts"]}
            if not set(data["premise_ids"]) <= ids or (data["decision"] != "unresolved" and not data["premise_ids"]):
                raise ValueError("Assessment requires premises from this edition")
        if len(journal[kind]) >= 10000:
            raise ValueError("Review journal limit reached")
        journal[kind].append({**data, "at": now()})
        write_json(_edition_path(root, edition_id) / "reviews.json", journal)
        return journal


def gis_file(store, run_id, edition_id, filename):
    edition = get_edition(store, run_id, edition_id, include_reviews=False)
    expected = {"manifest.json": edition["gis_manifest_sha256"], **{
        item["id"] + ".geojson": item["sha256"] for item in edition["gis"]["layers"]
    }}
    if filename not in expected:
        raise FileNotFoundError("GIS layer not found")
    file = _edition_path(pilot_root(store, run_id), edition_id) / "gis" / filename
    data = file.read_bytes()
    if sha256(data).hexdigest() != expected[filename]:
        raise ValueError("GIS layer failed the edition integrity check")
    return data, expected[filename]
