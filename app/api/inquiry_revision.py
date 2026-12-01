"""Revision/source-lineage routes mounted under the existing inquiries router."""
from fastapi import APIRouter, Header, Query
from starlette.concurrency import run_in_threadpool

from app.inquiry.impact import impact_report
from app.inquiry.lineage import LineageIn, LineageReviewIn, lineage_view, review_edge, save_lineage
from app.inquiry.store import NotFound

from app.inquiry.participation import ResearchRoute

router = APIRouter(route_class=ResearchRoute)
Token = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512)


async def _read(ref, token, key, operation):
    from app.api.inquiries import get_store, guard_read, mapped
    store = get_store()
    guard_read(store, ref, token, key)
    def read():
        with store.transaction(ref, "reader") as tx:
            return operation(tx)
    try:
        return await run_in_threadpool(read)
    except (ValueError, NotFound) as exc:
        raise mapped(exc)


@router.get("/{ref}/revision-impact")
async def revision_impact(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    return await _read(ref, token, key, impact_report)


@router.get("/{ref}/source-lineage")
async def source_lineage(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    return await _read(ref, token, key, lineage_view)


@router.put("/{ref}/source-lineage")
async def edit_source_lineage(ref: str, body: LineageIn, token: str | None = Token,
                              if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: save_lineage(tx, body))


@router.post("/{ref}/source-lineage/edges/{edge_id}/review")
async def review_source_relationship(ref: str, edge_id: str, body: LineageReviewIn, token: str | None = Token,
                                      if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: review_edge(tx, edge_id, body))
