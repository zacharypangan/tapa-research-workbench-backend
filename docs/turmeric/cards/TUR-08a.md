# TUR-08a — From reviewed table rows to a reviewable edition without typing

Owner: Codex · GPT-6.1 Terra (needs the pipeline runtime and the store).
Depends on TUR-08b (`draft.py`). Worktree `tmp/turmeric-instance/stling_backend`.
Do not change `contracts.py` or the edition format; ask Fable if you need to.

## Goal
The 53 rows of the reviewed table are already one source unit each. Turn them
into proposed annotations and then into a pre-filled review spreadsheet, so
the study lead reviews rows instead of typing identifiers.

## Part 1 — Proposed annotations from table rows
For a prepared table (`reviewed_table_v1`), given a column mapping
(`form`, `gloss`, `place`, `source` column names; for the study's table:
FORM, MEANING, LANGUAGE, SOURCE), build the manual-annotation submission for
the run's batches: per row a `WordForm` (one per printed variant when the
cell lists several, each exact in the row text), a `Sense` from the gloss
cell as printed, `has_sense`, and `sense_reported_at` a `Place` labelled with
the place cell as printed. No sense class, no language assignment, no place
identity, no date. Everything stays a proposal: it goes through the existing
annotation submission and graph review, where a person accepts or rejects.
Rows the mapping cannot handle are listed, not guessed.

## Part 2 — Routes
In `app/api/turmeric_pilot.py`, read-only helpers on a released graph:
- `GET /{run_id}/turmeric/v1/draft` → `draft.draft_edition(graph)`.
- `GET /{run_id}/turmeric/v1/draft.csv` → `draft.draft_to_csv(...)`.
- `POST /{run_id}/turmeric/v1/draft/apply` with the edited CSV and
  `reviewed_by` → the edition payload from `draft.apply_review_csv`, not yet
  registered. Registration stays `POST /editions`.

## Part 3 — Pre-fill what the table states
When a draft row's evidence is a transcribed table row, pre-fill in the CSV,
as copied values the reviewer can change: `etymological_set` from the set
label in the row locator (for the study's table the locator reads
"…; Set A; data row 1" → `set-a`), and a `cited_source_printed` helper column
with the source cell as printed. Mapping printed sources to reference keys
(B01–B47) is the reviewer's step.

## Tests
Synthetic table only (`test/fixtures/turmeric/synthetic_table.csv`, extended
if needed): variants in one cell, an empty gloss, a row the mapping rejects;
the round trip table → proposals → accepted graph → draft → CSV → apply →
`POST /editions` succeeds end to end in the existing integration test style.

## Done when
The full suite passes; the receipt shows the round trip on the synthetic
table; nothing was submitted or accepted on the real baseline run.
