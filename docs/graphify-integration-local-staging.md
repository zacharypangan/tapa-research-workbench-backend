# Graphify-inspired Workbench integration: local staging

Implemented 22 October 2026 on `codex/document-processing-poc`. This uses
Graphify's *design ideas*, not its Python package or model output. No new
dependencies, database schema, authentication, environment file, or deployment
configuration were added. No production data was changed by the local test.

## What now runs

- Standard assisted document graph runs continue to bind
  `staged-document-candidates/1` through
  [`document_graph_runtime.py`](../app/repository/document_graph_runtime.py).
  V2 is an explicit local-staging experiment: pass `"graph_method":
  "graphify_v2"` to `POST /api/v1/research-runs` or
  `POST /api/v1/research-runs/from-extraction`. The selection is pinned in the
  new run's ontology/config fingerprint; resume preserves it. The runtime also
  accepts the original V1 execution hash for older pinned runs, with unchanged
  model and provider routing. Manual runs do not invoke either provider.
- V2's [`_windows`](../app/repository/document_graph_candidates_v2.py) chooses
  a nearby paragraph/sentence boundary before an OCR-wrapped line and retains
  exact original Unicode offsets with overlap. It never normalizes or rebuilds
  a quotation. Every source range and unprocessed window remains in coverage.
- V2 requests `scope={}` for entity typing; place/date/case qualifications
  belong on source-supported assertions. This prevents a local model from
  inventing cross-references while building its entity register. Its
  relationship prompt is shorter. If a large predicate catalog exceeds the
  existing prompt allowance, V2 removes the *prompt's predicate descriptions*
  while retaining names, type/case constraints and the full server validator.
  The compaction is marked in the request audit. For large ontologies, V2
  partitions the entire applicable predicate catalog into two relation calls
  per window, instead of making one oversized request; duplicate proposals are
  consolidated by their source-anchored claim identity. The batch ceiling is
  24 model calls across at most four windows, with the corresponding storage
  headroom admission check. Original-source quotation, failure accounting and
  researcher-review policies remain.
- Read-only network [`search`, `path`, and `diagnostics`](../app/api/graph_networks.py)
  endpoints adapt Graphify's exploration ideas. Search keeps same-named
  entities source-specific. Paths traverse retained source assertions, keep
  parallel claims and their directions/quotations separate, exclude rejected
  origin claims, and cap depth/visited nodes/claims. Diagnostics report
  evidence and coverage signals, not truth or extraction accuracy. These APIs
  do not create edges or approve candidates.

For an existing network ID, the routes are
`GET /api/v1/graph-networks/{id}/search?q=石拍`,
`GET /api/v1/graph-networks/{id}/path?source_id=...&target_id=...`, and
`GET /api/v1/graph-networks/{id}/diagnostics`. Path endpoints require exact
IDs returned by search or the graph view; a shared label is not an identity.

This implementation deliberately does **not** install Graphify, automatically
merge entities, convert similarity/community membership into facts, ingest
video/GIS as if they were textual evidence, or implement adaptive re-splitting
after a failed provider call. Those require separate evidence contracts and
evaluation; failure is still explicit in V2's coverage/rejections.

## Reproduce the local comparison

The comparator is [`scripts/compare_document_graph_candidates.py`](../scripts/compare_document_graph_candidates.py).
It reads one previously registered original-language source unit, runs V1 and
V2 against the same local Ollama model and ontology, then writes candidate
graphs and a normalized difference. It does not create a Workbench research
run or write into the repository database. Only use research material you are
allowed to process locally. Output contains original source text and model
audits; keep it in a private staging directory rather than committing it.

```sh
cd stling_backend
.venv/bin/python scripts/compare_document_graph_candidates.py \
  --input ../SampleReports/platform_services_2026-10-21/minpaku-taiwan-evaluation-bounded.json \
  --output-dir ../SampleReports/graphify_local_compare_2026-10-22/taiwan \
  --base-url http://127.0.0.1:11434 --model qwen2.5:7b --ontology tapa
```

The input is a saved 1,500-character OCR-derived Taiwan-paper unit, not the
entire PDF. The comparator checks the exact original unit with the unchanged
Workbench extraction prompt validator. It records source/method hashes,
window ranges, validated entity/assertion counts, rejections, provider attempts
and normalized node/edge differences. If a completed `v1.json` exists and V2
needs to be retried without paying for V1 again, use `--reuse-v1`; the script
verifies the saved model, ontology and source hashes first.

