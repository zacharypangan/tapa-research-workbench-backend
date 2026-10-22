# Claim-first research document graphs

This is an opt-in local staging method, `atomic_research_v4`. It addresses the
earlier pilot's missing relationships by extracting a supported claim and both
endpoints together, before constructing an entity inventory. It creates
provisional, source-attributed candidates; structural grounding does not establish
scientific truth. Existing automatic upload processing retains its selected method.

## Implemented flow

1. **Register evidence.** Existing Workbench extraction produces source units
   with original text, unit IDs, locators and hashes. Graph runs snapshot those
   registered representations. They do not overwrite documents or earlier runs.
2. **Prepare context.** `document_graph_structure.chunk_contexts()` slices one
   original unit at a time into sentence/paragraph windows with overlap. It
   preserves known unit/page boundaries and heuristic section headings. Every
   window is an exact original Unicode slice with start/end offsets. Repeated
   marginal lines require observations on at least three distinct pages of the
   same source. They are annotated as possible noise and remain in the text;
   the source hash, evidence offsets and coverage do not change.
3. **Read in English.** The configured text model translates source windows unless
   the unit declares its language as `en` or `eng`, preserving numbers, attribution
   and uncertainty. This includes unknown-language text instead of assuming Latin
   script means English. Original and English text accompany extraction; original
   wording supplies evidence. English labels remain proposed translations requiring
   review; an English language declaration is a caller assertion, not a detector.
4. **Extract atomic frames.** Schema-constrained calls request a subject, predicate,
   object, original supporting quote, polarity and epistemic status. Both endpoint
   phrases must resolve inside that quote. The ontology supplies permissible
   types and predicate definitions. Co-occurrence alone cannot establish a link.
5. **Separate sensitive claims.** Counts use a separate schema and original
   counted phrase. Deterministic referent checks distinguish fourteen beaters
   from eleven sites. In the Tapa profile, one dedicated recovery pass looks for
   an explicitly proposed tool function, including its activity/material phrase.
   Such claims retain `author_interpretation`; inferred ancient use is not an
   observation. A separate scientific-value stage extracts explicit `Result` or
   `Metric` values when the selected ontology supports them, retaining original
   value wording, English rendering and the quote's units/conditions. Other
   profiles use one recovery pass for missed explicit links.
   Execution order is profile-specific: Tapa runs translation → function recovery
   → counts → general links, preserving its central purpose/count candidates if
   the slower general pass fails. Scientific research runs translation → links
   → values → recovery/gleaning. Stages unsupported by the ontology are omitted.
6. **Ground and consolidate.** Original spans resolve exactly, with whitespace-only
   matching permitted when it maps back to the original glyphs. Repeated typed
   terms consolidate within one source unit; identified objects and people keep
   mention context. Repeated claims accumulate evidence. The unchanged graph
   validator checks source offsets and ontology constraints before retention.
   There is no automatic global identity merge or unsupported implicit inference.
   Nominal entity types reject labels containing Chinese sentence punctuation
   (`。！？`), preventing an entire quoted sentence from becoming a tool/place
   name. Numerically described unnamed location groups such as “11 sites” cannot
   become a named `Place` identity. Numeric value translations must retain signed original numbers and percent
   units: `81.3%` cannot become `99.9%` or lose its percentage qualifier. These are
   targeted guards, not complete linguistic or dimensional validation. Scientific
   measurement values retain their exact original source literal. Proposed English
   renderings live only in unverified, review-required audit metadata, so a proposed
   translation of `2 ms` as `2 s` cannot change the graph's authoritative value.
7. **Store and review.** Existing persistent run artifacts retain method/source
   hashes, requests, responses, translations, source ranges, failures and coverage.
   Invalid frames are withheld. Grounded candidates survive later task failures;
   missing stages, saturated allowances and outages remain visible. Researchers
   review candidates before publication.

