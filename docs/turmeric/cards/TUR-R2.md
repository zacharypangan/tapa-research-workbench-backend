# TUR-R2 — Run on the Mac and review the export and the draft

Owner: Codex · GPT-6.1 Terra. Worktree `tmp/turmeric-instance/stling_backend`,
branch `turmeric-pilot-wt`. Claim first. Review plus runs; no feature work.

## Context
Three changes were made in Fable's cloud workspace, which has no FastAPI and
no pyarrow, so only pure-Python tests ran there:

- `2aeb4e0` reserves the set key `unassigned` (your TUR-R1 finding).
- TUR-07 adds `app/repository/turmeric_pilot/export.py`,
  `scripts/export_turmeric_catalog.py` and `test/test_turmeric_export.py`.
- TUR-08b adds `app/repository/turmeric_pilot/draft.py` and
  `test/test_turmeric_draft.py`.

## Steps
1. Full suite in the backend `.venv`:
   `python -m unittest test.test_turmeric_ingest test.test_turmeric_analysis
   test.test_turmeric_contracts test.test_turmeric_draft
   test.test_turmeric_export test.test_turmeric_pilot
   test.test_fetch_turmeric_gis test.test_research_runs -v`
2. **Export against the real catalog.** Produce a synthetic edition (the
   end-to-end test's fixture is enough; never the real baseline), run
   `python -m scripts.export_turmeric_catalog <edition_dir> <fresh_dir>
   --allow-synthetic --parquet`, copy the parquet output into a scratch copy
   of `data/parquet/` (not the tracked folder), start the API against it and
   check: the dataset appears in `/api/v1/catalog` under `spoken_language`
   and its context dataset under `archaeology` with the expected counts;
   `/api/v1/schema` and `/api/v1/data?format=json` return rows with
   coordinates, `form_value` and `parameter_name`; `/api/v1/full_data` works.
   Compare the column names and types with an existing dataset such as
   `tuled` and report any column the catalog code needs that the export
   lacks or mistypes.
3. If the frontend still has a working catalog map (`Catalog.tsx`), load the
   synthetic dataset there and note what a point shows.
4. Review the three diffs against `CONTRACT-v2.md` and their cards' intent.
   For the draft: does `draft_edition` on the synthetic accepted graph yield
   rows that `POST /editions` accepts after the judgment fields are filled?

## Receipt
Exact test counts; findings with file and line; the catalog responses you
saw (counts only, no data dumps); whether TUR-08a and TUR-13 may start.
