# Improving document knowledge graphs: research and implementation review

Reviewed 21 October 2026. **Research and design, not a deployed extraction change.**
Workbench baseline: `e605ed266e2b8e34ba13976709e3e4e43f5ea1fd`.
Graphify inspected at `b90b9df7949bd04a15b40a1624af85d0a9cfdf04`, package version
`0.9.93`. Its code was read from an isolated temporary clone; no packages, models
or external skills were installed or executed.

The accompanying [evaluation protocol](document-kg-evaluation-protocol.json)
records the proposed experiment in a machine-readable form. Operational hosting
and access are documented in [Document services and information
flow](document-services-and-data-flow.md).
The later [Graphify codebase audit](graphify-codebase-comparison.md) traces its
auxiliary modules and maps specific integration points to the current Workbench.

## Recommendation

Improve the Workbench's evidence-preserving pipeline with **staged extraction,
semantic verification, bounded coverage checks and incremental reuse**. Evaluate
Graphify as an optional candidate generator and exploration tool. Preserve the
Workbench's source-specific assertions, quotation offsets, competing accounts
and researcher decisions as the authoritative research records.

The most useful combination is:

- **KGGen:** separate entity identification, relationship extraction and resolution.
- **Graphify:** incremental processing, extraction diagnostics and exploration.
- **SocraticKG:** a limited question-driven pass for overlooked information.
- **Neo4j KG Builder:** explicit document/chunk/entity connections and schema patterns.
- **Docling:** evaluate layout-aware representations for difficult PDF pages.
- **ATR4CH:** distinguish cultural-heritage evidence, interpretations and hypotheses.

These are proposed adaptations. No reviewed benchmark establishes that a tool
will produce accurate archaeological graphs from our scanned Chinese papers.
More edges, valid JSON and a larger connected component are insufficient tests.

## 1. What the current Workbench needs to improve

The current flow already registers document snapshots, extracts original-language
units, requests entity/assertion candidates, validates evidence and ontology
constraints, generates source-driven web seeds, collects external snapshots and
proposes alignments. Augmentation is **already downstream of primary extraction**;
it is not simply an independent web graph. See
[`ResearchPipeline._advance`](../app/repository/knowledge_pipeline/service.py),
[`configured_pipeline`](../app/repository/knowledge_pipeline/jobs.py) and
[`infer_connections`](../app/repository/graph_inferences.py).

The [21 October staging evaluation](../../SampleReports/platform_services_2026-10-21/MINPAKU_STAGING_RESULT.md)
shows three distinct problems:

| Observed example | What it means | Proposed correction |
| --- | --- | --- |
| Taiwan-paper excerpt: one validated entity, zero assertions; wrong spans and changed Chinese glyphs were rejected | The model confuses mention selection, translation and typing. Whitespace-only restoration recovered no additional candidates | Select original mentions first; build labels from source slices; keep readable/translated names separate |
| Detailed tapa ontology: invented `ProductionCase_1` scope references | A large joint task encourages references to entities that do not exist | Build an entity register before relations; select scope IDs from that register; permit abstention |
| General ontology: six entities/four statements, but “c.” becomes a date entity and dates attach to places | Structural validity and lexical overlap do not establish semantic support | Check date referents, relation direction and category/object distinctions separately |

The staging gateway asks for at most six entities and six assertions per graph
response. This is a request/schema bound, not an independently enforced returned
candidate limit, and it is not a document coverage target. A large passage can
contain more than six relevant entities. Simply removing the bound risks longer,
truncated requests; a better experiment is smaller, tracked passages with a
bounded continuation for genuinely uncovered content.

The existing prompt includes the complete ontology, schema and examples in one
request. That is demanding for the evaluated 8B model. The proposed improvement
is to reduce each model task while retaining the full ontology checks on the
server. A stronger model remains a separate benchmark variable, not an assumed fix.

## 2. Graphify: what its implementation actually provides

All links in this section are pinned to the inspected commit.