This is a property-style entity/assertion graph with claim evidence. Atomic frames
are extraction intermediates, not a new hypergraph store or automatically created
argumentation ontology. Non-contiguous evidence and multi-hop scientific arguments
remain limitations; the system must not invent an edge to increase graph density.

Two narrowly defined schema projections are explicit in the provider's
`schema_projections` audit. A count greater than one whose model-assigned subject
is a physical archaeological object becomes an `Assemblage` candidate when that
type is available. A proposed `found_in_context` link to a `Place`, accompanied by
explicit discovery wording, becomes the weaker `has_reported_place_context`
predicate when available. Neither projection repairs or invents source text;
both still undergo grounding/ontology checks and require specialist review.

## Parsing and layout: scope of the new helper

`parse_elements(path)` in `document_graph_structure.py` supplies a standalone
parser-neutral representation: text, element kind, section path, source locator,
offsets and available page/bounding-box metadata. It supports native PDF text
through the existing PyMuPDF installation, static HTML through `HTMLParser`, and
static TeX source. Plain text and Markdown are also accepted.

PDF offsets refer to the returned per-page text. PDF font/title and reading-order
hints are heuristic; tables are not reconstructed and there is no OCR in this
helper. Empty native-text pages are flagged unreadable. HTML scripts/styles and
non-visible template content are skipped, while retained spans reference raw
source text. TeX comments are omitted from elements, but macros and includes are
never executed or expanded. HTML entities and TeX syntax remain literal.

**HTML/TeX parsing is not wired into the Workbench upload route by this change.**
The live graph route consumes the existing registered extraction. This avoids
claiming that adding a parser helper has completed end-to-end ingestion support.
The native layout helper can be evaluated separately without calling a model:

```python
from app.repository.document_graph_structure import parse_elements
result = parse_elements("/absolute/path/paper.pdf")
print(result["source_sha256"], result["limitations"], result["truncated"])
```

For a complete bounded local model trial, use the new evaluation CLI from the
backend directory. These examples require an already running local Ollama model:

```sh
.venv/bin/python scripts/evaluate_atomic_graph.py \
  --source /absolute/path/paper.pdf --page 1 --ontology tapa \
  --model qwen2.5:7b --output-dir /tmp/claim-first-paper-page-1

.venv/bin/python scripts/evaluate_atomic_graph.py \
  --input /absolute/path/source-bundle.json --ontology research \
  --model qwen2.5:7b --output-dir /tmp/claim-first-research-trial
```

Use a new output directory for every trial. `--source` also accepts HTML, TeX,
text and Markdown. `--page` explicitly selects one PDF page; omitting it retains
all available native page units and reports any parser/model budget shortfall.
`--language en` skips translation only when the source language is known.
`--base-url` accepts an existing loopback HTTP Ollama endpoint without credentials.
The CLI writes private `ingestion.json`, `input.json`, `result.json`, `summary.json`
and `graphanalysis.json`, plus a bounded translation cache. Source-bundle JSON is
limited to 2 MB and validated for IDs, hashes, locators and ownership before model
calls. Native inputs retain the helper's limits; more than 2,000 resulting units
fails explicitly. PDF units retain page text and block/bounding-box metadata;
HTML/TeX elements remain separate, so cross-element links are currently missed.
The CLI never registers, changes or publishes a Workbench graph.

## Scientific vocabulary and graph navigation

`GET /api/v1/research-runs/ontologies/research` returns the **Scientific research**
template. It extends General research with `ResearchQuestion`, `Method`, `Dataset`,
`Metric`, `Hypothesis`, `Author` and attributed `Result` types. Predicates include
`investigates`, `uses_method`, `evaluates_on`, `measured_by`, `reports_result`,
`supports_hypothesis` and `challenges_hypothesis`. The ontology may express more
than the current extraction adapter emits; it is not evidence of full recall or
of complete numerical-result/condition extraction. Tapa remains the domain
profile for archaeological beaters, places, typology and proposed functions.

