"""Register the supplied turmeric PDFs and Table 5 in a fresh local Workbench."""

import argparse
import asyncio
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_directory", type=Path)
    parser.add_argument("fresh_storage", type=Path)
    parser.add_argument("--table5-review", type=Path, required=True, help="Path to the private reviewed Table 5 CSV")
    args = parser.parse_args()
    specs = [
        ("1a ", "kikusawa-intoh-table5", "Kikusawa — The Movement of People and Plants in the Pacific (supplied manuscript)", "Ritsuko Kikusawa", 2010, "other",
         "PDF pp. 12–17 turmeric section; Table 5 pp. 13–14; references pp. 18–20. 2010 is from the supplied filename. Earlier 2009 symposium noted in the manuscript."),
        ("1b ", "kikusawa-intoh-table5", "Kikusawa — Taiwan symposium slides, The Movement of People and Plants in the Pacific", "Ritsuko Kikusawa", None, "presentation",
         "Slides 24–43 are the turmeric presentation. Same study family as the manuscript. Slide 30 expands manuscript Set A variants and has a provisional Palau citation."),
        ("2 ", "kikusawa-reid-2007", "Kikusawa and Reid — Proto who utilized turmeric, and how? (supplied copy)", "Ritsuko Kikusawa; Lawrence A. Reid", 2007, "publication",
         "DOI 10.1075/cll.30.32kik. Supplied copy lacks final references; local PDF pages differ from final printed pagination. Its Micronesian discussion draws on the overlapping Kikusawa–Intoh project."),
    ]
    pdfs = []
    for prefix, *metadata in specs:
        matches = list(args.pdf_directory.glob(prefix + "*.pdf"))
        if len(matches) != 1:
            parser.error(f"Expected exactly one PDF starting with {prefix!r}")
        pdfs.append((matches[0], metadata))
    root = args.fresh_storage.resolve()
    root.mkdir(mode=0o700)
    # Applies to this process and its local PDF worker only.
    os.environ["REPOSITORY_STORAGE_ROOT"] = str(root)

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import repository, research_runs
    from app.repository.knowledge_pipeline.jobs import GraphScheduler, SHARED_WORKSPACE
    from app.repository.knowledge_pipeline.service import ResearchPipeline
    from app.repository.knowledge_pipeline.store import RunStore, read_json, write_json
    from app.repository.turmeric_pilot.extraction import turmeric_ontology
    from app.repository.turmeric_pilot.ingest import COLLECTION, prepare_table

    repository.init_repository_db()
    scheduler = GraphScheduler(RunStore(root / "research_runs", SHARED_WORKSPACE),
                               pipeline_factory=ResearchPipeline)
    app = FastAPI()
    app.include_router(repository.router, prefix="/api/v1")
    app.include_router(research_runs.router, prefix="/api/v1")
    # A local, in-process staging run is the owner's own: skip the hosted sign-in checks.
    from app.api import library_guard
    for guard in (library_guard.require_library_owner, library_guard.require_owner, library_guard.require_observation_writer):
        app.dependency_overrides[guard] = lambda: None
    sources = []
    with TestClient(app) as client, patch.object(research_runs, "get_scheduler", return_value=scheduler):
        # Skip optional indexing/model work; the native graph scheduler below
        # is the only worker, and it runs with no provider or web frontier.
        with patch("app.repository.processing_jobs.enqueue_material", return_value={"job_id": "intake-manual-only"}):
            def upload(material, path, mime):
                data = path.read_bytes()
                reply = client.post(f"/api/v1/repository/materials/{material}/files",
                                    params={"filename": path.name, "mime_type": mime}, content=data)
                reply.raise_for_status()
                file_id = reply.json()["id"]
                return {"material_id": material, "file_id": file_id, "filename": path.name,
                        "sha256": sha256(data).hexdigest(),
                        "locator": f"workbench:material/{material}/file/{file_id}"}

            for path, (family, title, authors, year, source_type, note) in pdfs:
                reply = client.post("/api/v1/repository/materials", json={
                    "title": title, "authors": authors, "year": str(year) if year else None, "source_type": source_type,
                    "collection": COLLECTION, "status": "needs_review", "abstract_or_notes": note,
                })
                reply.raise_for_status()
                sources.append({**upload(reply.json()["id"], path, "application/pdf"),
                                "source_family": family, "title": title, "note": note})
            table_out = root / "table5"
            prepare_table(args.table5_review, pdfs[0][0], table_out,
                          source_locator=sources[0]["locator"], table_locator="Table 5; PDF pp. 13–14",
                          reviewed_by="Codex visual transcription check; specialist review pending")
            table = {**upload(sources[0]["material_id"], table_out / "table.json", "application/json"),
                     "source_family": sources[0]["source_family"], "derived_from": sources[0]["locator"],
                     "title": "Table 5 (review transcription)", "note": "One unit per printed row; preserve forms and citations."}
        sources.append(table)
        reply = client.post("/api/v1/research-runs", json={
            "title": "Micronesian turmeric — starting documents (manual review)",
            "documents": [{key: src[key] for key in ("material_id", "file_id")} for src in sources],
            "config": {"ontology": turmeric_ontology(), "research_topic": "Micronesian turmeric plant and processed product",
                       "processing": {"mode": "manual"}, "augmentation": {"enabled": False}},
        })
        reply.raise_for_status()
        run_id = reply.json()["run_id"]
        if not asyncio.run(scheduler.process(run_id)):
            raise RuntimeError("Could not advance the local baseline")
        status = client.get(f"/api/v1/research-runs/{run_id}").json()
    if status["status"] != "awaiting_annotations":
        raise RuntimeError(f"Expected the manual review gate, got {status['status']}")
    run = scheduler.store.path(run_id)
    ingest = read_json(run / "ingest.json")
    counts = Counter(row["source_id"] for row in ingest["units"])
    assert counts["DOC_004"] == 53
    assert all(snapshot["raw_sha256"] == source["sha256"] for snapshot, source in zip(ingest["sources"], sources, strict=True))
    for snapshot, source in zip(ingest["sources"], sources, strict=True):
        source.update(run_source_id=snapshot["source_id"], units=counts[snapshot["source_id"]],
                      ingest_status=snapshot["status"], unreadable_locators=snapshot.get("unreadable_locators", []))
    summary = {"collection": COLLECTION, "local_only": True, "run_id": run_id, "status": status["status"],
               "storage": str(root), "run_directory": str(run), "batches": str(run / "primary_batches.json"),
               "batch_count": len(read_json(run / "primary_batches.json")), "sources": sources,
               "table_rows": counts["DOC_004"], "external_model_calls": False, "web_collection": False}
    write_json(root / "baseline-intake.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
