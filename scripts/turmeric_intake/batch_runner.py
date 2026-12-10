"""Resumable TAPA source intake and draft graph runner. Production writes require --apply."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import batch_graph as graph


def library_headers(content_type: str) -> dict[str, str]:
    # Library writes are owner-only on the hosted Workbench; set WORKBENCH_ADMIN_TOKEN to the owner token.
    token = os.environ.get("WORKBENCH_ADMIN_TOKEN", "").strip()
    return {"Content-Type": content_type, **({"X-Workbench-Admin-Token": token} if token else {})}
from batch_verify import verify

COLLECTION = "TAPA / Micronesian Turmeric"


def sha_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def get_materials():
    """Walk the API pagination until the full, dedicated collection has been read."""
    offset = 0
    while True:
        rows = graph.req(f"/repository/materials?limit=100&offset={offset}")["materials"]
        yield from (r for r in rows if graph.collection(r.get("collection")))
        if len(rows) < 100:
            return
        offset += 100


def material_path(mid: str) -> str:
    from uuid import UUID
    return "/repository/materials/" + str(UUID(mid))


def upload(mid: str, source: Path, expected: str):
    if not source.is_file() or sha_file(source) != expected:
        raise ValueError("Source hash changed before upload")
    route = material_path(mid)
    row = graph.req(route)
    if not graph.collection(row.get("collection")):
        raise ValueError("Outside turmeric collection")
    for item in row["files"]:
        url = graph.api + route + "/files/" + item["id"]
        if item["file_size"] != source.stat().st_size:
            continue
        with urlopen(url, timeout=60) as handle:
            if hashlib.sha256(handle.read()).hexdigest() == expected:
                return item["id"]
    if row["files"]:
        raise ValueError("Existing attachment differs; use a new explicitly scoped source record")
    query = urlencode({"filename": source.name, "mime_type": "application/pdf"})
    req = Request(graph.api + route + "/files?" + query, data=source.read_bytes(), method="POST",
                  headers=library_headers("application/pdf"))
    with urlopen(req, timeout=60) as response:
        item = json.load(response)
    with urlopen(graph.api + route + "/files/" + item["id"], timeout=60) as reply:
        if hashlib.sha256(reply.read()).hexdigest() != expected:
            raise ValueError("Hosted bytes do not match validated original")
    return item["id"]


def recover(manifest: Path, apply: bool):
    from batch_download import CaptureError, capture_pdf
    from batch_extract import extract_pdf

    entries = graph.read(manifest)["sources"]
    known = {m["id"]: m for m in get_materials()} if apply else {}
    receipts = []
    for job in entries:
        source_key = job["id"]
        if (not isinstance(source_key, str) or not source_key.isascii() or
                not source_key.replace("-", "").replace("_", "").isalnum()):
            raise ValueError("Invalid stable source ID")
        root = graph.root / "sources" / source_key
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        path = root / "source.pdf"
        receipt_file = root / "receipt.json"
        receipt = {"id": source_key, "acquisition": "not_attempted", "extraction": "pending", "ingest": "pending"}
        try:
            if job.get("blocked_reason"):
                receipt.update(acquisition="held", reason=job["blocked_reason"])
                continue
            if not job.get("url_approved"):
                raise ValueError("An operator must nominate this specific download URL")
            expected = job.get("sha256")
            cached = graph.read(receipt_file) if receipt_file.exists() else {}
            prior = cached.get("download", {})
            recorded_hash = expected or prior.get("sha256")
            if job.get("verified_local_pdf"):
                path = Path(job["verified_local_pdf"])
                if not expected or not path.is_file() or sha_file(path) != expected or not job.get("capture_receipt"):
                    raise ValueError("Reuse requires a saved capture receipt and exact original SHA-256")
                original = graph.read(Path(job["capture_receipt"]))
                if original.get("sha256") != expected or original.get("url", original.get("requested_url")) != job["url"]:
                    raise ValueError("Capture receipt does not match approved URL and source")
                downloaded = {"status": "reused_verified_capture", "sha256": expected, "requested_url": job["url"],
                              "bytes": path.stat().st_size, "capture_receipt": job["capture_receipt"]}
            elif path.exists() and recorded_hash and sha_file(path) == recorded_hash and prior.get("sha256") == recorded_hash:
                downloaded = prior
            else:
                downloaded = capture_pdf(job["url"], path, expected_sha256=expected)
            receipt.update(acquisition=downloaded["status"], download=downloaded)
            graph.save(receipt_file, receipt)
            ocr = None
            if job.get("ocr_receipt"):
                index = graph.read(Path(job["ocr_receipt"]))
                if index.get("source_sha256") != downloaded["sha256"]:
                    raise ValueError("OCR is for a different original PDF")
                ocr = graph.read(Path(index["page_artifact"]))
                if sha_file(Path(index["page_artifact"])) != index.get("page_artifact_sha256"):
                    raise ValueError("OCR page receipt hash mismatch")
            receipt.update(extraction=extract_pdf(path, root / "extraction", downloaded["sha256"], ocr))
            if apply and job.get("reuse") == "cleared":
                mid = job["material_id"]
                if mid not in known:
                    raise ValueError("Unregistered or out-of-scope material ID")
                if expected != downloaded["sha256"] or not job.get("rights_note"):
                    raise ValueError("Hosted upload requires a pinned hash and recorded reuse decision")
                current = graph.req(material_path(mid))
                note = job["rights_note"]
                notes = current.get("abstract_or_notes") or ""
                if note not in notes:
                    patch = Request(graph.api + material_path(mid), method="PATCH",
                                    data=json.dumps({"abstract_or_notes": notes.rstrip() + "\n" + note}).encode(),
                                    headers=library_headers("application/json"))
                    with urlopen(patch, timeout=30) as response:
                        response.read()
                receipt.update(ingest="bytes_verified", file_id=upload(mid, path, expected))
            else:
                receipt["ingest"] = "local_only"
        except CaptureError as err:
            receipt.update(acquisition=err.code, reason=str(err), attempted=err.receipt)
        except (ValueError, OSError, KeyError) as err:
            receipt["error"] = f"{type(err).__name__}: {err}"
        finally:
            graph.save(receipt_file, receipt)
            receipts.append(receipt)
            print(source_key, receipt["acquisition"], receipt["ingest"], flush=True)
    return receipts


def ensure_runs(only, apply):
    receipts = []
    for material in get_materials():
        mid = material["id"]
        name = material.get("keywords") or material["title"][:70]
        if only and name not in only and mid not in only:
            continue
        if not material["file_count"]:
            continue
        associated = graph.req("/research-runs?material_id=" + mid)["items"]
        # Leave all existing and user-reviewed runs alone.
        if associated:
            continue
        inventory = graph.req("/research-runs/extraction-inventory/" + mid)
        files = sorted(f["file_id"] for f in inventory["files"] if f["eligible"])
        if not files:
            receipts.append({"material_id": mid, "name": name, "status": "awaiting_readable_extraction"})
            continue
        if not apply:
            receipts.append({"material_id": mid, "name": name, "status": "would_create_run"})
            continue
        ontology = graph.req("/research-runs/ontologies/general")
        config = {"ontology": ontology, "research_topic": "TAPA source reading; extraction candidates only",
                  "processing": {"mode": "manual"}, "augmentation": {"enabled": False}}
        data = {"title": ("TAPA source dossier — " + material["title"])[:195],
                "material_id": mid, "file_ids": files, "config": config}
        idempotency = "tapa-source-" + graph.digest([mid, files])
        request = Request(graph.api + "/research-runs/from-extraction", data=json.dumps(data).encode(),
                          headers={"Content-Type": "application/json", "Idempotency-Key": idempotency})
        with urlopen(request, timeout=40) as response:
            created = json.load(response)
        receipts.append({"material_id": mid, "name": name, "run_id": created["run_id"], "status": created["status"]})
    graph.save(graph.root / "created-runs.json", receipts)
    return receipts


def submit_drafts(progress_path, apply):
    """Write only nonempty, fully visited annotation batches. No accepts or releases."""
    progress = graph.read(progress_path)
    by_run = defaultdict(lambda: defaultdict(list))
    for summary in progress:
        by_run[summary["run_id"]][summary["batch_id"]].append(summary)
    receipts = []
    for run_id, batches in by_run.items():
        if run_id == "bc30a2ee-3c29-4091-a1e8-1b7e84fba5ed":
            continue
        path = "/research-runs/" + run_id
        snap = graph.cached_run(run_id)
        if apply:
            try:
                state = graph.req(path, attempts=1)
            except (TimeoutError, HTTPError, URLError) as err:
                receipts.append({"run_id": run_id, "status": "host_unavailable", "error": type(err).__name__})
                break
        else:
            state = snap["info"]
        if state["status"] != "awaiting_annotations":
            receipts.append({"run_id": run_id, "status": "not_awaiting_annotations"})
            continue
        missing = set(state["missing_batch_ids"])
        responses = {}
        for batch in snap["batches"]:
            bid = batch["batch_id"]
            if bid not in missing or bid not in batches:
                continue
            scanned = {
                r["unit_id"]: graph.read(graph.root / "gpu-windows" / (r["key"] + ".json"))["offsets"]
                for r in batches[bid] if r["status"] == "scanned"
            }
            if any(scanned.get(u["unit_id"]) != [0, len(u["text"])] for u in batch["units"]):
                continue
            units = {u["unit_id"]: u for u in batch["units"]}
            entities = {}
            assertions = {}
            for slot in batches[bid]:
                key = slot["key"]
                verdict_path = graph.root / "verdicts" / (key + ".json")
                if not verdict_path.exists():
                    continue
                response = graph.read(graph.root / "gpu-windows" / (key + ".json"))["response"]
                verifier = graph.read(verdict_path)
                if verifier["status"] != "screened":
                    continue
                source = units[slot["unit_id"]]
                labels = {e["local_id"]: e["label_original"] for e in response["entities"]}
                claims = [
                    {"id": a["local_id"], "subject": labels[a["subject"]], "predicate": a["predicate"],
                     "object": labels[a["object"]],
                     "quote": source["text"][a["evidence"][0]["start_char"]:a["evidence"][0]["end_char"]],
                     "attribution": a["epistemic_kind"]}
                    for a in response["assertions"]
                ]
                if verifier["claims_sha256"] != graph.digest(claims):
                    continue
                kept = [a for a in response["assertions"] if verifier["verdict"].get(a["local_id"]) == "draft"]
                used = {a[role] for a in kept for role in ("subject", "object")}
                for entity in response["entities"]:
                    if entity["local_id"] in used:
                        entities.setdefault(entity["local_id"], entity)
                for assertion in kept:
                    assertions.setdefault(assertion["local_id"], assertion)
            if not assertions:
                continue
            payload = {"entities": list(entities.values()), "assertions": list(assertions.values())}
            check = graph.process_response(payload, batch["units"], snap["ontology"])
            if not check["rejections"] and len(check["assertions"]) == len(assertions):
                responses[bid] = payload
        if not responses:
            continue
        graph.save(graph.root / "draft-payloads" / (run_id + ".json"), {"responses": responses})
        row = {"run_id": run_id, "status": "would_save",
               "batches": len(responses), "assertion_count": sum(len(r["assertions"]) for r in responses.values())}
        if apply:
            try:
                for index in range(0, len(responses), 30):
                    chunk = dict(list(responses.items())[index:index + 30])
                    graph.req(path + "/annotations", {"responses": chunk}, attempts=1)
                graph.req(path + "/resume", {}, attempts=1)
                row["status"] = "queued_for_draft"
            except (TimeoutError, HTTPError, URLError) as err:
                row.update(status="submit_or_resume_pending", error=type(err).__name__)
        receipts.append(row)
        graph.save(graph.root / ("draft-apply.json" if apply else "draft-preflight.json"), receipts)
        print(json.dumps(row), flush=True)
    graph.save(graph.root / ("draft-apply.json" if apply else "draft-preflight.json"), receipts)
    return receipts


def audit():
    runs = graph.req("/research-runs?limit=100")["items"]
    records = []
    for m in get_materials():
        prefix = "workbench:material/" + m["id"] + "/"
        attached_runs = [r for r in runs if any(d["locator"].startswith(prefix) for d in r["documents"])]
        records.append({"key": m.get("keywords") or m["title"], "material_id": m["id"], "files": m["file_count"],
                        "segments": m["segment_count"], "runs": len(attached_runs),
                        "draft_graphs": [r["run_id"] for r in attached_runs if r["has_saved_candidates"]]})
    graph.save(graph.root / "corpus-audit.json", records)
    print(json.dumps({"materials": len(records), "with_file": sum(r["files"] > 0 for r in records),
                      "with_attached_text": sum(r["files"] > 0 and r["segments"] > 0 for r in records),
                      "text_without_file": sum(r["files"] == 0 and r["segments"] > 0 for r in records),
                      "with_graph_candidates": sum(bool(r["draft_graphs"]) for r in records),
                      "attached_without_graph_candidates": sum(r["files"] > 0 and not r["draft_graphs"] for r in records)}))


def cli():
    parse = argparse.ArgumentParser(description=__doc__)
    parse.add_argument("action", choices=["recover", "ensure-runs", "graph", "graph-local", "verify", "submit", "source-rules", "audit", "all"])
    parse.add_argument("--manifest", type=Path)
    parse.add_argument("--apply", action="store_true")
    parse.add_argument("--only", nargs="+")
    parse.add_argument("--label", default="attached")
    parse.add_argument("--per-source", type=int, default=7)
    parse.add_argument("--all-windows", action="store_true")
    parse.add_argument("--include-existing", action="store_true",
                       help="Process only still-missing batches from eligible preexisting drafts")
    parse.add_argument("--unsaved", action="store_true")
    opts = parse.parse_args()
    if not opts.label.isascii() or not opts.label.replace("-", "").replace("_", "").isalnum():
        parse.error("Invalid run label")
    progress = graph.root / (opts.label + "-progress.json")
    if opts.action == "recover" or (opts.action == "all" and opts.manifest):
        if not opts.manifest:
            parse.error("--manifest is required for recover")
        recover(opts.manifest, opts.apply)
    if opts.action in ("ensure-runs", "all"):
        print(json.dumps(ensure_runs(opts.only, opts.apply)), flush=True)
    if opts.action in ("graph", "all"):
        asyncio.run(graph.main(opts))
    if opts.action == "graph-local":
        if not opts.manifest:
            parse.error("--manifest is required for graph-local")
        from batch_local import graph_local
        asyncio.run(graph_local(opts.manifest, opts.label, opts.per_source))
    if opts.action in ("verify", "all"):
        print(json.dumps(asyncio.run(verify(progress))), flush=True)
    if opts.action in ("submit", "all"):
        submit_drafts(progress, opts.apply)
    if opts.action == "source-rules":
        if not opts.manifest:
            parse.error("--manifest is required for source-rules")
        from batch_rules import apply_rules
        apply_rules(opts.manifest, opts.apply)
    if opts.action in ("audit", "all"):
        audit()


if __name__ == "__main__":
    cli()
