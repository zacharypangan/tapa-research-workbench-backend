"""Source-preserving graph combination and library database snapshots."""
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.repository.graph_networks import shared_network_store
from app.api.library_guard import OWNER_ONLY

router = APIRouter(prefix="/graph-networks", tags=["graph-networks"])


class NetworkCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    run_ids: list[str] = Field(default_factory=list, max_length=200)
    scope: Literal["selected", "library"] = "selected"
    infer_connections: bool = True


def mapped_error(exc):
    if isinstance(exc, FileNotFoundError):
        return HTTPException(404, "Graph network, research run or source artifact not found.")
    if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
        return HTTPException(503, "Graph network storage is temporarily unavailable. Retry after storage recovers.")
    return HTTPException(422, str(exc))


@router.get("")
def list_networks(limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100000),
                  scope: Literal["selected", "library"] | None = None):
    try:
        return shared_network_store().list(limit, offset, scope)
    except OSError as exc:
        raise mapped_error(exc) from exc


@router.post("", status_code=201, dependencies=OWNER_ONLY)
async def create_network(body: NetworkCreate):
    try:
        return await run_in_threadpool(shared_network_store().create, body.title, body.run_ids, body.scope, body.infer_connections)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/library/preparation")
def library_preparation():
    from app.repository.graph_library import library_preparation as inventory
    try:
        return inventory()
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.post("/library/preparation", status_code=202)
async def prepare_library(token: str | None = Header(default=None, alias="X-Workbench-Admin-Token", max_length=512)):
    # Queues graph jobs for every document, so only the owner may start it.
    from app.api.inquiries import is_owner
    if not is_owner(token):
        raise HTTPException(403, "Preparing the whole library requires the owner's admin token")
    from app.repository.graph_library import prepare_library_graphs
    try:
        return await run_in_threadpool(prepare_library_graphs)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/documents")
async def document_graphs():
    """Every document with the status of its current (most recent working) graph."""
    from app.repository.document_graphs import documents
    try:
        return await run_in_threadpool(documents)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/documents/view")
async def document_graphs_view(material_id: list[str] = Query(min_length=1, max_length=80),
                               join: bool = True, limit: int = Query(default=1000, ge=50, le=1000),
                               entity_id: str | None = Query(default=None, min_length=1, max_length=300)):
    """One read-only graph for the chosen documents; similar concepts joined when asked."""
    from app.repository.document_graphs import compose
    try:
        return await run_in_threadpool(compose, material_id, join, limit, entity_id)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/documents/search")
async def document_graphs_search(material_id: list[str] = Query(min_length=1, max_length=80),
                                 q: str = Query(min_length=1, max_length=200), join: bool = True,
                                 limit: int = Query(default=20, ge=1, le=50)):
    from app.repository.document_graphs import search
    try:
        return {"items": await run_in_threadpool(search, material_id, q, join, limit)}
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}")
def get_network(network_id: str):
    try:
        return shared_network_store().get(network_id)["network"]
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.post("/{network_id}/refresh", status_code=201, dependencies=OWNER_ONLY)
async def refresh_network(network_id: str):
    """Build a new snapshot with current saved candidates and connection methods."""
    try:
        return await run_in_threadpool(shared_network_store().refresh, network_id)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/graph")
def network_graph(network_id: str):
    try:
        return shared_network_store().get(network_id)["graph"]
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/view")
def bounded_network_view(network_id: str, entity_id: str | None = Query(default=None, min_length=1, max_length=255),
                         hops: int = Query(default=1, ge=1, le=2), limit: int = Query(default=500, ge=1, le=1000),
                         include_suggestions: bool = True):
    from app.repository.graph_views import network_view
    try:
        return network_view(shared_network_store().get(network_id)["graph"], entity_id, hops, limit, include_suggestions)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/search")
def search_network(network_id: str, q: str = Query(min_length=1, max_length=200),
                   limit: int = Query(default=10, ge=1, le=50)):
    from app.repository.graph_exploration import search_entities
    try:
        return search_entities(shared_network_store().get(network_id)["graph"], q, limit)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/path")
def network_path(network_id: str, source_id: str = Query(min_length=1, max_length=255),
                 target_id: str = Query(min_length=1, max_length=255),
                 max_depth: int = Query(default=3, ge=1, le=4)):
    from app.repository.graph_exploration import explain_path
    try:
        return explain_path(shared_network_store().get(network_id)["graph"], source_id, target_id, max_depth)
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/diagnostics")
def network_diagnostics(network_id: str):
    from app.repository.graph_exploration import diagnose_graph
    try:
        return diagnose_graph(shared_network_store().get(network_id)["graph"])
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc


@router.get("/{network_id}/export")
def export_network(network_id: str):
    try:
        store = shared_network_store()
        store.get(network_id)  # Validate cached JSON before offering a download.
        return Response(store.path(network_id).read_bytes(), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="graph-network-{network_id}.json"'})
    except (ValueError, OSError) as exc:
        raise mapped_error(exc) from exc
