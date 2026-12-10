"""Additive specialist review and GIS routes for opted-in research runs."""

from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from app.repository.knowledge_pipeline.store import read_json
from app.api.library_guard import OWNER_ONLY
from app.repository.turmeric_pilot import augmentation, draft, editions, interop
from app.repository.turmeric_pilot.connection import evaluate_rankings, related_records
from app.repository.turmeric_pilot.contracts import (
    Assessment, CoverageInput, EditionInput, EditionRef, Hypothesis, Identifier, MatchReview,
    PlaceInput, ReconstructionInput, ReferenceInput, SetInput,
)

router = APIRouter(prefix="/{run_id}/turmeric/v1")
_vectors = OrderedDict()


class DraftApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csv_text: str = Field(min_length=1, max_length=2_000_000)
    reviewed_by: Identifier
    synthetic: bool = Field(strict=True)
    context_policy: Literal["omit"] | None = None
    baseline: EditionRef | None = None
    hypothesis: Hypothesis | None = None
    embedding_allowed: bool = Field(default=False, strict=True)
    sets: list[SetInput] | None = Field(default=None, max_length=50)
    references: list[ReferenceInput] | None = Field(default=None, max_length=200)
    places: list[PlaceInput] | None = Field(default=None, max_length=500)
    coverage: list[CoverageInput] | None = Field(default=None, max_length=2000)
    reconstructions: list[ReconstructionInput] | None = Field(default=None, max_length=200)

    @field_validator("csv_text")
    @classmethod
    def bound_csv_bytes(cls, value):
        if len(value.encode("utf-8")) > 2_000_000:
            raise ValueError("Review CSV exceeds the 2 MB limit")
        return value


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


def _released_draft(run_id):
    store = _store()
    root = editions.pilot_root(store, run_id)
    graph, _ = editions._release(store, run_id)
    baseline = read_json(root / "baseline.json")
    return draft.draft_edition(graph, source_role="web" if baseline else "primary"), baseline


@router.get("/draft")
def read_draft(run_id: str):
    with _errors():
        result, _ = _released_draft(run_id)
        return result


@router.get("/draft.csv")
def read_draft_csv(run_id: str):
    with _errors():
        result, _ = _released_draft(run_id)
        content = draft.draft_to_csv(result)
    return Response(content, media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="turmeric-draft.csv"',
    })


@router.post("/draft/apply", dependencies=OWNER_ONLY)
def apply_draft(run_id: str, body: DraftApplyRequest):
    with _errors():
        result, baseline = _released_draft(run_id)
        if result["contexts"] and body.context_policy != "omit":
            raise ValueError("The CSV reviews attestations only. Review contexts separately or set context_policy to omit.")
        settings = body.model_dump(exclude={"csv_text", "reviewed_by", "context_policy"}, exclude_none=True)
        if body.baseline and settings["baseline"] != baseline:
            raise ValueError("Edition baseline does not match the run's frozen parent")
        if baseline:
            settings["baseline"] = baseline
            frozen = editions.get_edition(_store(), **baseline, include_reviews=False)
            if body.synthetic != frozen["synthetic"]:
                raise ValueError("Synthetic status must match the frozen baseline")
        payload = draft.apply_review_csv(result, body.csv_text, reviewed_by=body.reviewed_by)
        payload.update(settings, contexts=[])
        return EditionInput.model_validate(payload)


@router.get("/editions")
def edition_index(run_id: str):
    with _errors():
        return editions.list_editions(_store(), run_id)


@router.post("/editions", status_code=201, dependencies=OWNER_ONLY)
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


@router.post("/editions/{edition_id}/match-reviews", status_code=201, dependencies=OWNER_ONLY)
def review_match(run_id: str, edition_id: str, body: MatchReview):
    with _errors():
        return editions.record_review(_store(), run_id, edition_id, "matches", body.model_dump())


@router.post("/editions/{edition_id}/assessments", status_code=201, dependencies=OWNER_ONLY)
def record_assessment(run_id: str, edition_id: str, body: Assessment):
    with _errors():
        return editions.record_review(_store(), run_id, edition_id, "assessments", body.model_dump())


@router.post("/editions/{edition_id}/augmentation", status_code=201, dependencies=OWNER_ONLY)
async def create_augmentation(run_id: str, edition_id: str):
    from .research_runs import ACTOR, queue_run

    store = _store()
    with _errors():
        run = await run_in_threadpool(augmentation.start_augmentation, store, run_id, edition_id, ACTOR)
    if run["status"] != "created":
        return run
    queued = await queue_run(run["run_id"])
    return {**store.describe(run["run_id"]), **queued}


@router.post("/leads", dependencies=OWNER_ONLY)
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


def _interop_response(run_id: str, edition_id: str, filename: str, request: Request):
    with _errors():
        data = interop.files(_store(), run_id, edition_id)[filename]
    etag = '"' + sha256(data).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type="application/json", headers=headers)


_INTEROP_STATUS = {
    304: {"description": "Unchanged bytes; use the cached representation"},
    404: {"description": "No approved edition at this address"},
}


@router.get("/editions/{edition_id}/interop/manifest.json", response_model=interop.Manifest,
            responses=_INTEROP_STATUS)
def read_interop_manifest(run_id: str, edition_id: str, request: Request):
    """Discover FanSan's geographic, semantic and temporal views for one edition."""
    return _interop_response(run_id, edition_id, "manifest.json", request)


@router.get("/editions/{edition_id}/interop/semantic.json", response_model=interop.SemanticView,
            responses=_INTEROP_STATUS)
def read_interop_semantic(run_id: str, edition_id: str, request: Request):
    """Read map-safe meanings and source locators, keyed by GeoJSON Feature.id."""
    return _interop_response(run_id, edition_id, "semantic.json", request)


@router.get("/editions/{edition_id}/interop/temporal.json", response_model=interop.TemporalView,
            responses=_INTEROP_STATUS)
def read_interop_temporal(run_id: str, edition_id: str, request: Request):
    """Read observed year bounds and dating basis, keyed by GeoJSON Feature.id."""
    return _interop_response(run_id, edition_id, "temporal.json", request)
