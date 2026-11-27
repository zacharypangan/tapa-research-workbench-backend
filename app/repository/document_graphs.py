"""One current graph per document, composed on request.

For every attached file the newest *working* extraction is chosen: a run that is
not owner-cancelled and has validated concepts for that file. A newer run that is
much smaller than the file's best run (for example a test or a stalled partial
run) does not hide it. Several documents are composed into one read-only view;
nothing is saved, so no extra "network" snapshots accumulate.
"""
from __future__ import annotations

import copy
from pathlib import Path
import threading
import time

from .graph_networks import LOCATOR, _registered_documents, load_saved_graph, namespace_graph
from .knowledge_pipeline.store import read_json

# A newer run must keep at least this share of the file's largest graph to replace it.
MIN_SHARE_OF_BEST = 0.5
VIEW_LIMIT = 1000
MAX_DOCUMENTS = 80
RUNNING = {"created", "queued", "running"}
_summaries: dict[str, tuple[tuple, dict]] = {}
_graphs: dict[str, tuple[tuple, dict]] = {}
_lock = threading.Lock()
# One request computes each run's signature several times; each walks the run
# folder and opens the database. Reuse it briefly so a click stays fast.
SIGNATURE_TTL_SECONDS = 3.0
_signature_memo: dict[str, tuple[float, tuple]] = {}


def _store():
    from .knowledge_pipeline.jobs import shared_store
    return shared_store()


def _signature(path: Path) -> tuple:
    key = str(path)
    now = time.monotonic()
    with _lock:
        memo = _signature_memo.get(key)
    if memo and now - memo[0] < SIGNATURE_TTL_SECONDS:
        return memo[1]
    result = _compute_signature(path)
    with _lock:
        _signature_memo[key] = (now, result)
        if len(_signature_memo) > 4096:
            _signature_memo.clear()
    return result


