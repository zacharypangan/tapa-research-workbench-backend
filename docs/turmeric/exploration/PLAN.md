# Turmeric: exploratory historical-linguistic inquiry

27 November 2026. Implements the owner's request to complement the replication
of Kikusawa (2010), the 2009 slides and Kikusawa & Reid (2007) with exploratory
research. This request brings exploration forward from the earlier platform
plan's post-meeting backlog.

The replication inquiry remains the baseline. This inquiry asks what the wider
evidence might qualify, extend or contradict, without assuming that a different
narrative is required. Its unit of work is a question with competing
explanations, rather than a finding that must be corroborated.

## Starting point and scope

Read alongside:

- the workspace `docs/research-inquiry-platform-plan.md` and
  `docs/turmeric-findings-replication-plan.md`;
- the canonical findings package in `../findings/`;
- Claude's `../findings/graph_connections/REPORT.md` and its connection and
  Quackenbush check tables (TUR-F6, backend commit `25099d0`).

TUR-F6 supplies leads, not accepted connections. It read 37 saved candidate
graphs and source-text contexts, but documents errors caused by flattened
tables and OCR. Its 40 connections and 22 Quackenbush row comparisons remain
drafts. Newly generated graphs are also subject to the extraction failures
documented in TUR-G2; graph completeness is not a prerequisite for manual work.

The existing inquiry platform already provides question inquiries, typed
evidence, links, requirements, seven general checks, source checks, consistency
comparison, review and saved snapshots. An ACD lookup path and manual source
checks are implemented. POLLEX, ABVD and Glottolog adapters must not be described
as implemented merely because they appear in a plan. A deterministic table
audit is not an automated cognacy, semantic-history or migration analysis.

This phase uses versioned files and existing inquiry objects. It needs no
database schema, authentication, deployment or extraction-pipeline change.
Current Graph and Map screens do not yet provide a complete inquiry-connected
research workflow; that integration remains a separate implementation phase.

## Method and evidence discipline

Specialized linguistic inference is allowed as a provisional analysis. Record
the reasoning, alternatives and uncertainty so that another linguist can assess
it. Scientific acceptance, source verification and author confirmation remain
human decisions; none is implied by running a script or writing this package.

Keep four statements distinct in every lead:

1. **Observation:** a form, gloss, use, location or statement documented at a
   specific source anchor; distinguish printed reading from source-checked
   reading and from uncertain OCR.
2. **Author interpretation:** a published reconstruction or explanation,
   attributed to its author and page.
3. **Provisional inference:** our proposed account of the observations, with
   assumptions, counterevidence and viable alternatives.
4. **Prediction:** an observation that would distinguish those alternatives,
   including what would weaken the preferred explanation.

For each historical comparison:

- Separate lexical form, language/variety, sense, botanical referent and
  documented practice. Preserve polysemy and conflicting identifications.
- Evaluate inheritance and borrowing using correspondences, morphology,
  subgroup distribution and chronology. Similar spelling, a shared gloss or a
  graph path creates a candidate comparison, not established cognacy.
- A reconstructed lexical node does not by itself locate an innovation or
  establish the direction and date of diffusion. A modern colour derivative
  does not date the plant's arrival or order the semantic changes.
- Record source genealogy. A paper, its slides and a later source quoting the
  same dictionary are not independent observations. Count underlying sources
  and varieties alongside row counts.
- Distinguish documented absence, a failed lookup and unexamined coverage.
  Missing table rows do not establish lexical loss or ecological absence.
- Keep publication, collection/fieldwork, historical event, reconstruction and
  retrieval dates separate. Unknown dates stay unknown; modern coordinates do
  not turn into ancient homelands.
- Expose uncertain, regional and proposed locations, excluded records,
  denominator choices and unbalanced source coverage. Multiple forms in one
  variety are not independent settlement events.

## Six initial questions

| Question | Competing explanations and useful tests |
|---|---|
| **Q1. How stable is the plant/product/colour distinction?** | A transmitted plant/product contrast; local semantic specialization or extension; differing dictionary practices; different botanical referents. Examine Set D/E colour and dye derivatives and Set C product uses by variety and source. Preserve mixed senses. Seek morphological and dated contextual evidence before ordering semantic changes. |
| **Q2. What does the high-island/atoll contrast actually explain?** | Absolute inability to grow turmeric; cultivation with low rhizome yield; leaves used locally while powder is imported; variable local conditions. Separate occurrence, cultivation, productive rhizomes, powder manufacture and trade. Search botanical specimens, cultivation descriptions and ethnography for locality-specific observations. A plant record on an atoll does not establish local powder production. |
| **Q3. Is Tobi `cawyrijong` an additional lexical lineage?** | An overlooked form outside Sets A–E; an alternative transcription, compound or morphological variant; a dialect-key/OCR alignment error; a different referent. First verify Quackenbush item 472 and dialect row 2 against the page image, then seek an independent Tobian lexical source. Keep the reading and segmentation unresolved until checked. |
| **Q4. What distinguishes exchange diffusion from inheritance and documentation bias?** | Product vocabulary spread through sawei/contact; inherited Chuukic vocabulary with subsequent semantic change; uneven sampling or multiple rows derived from one source. Compare language/subgroup, island type, meaning, exchange membership and underlying source. A reconstruction such as PCK `*daiko` does not alone identify a Chuuk-to-west route. |
| **Q5. Which apparent agreements or anomalies come from citation and table structure?** | Independent attestations; copied glosses; changed botanical nomenclature; dialect-row misalignment; OCR error. Audit the 22 Quackenbush-dependent Table 5 rows and citation chains. Count a corroborating work as independent only after checking its observational basis. Preserve both original readings when sources differ. |
| **Q6. What can be inferred about chronology and multiple introductions?** | Multiple introductions of turmeric; multiple lexical borrowings for an already present plant; sense differentiation without plant movement; later recollection of older practices. Separate word, plant, processing technique and social use. Compare dated attestations and explicit sound-change arguments; record temporal bounds and unresolved intervals. Coexisting Yapese terms do not by themselves establish two botanical arrivals. |

