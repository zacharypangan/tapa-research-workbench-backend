"""Research inquiries API (contract research-inquiry/1, phase 1).

Reads: public inquiries are open; private ones need the owner token; `link` ones accept ?key=<link_key>.
Writes always need the owner token (X-Workbench-Admin-Token), the same pattern as cancelling research runs,
until the site has accounts. Send hosted calls one at a time.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.inquiry.participation import ResearchRoute, can_contribute, key_hash
from app.inquiry import scan as consistency
from app.inquiry.comparison import (ComparisonCaptureIn, ComparisonGroupIn, ComparisonPatch,
                                    assign_group, capture_observation, comparison_view, patch_comparison)
from app.inquiry.reasoning import (ReasoningIn, ReasoningReviewIn, reasoning_view, review_reasoning,
                                  save_reasoning)
from app.inquiry.models import (ClaimIn, ClaimPatch, InquiryCreate, InquiryPatch, LinkIn, LookupIn, RecordIn,
                                RecordPatch, RequirementIn, RequirementPatch, ReviewBatch, ScanIn, SourceCheckIn)
from app.inquiry.sources import (ADAPTERS, SNIPPET_MAX, Fetcher, SourceUnavailable, check_label,
                                 queue as source_queue)
from app.inquiry.packs import PACKS, validate_record
from app.inquiry.checks import catalog as check_catalog
from app.inquiry.runs import rerun, run_and_store
from app.inquiry.release import build_view
from app.inquiry.cldf import dataset_zip
from app.inquiry.view_extras import add_exploration_fields
from app.inquiry.store import InquiryStore, NotFound, RevisionConflict
from app.repository.settings import STORAGE_ROOT
from app.api.inquiry_revision import router as revision_router
from app.api.inquiry_composition import router as composition_router
from app.api.inquiry_spatial import router as spatial_router

router = APIRouter(prefix="/inquiries", tags=["inquiries"], route_class=ResearchRoute)
router.include_router(revision_router)
router.include_router(composition_router)
router.include_router(spatial_router)
ACTOR = "owner"


@lru_cache(maxsize=1)
def _store_for(root: str) -> InquiryStore:
    return InquiryStore(Path(root))


def storage_root() -> str:
    return os.getenv("INQUIRY_STORAGE_ROOT", os.path.join(STORAGE_ROOT, "inquiries"))


def get_store() -> InquiryStore:
    return _store_for(storage_root())


@lru_cache(maxsize=1)
def _fetcher_for(root: str) -> Fetcher:
    return Fetcher(Path(root) / "_source_cache")


def get_fetcher() -> Fetcher:
    """Shared so the per-host pause and the cache apply across requests."""
    return _fetcher_for(storage_root())


def is_owner(token: str | None) -> bool:
    expected = os.getenv("MODEL_GATEWAY_TOKEN", "").strip()
    return bool(token) and len(expected) >= 32 and secrets.compare_digest(token.encode(), expected.encode())


def require_owner(token: str | None) -> None:
    if not is_owner(token):
        raise HTTPException(403, "Changing inquiries requires the owner's admin token")


def can_read(meta: dict, token: str | None, key: str | None) -> bool:
    if meta.get("visibility") == "public" or is_owner(token) or can_contribute(meta):
        return True
    return meta.get("visibility") == "link" and bool(key) and secrets.compare_digest(
        str(key).encode(), str(meta.get("link_key", "")).encode())


def public_meta(meta: dict, owner: bool) -> dict:
    return {**{k: v for k, v in meta.items() if k != "contribution_access" and (owner or k not in ("link_key", "source_package"))},
            "can_contribute": owner or can_contribute(meta), "contribution_link_enabled": bool((meta.get("contribution_access") or {}).get("enabled")) if owner else False}


def guard_read(store: InquiryStore, ref: str, token: str | None, key: str | None) -> dict:
    try:
        meta = store.get(ref)
    except NotFound:
        raise HTTPException(404, "Inquiry not found")
    if not can_read(meta, token, key):
        raise HTTPException(404, "Inquiry not found")  # do not reveal private inquiries
    return meta


def mapped(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFound):
        return HTTPException(404, str(exc).strip("'"))
    if isinstance(exc, RevisionConflict):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def expected_revision(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    try:
        return int(if_match.strip('"W/ '))
    except ValueError:
        raise HTTPException(400, "If-Match must be the inquiry revision number")


Token = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512)


@router.get("/packs")
async def list_packs() -> dict:
    return PACKS


@router.get("/check-catalog")
async def list_checks() -> dict:
    return check_catalog()


@router.get("/source-adapters")
async def list_source_adapters() -> list[dict]:
    return [a.describe() for a in ADAPTERS.values()]


@router.get("")
async def list_inquiries(token: str | None = Token) -> list[dict]:
    store, owner = get_store(), is_owner(token)
    metas = await run_in_threadpool(store.list)
    return [public_meta(m, owner) for m in metas if owner or m.get("visibility") == "public"]


@router.post("", status_code=201)
async def create_inquiry(body: InquiryCreate, token: str | None = Token,
                         idempotency_key: str | None = Header(default=None, max_length=200)) -> dict:
    require_owner(token)
    try:
        return await run_in_threadpool(get_store().create, body.model_dump(), ACTOR, idempotency_key)
    except ValueError as exc:
        raise mapped(exc)


@router.get("/{ref}")
async def get_inquiry(ref: str, token: str | None = Token, key: str | None = Query(default=None)) -> dict:
    return public_meta(guard_read(get_store(), ref, token, key), is_owner(token))


@router.post('/{ref}/contribution-link')
async def invite_contributor(ref: str, token: str | None = Token, if_match: str | None = Header(default=None)):
    require_owner(token)
    secret = secrets.token_urlsafe(32)
    def invite():
        with get_store().transaction(ref, ACTOR, expected_revision(if_match)) as tx:
            tx.set_meta({'contribution_access':{'enabled':True,'key_hash':key_hash(secret)}})
        return {'key':secret,'inquiry':ref,'revision':get_store().get(ref)['revision']}
    try:
        return await run_in_threadpool(invite)
    except (NotFound, RevisionConflict, ValueError) as exc:
        raise mapped(exc)


@router.delete('/{ref}/contribution-link')
async def revoke_contributor(ref: str, token: str | None = Token, if_match: str | None = Header(default=None)):
    require_owner(token)
    def revoke():
        with get_store().transaction(ref, ACTOR, expected_revision(if_match)) as tx:
            tx.set_meta({'contribution_access':{'enabled':False}})
        return {'revoked':True,'revision':get_store().get(ref)['revision']}
    try:
        return await run_in_threadpool(revoke)
    except (NotFound, RevisionConflict, ValueError) as exc:
        raise mapped(exc)


@router.patch("/{ref}")
async def patch_inquiry(ref: str, body: InquiryPatch, token: str | None = Token,
                        if_match: str | None = Header(default=None)) -> dict:
    require_owner(token)

    def run():
        with get_store().transaction(ref, ACTOR, expected_revision(if_match)) as tx:
            tx.set_meta(body.model_dump(exclude_none=True))
        return get_store().get(ref)
    try:
        return await run_in_threadpool(run)
    except (NotFound, RevisionConflict, ValueError) as exc:
        raise mapped(exc)


def _list(collection: str):
    async def handler(ref: str, token: str | None = Token, key: str | None = Query(default=None),
                      type: str | None = Query(default=None), claim: str | None = Query(default=None)) -> list[dict]:
        store = get_store()
        guard_read(store, ref, token, key)
        items = list((await run_in_threadpool(store.items, ref, collection)).values())
        if type:
            items = [i for i in items if i.get("type") == type]
        if claim:
            claims = store.items(ref, "claims")
            cid = claim if claim in claims else next((k for k, c in claims.items() if c["label"] == claim), None)
            items = [i for i in items if i.get("claim_id") == cid]
        return items
    return handler


for _collection in ("claims", "records", "links", "check_runs", "requirements", "source_checks"):
    router.add_api_route(f"/{{ref}}/{_collection.replace('_', '-')}", _list(_collection), methods=["GET"])


async def _write(ref: str, token: str | None, if_match: str | None, fn) -> Any:
    def run():
        with get_store().transaction(ref, ACTOR if is_owner(token) else "contributor") as tx:
            if not is_owner(token) and not can_contribute(tx.meta):
                raise HTTPException(403, "Open an enabled contribution link to edit this inquiry")
            expected = expected_revision(if_match)
            if expected is not None and int(tx.meta["revision"]) != expected:
                raise RevisionConflict(f"revision is {tx.meta['revision']}, not {expected}")
            return fn(tx)
    try:
        return await run_in_threadpool(run)
    except NotFound as exc:
        if not is_owner(token):
            raise HTTPException(403, "Open an enabled contribution link to edit this inquiry")
        raise mapped(exc)
    except (RevisionConflict, ValueError) as exc:
        raise mapped(exc)


@router.get("/{ref}/comparison")
async def get_comparison(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    store = get_store()
    guard_read(store, ref, token, key)

    def read():
        # One lock gives the sheet and its map a consistent revision.
        with store.transaction(ref, "reader") as tx:
            return comparison_view(tx)
    try:
        return await run_in_threadpool(read)
    except (NotFound, ValueError) as exc:
        raise mapped(exc)


@router.patch("/{ref}/comparison/{record}")
async def edit_comparison(ref: str, record: str, body: ComparisonPatch, token: str | None = Token,
                          if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: patch_comparison(tx, record, body))


@router.post("/{ref}/comparison/groups")
async def group_comparison(ref: str, body: ComparisonGroupIn, token: str | None = Token,
                           if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: assign_group(tx, body))


@router.post("/{ref}/comparison/capture", status_code=201)
async def capture_comparison(ref: str, body: ComparisonCaptureIn, token: str | None = Token,
                             if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: capture_observation(tx, body))


@router.get("/{ref}/reasoning")
async def get_reasoning(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    store = get_store()
    guard_read(store, ref, token, key)

    def read():
        with store.transaction(ref, "reader") as tx:
            return reasoning_view(tx)
    try:
        return await run_in_threadpool(read)
    except (NotFound, ValueError) as exc:
        raise mapped(exc)


@router.post("/{ref}/reasoning", status_code=201)
async def add_reasoning(ref: str, body: ReasoningIn, token: str | None = Token,
                        if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: save_reasoning(tx, body))


@router.patch("/{ref}/reasoning/{cref}")
async def edit_reasoning(ref: str, cref: str, body: ReasoningIn, token: str | None = Token,
                         if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: save_reasoning(tx, body, cref))


@router.post("/{ref}/reasoning/{cref}/review")
async def record_reasoning_review(ref: str, cref: str, body: ReasoningReviewIn, token: str | None = Token,
                                  if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: review_reasoning(tx, cref, body))


@router.post("/{ref}/claims", status_code=201)
async def add_claim(ref: str, body: ClaimIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    def fn(tx):
        for dep in body.depends_on + body.competes_with:
            tx.resolve("claims", dep)
        order = 1 + max((c.get("order", 0) for c in tx.items("claims").values()), default=-1)
        return tx.items("claims")[tx.add("claims", {**body.model_dump(), "order": order})]
    return await _write(ref, token, if_match, fn)


@router.patch("/{ref}/claims/{cref}")
async def patch_claim(ref: str, cref: str, body: ClaimPatch, token: str | None = Token,
                      if_match: str | None = Header(default=None)):
    def fn(tx):
        key = tx.resolve("claims", cref)
        claim = tx.items("claims")[key]
        changes = body.model_dump(exclude_none=True)
        if claim.get("analysis") and any(field in changes and changes[field] != claim.get(field)
                                         for field in ("statement", "depends_on", "competes_with", "reasoning")):
            raise ValueError("Edit this explanation through Develop explanations so its assumptions and reviews remain consistent")
        return tx.update("claims", key, changes)
    return await _write(ref, token, if_match, fn)


@router.post("/{ref}/records", status_code=201)
async def add_record(ref: str, body: RecordIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    def fn(tx):
        validate_record(tx.meta.get("pack", "linguistics/1"), body.type, body.fields)
        return tx.items("records")[tx.add("records", body.model_dump())]
    return await _write(ref, token, if_match, fn)


@router.patch("/{ref}/records/{rref}")
async def patch_record(ref: str, rref: str, body: RecordPatch, token: str | None = Token,
                       if_match: str | None = Header(default=None)):
    def fn(tx):
        key = tx.resolve("records", rref)
        rec = tx.items("records")[key]
        if body.fields is not None:
            validate_record(tx.meta.get("pack", "linguistics/1"), rec["type"], body.fields)
        return tx.update("records", key, body.model_dump(exclude_none=True))
    return await _write(ref, token, if_match, fn)


@router.post("/{ref}/links", status_code=201)
async def add_link(ref: str, body: LinkIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    def fn(tx):
        claim_id = tx.resolve("claims", body.claim)
        collection = {"record": "records", "check_run": "check_runs", "requirement": "requirements"}[body.target_kind]
        target_id = tx.resolve(collection, body.target)
        order = 1 + max((lk.get("order", 0) for lk in tx.items("links").values() if lk["claim_id"] == claim_id), default=-1)
        key = tx.add("links", {"claim_id": claim_id, "target_kind": body.target_kind, "target_id": target_id,
                               "role": body.role, "note": body.note, "order": order})
        return tx.items("links")[key]
    return await _write(ref, token, if_match, fn)


@router.delete("/{ref}/links/{lref}", status_code=204)
async def delete_link(ref: str, lref: str, token: str | None = Token, if_match: str | None = Header(default=None)):
    await _write(ref, token, if_match, lambda tx: tx.delete("links", lref))
    return Response(status_code=204)


@router.post("/{ref}/requirements", status_code=201)
async def add_requirement(ref: str, body: RequirementIn, token: str | None = Token,
                          if_match: str | None = Header(default=None)):
    def fn(tx):
        data = body.model_dump()
        data["claim_id"] = tx.resolve("claims", data.pop("claim"))
        return tx.items("requirements")[tx.add("requirements", data)]
    return await _write(ref, token, if_match, fn)


@router.patch("/{ref}/requirements/{rref}")
async def patch_requirement(ref: str, rref: str, body: RequirementPatch, token: str | None = Token,
                            if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: tx.update("requirements", rref, body.model_dump(exclude_none=True)))


@router.post("/{ref}/review")
async def review(ref: str, body: ReviewBatch, token: str | None = Token, if_match: str | None = Header(default=None)):
    if any(item.status == "author_confirmed" for item in body.items):
        require_owner(token)
    def fn(tx):
        return [tx.review(i.collection, i.target, i.status, i.note) for i in body.items]
    return await _write(ref, token, if_match, fn)


class ReleaseIn(BaseModel):
    include_drafts: bool = True


@router.post("/{ref}/releases", status_code=201)
async def make_release(ref: str, body: ReleaseIn, token: str | None = Token) -> dict:
    require_owner(token)
    store = get_store()
    try:
        view = await run_in_threadpool(build_view, store, ref, body.include_drafts)
        view = await run_in_threadpool(add_exploration_fields, view, store, ref, body.include_drafts)
        return await run_in_threadpool(store.save_release, ref, view, ACTOR, body.include_drafts)
    except (NotFound, ValueError) as exc:
        raise mapped(exc)


@router.get("/{ref}/releases/{release_id}/view")
async def release_view(ref: str, release_id: str, request: Request, response: Response,
                       token: str | None = Token, key: str | None = Query(default=None)) -> Any:
    store = get_store()
    guard_read(store, ref, token, key)
    try:
        snap = await run_in_threadpool(store.release_view, ref, release_id)
    except NotFound as exc:
        raise mapped(exc)
    etag = f'"{snap["release"]["digest"][:32]}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    # Revalidate every time (a 304 via the ETag is cheap), so a new release shows at once after review.
    response.headers["Cache-Control"] = "public, no-cache" if snap.get("inquiry", {}).get("visibility") == "public" else "private, no-store"
    return snap


@router.get("/{ref}/releases/{release_id}/cldf")
async def release_cldf(ref: str, release_id: str, token: str | None = Token,
                       key: str | None = Query(default=None)) -> Response:
    """The release as a CLDF Wordlist (zip) with its provenance (app/inquiry/cldf.py). Same read rules as the view."""
    store = get_store()
    guard_read(store, ref, token, key)
    try:
        snap = await run_in_threadpool(store.release_view, ref, release_id)
    except NotFound as exc:
        raise mapped(exc)
    data = await run_in_threadpool(dataset_zip, snap)
    name = f'{snap["inquiry"]["label"]}-{snap["release"]["release_id"]}-cldf.zip'
    public = snap.get("inquiry", {}).get("visibility") == "public"
    return Response(content=data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "public, no-cache" if public else "private, no-store"})


@router.get("/{ref}/gaps")
async def gaps(ref: str, token: str | None = Token, key: str | None = Query(default=None)) -> dict:
    store = get_store()
    guard_read(store, ref, token, key)

    def run():
        claims, links = store.items(ref, "claims"), store.items(ref, "links")
        records, runs = store.items(ref, "records"), store.items(ref, "check_runs")
        checks = store.items(ref, "source_checks")
        linked = {lk["claim_id"] for lk in links.values()}
        verification: dict[str, int] = {}
        for r in records.values():
            if r["type"] == "language_ref":
                continue
            v = r.get("provenance", {}).get("verification", {}).get("status", "not_checked")
            verification[v] = verification.get(v, 0) + 1
        review: dict[str, int] = {}
        for c in claims.values():
            s = c.get("review", {}).get("status", "draft")
            review[s] = review.get(s, 0) + 1
        return {
            "claims_without_evidence": sorted(c["label"] for k, c in claims.items() if k not in linked),
            "stale_checks": sorted(r["label"] for r in runs.values() if r.get("stale")),
            "open_discrepancies": sorted(r["label"] for r in records.values()
                                         if r["type"] == "discrepancy" and r.get("review", {}).get("status") != "owner_reviewed"),
            "records_by_verification": verification,
            "claims_by_review_status": review,
            "requirements_missing": sorted(q.get("description", "") for q in store.items(ref, "requirements").values()
                                           if q.get("status") == "missing"),
            "source_checks_by_verdict": _count(c.get("verdict", "not_checked") for c in checks.values()),
            "source_checks_to_review": sorted(c["label"] for c in checks.values()
                                              if c.get("review", {}).get("status", "draft") == "draft"),
            "records_awaiting_source_check": sum(1 for row in source_queue(records, checks) if row["last_check"] is None),
        }
    try:
        return await run_in_threadpool(run)
    except NotFound as exc:
        raise mapped(exc)


@router.get("/{ref}/events")
async def events(ref: str, token: str | None = Token, limit: int = Query(default=200, ge=1, le=2000)) -> list[dict]:
    require_owner(token)
    try:
        return await run_in_threadpool(get_store().events, ref, limit)
    except NotFound as exc:
        raise mapped(exc)


class CheckRunIn(BaseModel):
    claim: str
    check_id: str
    params: dict = {}
    record_types: list[str] | None = None
    label: str | None = None
    question: str | None = None


@router.post("/{ref}/checks", status_code=201)
async def run_check_for_claim(ref: str, body: CheckRunIn, token: str | None = Token,
                              if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: run_and_store(
        tx, body.claim, body.check_id, body.params, body.record_types, body.label, body.question))


@router.post("/{ref}/check-runs/{run_ref}/rerun")
async def rerun_check(ref: str, run_ref: str, token: str | None = Token, if_match: str | None = Header(default=None)):
    return await _write(ref, token, if_match, lambda tx: rerun(tx, run_ref))


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


# ---- source checks: query -> candidates -> comparison -> saved check (draft) -> review ----------------------
def _adapter(adapter_id: str):
    adapter = ADAPTERS.get(adapter_id)
    if adapter is None:
        raise HTTPException(422, f"Unknown database {adapter_id}; choose one of {', '.join(ADAPTERS)}")
    return adapter


def _record_for(store: InquiryStore, ref: str, rref: str) -> dict:
    with store.transaction(ref, ACTOR) as tx:  # read-only: an empty transaction does not bump the revision
        return tx.items("records")[tx.resolve("records", rref)]


def _lookup(store: InquiryStore, ref: str, rref: str, adapter_id: str, query: dict) -> tuple[dict, dict]:
    adapter = _adapter(adapter_id)
    record = _record_for(store, ref, rref)
    if record["type"] not in adapter.record_types:
        raise ValueError(f"{adapter.name} checks {', '.join(adapter.record_types)} records, not {record['type']}")
    return record, adapter.lookup(record.get("fields", {}), get_fetcher(), query)


@router.get("/{ref}/source-checks/queue")
async def source_check_queue(ref: str, token: str | None = Token, key: str | None = Query(default=None),
                             type: str | None = Query(default=None)) -> list[dict]:
    store = get_store()
    guard_read(store, ref, token, key)
    try:
        return await run_in_threadpool(lambda: source_queue(store.items(ref, "records"),
                                                            store.items(ref, "source_checks"), type))
    except NotFound as exc:
        raise mapped(exc)


@router.post("/{ref}/source-checks/lookup")
async def source_check_lookup(ref: str, body: LookupIn, token: str | None = Token) -> dict:
    """Ask the database; nothing is saved. Owner only, because it fetches from another site."""
    require_owner(token)
    try:
        record, result = await run_in_threadpool(_lookup, get_store(), ref, body.record, body.adapter, body.query)
    except SourceUnavailable as exc:
        raise HTTPException(503, f"{exc}. You can still record the check by hand.")
    except (NotFound, ValueError) as exc:
        raise mapped(exc)
    return {**result, "record": {"id": record["id"], "label": record["label"], "type": record["type"],
                                 "fields": record.get("fields", {})}}


@router.post("/{ref}/source-checks", status_code=201)
async def add_source_check(ref: str, body: SourceCheckIn, token: str | None = Token,
                           if_match: str | None = Header(default=None)) -> dict:
    store = get_store()
    entry: dict[str, Any]
    if body.adapter:
        require_owner(token)
        try:
            _, result = await run_in_threadpool(_lookup, store, ref, body.record, body.adapter, body.query)
        except SourceUnavailable as exc:
            raise HTTPException(503, f"{exc}. Save it as a manual check instead.")
        except (NotFound, ValueError) as exc:
            raise mapped(exc)
        info = result["adapter"]
        if body.candidate_id:
            hit = next((c for c in result["candidates"] if c["source_id"] == body.candidate_id), None)
            if hit is None:
                raise HTTPException(422, f"{body.candidate_id} is not among the {info['name']} results for this query")
            comparison = hit["comparison"]
            entry = {"source": {"kind": info["kind"], "name": f"{info['title']} ({info['name']})", "url": hit["url"],
                                "accessed_at": result["accessed_at"], "license": info["license"]},
                     "found_value": hit.get("found_value") or f"{hit['protolanguage']} {hit['form']}".strip(),
                     "found": {k: hit[k] for k in ("source_id", "protolanguage", "protolanguage_name", "form", "meaning")},
                     "comparison": comparison, "proposed_verdict": comparison["verdict"],
                     "verdict": body.verdict or comparison["verdict"],
                     "snippet": (body.snippet or hit["meaning"])[:SNIPPET_MAX]}
        else:
            entry = {"source": {"kind": info["kind"], "name": f"{info['title']} ({info['name']})",
                                "url": (result["requests"] or [{}])[0].get("url", info["url"]),
                                "accessed_at": result["accessed_at"], "license": info["license"]},
                     "found_value": "", "found": None, "comparison": None, "proposed_verdict": "not_found",
                     "verdict": body.verdict or "not_found", "snippet": body.snippet[:SNIPPET_MAX]}
        entry.update(method="database_lookup", adapter=info["id"], query=result["query"],
                     requests=result["requests"])
    else:
        if body.source is None or body.verdict is None:
            raise HTTPException(422, "A manual source check needs the source and a verdict")
        entry = {"source": body.source.model_dump(), "found_value": body.found_value, "found": None,
                 "comparison": None, "proposed_verdict": None, "verdict": body.verdict,
                 "snippet": body.snippet[:SNIPPET_MAX], "method": "manual", "adapter": None, "query": body.query}

    def fn(tx):
        key = tx.resolve("records", body.record)
        record = tx.items("records")[key]
        entry.update(record_id=key, record_label=record["label"], record_type=record["type"],
                     detail=body.detail or (entry.get("comparison") or {}).get("detail", ""), note=body.note,
                     label=check_label(tx.items("source_checks"), record["label"]))
        return tx.items("source_checks")[tx.add("source_checks", entry)]
    return await _write(ref, token, if_match, fn)


# ---- consistency scan: two versions of the same work ---------------------------------------------------------
@router.get("/{ref}/consistency-scan/options")
async def consistency_scan_options(ref: str, token: str | None = Token, key: str | None = Query(default=None)) -> dict:
    store = get_store()
    guard_read(store, ref, token, key)
    try:
        return await run_in_threadpool(lambda: consistency.options(store.items(ref, "records").values()))
    except NotFound as exc:
        raise mapped(exc)


@router.post("/{ref}/consistency-scan")
async def consistency_scan(ref: str, body: ScanIn, token: str | None = Token,
                           key: str | None = Query(default=None)) -> dict:
    """Read-only. Recording a difference is a normal `discrepancy` record (POST /records)."""
    store = get_store()
    guard_read(store, ref, token, key)
    try:
        return await run_in_threadpool(lambda: consistency.scan(
            store.items(ref, "records").values(), body.record_type, body.doc_a, body.doc_b,
            body.key_fields, body.compare_fields))
    except (NotFound, ValueError) as exc:
        raise mapped(exc)
