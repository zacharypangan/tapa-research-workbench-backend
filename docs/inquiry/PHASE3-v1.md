# Revisions, source lineage and argument pages — Phase 3

Local implementation dated **2026-12-01**, continuing the [comparison](COMPARISON-v1.md) and [conditional reasoning](REASONING-v1.md) workflows in `tmp/linguist-phase1/`. This document records the local contracts and intended research workflow. It records an implemented and locally verified phase; it does not record a commit or deployment. There is no new dependency, database migration or authentication change.

## Research workflow

1. Continue to capture and compare source readings before deciding on an explanation. Keep a paper's resemblance groups, an analyst's provisional groups and established cognacy distinct.
2. In **Sources and revisions**, record the publication, lexical entry or collection event behind an observation. A source unit can carry a citation, URL, collector, observation date as stated, locality and qualification. Assign evidence to the appropriate unit; unassigned evidence remains visible.
3. State the basis of a proposed source relationship, save the lineage and review the relationship separately. An arrow reads “this source copied/quoted/derived from, or reports an observation from, that source.” A possible shared origin remains a possibility even after review.
4. Inspect the source groups. Multiple source units join only through reviewed derivations. Singleton units are also available for selection/exclusion; a singleton implies no relationship review. Neither disjoint groups nor different publication titles establish independence.
5. Select forms in **Compare forms**, preview the records removed by excluding a source group, and compare the remaining distribution. Exclusion changes the browser's comparison selection only; the original records and their judgments remain available. Counts describe records, not independent observations or historical events.
6. Inspect the revision-impact list, then open each affected explanation. Read the reasons, changed observations, affected premises and checks to inspect or rerun. A missing dependency baseline differs from a known change. An attributed source statement without an analysis is not invalidated by its missing baseline.
7. Reconsider the affected readings, premises and assumptions in **Develop explanations**, record a reasoned analysis revision, then perform the separate grouping and historical-interpretation reviews. The system changes no linguistic conclusion automatically.
8. In **Compose argument**, arrange explanation text, selected evidence tables, distribution maps, conditional reasoning and chronology blocks in a researcher-chosen order. Preview the current argument; saving and reviewing a page concerns its selection and presentation, separately from scientific review of its claims.
9. Save an inquiry edition through the existing presentation workflow. The saved argument page contains its input versions, source context, locations, qualifications and review state. Later working edits do not replace those frozen inputs in Explorer or synthesis.

Lineage and page drafts are retained in the browser tab with versioned draft contracts. A refresh does not remount an active editor. A changed saved lineage/page requires an explicit retained-draft overwrite or discard decision; the latest saved values are inspectable. Saving a lineage and reviewing one of its relationships are separate actions. Existing owner controls still govern writes in this implementation.

## Revision-impact contract

`GET /api/v1/inquiries/{ref}/revision-impact` returns:

```json
{
  "revision": 12,
  "items": [{
    "claim_id": "claim-id",
    "label": "H1",
    "status": "needs_reconsideration",
    "reasons": ["A premise needs reconsideration; dependent conclusions must be inspected."],
    "changed_records": [],
    "affected_by": ["premise-claim-id"],
    "checks": ["check-run-id"]
  }]
}
```

Statuses are `current`, `needs_reconsideration` and `baseline_missing`. `current` means unchanged against the recorded dependency basis; it is not a scientific-validity verdict. The frontend renders readable record/claim/check labels rather than internal identifiers. Failed impact reads are shown as unavailable rather than current.

New analysis versions retain the `reasoning-dependencies/1` basis alongside selected-observation digests: premise content and its supporting evidence, evidence-link roles/notes, relevant source comparisons and reviews, relevant place records, and lineage context. Known premise changes propagate to dependent claims. Direct observation changes remain visible separately. The reasoning GET adds `claim.analysis_impact` for the same explanation of review requirements.

An analyzed legacy claim without the broader baseline must be inspected and saved as a reasoned version before scientific review. A source quotation without an analysis has an informational missing baseline; this alone does not require inventing a new analysis. Reconsideration identifies checks to inspect/rerun; it does not rerun them, change their reported results or resolve an explanation automatically.

The lineage dependency is deliberately conservative: a lineage revision can flag analyses beyond the directly assigned source group. The recorded basis is an engineering dependency aid, not a proof that all relevant historical premises have been captured.

## Source-lineage contract

All routes retain the existing read policy, owner-write controls and `If-Match` inquiry revision checks. A stale write returns 409. Lineage is stored in existing inquiry metadata, with the latest 20 previous lineage versions retained internally.

| Route | Purpose |
|---|---|
| `GET /api/v1/inquiries/{ref}/source-lineage` | Read saved lineage, source groups, unassigned record IDs and inquiry revision |
| `PUT /api/v1/inquiries/{ref}/source-lineage` | Save a reasoned lineage version |
| `POST /api/v1/inquiries/{ref}/source-lineage/edges/{id}/review` | Review or reopen a source relationship with attribution and a note |

The PUT body contains `nodes`, `edges`, `assignments`, `note` and optional `by`:

- Nodes: `id`, `title`, `kind` (`collection_event`, `publication`, `lexical_entry`, `other`), `citation`, `url`, `collector`, `observed_date`, `locality`, `note`.
- Edges: `id`, `from_node`, `to_node`, `relation` (`copied_from`, `quotes`, `derived_from`, `reports_observation`, `possible_shared_origin`), `basis`, `note`.
- Assignments: distinct `record_id` / `node_id` pairs.