| Area | Implementation finding | Workbench use |
| --- | --- | --- |
| Document input | Headless PDF reading uses `pypdf` text extraction. It does not create our OCR/page/span evidence ledger | Feed registered text representations; do not replace scanned-paper OCR with bare PDF extraction |
| Semantic extraction | Documents/papers use model extraction; deterministic AST parsing applies to code. Generic nodes/edges differ from our archaeological vocabulary | Benchmark a proposal adapter; retain domain typing and evidence validation |
| Provenance | Output has file/source metadata. The headless symbol-evidence check applies to code-typed nodes, not document/concept claims; it flags rather than proves support | Add exact quotation anchoring and entailment checks before importing a proposal |
| Confidence | The extraction specification assigns `EXTRACTED` a score of 1.0 and supplies inference score bands | Treat these as tool labels, not calibrated probabilities or scientific acceptance |
| Assembly | Core construction uses a plain `Graph` or `DiGraph`, with one stored edge per node pair and precedence rules | Keep every assertion in our ledger; export a simplified view only for exploration |
| Deduplication | Fuzzy/optional model-assisted resolution can join differently named nodes | Use matches to rank alignment proposals, with object/type/source protections |
| Incremental work | Content/path/prompt-aware semantic caching and partial-result handling avoid repeated extraction; default CLI cache identity does not also bind model/provider/policy | Reuse the design principle, adding full model/policy/adapter identities and source-provenance metadata |

