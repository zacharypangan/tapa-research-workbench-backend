"""Rank sense descriptions within a reviewed edition without changing the graph."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Mapping

from app.repository.embedding_index import text_spans, validated_vector

TOP_K = 5
METHOD = "turmeric-sense-retrieval/1"
_MAX_VECTOR_REQUESTS = 120
_MAX_CONCURRENCY = 3
_TIMEOUT_SECONDS = 20
_BUDGET_MESSAGE = "Sense corpus exceeds the interactive vector budget"


def _sense_text(record: dict) -> str:
    return "\n".join(
        " ".join(record[field].split())
        for field in ("sense_description", "use", "english_gloss")
        if record.get(field)
    )


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def _top(records: list[tuple[dict, float]]) -> list[dict]:
    return [
        {"record": record, "score": score}
        for record, score in sorted(records, key=lambda row: (-row[1], row[0]["id"]))[:TOP_K]
    ]


async def _semantic(query: str, candidates: list[tuple[dict, str]], embed) -> list[dict]:
    query_task, document_task = "RETRIEVAL_QUERY", "RETRIEVAL_DOCUMENT"
    query_spans = [span["text"] for span in text_spans(query)]
    documents = [(row, [span["text"] for span in text_spans(value)]) for row, value in candidates]
    if not query_spans or any(not spans for _, spans in documents):
        raise ValueError("Missing sense description")

    # Equal text in the same retrieval role needs only one vector per request.
    keys = dict.fromkeys(
        [(query_task, span) for span in query_spans]
        + [(document_task, span) for _, spans in documents for span in spans]
    )
    if len(keys) > _MAX_VECTOR_REQUESTS:
        raise ValueError(_BUDGET_MESSAGE)
    semaphore = asyncio.Semaphore(_MAX_CONCURRENCY)

    async def vector(task_type, text):
        async with semaphore:
            return validated_vector(await embed(text, task_type=task_type))

    async with asyncio.timeout(_TIMEOUT_SECONDS):
        async with asyncio.TaskGroup() as group:
            pending = {key: group.create_task(vector(*key)) for key in keys}
    vectors = {key: future.result() for key, future in pending.items()}
    if len({len(vector) for vector in vectors.values()}) != 1:
        raise ValueError("Embedding dimensions differ within the edition")

    query_vectors = [vectors[(query_task, span)] for span in query_spans]
    scored = []
    for row, spans in documents:
        score = max(
            sum(left * right for left, right in zip(query_vector, vectors[(document_task, span)]))
            for query_vector in query_vectors for span in spans
        )
        scored.append((row, max(-1.0, min(1.0, score))))
    return _top(scored)


async def related_records(
    records: list[dict],
    attestation_id: str,
    *,
    embed: Callable[..., Awaitable[list[float]]] | None = None,
    model: str | None = None,
) -> dict:
    """Compare lexical overlap and cosine retrieval over the same sense fields.

    Caller supplies an approved provider or omits it. A failed or incomplete
    semantic run leaves keyword ranking usable and makes no partial comparison.
    """
    anchor = next((row for row in records if row["id"] == attestation_id), None)
    if anchor is None:
        raise FileNotFoundError("Attestation not found in this edition")
    description = _sense_text(anchor)
    anchor_tokens = _tokens(description)
    candidates = [(row, _sense_text(row)) for row in records if row["id"] != attestation_id]
    keyword = []
    for row, candidate in candidates:
        tokens = _tokens(candidate)
        if shared := anchor_tokens & tokens:
            keyword.append((row, len(shared) / len(anchor_tokens | tokens)))

    result = {
        "query": anchor,
        "keyword": _top(keyword),
        "semantic": [],
        "semantic_status": "unavailable",
        # Why semantic ranking is missing: disabled, no_candidates, over_budget,
        # timeout, provider_error or invalid_response. None when ready.
        "semantic_reason": "disabled" if embed is None else "no_candidates" if not candidates else None,
        "model": model,
        "method": METHOD,
    }
    if embed is None or not candidates:
        return result
    try:
        result["semantic"] = await _semantic(description, candidates, embed)
    except (ExceptionGroup, TimeoutError, ValueError) as exc:
        # Provider error bodies may contain source text or credentials. The
        # module returns a coarse reason only; task cancellation still propagates.
        result["semantic_reason"] = (
            "over_budget" if isinstance(exc, ValueError) and str(exc) == _BUDGET_MESSAGE
            else "timeout" if isinstance(exc, TimeoutError)
            else "provider_error" if isinstance(exc, ExceptionGroup)
            else "invalid_response")
        return result
    result["semantic_status"] = "ready"
    return result


def evaluate_rankings(ranking: dict, judgments: Mapping[str, str]) -> dict:
    """Compare the shown results against pair labels keyed by candidate ID."""
    evaluated = {}
    anchor = ranking["query"]
    for method in ("keyword", "semantic"):
        hits = ranking[method]
        counts = {
            "returned": len(hits), "reviewed": 0, "useful": 0,
            "unclear": 0, "unreviewed": 0, "plant_product_false_matches": 0,
        }
        for hit in hits:
            record = hit["record"]
            judgment = judgments.get(record["id"])
            if judgment is None:
                counts["unreviewed"] += 1
                continue
            if judgment not in {"same_sense", "related_use", "unclear", "unrelated"}:
                raise ValueError("Unknown related sense judgment")
            counts["reviewed"] += 1
            if judgment in {"same_sense", "related_use"}:
                counts["useful"] += 1
            elif judgment == "unclear":
                counts["unclear"] += 1
            elif {anchor["sense_class"], record["sense_class"]} == {"plant", "processed_product"}:
                counts["plant_product_false_matches"] += 1
        evaluated[method] = counts
    return {"k": TOP_K, "semantic_status": ranking["semantic_status"], **evaluated}
