#!/usr/bin/env python3
"""Import provisional local source readings; CLI previews unless --apply is set."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.inquiry.models import Provenance, SourceCheckIn, SourceRef
from app.inquiry.store import InquiryStore


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _paraphrased(value):
    """Keep structured readings and limitations without copying prose excerpts."""
    if isinstance(value, dict):
        return {k: _paraphrased(v) for k, v in value.items() if k not in {"snippet", "essential_quote"}}
    if isinstance(value, list):
        return [_paraphrased(v) for v in value]
    return value


def _sources(bundle: dict, check: dict) -> dict:
    registry = bundle.get("sources")
    if registry:
        refs = check.get("source_refs") or ([check["source"]] if check.get("source") in registry else [])
        if not refs or any(key not in registry for key in refs):
            raise ValueError(f"{check['id']}: missing source reference")
        return {key: registry[key] for key in refs}
    if isinstance(bundle.get("source"), dict):
        return {"source": bundle["source"]}
    raise ValueError(f"{check['id']}: missing source metadata")


def _verify_sources(sources: dict, verified: dict) -> None:
    for value in sources.values():
        path = value.get("path") or value.get("pdf_path") or value.get("local_pdf_path")
        expected = value.get("sha256") or value.get("pdf_sha256")
        if not path or not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("source needs a local PDF path and SHA-256")
        if path not in verified:
            verified[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        if verified[path] != expected:
            raise ValueError(f"source hash mismatch: {path}")
        if value.get("image_sha256"):
            image = value.get("image_path")
            if not image or hashlib.sha256(Path(image).read_bytes()).hexdigest() != value["image_sha256"]:
                raise ValueError(f"image hash mismatch: {image}")


def _question_labels(bundle: dict, check: dict) -> list[str]:
    explicit = bundle.get("inquiry_questions")
    if explicit:
        questions = explicit
    elif check["id"].startswith("QC-"):
        questions = ["EXP-Q3", "EXP-Q4", "EXP-Q5"]
    elif check["id"].startswith(("WOL", "WOLEA")):
        questions = ["EXP-Q1", "EXP-Q4", "EXP-Q5", "EXP-Q6"]
    elif check["id"].startswith("POH-"):
        questions = ["EXP-Q1", "EXP-Q5", "EXP-Q6"]
    else:
        raise ValueError(f"{check['id']}: no inquiry-question mapping")
    labels = set()
    for label in questions:
        match = re.fullmatch(r"EXP-Q([1-6])", label)
        if not match:
            raise ValueError(f"invalid exploratory question: {label}")
        labels.update([label, f"EXP-H{match[1]}A", f"EXP-H{match[1]}B"])
    labels.update(label for label in check.get("record_labels", []) if label.startswith("EXP-H"))
    return sorted(labels)


def apply_source_comparisons(store: InquiryStore, ref: str, directory: Path, *, apply: bool = False,
                             actor: str = "cli-source-reading") -> dict:
    """Prevalidate every file and conflict, then add only new draft records/checks.

    A matching payload hash skips a prior check. A changed payload requires a new
    check identifier or explicit researcher reconciliation; it never overwrites.
    """
    meta = store.get(ref)
    if meta.get("type") != "explore":
        raise ValueError("source comparisons require a separate exploratory inquiry")
    records = store.items(ref, "records")
    claims = store.items(ref, "claims")
    existing_checks = {r["label"]: r for r in store.items(ref, "source_checks").values()}
    record_labels = defaultdict(list)
    for record in records.values():
        record_labels[record["label"]].append(record)
    claim_labels = {claim["label"]: claim for claim in claims.values()}
    paths = sorted(Path(directory).glob("*.json"))
    if not paths:
        raise ValueError("no source-comparison JSON files")
    plan, verified, seen = [], {}, set()
    skipped = 0
    for path in paths:
        raw = path.read_bytes()
        bundle = json.loads(raw)
        if bundle.get("status") not in {"draft", "draft_awaiting_review"}:
            raise ValueError(f"{path.name}: source bundle must have draft status")
        if not isinstance(bundle.get("checks"), list) or not bundle["checks"]:
            raise ValueError(f"{path.name}: missing checks")
        for check in bundle["checks"]:
            cid = check.get("id", "")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", cid) or cid in seen:
                raise ValueError(f"invalid or duplicate check id: {cid}")
            if check.get("status") not in {"draft", "draft_awaiting_review"}:
                raise ValueError(f"{cid}: source comparison must have draft status")
            seen.add(cid)
            sources = _sources(bundle, check)
            _verify_sources(sources, verified)
            for image in check.get("image_paths", []) + check.get("locator", {}).get("image_paths", []):
                if not Path(image).is_file():
                    raise ValueError(f"missing reading image: {image}")
            question_labels = _question_labels(bundle, check)
            if any(label not in claim_labels for label in question_labels):
                raise ValueError(f"{cid}: missing exploratory claims")
            targets = []
            for label in check.get("record_labels", []):
                matches = record_labels.get(label, [])
                if len(matches) > 1:
                    raise ValueError(f"ambiguous record label: {label}")
                if matches:
                    targets.append(matches[0])
                elif label not in claim_labels:
                    raise ValueError(f"unknown record or claim label: {label}")
            observation = check.get("source_observation", check.get("observation"))
            if not observation or not check.get("proposed_comparison"):
                raise ValueError(f"{cid}: observation and provisional comparison required")
            payload = {"check": check, "sources": sources,
                       "inquiry_questions": question_labels,
                       "literal_forms": bundle.get("literal_forms", {})}
            payload_hash = _digest(payload)
            label = "EXP-READ-" + cid
            old = record_labels.get(label, [])
            if old:
                if len(old) != 1 or old[0].get("fields", {}).get("source_reading_hash") != payload_hash:
                    raise ValueError(f"conflicting existing source-reading label: {label}")
                skipped += 1
                continue
            comparison = check["proposed_comparison"]
            original_verdict = comparison.get("verdict", "not_checked") if isinstance(comparison, dict) else "not_checked"
            verdict = {"supports": "supports", "differs": "differs", "not_checked": "not_checked",
                       "supports_as_printed_transcription": "supports"}.get(original_verdict, "not_checked")
            name_parts = []
            for source in sources.values():
                name = source.get("document") or source.get("citation") or " ".join(
                    str(source.get(key, "")) for key in ("authors", "year", "title")).strip()
                if not name:
                    raise ValueError(f"{cid}: source name required")
                if name not in name_parts:
                    name_parts.append(name)
            source_ref = SourceRef(name="; ".join(name_parts)[:200], kind="cited_reference", url="",
                                   accessed_at=check.get("read_date") or bundle.get("read_date")
                                   or bundle.get("read_on") or bundle.get("checked_at_date"))
            scope = comparison.get("scope", "See the full provisional comparison in the linked reading fact.") if isinstance(comparison, dict) else "See the full provisional comparison in the linked reading fact."
            note = (f"Draft source reading {cid}; original nuanced verdict: {original_verdict}; scope: {scope}. "
                    f"Full comparison and limitations: {label}. No scientific acceptance or source independence established.")
            source_entries = []
            for target in targets:
                body = SourceCheckIn(record=target["id"], source=source_ref, verdict=verdict, found_value="",
                                     detail=f"Provisional source-image comparison; full observation: {label}.", note=note)
                source_label = f"EXP-SRC-{cid}-{target['label']}"
                if source_label in existing_checks:
                    raise ValueError(f"conflicting existing source-check label: {source_label}")
                source_entries.append({"label": source_label, "record_id": target["id"],
                    "record_label": target["label"], "record_type": target["type"], "source": body.source.model_dump(),
                    "method": "manual", "adapter": None, "query": {}, "found_value": "", "found": None,
                    "comparison": None, "proposed_verdict": None, "verdict": body.verdict,
                    "snippet": "", "detail": body.detail, "note": body.note,
                    "source_reading_hash": payload_hash, "source_reading_label": label})
            fields = {"text": f"Provisional source reading {cid}; compare the structured observation and limitations before interpretation.",
                      "epistemic_status": "provisional_source_reading", "source_reading_hash": payload_hash,
                      "source_check_file": str(path.resolve()), "source_check_file_sha256": hashlib.sha256(raw).hexdigest(),
                      "source_check_id": cid, "source_independence": "not_established",
                      "observation": _paraphrased(observation), "proposed_comparison": _paraphrased(comparison),
                      "limitations": check.get("limitations", []), "source_metadata": _paraphrased(sources),
                      "reading_payload": _paraphrased(check),
                      "literal_forms": bundle.get("literal_forms", {}), "scientific_review": "pending"}
            provenance = Provenance(method="manual", cited_source=source_ref.name,
                                    anchor={"document_label": source_ref.name, "locator": f"{path.name} / {cid}"},
                                    verification={"status": "not_checked", "detail": "Local image reading proposal; researcher source review pending."}).model_dump()
            plan.append({"label": label, "fields": fields, "provenance": provenance,
                         "claims": [claim_labels[key]["id"] for key in question_labels],
                         "source_checks": source_entries})
    counts = {"checks_parsed": len(seen), "facts": len(plan), "links": sum(len(p["claims"]) for p in plan),
              "source_checks": sum(len(p["source_checks"]) for p in plan), "skipped": skipped, "applied": apply}
    if apply and plan:
        with store.transaction(ref, actor, expected_revision=meta["revision"]) as tx:
            for item in plan:
                rid = tx.add("records", {"label": item["label"], "type": "fact", "fields": item["fields"],
                                         "provenance": item["provenance"]})
                for claim_id in item["claims"]:
                    tx.add("links", {"claim_id": claim_id, "target_kind": "record", "target_id": rid,
                                     "role": "caveat", "order": 0,
                                     "note": "Provisional source reading with limits; no scientific acceptance or independent corroboration implied."})
                for entry in item["source_checks"]:
                    tx.add("source_checks", entry)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Existing inquiry-store root")
    parser.add_argument("--ref", default="turmeric-exploration")
    parser.add_argument("--directory", type=Path, default=ROOT / "docs/turmeric/exploration/source_checks")
    parser.add_argument("--apply", action="store_true", help="Save drafts after successful prevalidation")
    args = parser.parse_args()
    organization_dir = args.root / hashlib.sha256(b"workbench").hexdigest()[:32]
    if not organization_dir.is_dir():
        parser.error("--root must point to an existing inquiry-store root")
    print(json.dumps(apply_source_comparisons(InquiryStore(args.root), args.ref, args.directory, apply=args.apply), indent=2))


if __name__ == "__main__":
    main()
