"""Save the curated bibliography as citation-only leads in the isolated intake."""

import argparse
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake_storage", type=Path)
    parser.add_argument("--augmentation-candidates", type=Path, required=True, help="Path to the private augmentation candidates JSON")
    args = parser.parse_args()
    root = args.intake_storage.resolve()
    receipt = json.loads((root / "baseline-intake.json").read_text())
    if not receipt.get("local_only") or Path(receipt["storage"]) != root:
        parser.error("Supply the isolated storage created by stage_baseline.py")
    os.environ["REPOSITORY_STORAGE_ROOT"] = str(root)
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import repository
    from app.repository.knowledge_pipeline.store import write_json

    source_pack = json.loads(args.augmentation_candidates.read_text())
    collection = receipt["collection"] + " / Augmentation leads"
    app = FastAPI()
    app.include_router(repository.router, prefix="/api/v1")
    records = []
    with TestClient(app) as client:
        for lead in source_pack["candidates"]:
            marker = f"turmeric-intake:{lead['id']}"
            with repository.get_connection() as conn:
                row = conn.execute("SELECT id FROM materials WHERE collection=? AND raw_reference=?",
                                   (collection, marker)).fetchone()
            if row is None:
                notes = "\n".join([lead["contribution"], "Locator: " + lead["locator"],
                                   "Limits: " + lead["limit"], "Intake: " + lead["intake"],
                                   "Review seeds: " + ", ".join(lead["seed_labels"])])
                if lead.get("document_url"):
                    notes += "\nDocument: " + lead["document_url"]
                response = client.post("/api/v1/repository/materials", json={
                    "title": lead["citation"], "collection": collection, "source_type": "bibliography",
                    "source_url": lead["url"], "abstract_or_notes": notes, "raw_reference": marker,
                    "status": "needs_review",
                })
                response.raise_for_status()
                row = response.json()
            records.append({"candidate_id": lead["id"], "material_id": row["id"], "track": lead["track"]})
    write_json(root / "augmentation-intake.json", {"collection": collection, "count": len(records),
                                                  "citations_only": True, "materials": records})
    print(f"{len(records)} citation-only leads available for review in {collection}")


if __name__ == "__main__":
    main()
