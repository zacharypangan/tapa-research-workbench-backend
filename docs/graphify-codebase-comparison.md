# Graphify codebase audit and Workbench integration plan

Reviewed 22 October 2026. Graphify source is pinned to commit
[`847a93f`](https://github.com/Graphify-Labs/graphify/tree/847a93f3cab5e2c82ea9170014b21cd2c52a4417),
package `graphifyy` 0.9.93. This is a source audit and integration design, **not**
a claim that Graphify ran against our papers or that the new Workbench provider
has finished a production backfill. I inventoried the repository's functional
modules, traced the relevant call paths and inspected the architecture and test layout;
I did not execute untrusted repository code. Compared with the previously
inspected `b90b9df`, the functional code and package metadata are unchanged;
only six README lines differ. The earlier [research review](document-knowledge-graph-research.md)
and [evaluation protocol](document-kg-evaluation-protocol.json) remain applicable.

## Conclusion

Graphify is an effective *exploration projection* for connected code and mixed
files. Its reusable ideas are bounded extraction with adaptive splitting,
incremental caching, guarded identity matching, graph diagnostics, community
views, query/path search and snapshot diffs. Its deterministic code parsing
should not be confused with document extraction: PDF, image and other semantic
claims rely on a model. Its core graph builder stores one edge per node pair,
and its document claims do not receive the exact original-source span checks
required for archaeological research. Keep the Workbench's source-specific,
evidence-anchored assertion ledger authoritative; derive Graphify-like views
from it. An imported Graphify proposal must pass the Workbench validator and
researcher review before it can become a retained assertion.

## Functional map of the inspected repository

| Subsystem | Actual mechanism | Benefit or limit for our work |
| --- | --- | --- |
| Detection, structured extraction | [`detect.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/detect.py), language extractors, tree-sitter/AST and manifest parsers emit deterministic code/dependency structure | Useful for software/service provenance; code-level zero-LLM operation says nothing about Chinese paper accuracy. `pypdf` text-layer extraction has no scanned-page OCR. |
| Headless semantic extraction | [`llm.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/llm.py#L502) prompts for nodes, edges and hyperedges, with explicit/inferred/ambiguous labels; [`file_slice.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/file_slice.py#L141) splits long files near headings/paragraph breaks and bisects failures | Boundary-aware passages, bounded retry and claim type labels are useful. Model labels are not calibrated probabilities. Headless verification around [`_bind_node_evidence`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/llm.py#L734) applies to code-typed symbols, not exact document assertions. |
| Assistant skill path | [`extraction-spec.md`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/skills/codex/references/extraction-spec.md) asks full-file coverage, rationale, image observations and hyperedges; [`semantic_cleanup.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/semantic_cleanup.py#L172) validates bounded fragments and can remove generated concept/rationale nodes | This is a distinct route from headless `llm.py`, not an automatic guarantee. Its cleanup would discard kinds of concepts we need, so do not copy it into our claim store. |
| Model/media input | [`llm.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/llm.py#L861) can attach bounded raster image payloads to a vision-capable backend; [`transcribe.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/transcribe.py#L50) downloads video audio and uses faster-whisper | Vision input is possible, but there are no research-grade image-region anchors; transcript output is plain text without timestamps. We would need page/region, time interval, speaker, language and rights/retention metadata. |
| Web and external intake | [`ingest.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/ingest.py#L244) supports web, social, arXiv, PDFs, images and YouTube; [`security.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/security.py) guards URL fetches; Google Workspace, manifest, MCP, SCIP and PostgreSQL introspection adapters supply other kinds of source objects | Reuse patterns for safe fetch, never bypass our source-seeded web frontier, immutable captured snapshot, hash, expiry and attribution. Software/schema facts are useful metadata bridges, not field evidence. |
| Assembly and resolution | [`build.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/build.py#L1153) canonicalizes IDs and builds a `Graph`/`DiGraph`; [`dedup.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/dedup.py#L950) combines lexical variants, MinHash/LSH, guards and optional model tie-breaks | A plain graph keeps one edge per pair; relation precedence can suppress a parallel claim. Matching signals could rank proposals, but Workbench must keep separate objects, typologies, contexts and conflicting claims. |
| Incremental maintenance | [`cache.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/cache.py#L1375) reuses content/path/prompt-matched semantic fragments, distinguishes standard/deep and handles partials; [`global_graph.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/global_graph.py) namespaces graphs; `watch.py` monitors file changes | We already queue on upload, checkpoint batches and namespace network runs. A new per-stage cache must bind source hash, extraction/OCR/translation version, prompt, model identity and digest when supplied, routing and ontology; matching text alone is unsafe. A filesystem watcher is inappropriate as a Railway trigger. |
| Search and analysis | [`serve.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/serve.py#L222) handles multilingual tokenization, trigram/IDF ranking, bounded traversals and path ambiguity; [`cluster.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/cluster.py#L233) partitions communities; [`analyze.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/analyze.py#L475) surfaces hubs, bridges, questions and diffs | Highest near-term user value: evidence-filtered graph search, shortest explainable paths, source-specific community views and before/after comparison. Communities and structural surprises generate questions, not archaeological facts. |
| Diagnostics, reflection, export | [`diagnostics.py`](https://github.com/Graphify-Labs/graphify/blob/847a93f3cab5e2c82ea9170014b21cd2c52a4417/graphify/diagnostics.py#L156) counts build losses and anomalies; `reflect.py` stores query-result lessons; `export.py` supports JSON, HTML, GraphML, Cypher and other views | Add read-only QA and review feedback. Do not promote reflection notes into source assertions. Any export must carry parallel assertion IDs, evidence, uncertainty, review state and permissions; a simplified Cypher `MERGE` can erase these. |

Several tools are primarily for code-agent workflows: import-cycle analysis,
call flow, PR/change impact, git hooks, MCP service exposure and code-symbol
resolution. They are useful for operating the Workbench itself but do not
extract archaeological evidence. Graphify's markdown `path::Symbol` linker
does demonstrate an important safe rule: create a reference only when the
target is unique; ambiguous bibliography or place names should remain proposed
links. A paper citation is not endorsement of every claim in the cited paper.

## Extraction flow: what differs

```text
Graphify code: file -> language parser/AST -> structural symbols/edges
             -> optional LLM semantic enrichments -> dedup -> Graph/DiGraph

Graphify document: PDF text layer / converted content -> slices -> LLM
                  -> generic nodes/edges/hyperedges -> dedup -> Graph/DiGraph

Workbench paper: immutable PDF/hash -> page-aware native text or OCR
               -> registered original units -> exact mentions -> typed IDs
               -> source-explicit relations -> bounded recall/diagnostics
               -> quotation/ontology validation -> assertion ledger/review
               -> seeded external snapshots -> scoped alignment proposals
               -> combined immutable network/exploration projection
```

Graphify wraps source text with an untrusted-source marker and a content hash,
and sanitizes prompt delimiter lookalikes; adopt equivalent prompt isolation
without changing original offset accounting. Its semantic extractor adaptively
bisects passages after timeouts/context or truncated output and distinguishes
partial progress. Our staged provider currently makes fixed 600-character
source blocks with 64-character overlap inside 1,500-character registered
batches, up to four windows and twenty calls, then records explicit failures.
Boundary-aware slicing and one bounded retry by splitting a *failed* block are
reasonable improvements; both must retain character-address mapping to the
original unit. A partial response must never be marked complete because it
contains some entities.

The Workbench's [`document_graph_candidates.py`](../app/repository/document_graph_candidates.py)
already separates exact mention selection, typing, relationships, limited
recall and semantic diagnostics. [`processing_jobs.py`](../app/repository/processing_jobs.py)
queues graph creation after readable text is registered, and the
[`backfill script`](../scripts/reprocess_document_graphs.py) submits all eligible
registered batches. The final authority is
[`processing.py`](../app/repository/knowledge_pipeline/processing.py) plus
[`graph.py`](../app/repository/knowledge_pipeline/graph.py): evidence must be
original-source anchored, semantically typed, scoped and reviewable. No generic
Graphify JSON should be imported directly as a released Workbench graph.

## Gap-by-gap comparison and implementable seams

| Capability | Workbench today | Integrate without weakening evidence |
| --- | --- | --- |
| OCR, translation, source anchoring | Registered extraction has source hash, page/segment locators and original-language spans; translation is a reading aid | Retain this path. Feed Graphify comparison only text from registered units, then map any proposed quotation back to exact original characters. OCR/image uncertainty must travel with the candidate. |
| Candidate extraction | Versioned five-stage provider with bounded calls and explicit incomplete windows | Add heading/paragraph-aware block boundaries and limited adaptive re-splitting in `document_graph_candidates.py`; issue a new method/profile identity so old runs remain reproducible. |
| External augmentation | `knowledge_pipeline/adapters.py` records snapshots and seeded lineage; `graph_inferences.py` labels primary-to-web links | Apply the same candidate/evidence contract to web snapshots. Web pages provide independently attributed claims or corroborating passages, never silently fill an uploaded paper's quotation. |
| Identity resolution | `graph_inferences.py` makes exact/scoped, provenance-labeled proposals without merging IDs | Add optional lexical/MinHash blocking as a *proposal ranker*, then enforce type, temporal, GIS, typology-scheme and physical-object guards; researcher decides. Start with existing/standard-library code; any new package needs a benchmark and approval. |
| Multi-document graph | `graph_networks.py` namespaces runs and preserves version/retention/review | Generate a read-only projection with parallel assertion IDs, source IDs, scope and edge kind (`reported`, `supported`, `proposed`). Rebuild it from immutable ledger records; never persist projection edges as new facts. |
| Discovery/query | `knowledge_pipeline/search.py` scans up to 100 historical runs with simple label matching | Add a per-snapshot normalized search index and guarded entity selection, followed by bounded BFS/shortest path. Every returned hop needs original quotation, source title/page, direction and epistemic/review status. Index identity binds network snapshot and access scope. |
| Graph interpretation | Deterministic `graph_inferences.py` proposals exist; no evidence-layer community/path explorer found in current backend | Compute clusters/bridges on an explicit assertion-only projection, downweight proposals, remove source/document/place/time superhubs for clustering, and show an “exploration” label. Do not interpret graph proximity as causation or a new claim. |
| QA | Candidate rejection/audits, window failure states and source validation are present | Add `diagnose_run/network` read-only report: coverage by registered unit, unsupported/failed windows, unresolved referents, duplicate/pair suppression in views, source/evidence integrity, source-family dependence, inclusion status and unused image/table units. |
| Change tracking | Immutable runs and network snapshots are available | Compare two snapshots by *assertion identity + source version*, reporting added/removed/changed claims, evidence and review state, rather than only node/edge counts. |

## Interdisciplinary and multimodal connection model

The useful unit is a **source observation**, not a generic model-created node.
Each observation should carry modality, source snapshot/version, locator and
method: text `page + unit + start/end`, image `page + image + region` (when a
region is actually identified), video/audio `time start/end + speaker/language`,
GIS `feature/layer + geometry + CRS + validity interval`, or web/social
`captured URL + capture time + post/comment ID`. The observation can support a
typed assertion; an interpretation (for example “this grooved stone was used
for tapa production”) is recorded separately from a reported find or an image
description. Translated text and machine captions cite their originals and
transformation versions; they are not independent evidence.

For Watanabe-sensei's village → people → activity → tool/material → environment
question, represent a source-specific `ProductionCase`/`Activity` with role,
place and time qualifiers. That is more faithful than a generic hyperedge with
unlabeled member roles. An archaeological artifact, a published typology class,
a modern production tool and a linguistic term are different entities. A link
between them is a source-backed assertion or a clearly labeled *research
proposal* with its comparison basis. Semantic similarity, co-occurrence,
network community and model inference can nominate links; none independently
proves a production practice or an archaeological interpretation.

Potential future adapters should use this contract: captions and figure tables,
image-to-text/OCR, geocoded excavation records, toponyms, audio/video field
interviews, bibliographic citations, web snapshots and software/database
metadata. Graphify's intake modules are examples of *transport*, not a ready
research provenance system. Rights, retention, reviewer visibility and
language/translation lineage must be checked per modality.

## Ordered implementation and acceptance gates

1. **Read-only graph diagnostics and query projection.** Add a derived snapshot
   index/path API using existing graph and network data, then show quotation and
   review state on every path hop. This can use existing dependencies and schema.
   Acceptance: identical graph snapshot yields identical results; ambiguous
   entity names cause a choice/refusal; rejected or expired-source claims do not
   appear as accepted facts; multiple claims between two entities remain
   individually inspectable.
2. **Provider v-next experiment.** Boundary-aware original-unit slicing,
   bounded adaptive retry and failed-window accounting; preserve all original
   offsets and version the method. Evaluate against the existing
   [protocol](document-kg-evaluation-protocol.json) on the four Chinese tapa
   papers and other representative modalities. Score original-source citation
   accuracy, entity typing, relation direction, omission and researcher time;
   count model calls and disk. More edges/coverage alone do not pass.
3. **Identity proposal ranking and graph exploration.** Start with standard
   library lexical blocking, type/place/time/typology guards and reviewer
   decisions. Evaluate false merges especially for same-named archaeological
   objects. Build optional community and cross-source bridge views from the
   approved projection; label them exploratory.
4. **Multimodal pilot.** Choose a small set of figures/interviews/GIS features
   with manually checkable regions, timecodes and coordinates. Register
   immutable derivative representations first; then allow candidate assertions
   with modality-specific evidence. Image captioning and transcription alone
   cannot make artifacts or production methods certain.
5. **Optional Graphify adapter/exports.** Only after a pinned compatibility and
   license/dependency review. Feed registered text, capture Graphify output as
   *untrusted proposals*, apply Workbench quotation/ontology validation and
   compare precision/cost with our staged provider. Never attach Graphify's
   cache or collapsed edge graph as the Workbench system of record.

Implementation belongs in the backend's existing asynchronous processing and
network APIs; no separate always-running Graphify server or model process is
required for the first three steps. The Railway API/scheduler should dispatch
bounded inference to its configured provider/Minpaku worker when available,
while read-only search and diagnostics should work without a model. A model
benchmark or additional Graphify/vision/transcription dependency requires its
own resource and approval decision under this repository's `AGENTS.md`.

The staged provider/backfill changes are committed and pushed, but the 22
October Railway platform incident prevented verified production deployment and
full hosted reprocessing at this review's cutoff. This document does not
upgrade that state to “live” or imply that the four papers have been fully
reprocessed by the new method.
