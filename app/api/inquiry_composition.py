"""Composition routes attached to the existing inquiry router."""
from fastapi import APIRouter, Header, Query
from starlette.concurrency import run_in_threadpool

from app.inquiry.composition import ContextIn, PageIn, PageReviewIn, capture_context, composition_view, review_page, save_page

from app.inquiry.participation import ResearchRoute

router = APIRouter(route_class=ResearchRoute)
Token = Header(default=None, alias='X-Workbench-Admin-Token', max_length=512)


@router.get('/{ref}/composition')
async def get_composition(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    from app.api.inquiries import get_store, guard_read, mapped
    store = get_store()
    guard_read(store, ref, token, key)
    def read():
        with store.transaction(ref, 'reader') as tx:
            return composition_view(tx)
    try:
        return await run_in_threadpool(read)
    except (KeyError, ValueError) as exc:
        raise mapped(exc)


@router.post('/{ref}/composition/pages', status_code=201)
async def add_page(ref: str, body: PageIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: save_page(tx, body))


@router.put('/{ref}/composition/pages/{page_id}')
async def put_page(ref: str, page_id: str, body: PageIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: save_page(tx, body, page_id))


@router.post('/{ref}/composition/pages/{page_id}/review')
async def page_review(ref: str, page_id: str, body: PageReviewIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: review_page(tx, page_id, body))


@router.post('/{ref}/context-observations', status_code=201)
async def add_context(ref: str, body: ContextIn, token: str | None = Token, if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: capture_context(tx, body))