Sources: [PDF extraction](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/detect.py),
[headless extraction and code-only evidence check](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/llm.py#L734),
[semantic extraction specification](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/skills/codex/references/extraction-spec.md),
[graph assembly](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/build.py#L1715),
[deduplication](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/dedup.py),
[cache](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/cache.py).

The compact prompt requests ASCII-style IDs, while the
[ID implementation](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/ids.py)
supports Unicode. This is a prompt/implementation mismatch worth testing on
Chinese names, not evidence that Graphify necessarily loses all Chinese IDs.
Workbench-generated opaque IDs should avoid dependence on a model's spelling.

Graphify creates an exploratory graph; its generic node categories and relation
labels do not implement our domain ontology or its scientific interpretation
rules. Its deep extraction mode deliberately encourages additional inferred
connections. Evaluate those in a separate hypothesis layer rather than importing
them as reported archaeological facts.

### Minpaku compatibility

The inspected [Ollama adapter](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/graphify/llm.py#L1395)
tries native `/api/chat` before an OpenAI-compatible fallback. Our gateway
supports the native route; this is not a `/v1`-only incompatibility. However,
Graphify defaults include a different model, larger output/context assumptions
and longer model retention. Our gateway imposes the approved model allowlist,
16,384-token context, at most 4,096 output tokens, unloading and an 80-second text
deadline. Its model JSON shape also differs from ours. Therefore route support
alone does not establish end-to-end compatibility.

Graphify's native request does not supply our graph extraction `format` schema,
so the gateway's recognized-schema six-candidate rule would not activate for it.
A comparison adapter must independently bound and validate external proposals.

An isolated comparison would explicitly select Ollama and the approved text
model, use the private broker rather than expose a GPU port, constrain requests,
and verify authorization, prefix handling, response parsing, timeouts and audits.
The provider must be explicit: automatic selection can prefer configured cloud
providers. Secrets stay server-side. One Minpaku worker still means one active
inference, even if an external tool has parallel extraction workers.

Package identity is `graphifyy`, not the similarly named `graphify` package.
The pinned project uses Apache-2.0 with NOTICE and retained MIT-covered earlier
portions; any copied implementation must retain applicable notices. See
[package metadata](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/pyproject.toml),
[LICENSE](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/LICENSE)
and [NOTICE](https://github.com/Graphify-Labs/graphify/blob/b90b9df7949bd04a15b40a1624af85d0a9cfdf04/NOTICE).

## 3. Research and alternative implementations

| Work | Useful contribution | Application and limits |
| --- | --- | --- |
| **KGGen**, NeurIPS 2025 | Staged extraction and aggregation; lexical/embedding-assisted resolution | Best construction baseline. Borrow entity-first extraction and candidate blocking. Its MINE evaluation does not establish Chinese OCR precision; resolution can over- or under-merge. [Paper](https://proceedings.neurips.cc/paper_files/paper/2025/file/2b368455e832d2b1a60bcad8c4c6481f-Paper-Conference.pdf), [implementation](https://github.com/stair-lab/kg-gen) |
| **Microsoft GraphRAG** | Entity/relationship descriptions, community summaries and corpus-level retrieval | Useful after trustworthy extraction. Default aggregation by names/endpoints needs safeguards for our scoped claims. Its existing-graph workflow allows later reuse. FastGraphRAG co-occurrence edges are navigation signals, not asserted domain relationships. [Dataflow](https://microsoft.github.io/graphrag/index/default_dataflow/), [methods](https://microsoft.github.io/graphrag/index/methods/), [existing graphs](https://microsoft.github.io/graphrag/index/byog/) |
| **LightRAG** | Incremental graph/vector retrieval and local/global search | Useful retrieval ideas. Its current prompt generally treats relations as undirected and allows language normalization, conflicting with direct source-exact assertion import. Answer-quality results are not edge-accuracy measurements. [Paper](https://arxiv.org/abs/2410.05779), [implementation prompt](https://github.com/HKUDS/LightRAG/blob/main/lightrag/prompt.py) |
| **SocraticKG**, 2026 arXiv paper | Question–answer intermediates using who/what/when/where/why/how before triples | Trial a capped recall pass for missing materials, actors, places and date referents. Extra calls increase cost; generated answers must cite originals and cannot become evidence themselves. [Paper](https://arxiv.org/abs/2601.10003), [implementation](https://github.com/LABA-SNU/SocraticKG) |
| **ATR4CH**, cultural-heritage arXiv paper | Sequential extraction with ontology, attribution, evidence and hypotheses | Strong methodological fit for distinguishing a paper's interpretation from an observed find. Its English Wikipedia evaluation does not establish performance on multilingual scholarly PDFs. [Paper](https://arxiv.org/abs/2511.10354) |
| **Neo4j KG Builder** | Modular loading, schema patterns, extraction, pruning, lexical graph and resolution | Borrow the explicit Document → Chunk → Entity structure and controlled patterns. An experimental builder; importing the stack would also require a database/dependency decision. No Neo4j migration is needed to adopt the pattern. [Documentation](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_kg_builder.html), [application](https://github.com/neo4j-labs/llm-graph-builder) |
| **Docling** | Layout, reading order and table representations; hierarchical/token-aware chunking | Evaluate on problematic columns, tables and captions before graph extraction. It is an input-processing option, not a claim verifier; new parser/model dependencies require approval. [Technical report](https://arxiv.org/abs/2408.09869), [chunking implementation guide](https://docling-project.github.io/docling/concepts/chunking/) |

The research suggests complementary components rather than a single replacement.
Construction, identity resolution, inference and graph-assisted retrieval are
different tasks and should have separate evaluation results.

## 4. Proposed pipeline for uploaded documents

```mermaid
flowchart TD
  A[Registered original and hash] --> B[Native text or OCR with page locators]
  B --> C[Original evidence units plus mapped reading view]
  C --> D[Verbatim mention selection]
  D --> E[Typed entity register]
  E --> F[Relations and qualifiers from registered IDs]
  F --> G[Evidence and semantic verification]
  G --> H[Source-specific claim ledger and review]
  G --> I[Bounded missing-fact questions]
  I --> D
  H --> J[Cross-document alignment proposals]
  H --> K[Source-driven web queries and snapshots]
  K --> C
  J --> L[Combined research network]
  H --> L
  L --> M[Graph exploration and hybrid retrieval]
```

### A. Register evidence and prepare usable input

1. Retain the original bytes, hash, acquisition method, extraction version and
   page/segment identifiers. Distinguish unreadable pages from pages with no
   relevant claims. Track native text, OCR, tables, captions and image regions.
2. Split by meaningful blocks, preserving table headers and caption context.
   Start with smaller passages on the existing parser. Benchmark Docling on the
   pages whose reading order or table structure remains poor, rather than
   reprocessing the whole library by default.
3. Keep original text immutable. A cleaned reading view may remove OCR spacing or
   provide English names **only with a traceable mapping to original slices**.
   Unmapped corrections remain separate machine suggestions. A translated phrase
   is never silently substituted for original quotation evidence.

### B. Identify mentions, then type concepts

4. First ask for source-span/mention selections with a small output shape. Derive
   `label_original` on the server from the selected original text. Issue local
   IDs on the server. Preserve repetitions as mentions before deduplicating.
5. Type selected mentions using a compact subset of existing ontology definitions.
   Include likely alternatives such as `Artifact` versus `ArtifactType`, and
   allow unresolved typing in the proposal register. An unresolved mention stays
   outside the graph until assigned a declared type; use existing `Concept` only
   when its definition applies. Apply the complete ontology validator afterward.
   Reduced prompt content must not silently expand or redefine the ontology.
6. Supply only registered IDs to later steps. A physical object, an assemblage,
   a tool form, a classification scheme and a production event stay distinct.
   Archaeological passages should not acquire a contemporary `ProductionCase`
   solely because another part of the ontology uses it.

### C. Extract and verify claims

7. Ask for relations among the selected IDs, each with its own original evidence.
   Keep counts and measurements as literals where appropriate. Resolve dates to
   the entity/event the source actually dates; keep approximations, BP/calendar
   conventions, negation, author attribution and proposed explanations.
8. Run deterministic evidence/reference/type checks, then a separate semantic
   check: does this passage support these endpoints, this direction and this
   qualification? Record `supported`, `unsupported` or `needs_review` with a
   reason. A second model's judgment is another diagnostic, not independent
   scholarly confirmation. Do not auto-accept its score.
9. Ask a bounded set of questions about **uncovered evidence**, such as which
   tools were found where or what a dating statement refers to. Add only new,
   verifiable proposals. This is a recall pass, not a repetition of malformed-JSON
   repair. Log unanswered questions and exhausted budgets as incomplete coverage.

For the observed Sulawesi passage, an intended interpretation to adjudicate is:
Type IV is a category; the source reports 16 beaters at Buttu Batu; the dating
statement concerns local adoption of the type. “c.” qualifies the date. The
passage does not justify dating the island itself or creating 16 individually
identified objects. This example is an evaluation target, not a newly validated
or published graph.

### D. Integrate documents and internet evidence

10. Resolve aliases within a source, then rank cross-source matches with lexical
    retrieval, existing embeddings, type compatibility and context. Compare the
    same date, place, taxonomy and typology scope before proposing a match.
    A similarly named object or a shared type code does not establish identity.
11. Generate web questions from primary concepts and missing attributes. Every
    acquired page becomes a separately registered snapshot with URL, acquisition
    date, method, hash, attribution and applicable eligibility/retention. Process
    its evidence through the same mention/claim checks.
12. Return web assertions to their seed concepts through explicit, reviewable
    alignment proposals. Record what the page adds, supports, disputes or leaves
    unresolved. An alignment never transfers all facts between its endpoints.
    Exclude irrelevant page-level entities; keep unresolved matches visible.

Stop augmentation using budgets and declining **relevant, supported novelty**,
not a graph-density target. Report new source-local mentions separately from
new concepts and new claims, so repeated web copies do not appear as discoveries.
Retain existing source eligibility and expiry rules; this research does not
authorize renewal or new social-media transformations.

### E. Present evidence and analytical connections separately

Provide three selectable layers: source reports, proposed cross-source matches,
and derived hypotheses/similarity. For every edge, the side panel should show
source, exact passage/page, method, scope, uncertainty and review status. Preserve
multiple predicates and conflicting accounts between the same nodes. Source and
document nodes can be expanded without overwhelming the default concept view.

Use communities and graph/vector retrieval to aid navigation and corpus questions
after these distinctions survive export. A similarity link or a community
membership is not a scientific causal or historical relationship.

## 5. Fit this into the current application safely

Implement the experiment **outside the hash-pinned pipeline modules**. Existing
runs fingerprint that implementation; editing it would invalidate resumability.
The same applies to the pinned translation and document-representation code.

Suggested new modules, not created by this research change:

- `app/repository/document_graph_candidates.py`: staged provider implementing the
  existing `provider(units, ontology)` contract; adapts candidates and calls
  `process_response()` with original units and the full ontology. It must return
  normalized processing output (`entities`, `assertions`, `evidence`, `rejections`),
  not raw extraction JSON. Preserve `provider_response`, `provider_metadata` and
  `provider_attempts` for existing checkpoints; it does not write accepted records.
- `app/repository/document_graph_verification.py`: semantic diagnostics and
  review queue, separate from structural validation and specialist acceptance.
- `scripts/evaluate_document_graphs.py`: registered-input experiment runner,
  capture/replay and comparison, initially usable without production routing.

The existing `ResearchPipeline` provider injection is a useful evaluation seam.
Adapt selected mentions back to registered parent-unit/span identities; do not
invent evidence units unknown to its validator. Unsupported external output
remains an external proposal until evidence can be anchored. Preserve the raw
tool response alongside the adapted response.

For a Graphify comparison adapter, map fields explicitly:

| Graphify field | Workbench treatment |
| --- | --- |
| `nodes[].id` | External proposal ID; map to a server-issued local entity ID |
| `label` | Candidate readable name; recover the actual source mention before assigning `label_original` |
| `file_type` | Input/proposal category, not an archaeological entity type; classify against our ontology |
| `source_file`, `source_location` | Resolve against an allowlisted manifest of registered snapshots; location is a hint until verified |
| `edges[].relation`, endpoints | Map to declared predicates and registered entity IDs; preserve each raw claim before graph assembly can collapse it |
| `confidence`, score | Tool metadata only; evidence, epistemic status and researcher acceptance are checked separately |
| Missing quotation/offset | Unanchored proposal requiring source inspection, not an importable research assertion |

Use raw per-extraction fragments for this comparison, rather than treating a
deduplicated, assembled `graph.json` as the complete claim inventory. A Graphify
HTML export can remain an optional exploration artifact after those limits are
made visible.

Every new experimental run should include adapter/code version, ontology and
prompt hashes, source/representation/provenance hashes, model tag **and digest**, effective
gateway policy/request hashes and generation options. Put adapter identity in
immutable run configuration as well as audit metadata; do not rely on a module
outside the existing fingerprint to identify itself automatically. Cache only
exactly matching inputs and settings; revalidate derived outputs on replay.

Begin with an offline/new-run evaluation constructor. Enabling it in scheduled
hosted jobs needs an explicit versioned selector outside the pinned code,
compatibility tests and a reviewed staging change. Do not silently rewrite old
runs or reinterpret old accepted candidates.

Keep GPU requests sequential through the existing broker. Additional extraction
phases may improve usable output but also increase latency; checkpoint each
phase, reuse unchanged results, cap recall/repair calls and compare total GPU
time. The existing interactive-versus-backfill scheduling limitations still
apply. A Graphify installation or parser/model change needs separate dependency
approval; no auth, schema, environment or deployment change is included here.

## 6. Repeatable evaluation and adoption gates

Use the four supplied Watanabe papers, the registered English Sulawesi material
and independently registered augmentation pages. First create a versioned
manifest of original hashes and exact unit/page locators. Assign related or
duplicated sources to the same split before prompt tuning; do not split an
abstract and its body into tuning and test sets.

The protocol proposes an initial **40-passage human-adjudicated benchmark**,
including mixed Simplified/Traditional Chinese OCR, English, tables/captions,
date/type distinctions, negative statements and cross-source matches. Forty is
a starting design, not an existing annotated dataset or a statistical guarantee.
Freeze at least half for held-out evaluation and expand if estimates are unstable.

Compare, on the same inputs/model/budgets where feasible:

1. Current extraction baseline.
2. Compact mention → typing → relation provider.
3. The same provider with a bounded QA recall pass.
4. The same provider with semantic verification.
5. Isolated Graphify standard extraction; deep mode scored separately as hypotheses.
6. Optional KGGen implementation after dependency approval; distinguish a faithful
   library run from our own KGGen-inspired adaptation.

For each variant retain raw outputs, rejections, original and effective requests,
source locators, model/runtime identities, complete/incomplete coverage, calls,
tokens, wall/GPU time and any manual intervention. A failed call is not an empty
document. Do not hide anchoring failures by scoring only surviving candidates.
Before execution, freeze numerical call/token/repair/QA budgets, repeat counts,
repeatability subset IDs and supported seeds. An executor must reject the design
protocol while these settings or the manifest remain unpopulated.

Measure entity/type precision and recall; relation precision/recall including
direction, qualifiers and dates; evidence anchoring; false physical-object
merges; cross-source alignment quality; and supported claims per GPU-minute.
Measure novelty and recall only against an adjudicated reference set, allowing
equivalent wording. Review valid novel facts missing from the gold annotation;
pool such proposals across all variants, blind method identity during adjudication,
freeze one common reference version and rescore every variant. Held-out feedback
must not be used for prompt tuning. These principles are supported by
[BenchIE](https://aclanthology.org/2022.acl-long.307/) and the
[2026 schema-constrained evaluation framework](https://lrec.elra.info/lrec2026-ws-kgllm-21).

For external tools, report two results separately: semantic candidate correctness
under manual evidence assessment, and the fraction that can enter our ledger
with verifiable source evidence. This distinguishes a useful extraction idea
from an import format that lacks evidence. An adapter may not fabricate offsets
or infer missing provenance from labels.

Proposed pilot gates: 100% original-evidence anchoring for imported assertions;
zero false physical-object merges on the reviewed pilot; no regression in
reviewed **qualified claim precision** (including date/value, scope, polarity
and attribution); and a measurable held-out recall improvement within
the fixed compute budget. These are adoption targets, not achieved results.
Record actual sample counts and uncertainty; zero observed errors does not prove
zero error risk. Researcher acceptance remains separate from benchmark scores.

Roll out only the winning evaluated adapter to new staging runs, inspect complete
graphs from at least one Chinese and one English document, then decide on
production. Keep the old provider and immutable artifacts available for rollback.

## Deliverables and outstanding work

Completed here: pinned Graphify source review, primary-source research comparison,
current-pipeline diagnosis, integration design and a reusable experiment protocol.
No Graphify benchmark, new extraction run, runtime migration or production
improvement is claimed. The next concrete work is to register/adjudicate the
benchmark and implement the compact provider against the existing contract;
external packages are optional comparison arms rather than prerequisites.
