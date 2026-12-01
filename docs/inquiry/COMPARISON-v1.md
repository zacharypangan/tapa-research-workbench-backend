# Working lexical comparison — Phase 1

Implemented 1 December 2026. The comparison is a researcher-operated view of an inquiry's form records; it needs no claim or saved release. It uses the existing inquiry file store and adds no database migration or dependency.

## Research workflow

1. Open an inquiry and choose **Compare forms**, or read a source and save an observation.
2. In Sources → Observations, choose **Add to comparison**. Confirm the language, individual form and gloss; source text, context and location come from the saved observation.
3. Select form records. The table, distribution plot and provisional-group graph share the selection.
4. Assign a primary or alternative resemblance group with a rationale. The paper's `group` and original `value_printed` remain separate from working annotations.
5. Inspect a reading to record normalization, multiple senses, lect, botanical identification and uncertainty, coverage, and location provenance. Corrections require a revision note.
6. Reopen the original source entry; returning to the comparison retains its selection and filters in the browser session.

Source capture preserves an observation snapshot. One observation can supply multiple lexical readings. An exact repeat of the same initial language/form/gloss/place returns its existing record, including later corrections, without overwriting it.

## API

Existing read permissions and owner-write controls apply. Mutation endpoints accept the existing `If-Match` revision header. A stale revision returns 409; the client retains the draft and submits only changed fields on an explicit retry.

- `GET /api/v1/inquiries/{ref}/comparison`: working form records, language/place registry and inquiry revision. No release needed.
- `PATCH /api/v1/inquiries/{ref}/comparison/{record}`: reasoned corrections to language/form/gloss and partial working annotations. Unrelated fields are retained.
- `POST /api/v1/inquiries/{ref}/comparison/groups`: atomic primary or alternative assignment for up to 500 distinct form records, with rationale and optional analyst attribution.
- `POST /api/v1/inquiries/{ref}/comparison/capture`: material and observation identifiers plus the analyst's lexical reading; authoritative source wording and locators are loaded from the repository.

Working annotations live under `fields.comparison`. They include normalized form, lect, locality, coordinates and location note, senses, botanical identification and note, coverage and note, provisional groups and rationale, and analyst attribution. Coordinate bounds are validated; the editor requires a complete pair or neither coordinate.

Original comparison readings and the latest 50 reasoned edits are retained in `comparison_original` and `comparison_history`. Existing review decisions return to draft when the record changes. Direct-input checks become stale through the existing store behavior. Earlier releases remain unchanged. Wider dependency propagation is Phase 3 work.

## Limits

- Group links record provisional assignments; they do not establish cognacy, borrowing, direction or dated movement.
- Coverage labels are researcher assertions, not automated negative evidence.
- Gazetteer points may represent a language, island or region; missing coordinates stay unmapped.
- Captured observations have direct source IDs. Older imported records without a registered material ID retain their citation/page but cannot reopen an exact entry until that source is linked.
- This does not add sound alignment, versioned tree assumptions, source genealogy or a causal estimator; those belong to later phases.

## Verification

- Backend: 38 focused comparison, inquiry API and source-check tests passed, including multiword capture, repeated capture after correction, atomic rollback, permissions, conflicts and immutable releases.
- Frontend: 15 comparison/source-navigation/inquiry-boundary checks passed; all changed source files pass scoped ESLint; production build passes.
- Browser: synthetic local data verified zero-claim capture, grouping, normalized reading and polysemy, exact observation reopening, retained selection, conflict draft preservation and safe retry, and the new guide spotlight.
- Full frontend lint still reports 95 errors and six warnings in unchanged files; modified files pass.