The single 1,500-character Taiwan OCR passage yielded:

| Method | Retained entities | Retained assertions | Rejections | Model attempts | Complete? |
| --- | ---: | ---: | ---: | ---: | --- |
| V1 | 23 | 0 | 39 | 8 | No |
| V2 initial, without predicate grouping | 29 | 0 | 34 | 12 | No |
| V2 with predicate grouping | 29 | 0 | 73 | 15 | No |

V1 exceeded the 11 KiB relation prompt bound for some windows and elicited
invalid model-created entity scopes. Initial V2's main relation requests timed
out. Predicate grouping let more relation calls run, but their proposals failed
evidence/shape validation. All outputs include questionable OCR-fragment entity
labels, so a higher entity count is **not** an accuracy gain. Neither method
produced a connected graph from this passage with local `qwen2.5:7b`. V2 remains
opt-in while we evaluate cleaner text, model suitability and Chinese OCR. These
figures are one model run per method, not precision/recall estimates. Full
response audits are saved privately in
`SampleReports/graphify_local_compare_2026-10-22/taiwan/`.

A second comparison used 550 native-text characters from page 1 of
`广西发现的史前石拍初探_谢莉.pdf`, beginning at `内容提要：`. This was a
source-addressed local excerpt with its PDF hash and page/offset, not a
registered Workbench DB source. Both methods used the same `tapa` ontology and
local `qwen2.5:7b`. V1 retained 12 entities, 0 assertions, 4 rejections and
made 2 model requests in 91 seconds. V2 retained 12 entities, 0 assertions,
12 rejections and made 5 requests in 335 seconds. V1's relation/recall prompts
exceeded the bound; V2 got past that bound but produced a duplicate JSON key,
a relation timeout, and invalid recall endpoints/values. Both entity lists
contain incomplete text fragments, such as `内容提要：石拍是中国南方及东`.
Neither graph is fit for scientific interpretation. The 12 V2 node keys differ
from the 12 V1 node keys because of type changes, not because V2 discovered
12 trustworthy new concepts. Full local output is in
`SampleReports/graphify_local_compare_2026-10-22/guangxi/`.

**Decision:** preserve V1 as the default and keep V2 API opt-in. Prioritize
Chinese text/OCR quality, mention-boundary evaluation, a model that reliably
returns schema-conformant JSON, and expert adjudication on a labelled passage
set before promoting it. The new network exploration routes can already help
inspect existing reviewed graphs; they do not depend on V2 extraction.

I also compared the first-page native text layer of all four supplied PDFs in
[`four_papers_structure.json`](../../SampleReports/graphify_local_compare_2026-10-22/four_papers_structure.json).
V2 moved the first cut from character 600 to 590, 538, 599 and 576 respectively;
all four still occupied three windows. This tests exact-offset segmentation,
**not** knowledge-graph accuracy. Two native text layers contain many control
or private-use glyphs (378 and 190 in the 1,500-character samples); those pages
need the registered OCR representation, not blind text-layer extraction, before
model comparisons can be interpreted.

Focused checks:

```sh
.venv/bin/python -m unittest \
  test.test_document_graph_candidates \
  test.test_document_graph_candidates_v2 \
  test.test_document_graph_runtime \
  test.test_graph_networks \
  test.test_graph_generation_profiles \
  test.test_document_graph_preparation -q
```

The API tests use an isolated temporary Workbench storage root. They verify
source quotations, parallel directed assertions, rejected-origin filtering,
diagnostic counts, exact endpoint selection and V1/V2 routing. They do not
replace a full application/browser smoke test or specialist review of Chinese
OCR and archaeological meaning.

A read-only smoke check against the previously saved
`SampleReports/tapa_graph_staging_2026-10-17/graph.json` also found its one
source-anchored hop between two entities and returned the correct one-claim
diagnostic. A short-lived local FastAPI process served `/health`, listed the
network route, exposed all three new OpenAPI paths, returned 404 for an absent
well-formed network ID, and was then stopped. The comparator's model run does
not depend on that API process.
