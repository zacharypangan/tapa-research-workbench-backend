"""Source-attributed place covariates and model-input exports."""
from fastapi import APIRouter, Header, Query, Response
from starlette.concurrency import run_in_threadpool

from app.inquiry.spatial import AreasPatch, Basis, EnvironmentPatch, export_zip, model_table, patch_environment, save_areas, spatial_view
from app.inquiry.store import NotFound

from app.inquiry.participation import ResearchRoute

router = APIRouter(route_class=ResearchRoute)
Token = Header(default=None, alias='X-Workbench-Admin-Token', max_length=512)


async def _read(ref, token, key, operation):
    from app.api.inquiries import get_store, guard_read, mapped
    store = get_store()
    guard_read(store, ref, token, key)
    def read():
        with store.transaction(ref, 'reader') as tx:
            return operation(tx)
    try:
        return await run_in_threadpool(read)
    except (ValueError, NotFound) as exc:
        raise mapped(exc)


@router.get('/{ref}/spatial')
async def get_spatial(ref: str, token: str | None = Token, key: str | None = Query(default=None)):
    return await _read(ref, token, key, spatial_view)


@router.patch('/{ref}/spatial/places/{place_id}')
async def edit_environment(ref: str, place_id: str, body: EnvironmentPatch, token: str | None = Token,
                            if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: patch_environment(tx, place_id, body))


@router.put('/{ref}/spatial/areas')
async def edit_areas(ref: str, body: AreasPatch, token: str | None = Token,
                     if_match: str | None = Header(default=None)):
    from app.api.inquiries import _write
    return await _write(ref, token, if_match, lambda tx: save_areas(tx, body))


@router.get('/{ref}/spatial/model-table')
async def get_model_table(ref: str, basis: Basis = 'primary', token: str | None = Token,
                          key: str | None = Query(default=None)):
    return await _read(ref, token, key, lambda tx: model_table(tx, basis))


@router.get('/{ref}/spatial/export')
async def get_model_export(ref: str, basis: Basis = 'primary', token: str | None = Token,
                           key: str | None = Query(default=None)):
    table = await _read(ref, token, key, lambda tx: model_table(tx, basis))
    return Response(export_zip(table), media_type='application/zip',
                    headers={'Content-Disposition':'attachment; filename="inquiry-place-set-inputs.zip"'})
