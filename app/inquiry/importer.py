"""Import a findings package (the turmeric pilot format) as an inquiry.

The importer reads the package's exported `findings_bundle.json` (v1), which already resolves every link of
the package's evidence_links_*.csv except place links (places are reached through their forms). It creates one
claim per finding, one record per distinct evidence item, one check run per check, one language_ref record
per place, and the links with their roles, notes and order. Everything starts as review status `draft`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Provenance
from .packs import validate_record
from .store import InquiryStore, canonical

BUCKET_TYPES = {"forms": "form", "protoforms": "reconstruction", "correspondences": "correspondence", "facts": "fact",
                "routes": "route", "shifts": "meaning_change", "figures": "figure", "discrepancies": "discrepancy",
                "map_labels": "map_label", "sets": "cognate_set"}
LINK_FIELDS = ("role", "link_note")


def _provenance(record_type: str, item: dict) -> dict:
    """How each pilot record was obtained, as documented in the package READMEs."""
    dataset = str(item.get("dataset", ""))
    if record_type in ("form", "reconstruction"):
        verified = not dataset.startswith("K2010 Table 5") and dataset != ""
        return Provenance(
            anchor={"document_label": dataset, "page": str(item.get("page", "")), "locator": str(item.get("id", ""))},
            cited_source=item.get("source") or None, method="as_printed",
            verification={"status": "matched" if verified else "not_checked",
                          "detail": "value found in the PDF text layer" if verified
                          else "Workbench transcription of K2010 Table 5; not re-checked against the text layer"},
        ).model_dump()
    if record_type == "map_label" or (record_type == "correspondence" and "image" in str(item.get("status", ""))):
        return Provenance(anchor={"document_label": str(item.get("where", "") or "slide/figure")},
                          method="read_from_image",
                          verification={"status": "read_by_eye", "detail": "read from a rendered image"}).model_dump()
    return Provenance(anchor={"document_label": str(item.get("where", ""))}, method="manual").model_dump()


def import_findings_bundle(store: InquiryStore, bundle_path: Path, *, label: str, title: str, question: str,
                           scope: str = "", visibility: str = "private", actor: str = "importer") -> dict[str, Any]:
    bundle = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    if bundle.get("bundle_version") != 1:
        raise ValueError("expected a findings bundle v1")
    meta = store.create({
        "label": label, "title": title, "type": "replicate", "question": question, "scope": scope, "anchors": [],
        "pack": "linguistics/1", "reviewers": ["owner"], "visibility": visibility,
        "presentation": {"notice": bundle.get("notice", ""), "documents": bundle.get("documents", {}),
                         "sections": bundle.get("sections", [])},
        "source_package": {"path": str(bundle_path), "generated_at": bundle.get("generated_at")},
    }, actor=actor)

    counts = {"claims": 0, "records": 0, "check_runs": 0, "links": 0, "places": 0}
    with store.transaction(meta["inquiry_id"], actor) as tx:
        for place_id, fields in bundle.get("places", {}).items():
            validate_record("linguistics/1", "language_ref", fields)
            tx.add("records", {"label": place_id, "type": "language_ref", "fields": fields,
                               "provenance": Provenance(method="imported", anchor={"document_label": "reference_data / Table 5 dataset"}).model_dump()})
            counts["places"] += 1

        record_keys: dict[str, tuple[str, str]] = {}   # "<type>:<label>" -> (record id, canonical fields)
        run_keys: dict[str, str] = {}
        for order, f in enumerate(bundle["findings"]):
            claim_id = tx.add("claims", {
                "label": f["id"], "statement": f["claim"], "section": f.get("section", ""), "order": order,
                "origin": {"kind": "method" if f.get("section") == "method" else "paper",
                           "anchor": {"document_label": f.get("document", ""), "page": f.get("pages", "")}},
                "reasoning": [r.strip() for r in f.get("reasoning", "").split(";") if r.strip()],
                "depends_on": list(f.get("depends_on", [])), "competes_with": [],
                "evidence_summary": f.get("evidence_summary", ""), "cited_sources": f.get("cited_sources", ""),
                "figure_to_rebuild": f.get("figure_to_rebuild", "")})
            counts["claims"] += 1
            link_order = 0
            for bucket, items in f.get("evidence", {}).items():
                for item in items:
                    role, note = item.get("role", "data"), item.get("link_note", "")
                    if bucket == "checks":
                        key = item["check_id"]
                        if key not in run_keys:
                            run_keys[key] = tx.add("check_runs", {
                                "label": key, "claim_id": claim_id, "check_id": key.split("-")[0].lower(),
                                "question": item["question"], "reading": item["reading"],
                                "caveats": item.get("caveats", []), "result": None, "stale": False,
                                "provenance": {"method": "imported", "detail": "computed by the package builders"}})
                            counts["check_runs"] += 1
                        target_kind, target_id = "check_run", run_keys[key]
                    else:
                        rtype = BUCKET_TYPES[bucket]
                        fields = {k: v for k, v in item.items() if k not in LINK_FIELDS}
                        rlabel = str(fields.get("id") or fields.get("label"))
                        rkey = f"{rtype}:{rlabel}"
                        if rkey in record_keys:
                            rid, canon = record_keys[rkey]
                            if canon != canonical(fields):
                                raise ValueError(f"record {rkey} has different content in two findings")
                        else:
                            validate_record("linguistics/1", rtype, fields)
                            rid = tx.add("records", {"label": rlabel, "type": rtype, "fields": fields,
                                                     "provenance": _provenance(rtype, fields)})
                            record_keys[rkey] = (rid, canonical(fields))
                            counts["records"] += 1
                        target_kind, target_id = "record", rid
                    tx.add("links", {"claim_id": claim_id, "target_kind": target_kind, "target_id": target_id,
                                     "role": role, "note": note, "order": link_order})
                    link_order += 1
                    counts["links"] += 1
    return {"inquiry": store.get(meta["inquiry_id"]), "counts": counts}