`GET /api/v1/research-runs/{run_id}/research-analysis` is read-only. It proposes
label groups for eligible concept types using normalized original or proposed
English labels, compatible types and available scope. English-only matches are
weaker candidates. Objects, people and unscoped typology categories are not
automatically equated. Every proposal keeps its member IDs and source evidence;
it merges no entities, transfers no facts and establishes no source independence.

The same response reports connected components formed from eligible positive
entity assertions, including isolated nodes. Labels summarize existing terms
extractively. These are **connected components, not Leiden communities**, verified
semantic themes or independent scientific corroboration. Literal attributes,
negative/uncertain assertions and rejected candidates do not join components.

In the graph interface, **Research overview** starts collapsed and loads these
read-only results when opened after processing. It shows connected groups,
scientific-type counts, isolated concepts and possible duplicate labels. A partial
extraction warning identifies saved incomplete results; no merge or acceptance
action occurs when opening the panel.

## Service use and reproducibility

For existing uploaded documents, submit the normal registered-extraction request:

```json
{
  "material_id": "REGISTERED_MATERIAL_ID",
  "file_ids": ["REGISTERED_FILE_ID"],
  "graph_method": "atomic_research_v4",
  "config": {
    "ontology": "REPLACE_WITH_THE_OBJECT_RETURNED_BY_THE_ONTOLOGY_ENDPOINT",
    "processing": {"mode": "ollama"}
  }
}
```

Send it to `POST /api/v1/research-runs/from-extraction`; replace the explanatory
ontology string with the actual JSON object. `/research-runs` also accepts this
method with its existing `documents` request. Persist the returned run ID and poll
`GET /api/v1/research-runs/{run_id}`. Download a listed graph artifact through
`/{run_id}/artifacts/{name}` (for example, `graph_input.json` or
`validated_preview.json`) and read `/{run_id}/research-analysis`. Retrying creates a derived run; it does not rewrite
the prior method identity. Use a new idempotency key for each source/method trial.

The existing backend job workflow hosts orchestration. V4 sends HTTP model calls
directly to the configured Ollama endpoint through the existing adapter; the
outbound Minpaku worker bridge does not automatically dispatch this new provider.
No browser session is required for completion. Calls within a batch run
sequentially. This iteration does not deploy models, change server admission or
make disconnected Minpaku services available. The current evaluation uses local
staging; remote worker routing requires its own integration and live verification.

V4 requests 400-character windows, 80-character overlap, at most six dispatched
windows and 24 model calls per batch. It requests 4,096 context tokens, 512 output
tokens and bounds each response at 128 KiB; prompt bytes are bounded at 14,000.
Each window permits at most two initial links, two counts or scientific values
when supported, and one recovery result. Reaching an allowance remains unverified
coverage, not proof that all claims were extracted.
API batches are capped at 1,000 source characters. Translation cache keys include
source/provider/model/method identity; cache writes require storage headroom and
respect a 32 MiB quota. A completed dispatch is not measured semantic completeness.
The structure helper separately bounds input at 10 MiB, 40 distinct pages and
2,000 context windows. Research analysis rejects graphs over 5,000 nodes or 20,000
assertions rather than reporting a partial census as complete.

No LlamaParse, Unstructured, Neo4j, Memgraph or Leiden dependency was installed.
No database schema, authentication, environment or deployment configuration was
changed for this method. Legacy graph and translation artifacts retain their
existing identities. Replication must retain source hashes, method hashes,
ontology, model, hardware/runtime, budgets and raw attempts alongside the graph.

## Evaluation and local results

Compare the same original source spans, ontology, model and budgets across V3 and
V4. Review claims individually for correct endpoints, predicate, source support,
count referent, conditions and attribution. Measure expected-claim recall,
grounded-claim precision, endpoint omissions, duplicate/false merges, source
coverage, failures, calls and elapsed time. Separate model-generated findings from
manually supplied fixtures. Edge count and structural grounding alone are not
quality or completeness metrics. Whole-paper and held-out multilingual evaluation
are still required before enabling automatic processing by default.

