# English-first document graphs: implemented pilot

The Workbench now offers `english_first_v3` for explicit graph creation. It is
an opt-in method; existing automatic processing and pinned V1/V2 graph methods
retain their original behavior. No dependency, database schema, authentication
or deployment configuration change is required.

## Implemented flow

1. Split registered original units into exact, bounded sentence/paragraph
   slices. Keep original unit IDs, Unicode offsets and hashes.
2. Translate each slice into English through the configured Ollama endpoint.
   Pin translated text, source range, model/method identity and translation hash
   in the attempt audit. Translation never replaces original evidence.
3. Extract short original surface terms with English labels and ontology type
   definitions, rather than asking the model to guess from type names. Resolve them
   deterministically against the original: exact spelling first, then
   whitespace-only matching that copies the original glyphs. Unique matches
   do not depend on model ordinal counting. No fuzzy semantic match is used.
4. Build finite, distinct entity pairs compatible with the ontology. The model
   selects pair IDs and permitted predicates, rather than inventing or copying
   endpoints. The General research profile derives permitted predicates from
   ontology type constraints. The archaeology profile uses a documented paper
   menu and records deferred predicates. Relations requiring production-case
   scope are deferred by this pilot.
5. Extract links and literal attributes in separate model calls and schemas.
   Every link requires a server pair ID, which determines both endpoints;
   every attribute requires a server subject/predicate slot, English value and
   original value wording. Counts additionally require one source number in
   a phrase directly counting the subject, with constrained number/classifier
   adjacency. A phrase naming artifacts and sites together is insufficient.
   Category definitions are not offered for individual archaeological objects.
   Predicate definitions accompany extraction and checking; bare recovery verbs
   cannot become tool functions. Function statements retain author attribution.
   Literal functions must contain an extracted activity in their original value
   wording. Alias claims require an explicit naming cue with both terms in the
   same original clause. Numeric-only temporal values and vague labels such as
   “different types” are withheld. These conservative guards can miss valid
   statements and do not prove the semantics of every retained candidate.
6. Ask the model to check the proposed claims against original source text.
   Withhold claims it identifies as unsupported; ambiguity remains provisional.
   This check is a diagnostic, not independent scientific acceptance.
7. Convert retained candidates into the existing graph response and apply the
   unchanged exact-source/ontology validator. Original labels and quotes stay
   original; English labels and translated literal values remain proposed
   renderings. Literal rationales identify the original wording. Downstream
   comparison, review and graph visualization use the existing services.

Every unprocessed section and incomplete stage is reported. Saturated mention
or claim allowances do not mark semantic completeness. Availability failures
stop further requests within the batch. Responses are read with a cumulative
size bound, and all model attempts use the existing checkpoint numbering.
Already grounded candidates survive a later attribute or verification outage:
`verification_pending` identifies unchecked claims and the batch stays incomplete.
An explicit unsupported review withholds its claim even if its explanation is
malformed. All retained claims still require researcher review.

## API and UI

In **Knowledge graph → New graph → More options → Assisted extraction**, select
**English-first — translate, then extract (experimental)**. The option is
available only if the backend advertises
`extraction.english_first_candidate_provider`. Older backends remain usable.

For `POST /api/v1/research-runs` or `/from-extraction`, include:

```json
{"graph_method": "english_first_v3"}
```

The normal `documents`/`material_id` and `config` request fields are still
required as before. The method identity participates in the immutable run
fingerprint. Retry and relationship-improvement drafts preserve the selected
method while pinning current code/routing; resume uses the original config.

For a service integration, wait for registered document extraction to finish,
then submit `/research-runs/from-extraction` with its material/file IDs, the
selected method and the normal assisted-processing config. Use a new idempotency
key for each source-version/method combination and retain the returned run/job
IDs. Poll `/research-runs/{run_id}` and read its saved graph; an incomplete status
requires correction rather than publication. This belongs in the persistent
backend job workflow, outside an upload HTTP request or a browser session. The
one-passage CLI below is an evaluation harness, not the hosted worker. Automatic
post-upload extraction keeps its existing method until this pilot passes a
reviewed full-document evaluation.

Implementation lives in
[`document_graph_english.py`](../app/repository/document_graph_english.py),
[`document_graph_runtime.py`](../app/repository/document_graph_runtime.py) and
[`graph_generation_profiles.py`](../app/repository/graph_generation_profiles.py).
The existing reading-copy translator and immutable `knowledge_pipeline/`
implementation files were not edited. Saved full-document translations are
not assumed sentence-aligned; this method translates its exact original slices.

## Resource and hosting behavior

The configured text LLM performs translation, mentions, links, attributes and
verification sequentially within a batch. The pilot permits up to six source
sections and 30 calls, 4,096 requested context tokens, 384 output tokens per call and
128 KiB responses. The existing model gateway also applies its admission
policy. The request uses no retained model and no thinking output.
English-first API batches are capped at 1,000 source characters. Sentence cuts
near the start of a section are ignored to avoid wasting the window allowance;
all remaining budget limitations are recorded as incomplete coverage.

Loopback batches register activity with the API's process-local readiness guard.
While active, generation and Ollama embedding status checks reuse only fresh
cached results or report **busy/unverified**; they do not submit new model probes.
Translation and graph services inherit this busy status. Idle local generation
probes request only four output tokens and a 4,096-token context. This guard
does not serialize separate document jobs, cancel an earlier probe, or coordinate
multiple API processes. Minpaku's existing serial outbound worker remains the
server-side admission mechanism.

Document translations can reuse a content-addressed cache under managed
`graph_translation_cache` storage. Cache keys include the original hash,
provider/model and full method identity; writes stop at 32 MiB or low storage
headroom. Cache entries are derived text and belong with the research
artifacts. Web/API units do not use this document cache. Existing batch
checkpoints preserve completed graph work independently of this cache.

