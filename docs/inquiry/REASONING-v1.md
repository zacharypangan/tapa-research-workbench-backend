# Conditional linguistic reasoning — Phase 2

Implemented locally on 1 December 2026, on top of the source-linked comparison sheet. No database migration, dependency, authentication change or deployment is included.

## Research workflow

**Develop explanations** starts from selected comparison records or a provisional hypothesis. Starting from an attributed paper statement creates a separate researcher explanation that depends on that statement. Source readings remain distinct from the researcher's interpretation.

Each explanation records:

- A question, provisional statement and compatible historical mechanisms.
- Observations with separate support, counterevidence, premise and qualification roles. One record can legitimately have several roles.
- Assumptions such as a language tree, correspondence rules, chronology or ecological premise, with source, version and assumed/contested/unresolved status.
- Manually aligned expected and observed segments beside the original form, with the proposed ancestral form, rule, conditioning environment, comparative examples, source and researcher judgment. Equal alignment positions are validated; phonemic segmentation, cognacy, direction and chronology are not inferred automatically.
- A conditional conclusion, an unresolved/tentatively preferred/withheld assessment, alternatives, open questions and discriminating evidence.
- Independent grouping and historical-interpretation reviews. Transcription verification and source-comparison verdicts remain properties of the evidence; neither confers these scientific reviews or author confirmation.

Local browser drafts survive source navigation, additional-form capture and reload. If the saved argument changes, a retained draft requires an explicit overwrite-or-discard decision. Reviews are blocked while a draft or changed-input warning remains unresolved.

## API and storage

- `GET /api/v1/inquiries/{ref}/reasoning`: consistent revision, claims, records, links and source checks. Claims expose changed-input IDs.
- `POST /api/v1/inquiries/{ref}/reasoning`: create a provisional researcher explanation with a generated readable label.
- `PATCH /api/v1/inquiries/{ref}/reasoning/{claim}`: reasoned argument revision, preserving the claim's original attribution and unrelated fields.
- `POST /api/v1/inquiries/{ref}/reasoning/{claim}/review`: record grouping or interpretation review independently.

Existing owner controls and `If-Match` revision checks apply. Analysis lives in the existing claim's `analysis` object. The server records the analysis version, attribution, revision note, selected-input digests and review dimensions. The latest 20 prior analysis versions preserve their statements, dependencies and review context.

Observation roles bridge to ordinary evidence links. Only links explicitly managed by this reasoning workflow are replaced; imported/unmanaged links remain intact. Changes to managed membership/roles mark direct claim checks stale. The old Claims endpoint cannot bypass reasoning history/review by changing the basis of an analyzed claim.

Editing an argument reopens its scientific reviews. Changed selected-record fields/provenance are detected before another review. This covers direct inputs; broader dependency propagation and source genealogy remain Phase 3 work.

## Saved editions

Release extras freeze the argument, visible input records and visible source checks. Omitted draft/rejected inputs are counted explicitly. General claim review does not substitute for either scientific review dimension. Explorer and synthesis show the conditional argument using the saved data. Original printed variants remain visible. No working-data lookup substitutes a newer reading into an older edition.

R1–R4 display labels now describe kinds of arguments. They do not automatically equate regularity with first settlement, word coexistence with contact, or lexical history with plant movement.

## Verification

- Backend: 49 comparison, reasoning, API and release/export regression tests passed.
- Frontend: 36 reasoning, comparison, source-focus, inquiry-boundary and synthesis checks passed.
- Production build and changed-file lint passed. Full-project lint retains 95 errors and six warnings in unchanged files.
- Browser: created an explanation from two forms; saved a tree assumption and segment comparison; reviewed grouping while interpretation remained unreviewed; retained an unsaved question through additional source capture; detected a newer saved argument after background refresh and required explicit resolution; read the frozen argument, assumptions and separate reviews in Explorer.