The matched Guangxi abstract trial used the same 131 original Chinese characters,
source-unit hash, core Tapa ontology and local `qwen2.5:7b` model tag:

| Saved candidate structure | V3 English-first | V4 claim-first |
| --- | ---: | ---: |
| Entities | 4 | 5 |
| Assertions, including literal attributes | 2 | 3 |
| Entity-to-entity links | 1 | 2 |
| Model calls | 5 | 4 |
| Observed created-to-final-state time | 82.151 s | 48.314 s |

V4 retained the proposed stone-beater → **making barkcloth** function as an
`author_interpretation`, the Guangxi association and the count of 14 beaters on an
`Assemblage`. It rejected the unnamed “11 sites” Place candidate. Typed stone-beater
records remain separate; a tool category, counted group and described object are
not automatically the same identity. Both runs are partial and await correction/
review. The speed difference is observational: prompts, output budgets and stages
differ, and this single abstract is not an accuracy or performance benchmark.

The four supplied Chinese PDFs also passed native-text ingestion: **53 pages,
99,614 characters**, no empty native-text pages and no parser truncation. This is
not full-paper model extraction, OCR/layout quality verification or whole-paper
graph coverage. The scientific vocabulary/value path has focused fixture tests;
it has not received a representative live scientific-paper evaluation.

Saved inputs, attempts, method snapshots, failed/intermediate iterations and an
offline recomputation script are in
[the comparison package](../../SampleReports/claim_first_pilot_2026-10-23/comparison.md).
Its final live run is `d78be9f2-2844-40bf-8eb4-157c09f33ec1`; original-value
measurement hardening followed that Tapa trial and is separately fixture-tested.
Exact evaluated code hashes remain archived. Earlier V3 methodology is documented
in [English-first pilot](english-first-kg-implementation.md).

Validation: 17 atomic-provider tests cover grounded endpoints, failed/partial calls,
counts, label rejection, audited projections, translation caching, scientific
values and overlap. The focused integration suite and frontend build results are
recorded with the comparison package. Existing unrelated frontend lint failures
remain outside this change. Enable this method through **Reading method → Claim-first
research (experimental)**; it does not replace automatic ingestion defaults.

## Research basis and limits of attribution

- [SciGraph-LLM: official ACM proceedings abstract](https://www.sigweb.sigweb.hosting.acm.org/toc/wsdm26b.html)
  describes overlap, constrained atomic claims, source evidence and canonicalization.
  The full DOI returned HTTP 403; no public implementation/preprint was verified.
  Its reported evaluation is not a measurement of this Workbench implementation.
- [LightRAG implementation](https://github.com/HKUDS/LightRAG/blob/main/lightrag/operate.py)
  implements a bounded recovery/gleaning pass and a context-budget check. Its
  [paper](https://arxiv.org/abs/2410.05779) motivates graph/vector retrieval and
  incremental indexing, rather than guaranteeing factual extraction accuracy.
- [Unstructured chunking](https://docs.unstructured.io/open-source/core-functionality/chunking)
  supports element/section-aware boundaries and preserving original metadata.
  [LlamaParse layout](https://developers.llamaindex.ai/llamaparse/parse/features/layout-and-bounding-boxes/)
  provides typed elements and grounding boxes. These inform the helper contract;
  neither service was integrated or benchmarked in this iteration.
- [Hyper-Extract source lifecycle](https://github.com/yifanfeng97/Hyper-Extract/blob/main/docs/en/cli/commands/managing-documents.md)
  motivates source attribution, content hashes and reversible contributions.
  This iteration retains Workbench run provenance; it does not import that toolkit
  or claim to implement its complete source rollback/remerge machinery.