These questions are deliberately revisable. A botanical exception, overlooked
form or polysemous dictionary entry may qualify an argument without overturning
its broader historical account.

## Execution in five phases

### Phase 1 — Agenda and alternatives

Define the six questions above, their initial alternatives, required evidence
and potential counterexamples. Keep the replication baseline separate and
retain references to the original TM/KU/AL/CY findings where relevant.

**Accepted when:** each question has at least two viable explanations, a
discriminating prediction and a stated limit on what current data can decide.
Machine proposals and provisional expert reasoning are visibly identified.

### Phase 2 — Reproducible audit of existing evidence

Run a bounded audit over the canonical findings package and TUR-F6 tables.
Produce row/source/sense distributions, missingness and alignment flags with
input hashes, exact denominators and excluded-record counts. Use those outputs
to identify leads; do not relabel the authors' cognate sets or silently repair
transcriptions. Preserve source-specific readings and identifier links.

**Accepted when:** the audit reruns from local files, reports its input scope,
and separates computed descriptive results from proposed historical
interpretations. Every numerical statement can be traced to eligible rows.

### Phase 3 — Targeted external augmentation

Investigate sources that distinguish the alternatives, beginning with original
dictionaries, ethnobotanical observations, specimen records, ethnography and
open comparative databases. Use general web search to locate these sources,
not as an independent observation. Search failures and unavailable pages remain
coverage gaps. Do not require a new adapter for a manual source check.

Save candidate entries in `external_candidates.json`: source title and URL,
retrieval date, relevant page/entry where available, a brief observation,
question addressed, proposed implication, limitations and review status.
Clearly mark secondary summaries and citations that have not been inspected in
their originals. Retain short excerpts or summaries rather than bulk copies.

**Accepted when:** each external lead has inspectable provenance and explains
which alternative it could support or weaken. An inaccessible source is a
request for evidence, not evidence for the proposed history.

### Phase 4 — File-backed draft exploratory inquiry

Build a separate draft inquiry using the existing file store and object model.
Include questions, candidate explanations, evidence requirements, anchored
observations, counterevidence and source-check tasks. Reuse identifiers or
explicit provenance links to the baseline where useful; do not change baseline
records or carry baseline approvals into new interpretations.

The local package and builder should be reviewable before importing into any
running service. All new research items remain draft/awaiting review. Do not
accept findings, create a reviewed release or publish an external snapshot.

**Accepted when:** a clean local build produces a distinct inquiry, retains
support and counterevidence, preserves original source readings, and can be
inspected using existing inquiry facilities. The builder documents its inputs
and does not overwrite an existing inquiry silently.

### Phase 5 — Verification and provisional report

Verify the package structure, references, reproducibility and draft status.
Report what the existing data describe, which historical interpretations remain
plausible, what challenges the baseline, and which targeted checks would reduce
uncertainty. `REPORT.md` should state completed phases and remaining work,
rather than equate an inquiry package with a completed linguistic study.

**Accepted when:** the audit and inquiry build reproduce, links resolve, no
research approval has been fabricated, and the report distinguishes supported
observations, provisional inference and untested predictions. Human source and
scientific review remain explicit next steps.

## Execution record 27 November

- Agenda: six questions and twelve paired provisional hypotheses are implemented in a separate local working inquiry alongside the 33-claim source baseline.
- Audit: Table 5 row, lexical-reading and sense counts, source dependence, spatial coverage and date cautions reproduce byte-for-byte from hashed inputs.
- Augmentation: four external candidates are recorded. A further fifteen draft comparisons inspect original Quackenbush, Woleaian dictionary, Glassman, K2010 and KR2007 pages; `REPORT.md` explains how those readings qualify the initial leads.
- Working interface: the Claims view labels source statements and provisional hypotheses, displays rival statements and discriminating evidence needs, and resolves dependency IDs to readable labels. Full inquiry-connected Graph/Map navigation remains below.
- Validation: the implementation and research artifacts have separate checks recorded in the TUR-EXP1 receipt. Source-page matches and successful software checks do not constitute acceptance of historical conclusions.

The first research cycle produces a reviewable hypothesis agenda and source comparisons. Original observational independence, several cited sources, botanical identification and the competing historical accounts remain open work.

## Separate future implementation

After the local exploratory slice is reviewed, connect its live working
evidence to Sources, Graph and Map while preserving inquiry/claim/evidence
selection and source return position. Graph views should expose provenance,
candidate status and alternative explanations. Map comparisons should expose
coverage, location uncertainty and temporal scope rather than manufacture route
arrows or time-slider dates from undated records.

Acceptance of that later UI work requires following one real lead through
source → observation → competing explanations → check → Graph/Map → review in
the website. Current scripts and file packages do not establish that workflow.
