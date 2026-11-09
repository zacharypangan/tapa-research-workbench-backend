"""Metadata discovery and explicitly approved, baseline-bound web collection."""

from urllib.parse import urlsplit

from app.repository.knowledge_pipeline.discovery import discover_frontier, public_url
from app.repository.knowledge_pipeline.store import digest, read_json, write_json

from .editions import get_edition, pilot_root

PAGE_LIMIT = 5


def start_augmentation(store, run_id, edition_id, actor):
    baseline = get_edition(store, run_id, edition_id, include_reviews=False)
    if baseline["baseline"]:
        raise ValueError("Start augmentation from a frozen source-only edition")
    parent = store.path(run_id)
    inputs = read_json(parent / "inputs.json")
    config = inputs["config"]
    config["augmentation"].update(enabled=True, discovery="manual", max_pages=PAGE_LIMIT)
    title = (inputs["title"] or "Micronesian turmeric")[:175] + " — web augmentation"
    key = "turmeric-augmentation-" + digest([run_id, edition_id])
    run = store.derive(run_id, actor, config, title, key)
    root = pilot_root(store, run["run_id"])
    if not (root / "baseline.json").is_file():
        with store.lock(root.parent):
            if not (root / "baseline.json").is_file():
                root.mkdir(exist_ok=True)
                # The legacy validator processes these again against the new
                # run's identical source batches; no reviewed graph is copied.
                responses = read_json(parent / "responses.json", {})
                if responses:
                    write_json(root.parent / "responses.json", responses)
                write_json(root / "baseline.json", {"run_id": run_id, "edition_id": edition_id})
    return run


def _public_https(url):
    if not public_url(url) or "\\" in url or any(char.isspace() or ord(char) < 32 for char in url):
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and parsed.port in (None, 443)
    except ValueError:
        return False


def validate_frontier(store, run_id, items):
    root = pilot_root(store, run_id)
    if not (root / "baseline.json").is_file():
        raise ValueError("Web collection requires a frozen turmeric baseline edition")
    if len(items) > PAGE_LIMIT or any(not _public_https(item["url"]) for item in items):
        raise ValueError("Approve up to five public HTTPS URLs")
    if len({item["url"] for item in items}) != len(items):
        raise ValueError("Approve each web URL once")


async def leads(store, run_id):
    root = pilot_root(store, run_id)
    if not (root / "baseline.json").is_file() or store.summary(run_id)["status"] != "awaiting_frontier":
        raise ValueError("Find leads when a turmeric augmentation run is awaiting web sources")
    if (root.parent / "frontier.json").exists():
        raise ValueError("Web sources have already been approved for this run")
    cache = root / "crossref-leads.json"
    with store.lock(root):
        result = read_json(cache)
        if result is None:
            # Do not send unpublished original forms to a metadata registry.
            # Query only the public pilot topic. The operator binds the results
            # to relevant evidence seeds before approving a collection frontier.
            seeds = read_json(root.parent / "seeds.json", [])
            if not seeds:
                raise ValueError("The collection run has no document-derived seeds")
            label = "turmeric"
            public_seeds = [{"seed_id": sorted(seeds, key=lambda row: row["seed_id"])[0]["seed_id"],
                             "label": label, "question": "Which public sources provide Micronesian turmeric evidence?"}]
            result = await discover_frontier(public_seeds, "Micronesia cultivation and trade", cache, PAGE_LIMIT)
    return {"frontier": [{**row, "seed_ids": []} for row in result["frontier"] if _public_https(row["url"])],
            "attempts": [{key: attempt[key] for key in ("query", "at", "status", "http_status", "response_sha256")
                          if key in attempt} for attempt in result["attempts"]]}


def collection_audit(run_path):
    frontier = {row["url"]: row for row in read_json(run_path / "frontier.json", [])}
    web = read_json(run_path / "web.json", {})
    captures = {row.get("requested_url"): row for row in web.get("sources", [])}
    attempts = {row["url"]: row for row in web.get("attempts", [])}
    return {"sources": [{
        "url": url, "query": row.get("query"), "discovery_method": row.get("discovery_method"),
        "reuse_status": row.get("reuse_status") or "unverified",
        "status": attempts.get(url, {}).get("status", "not_attempted"),
        "reason": attempts.get(url, {}).get("reason"), "captured_at": captures.get(url, {}).get("captured_at"),
        "snapshot_sha256": captures.get(url, {}).get("snapshot_sha256"),
        "final_url": captures.get(url, {}).get("source_locator"),
    } for url, row in frontier.items()], "stopping": web.get("stopping", {}).get("reason"),
            "skipped": read_json(run_path / "augmentation_policy_decision.json")}
