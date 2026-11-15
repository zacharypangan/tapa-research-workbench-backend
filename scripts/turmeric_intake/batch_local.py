"""Build separate private draft graphs directly from verified extracted PDFs."""
from __future__ import annotations

from pathlib import Path

import httpx

import batch_graph as graph
from batch_extract import extract_pdf
from app.repository.knowledge_pipeline.adapters import _unit
from app.repository.knowledge_pipeline.ontologies import ontology_template


async def graph_local(manifest: Path, label: str, per_source: int):
    if not 1 <= per_source <= 2000:
        raise ValueError("per-source window limit must be 1–2000")
    ontology = ontology_template("general")
    results = []
    graphs = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=8)) as client:
        for job in graph.read(manifest)["sources"]:
            if job.get("blocked_reason"):
                continue
            key = job["id"]
            if not key.isascii() or not key.replace("-", "").replace("_", "").isalnum():
                raise ValueError("Invalid stable source ID")
            storage = graph.root / "sources" / key
            source = Path(job["local_pdf"]) if job.get("local_pdf") else storage / "source.pdf"
            if not source.is_file() or not job.get("sha256"):
                continue
            data = extract_pdf(source, storage / "extraction", job["sha256"])
            pages = []
            for record in data["pages"]:
                if record["status"] != "native_text":
                    continue
                raw = (storage / "extraction" / record["artifact"]).read_text()
                a = graph.explicit.search(raw)
                b = graph.focused.search(raw)
                c = graph.adjacent.search(raw)
                score = 100 * len(graph.explicit.findall(raw)) + 30 * len(graph.focused.findall(raw)) + len(graph.adjacent.findall(raw))
                preferred = record["pdf_page"] in job.get("preferred_pages", [])
                if not preferred and not (a or b or c):
                    continue
                center = (a or b or c).start() if a or b or c else 0
                start = max(0, center - 700) if len(raw) > 3000 else 0
                stop = min(len(raw), start + 3000)
                pages.append((10000 * int(preferred) + score, record["pdf_page"], raw, start, stop, bool(a or b)))
            pages.sort(key=lambda v: (-v[0], v[1]))
            run_id = "local-" + graph.digest([key, data["source_sha256"]])[:24]
            facts = []
            scope = []
            for _, page, raw, start, stop, topical in pages[:per_source]:
                locator = {"kind": "pdf_page", "pdf_page": page, "source_sha256": data["source_sha256"]}
                unit = _unit(key, key + ":" + data["source_sha256"], locator, raw)
                job_key = graph.digest([run_id, unit["unit_id"], start, stop, "private-source-v1"])
                batch_id = "local-" + graph.digest(unit["unit_id"])[:24]
                scan = {"key": job_key, "source": key, "run_id": run_id, "batch_id": batch_id, "ontology": ontology,
                        "unit": unit, "offsets": [start, stop], "page": page,
                        "scope": "turmeric_passage" if topical else "document_context"}
                receipt = await graph.scan_one(client, scan)
                scope.append({"batch_id": batch_id, "units": [unit]})
                results.append(receipt)
                if receipt["status"] != "scanned":
                    continue
                checked = graph.process_response(graph.read(graph.root / "gpu-windows" / (job_key + ".json"))["response"],
                                                 [unit], ontology)
                if not checked["rejections"]:
                    facts.append({"locator": locator, "unit_sha256": unit["text_sha256"], "graph": checked})
            graph.save(graph.root / "snapshots" / (run_id + ".json"),
                       {"info": {"status": "private_only"}, "ontology": ontology, "batches": scope})
            graphs.append({"source": key, "source_sha256": data["source_sha256"], "text_pages": data["text_pages"],
                           "ocr_required_pages": data["ocr_required_pages"], "scanned_pages": len(scope),
                           "draft_relationships": sum(len(f["graph"]["assertions"]) for f in facts),
                           "review_status": "pending", "pages": facts})
            print(key, "text pages", data["text_pages"], "draft relationships", graphs[-1]["draft_relationships"], flush=True)
            graph.save(graph.root / (label + "-private-graphs.json"), graphs)
    graph.save(graph.root / (label + "-progress.json"), results)
    return graphs
