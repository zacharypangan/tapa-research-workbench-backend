"""Additive specialist review and GIS routes for opted-in research runs."""

from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from app.repository.turmeric_pilot import augmentation, editions
from app.repository.turmeric_pilot.connection import evaluate_rankings, related_records
from app.repository.turmeric_pilot.contracts import Assessment, EditionInput, MatchReview

router = APIRouter(prefix="/{run_id}/turmeric/v1")
_vectors = OrderedDict()


def _store():
    from .research_runs import pipeline_for
    return pipeline_for().store


@contextmanager
def _errors():
    from .research_runs import mapped_error
    try:
        yield
    except (ValueError, FileNotFoundError) as exc:
        raise mapped_error(exc) from exc


@router.get("/editions")
def edition_index(run_id: str):
    with _errors():
        return editions.list_editions(_store(), run_id)


@router.post("/editions", status_code=201)
def create_edition(run_id: str, body: EditionInput):
    with _errors():
        return editions.create_edition(_store(), run_id, body)


@router.get("/editions/{edition_id}")
def read_edition(run_id: str, edition_id: str):
    with _errors():
        return editions.get_edition(_store(), run_id, edition_id)


@router.get("/editions/{edition_id}/related/{record_id}")
async def get_related_records(run_id: str, edition_id: str, record_id: str):
    from . import repository

    with _errors():
        edition = await run_in_threadpool(editions.get_edition, _store(), run_id, edition_id)
        model = repository.active_embedding_model_name() if edition["embedding_allowed"] else None
        identity = repository.embedding_runtime_identity() if model else None

        async def cached_embed(text, *, task_type):
            key = (run_id, edition_id, identity, task_type, sha256(text.encode()).digest())
            if key not in _vectors:
                _vectors[key] = await repository.request_embedding(text, task_type=task_type)
                if len(_vectors) > 256:
                    _vectors.popitem(last=False)
            _vectors.move_to_end(key)
            return _vectors[key]

        try:
            result = await related_records(edition["attestations"], record_id,
                                           embed=cached_embed if model else None, model=model)
        except KeyError as exc:
            raise FileNotFoundError("Attestation not found") from exc
        judgments = {}
        for row in edition["reviews"]["matches"]:
            if record_id == row["left_id"]:
                judgments[row["right_id"]] = row["label"]
            elif record_id == row["right_id"]:
                judgments[row["left_id"]] = row["label"]
        result["evaluation"] = evaluate_rankings(result, judgments)
        return result


@router.post("/editions/{edition_id}/match-reviews", status_code=201)
def review_match(run_id: str, edition_id: str, body: MatchReview):
    with _errors():
        return editions.record_review(_store(), run_id, edition_id, "matches", body.model_dump())


@router.post("/editions/{edition_id}/assessments", status_code=201)
def record_assessment(run_id: str, edition_id: str, body: Assessment):
    with _errors():
        return editions.record_review(_store(), run_id, edition_id, "assessments", body.model_dump())


@router.post("/editions/{edition_id}/augmentation", status_code=201)
async def create_augmentation(run_id: str, edition_id: str):
    from .research_runs import ACTOR, queue_run

    store = _store()
    with _errors():
        run = await run_in_threadpool(augmentation.start_augmentation, store, run_id, edition_id, ACTOR)
    if run["status"] != "created":
        return run
    queued = await queue_run(run["run_id"])
    return {**store.describe(run["run_id"]), **queued}


@router.post("/leads")
async def discover_leads(run_id: str):
    with _errors():
        return await augmentation.leads(_store(), run_id)


@router.get("/editions/{edition_id}/gis/{filename}")
def read_gis(run_id: str, edition_id: str, filename: str, request: Request):
    with _errors():
        data, digest = editions.gis_file(_store(), run_id, edition_id, filename)
    etag = '"' + digest + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type="application/json" if filename == "manifest.json" else "application/geo+json",
                    headers=headers)