def _compute_signature(path: Path) -> tuple:
    """Stat every loader input, including snapshots and registered originals.

    Metadata is the cache freshness signal; load_saved_graph still checks source
    content hashes whenever any input changes. ctime/inode also catch a rewrite
    or replacement that preserves a file's size and modification timestamp.
    """
    parts = []

    def add(name, artifact):
        try:
            stat = artifact.stat()
            parts.append((name, str(artifact.resolve()), stat.st_dev, stat.st_ino,
                          stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
        except OSError:
            parts.append((name, None))

    for name in ("inputs.json", "state.json", "graph_input.json", "validated_preview.json", "ingest.json", "decisions.json"):
        add(name, path / name)
    for directory in ("processed", "validated_candidates"):
        for artifact in sorted((path / directory).glob("*.json")):
            add(artifact.relative_to(path).as_posix(), artifact)
    for artifact in sorted({*path.glob("*batches.json"), *path.rglob("source.json")}):
        add(artifact.relative_to(path).as_posix(), artifact)
    try:
        inputs, state = read_json(path / "inputs.json", {}), read_json(path / "state.json", {})
        if state.get("status") == "released" and state.get("release_path"):
            add("released_graph", path / state["release_path"] / "graph.json")
        descriptors = inputs.get("documents", [])
        for index, document in enumerate(descriptors):
            add(f"snapshot:{index}", path / document["input_path"])
        # Include registration/deletion/replacement as well as the file's stats.
        from app.api import repository
        with repository.get_connection() as connection:
            for index, document in enumerate(descriptors):
                match = LOCATOR.fullmatch(document.get("original_locator", "") or "")
                if match is None:
                    continue
                row = connection.execute("SELECT stored_path FROM files WHERE material_id=? AND id=?", match.groups()).fetchone()
                if row is None:
                    parts.append((f"original:{index}", None))
                else:
                    add(f"original:{index}", Path(row["stored_path"]))
    except (ValueError, KeyError, TypeError, AttributeError):
        # The input/state stat above still changes when malformed JSON is fixed.
        parts.append(("invalid_descriptor",))
    return tuple(parts)


def _summary(path: Path) -> dict | None:
    """Cached inventory facts from the same integrity-checked graph as the view."""
    signature = _signature(path)
    with _lock:
        cached = _summaries.get(path.name)
        if cached and cached[0] == signature:
            return cached[1]
    try:
        inputs, state = read_json(path / "inputs.json"), read_json(path / "state.json")
    except (OSError, ValueError):
        return None
    if not isinstance(inputs, dict) or not isinstance(state, dict):
        return None
    try:
        locators = {row["source_id"]: row.get("original_locator", "") for row in inputs.get("documents", [])}
    except (KeyError, TypeError, AttributeError):
        return None
    counts: dict[tuple[str, str], int] = {}
    graph, error = None, None
    if not state.get("cancelled"):
        try:
            graph = _drop_excluded(_saved_graph(path.name))
        except (ValueError, FileNotFoundError, KeyError, TypeError, AttributeError) as exc:
            error = str(exc)[:200]
    for source in (graph or {}).get("sources", []):
        locators.setdefault(source.get("source_id"), source.get("source_locator", ""))
    for entity in (graph or {}).get("entities", []):
        match = LOCATOR.fullmatch(locators.get(entity.get("source_id"), "") or "")
        if match:
            counts[match.groups()] = counts.get(match.groups(), 0) + 1
    files = {match.groups() for value in locators.values() if (match := LOCATOR.fullmatch(value or ""))}
    summary = {"run_id": path.name, "status": state.get("status"), "cancelled": state.get("cancelled") is True,
               "created_at": inputs.get("created_at", ""), "title": inputs.get("title"),
               "files": sorted(files), "concepts": counts}
    if error:
        summary["load_error"] = error
    with _lock:
        _summaries[path.name] = (signature, summary)
    return summary


def _run_summaries() -> list[dict]:
    root = _store().root
    rows = []
    for path in root.iterdir() if root.is_dir() else ():
        if path.is_dir() and not path.is_symlink() and (path / "inputs.json").is_file():
            summary = _summary(path)
            if summary:
                rows.append(summary)
    return rows


def choose_runs(summaries: list[dict]) -> dict[tuple[str, str], dict]:
    """Per (material, file): the newest working run that is not much smaller than the best one."""
    options: dict[tuple[str, str], list[tuple[dict, int]]] = {}
    for summary in summaries:
        if summary["cancelled"]:
            continue
        for key, count in summary["concepts"].items():
            if count > 0:
                options.setdefault(key, []).append((summary, count))
    chosen = {}
    for key, rows in options.items():
        best = max(count for _, count in rows)
        eligible = [(summary, count) for summary, count in rows if count >= best * MIN_SHARE_OF_BEST]
        summary, count = max(eligible, key=lambda item: (item[0]["created_at"], item[1], item[0]["run_id"]))
        chosen[key] = {**summary, "file_concepts": count}
    return chosen


def _file_status(file: dict, chosen: dict | None, runs: list[dict]) -> str:
    if chosen:
        complete = chosen["status"] in {"awaiting_review", "released"}
        return "ready" if complete else "processing" if chosen["status"] in RUNNING else "partial"
    if any(run["status"] in RUNNING and not run["cancelled"] for run in runs):
        return "processing"
    return "no_graph" if file["extracted_segment_count"] else "no_text"


def documents() -> dict:
    """Every registered document with its current graph status (no graph content)."""
    summaries = _run_summaries()
    chosen = choose_runs(_usable(summaries))
    by_file: dict[tuple[str, str], list[dict]] = {}
    for summary in summaries:
        for key in summary["files"]:
            by_file.setdefault(tuple(key), []).append(summary)
    rows = []
    order = {"ready": 0, "partial": 1, "processing": 2, "no_graph": 3, "no_text": 4, "no_document": 5}
    for document in _registered_documents():
        files = []
        for file in document["files"]:
            key = (document["material_id"], file["file_id"])
            pick = chosen.get(key)
            files.append({"file_id": file["file_id"], "filename": file["original_filename"],
                          "status": _file_status(file, pick, by_file.get(key, [])),
                          "run_id": pick["run_id"] if pick else None,
                          "concepts": pick["file_concepts"] if pick else 0,
                          "updated": pick["created_at"] if pick else None})
        status = min((f["status"] for f in files), key=order.get) if files else "no_document"
        rows.append({"material_id": document["material_id"], "title": document["title"],
                     "year": document.get("year"), "collection": document.get("collection"),
                     "status": status, "concepts": sum(f["concepts"] for f in files), "files": files})
    rows.sort(key=lambda row: (order[row["status"]], (row["title"] or "").casefold()))
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    from .graph_library import model_worker_state
    return {"documents": rows, "counts": counts, "model_worker": model_worker_state(),
            "policy": "Each file shows its most recent working extraction; a newer run must keep at least half of the file's largest graph to replace it."}


def _saved_graph(run_id: str) -> dict:
    store = _store()
    path = store.path(run_id)
    signature = _signature(path)
    with _lock:
        cached = _graphs.get(run_id)
        if cached and cached[0] == signature:
            return cached[1]
    graph, _ = load_saved_graph(store, run_id)
    with _lock:
        _graphs[run_id] = (signature, graph)
        if len(_graphs) > 96:
            _graphs.pop(next(iter(_graphs)))
    return graph


def _only_files(graph: dict, files: set[tuple[str, str]]) -> dict:
    """Keep the parts of a (possibly multi-document) run that belong to the chosen files."""
    keep = {row["source_id"] for row in graph["sources"]
            if (match := LOCATOR.fullmatch(row.get("source_locator", "") or "")) and match.groups() in files}
    entities = [row for row in graph["entities"] if row["source_id"] in keep]
    ids = {row["entity_id"] for row in entities}
    inside = lambda row: row.get("subject_id") in ids and (not row.get("object_id") or row["object_id"] in ids)
    return {**graph, "sources": [row for row in graph["sources"] if row["source_id"] in keep], "entities": entities,
            "evidence": [row for row in graph["evidence"] if row["source_id"] in keep],
            "assertions": [row for row in graph["assertions"] if inside(row)],
            "alignments": [row for row in graph.get("alignments", []) if inside(row)]}


def _drop_excluded(graph: dict) -> dict:
    """Leave out what a reviewer excluded in the source graph."""
    from .graph_views import CONTEXT_KEYS
    decisions = {row.get("candidate_id"): row.get("decision") for row in graph.get("origin_decisions", [])}

    def out(row, key):
        decision = row.get("origin_review_decision", decisions.get(row.get(key)))
        if decision is not None:
            return decision == "reject"
        return str(row.get("review_status", row.get("inclusion_decision", ""))).lower() in {"reject", "rejected", "exclude", "excluded"}

    def context_inside(row, ids):
        return all(value in ids for key, value in (row.get("scope") or {}).items()
                   if key in CONTEXT_KEYS and isinstance(value, str))

    entities = [row for row in graph["entities"] if not out(row, "entity_id")]
    while True:
        ids = {row["entity_id"] for row in entities}
        visible = [row for row in entities if context_inside(row, ids)]
        if len(visible) == len(entities):
            break
        entities = visible
    inside = lambda row: (row.get("subject_id") in ids and (not row.get("object_id") or row["object_id"] in ids)
                          and context_inside(row, ids))
    return {**graph, "entities": entities,
            "assertions": [row for row in graph["assertions"] if not out(row, "assertion_id") and inside(row)],
            "alignments": [row for row in graph["alignments"] if not out(row, "alignment_id") and inside(row)]}


_composed: dict[tuple, dict] = {}


_unusable: dict[str, tuple] = {}


def _usable(summaries: list[dict]) -> list[dict]:
    """Leave out runs whose saved graph failed its integrity checks at this signature."""
    store = _store()
    return [row for row in summaries
            if _unusable.get(row["run_id"]) != _signature(store.path(row["run_id"]))]


def _full(material_ids: list[str], join: bool) -> dict:
    if not 1 <= len(material_ids) <= MAX_DOCUMENTS or len(set(material_ids)) != len(material_ids):
        raise ValueError(f"Choose between 1 and {MAX_DOCUMENTS} distinct documents")
    store = _store()
    wanted = set(material_ids)
    summaries = _run_summaries()
    loaded: dict[str, dict] = {}
    skipped = [{"run_id": row["run_id"], "reason": row["load_error"]} for row in summaries
               if row.get("load_error") and any(key[0] in wanted for key in row["files"])]
    failed_runs = set()
    while True:  # Every failure removes one candidate, so fallback is finite.
        chosen = choose_runs([row for row in _usable(summaries) if row["run_id"] not in failed_runs])
        by_run: dict[str, set[tuple[str, str]]] = {}
        for key, pick in chosen.items():
            if key[0] in wanted:
                by_run.setdefault(pick["run_id"], set()).add(key)
        failed = False
        for run_id in by_run:
            if run_id in loaded:
                continue
            try:
                loaded[run_id] = _saved_graph(run_id)
            except (ValueError, FileNotFoundError, KeyError, TypeError, AttributeError) as exc:
                _unusable[run_id] = _signature(store.path(run_id))
                skipped.append({"run_id": run_id, "reason": str(exc)[:200]})
                failed_runs.add(run_id)
                failed = True
        if not failed:
            break
    cache_key = (tuple(sorted(wanted)), join, tuple((row["run_id"], row["reason"]) for row in skipped),
                 tuple((run_id, tuple(sorted(files)), _signature(store.path(run_id))) for run_id, files in sorted(by_run.items())))
    with _lock:
        if cache_key in _composed:
            return copy.deepcopy(_composed[cache_key])
    combined = {"sources": [], "entities": [], "evidence": [], "assertions": [], "alignments": [], "origin_decisions": []}
    used = []
    for run_id in sorted(by_run):
        if run_id not in loaded:
            continue
        graph = _only_files(loaded[run_id], by_run[run_id])
        if not graph["entities"]:
            continue
        namespaced = namespace_graph(copy.deepcopy(graph), run_id)
        for field in combined:
            combined[field].extend(namespaced.get(field, []))
        used.append({"run_id": run_id, "files": sorted(by_run[run_id]), "partial": graph.get("partial_extraction", False)})
    combined = _drop_excluded(combined)
    combined["read_only"] = True
    combined["composed"] = True
    combined["partial_extraction"] = any(row["partial"] for row in used)
    combined["documents"] = sorted(wanted)
    combined["runs_used"] = used
    combined["runs_skipped"] = skipped
    if join and combined["entities"]:
        from .concept_matching import concept_groups, join_graph
        combined = join_graph(combined, concept_groups(combined))
    else:
        combined["joined_groups"] = 0
    with _lock:
        _composed[cache_key] = combined
        if len(_composed) > 16:
            _composed.pop(next(iter(_composed)))
    return copy.deepcopy(combined)


def compose(material_ids: list[str], join: bool = True, limit: int = VIEW_LIMIT, entity_id: str | None = None) -> dict:
    """One read-only graph for the chosen documents, optionally joining similar concepts."""
    combined = _full(material_ids, join)
    if entity_id or len(combined["entities"]) > limit:
        from .graph_views import network_view
        view = network_view(combined, entity_id=entity_id, hops=2 if entity_id else 1, limit=limit)
        for key in ("read_only", "composed", "partial_extraction", "documents", "runs_used", "runs_skipped", "joined_groups", "joined_entities",
                    "shared_groups", "repeat_groups"):
            if key in combined:
                view[key] = combined[key]
        return view
    return combined


def search(material_ids: list[str], query: str, join: bool = True, limit: int = 20) -> list[dict]:
    """Concepts in the whole composed graph (not just the bounded view) matching a query."""
    from .concept_matching import normalize
    needle = normalize(query)
    if not needle:
        return []
    combined = _full(material_ids, join)
    sources = {row["source_id"]: row.get("title") for row in combined["sources"]}
    hits = []
    for entity in combined["entities"]:
        labels = [entity.get("label_original"), entity.get("label_en"), *(entity.get("aliases") or [])]
        keys = [normalize(value) for value in labels if value]
        if any(needle in key for key in keys):
            exact = any(key == needle for key in keys)
            hits.append((not exact, len(entity.get("label_original") or ""), {
                "entity_id": entity["entity_id"], "label_original": entity.get("label_original"),
                "entity_type": entity.get("entity_type"), "joined": bool(entity.get("joined")),
                "source_title": "several documents" if entity.get("joined") else sources.get(entity.get("source_id"))}))
    hits.sort(key=lambda item: item[:2])
    return [hit for *_, hit in hits[:limit]]
