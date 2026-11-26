"""Run a library check over a claim's linked records and store the result as a check run linked to the claim."""
from __future__ import annotations

from .checks import run_check
from .store import Transaction, digest, now

INPUT_ROLES = {"data", "key_example", "counterpoint"}


def claim_inputs(tx: Transaction, claim_id: str, record_types: list[str] | None) -> list[dict]:
    records = tx.items("records")
    out = []
    for lk in sorted(tx.items("links").values(), key=lambda x: x.get("order", 0)):
        if lk["claim_id"] != claim_id or lk["target_kind"] != "record" or lk["role"] not in INPUT_ROLES:
            continue
        rec = records.get(lk["target_id"])
        if rec and rec.get("review", {}).get("status") != "rejected" and (not record_types or rec["type"] in record_types):
            out.append(rec)
    return out


def places_of(tx: Transaction) -> dict[str, dict]:
    return {r["label"]: r["fields"] for r in tx.items("records").values() if r["type"] == "language_ref"}


def compute(tx: Transaction, claim_id: str, check_id: str, params: dict, record_types: list[str] | None) -> dict:
    inputs = claim_inputs(tx, claim_id, record_types)
    if not inputs:
        raise ValueError("the claim has no linked records of the requested types")
    out = run_check(check_id, inputs, params, places_of(tx))
    return {"check_id": check_id, "params": params, "record_types": record_types or [], "claim_id": claim_id,
            "input_ids": [r["id"] for r in inputs],
            "inputs_digest": digest([[r["id"], r["fields"], r.get("provenance")] for r in inputs]),
            "result": out["result"], "reading": out["reading"], "caveats": out["caveats"], "stale": False,
            "ran_at": now(), "code_version": "research-inquiry/1 checks v1"}


def run_and_store(tx: Transaction, claim_ref: str, check_id: str, params: dict, record_types: list[str] | None,
                  label: str | None, question: str | None) -> dict:
    claim_id = tx.resolve("claims", claim_ref)
    run = compute(tx, claim_id, check_id, params, record_types)
    claim_label = tx.items("claims")[claim_id]["label"]
    n = 1 + sum(1 for r in tx.items("check_runs").values() if r.get("claim_id") == claim_id)
    run["label"] = label or f"CHK-{claim_label}-{n}"
    run["question"] = question or f"{check_id} on {claim_label}"
    key = tx.add("check_runs", run)
    order = 1 + max((lk.get("order", 0) for lk in tx.items("links").values() if lk["claim_id"] == claim_id), default=-1)
    tx.add("links", {"claim_id": claim_id, "target_kind": "check_run", "target_id": key, "role": "check",
                     "note": "", "order": order})
    return tx.items("check_runs")[key]


def rerun(tx: Transaction, run_ref: str) -> dict:
    key = tx.resolve("check_runs", run_ref)
    old = tx.items("check_runs")[key]
    if not old.get("input_ids"):
        raise ValueError("this check run was imported, not computed here; it cannot be re-run")
    fresh = compute(tx, old["claim_id"], old["check_id"], old.get("params", {}), old.get("record_types") or None)
    return tx.update("check_runs", key, fresh, note="re-run")