The response contains `revision`, `lineage`, `families`, `unassigned_records`, and `independence: "not_established"`. The stored lineage adds `version`, `updated_by`, `updated_at`, `revision_note` and server-controlled edge reviews. Review status is `proposed`, `reviewed` or `needs_revision`; review input permits `reviewed` or `needs_revision` with a nonblank note and optional attribution. A reviewed relationship requires a nonblank basis. The frontend requires a basis before saving any proposed relationship as well.

Asserted derivations must reference existing distinct nodes and contain no directed cycle. Possible-shared-origin links do not merge groups and do not participate in this derivation-cycle test. Editing a relationship or one of its endpoints reopens its review; an unchanged relationship preserves its review. Source groups are generated from reviewed strong relationships, with singleton units retained. There is no automatic claim of independence, cognacy, contact, direction or introduction date.

## Argument-page and context contracts

| Route | Purpose |
|---|---|
| `GET /api/v1/inquiries/{ref}/composition` | Pages, current records/claims/places, impact report and inquiry revision |
| `POST /api/v1/inquiries/{ref}/composition/pages` | Create a page |
| `PUT /api/v1/inquiries/{ref}/composition/pages/{id}` | Save a reasoned page version |
| `POST /api/v1/inquiries/{ref}/composition/pages/{id}/review` | Review/reopen the presentation with a note |
| `POST /api/v1/inquiries/{ref}/context-observations` | Capture a source-attributed physical/context observation as provisional evidence |

Page input is `title`, ordered `blocks`, revision `note` and optional `by`. Block kinds are `text`, `table`, `map`, `reasoning` and `chronology`. Each block retains its own title/text, selected record/claim references, map-layer assignments and chronological entries. The server validates references against the inquiry and records page version, attribution, input basis, presentation review and up to 20 previous versions. Page impact covers selected readings, selected arguments and their premises, location context, source checks and lineage. A changed basis requires reconsideration and a saved page version before another positive page review.

Maps distinguish these layers:

| Layer | Required evidence |
|---|---|
| Lexical attestation | A form record |
| Plant presence | An explicitly typed, source-attributed context observation |
| Productive cultivation | An explicitly typed, source-attributed context observation |
| Powder production | An explicitly typed, source-attributed context observation |
| Imported product | An explicitly typed, source-attributed context observation |
| Proposed movement | A route proposal record with its basis |

A lexical record cannot be relabelled as physical plant/cultivation/product evidence. A map assignment carries a location, optional complete coordinate pair, location qualification and source basis. Nonlexical layers require that basis. The displayed distribution is a point comparison of selected evidence; the layer label alone does not supply a route, causal mechanism or movement date.

Context capture preserves `statement`, `kind`, place/coordinates, location note, `time_frame`, literal `time_value`, `time_basis`, source title/page/citation and a provisional-capture note. A registered source can be supplied with both material and observation IDs; authoritative source wording and locator are retained from the repository. Manual capture requires a source title and page/entry or citation. Context records start with source verification `not_checked` and ordinary draft review.

Chronology frames are `document_date`, `observation_date`, `relative_order` and `proposed_event`. Entries carry literal wording, source basis, caveat and supporting records/claims. Relative order additionally requires `before`, `after` or `overlaps`, a comparison event and stated basis. Dates are not parsed into an inferred absolute event chronology. An early document date is not automatically an early introduction date, and a proposed event is not an observation.

## Saved editions and limits

Release extras carry `authored_pages`, `authored_pages_omitted`, saved `source_lineage` where present, and revision impact for analyzed claims. Authored-page editions freeze the selected records, reasoning and transitive premises, relevant visible source checks, places, lineage, impact and omission counts. Working page and explanation histories are excluded. Reviewed-only editions omit unreviewed or affected pages; draft-inclusive editions retain provisional status. Omitted/rejected inputs remain explicitly counted rather than being replaced with current working data.

The work supports an iterative descriptive/historical argument; it does not add a causal estimator, automatically infer regular sound correspondences, establish borrowing or inheritance, discover source copying, or infer island ecology from plant names. Source relationships and physical layers require evidence supplied and reviewed by a researcher. Source-group sensitivity here means inspecting a selection with a source group removed, not estimating an independent effect. Source review, scientific review and presentation review remain distinct; a contributor name is attribution rather than verified identity or author confirmation.

## Verification recorded so far

- The revision/lineage backend slice reports 46 focused and regression tests passing, including 13 revision/lineage tests.
- The revision/source-lineage frontend slice passed 22 revision, reasoning and comparison helper tests, scoped ESLint on its six modified source files, and a TypeScript build check.
- Final integrated build, saved-edition/export checks and browser acceptance are coordinated separately. Their completion is not asserted by this document.

## Local acceptance — 1 December 2026

The combined backend suite passed 82 tests across revision impact, composition, reasoning, release extras, API behavior, comparison, view extras and import parity. The frontend suite passed 51 tests across comparison, reasoning, revision, composition, synthesis, source focus and inquiry boundaries. The production build and scoped ESLint passed. Full lint retains 95 errors and six warnings in unrelated unchanged files.

Synthetic browser acceptance covered proposed/reviewed source derivations and family exclusion, missing and established dependency baselines, source-lineage changes requiring reconsideration, all five authored block kinds, separately sourced cultivation evidence, literal date qualifications, separate page review, edition rendering and map-layer toggles, unchanged frozen evidence after a working source edit, an argument-only edition with zero claims, tutorial activation, source visits retaining drafts, and concurrent page updates. A conflict preserves the local draft while offering a read-only latest saved page before explicit replacement or discard. Only isolated QA fixtures were edited.

Dependency tracking includes unmanaged linked evidence and the full chain of legacy premise claims, with cycle-safe traversal. Location and lineage comparisons are conservative and may flag more arguments than a researcher ultimately judges affected. Working research still requires source and linguistic judgment.