The new intermediate schemas are accepted by the existing Minpaku gateway
without its special full-graph schema rewrite. `qwen3:8b`, already approved for
the pilot, can serve this route through the outbound worker. The worker handles
one task at a time; the model port stays private. No additional KG-specific
model is required for this implementation. At this session's read-only check,
the staging worker was disconnected and the VPN/SSH route was unavailable.
The user chose local staging, so no server deployment or model download was
performed.

## Reproduce and evaluate

```sh
cd stling_backend
.venv/bin/python scripts/evaluate_english_graph.py \
  --input ../SampleReports/graphify_local_compare_2026-10-22/guangxi-abstract-input.json \
  --output-dir ../SampleReports/graphify_local_compare_2026-10-22/english-first-evaluation \
  --model qwen2.5:7b
```

Use a new output directory. The script accepts one source-addressed unit of at
most 1,000 characters, writes full method/source audits in a restricted directory, and does not
modify a Workbench graph. Local source excerpts are pilot inputs, not evidence
of complete-paper coverage. Expert-labelled passages are still needed for
precision/recall and promotion decisions.

Focused regression checks cover exact quotations, whitespace-only resolution,
English labels, link targets, General research predicates, count referents,
translation caching, availability stops, persisted partial checkpoints,
later-stage partial preservation, malformed unsupported reviews, local health
probe deferral, legacy dispatch and current Minpaku admission compatibility.

The archaeology mention stage offers 16 relevant entity types and at most four
short mentions per section. This is a bounded reading profile, not an exhaustive
entity census. A saturated allowance remains explicitly incomplete.
Its claim schemas allow source reports and author interpretations, with stable
enum ordering across interpreter restarts. This archaeology projection is for
paper passages; it does not cover all project-request, interview or meeting
semantics supported by the full Tapa ontology. Keep those on the existing method
until an appropriate English-first reading profile has been evaluated.
Relations are proposed within each source slice; cross-slice and cross-document
identity resolution are not established by this adapter. Existing network
combination and review remain separate operations. English label agreement alone
does not establish that artifacts or research concepts are identical.

## Local evaluation status

The live staging evaluation uses the 131-character original Chinese abstract
from `广西发现的史前石拍初探_谢莉.pdf`, not a whole paper. Its source-text SHA-256 is
`bfbba1df16525190cd101b8ae66287230202230859054ed75603265e30f6ab0e`.
The original-language V2 baseline is run
`784cf13b-15bc-4eca-add2-5d48c059e520`; the final guarded English-first run is
`9aae4477-83fd-4d4a-9660-13c82fc12a75` in the isolated local store at
`/tmp/tapa-english-kg-staging-2026-10-22`.

The V2 baseline produced 12 mentions and one entity link, including broken
boundaries such as `了14 件石` and `拍，\n分`. Earlier English-first revisions
yielded intact source terms but also wrong literal assignments, including a site
count as a period/function and an unrelated alias. Those results are preserved;
they motivated the new deterministic guards. Same-model self-review failed to
catch these errors, so its verdict is never scientific acceptance.

| Matched passage run | Entities | Entity links | Literal attributes | Interpretation |
|---|---:|---:|---:|---|
| Original-language V2 | 12 | 1 | 0 | Many broken source terms; the retained classification link is questionable. |
| Guarded English-first V3 | 4 | 1 | 1 | Retains the Guangxi place context and artifact count of 14; rejects the wrong function and alias. |

The V3 graph is visible in local staging with the original-language evidence
inspector and partial-extraction warning. It is **not publishable** in its current
state. The barkcloth-making interpretation is still missing, and the generic
stone-beater term's object/category typing needs review. The two disconnected
concepts are retained source mentions, not invitations to fabricate edges.
Only two retained claims on this passage have been inspected here; this does not
establish general extraction precision, recall or complete-document processing.

Private evaluation artifacts under
`SampleReports/graphify_local_compare_2026-10-22/english-first-final/` record the
matched-source comparison and an offline reproduction script. Different method
limits and prompts are intentional experimental variables; this is not an
isolated test of translation alone or an accuracy benchmark. All four complete
papers and Watanabe's project materials still require separate, reviewed runs
before default rollout. No existing production graph was replaced.

The local model is the already installed `qwen2.5:7b`. A `qwen3:14b` probe was
stopped after its timeout and high memory use on this 16 GiB Mac; no model was
downloaded. Model names alone do not pin weights: retain the installed model's
digest (`GET /api/tags`) with an evaluation release, plus the method/source
hashes and original provider attempts. A corrupted translation cache currently
leaves its batch partial; remove only the affected derived cache entry before a
new retry. The original source and attempts remain authoritative.

## Research methods applied and next model candidates

This implementation adopts schema-constrained extraction and independent
validation from [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs),
type/relation filtering as used by
[LLMGraphTransformer](https://reference.langchain.com/python/langchain-neo4j/graph_transformers/llm/LLMGraphTransformer),
and source text-unit lineage and distinct claim handling from
[GraphRAG's indexing dataflow](https://microsoft.github.io/graphrag/index/default_dataflow/).
Graphify's auditability and bounded reusable processing informed the earlier
[code comparison](graphify-codebase-comparison.md); its model output is not
imported as accepted research knowledge.

Two future evaluation candidates are
[GLiREL](https://github.com/jackboyla/GLiREL), which scores supplied relation
labels over entity spans, and
[NuExtract3](https://huggingface.co/numind/NuExtract3), a specialist document
extraction model. They would require separate model/dependency approval and
adapters. The current approved general text model should first be measured on
the same labelled archaeology passages; neither a new model nor a higher edge
count alone establishes better extraction.
