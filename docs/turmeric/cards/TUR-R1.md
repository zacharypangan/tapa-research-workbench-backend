# TUR-R1 — Run the full suite on the Mac and review TUR-05 and TUR-06

Owner: Codex · GPT-6.1 Terra. Read-only review plus a test run. Claim first.

## Context
Commit `c2bcd54` on `turmeric-pilot` adds contract `turmeric-pilot/2` and
analysis method `turmeric-evidence-comparison/3`, specified in
`docs/turmeric/CONTRACT-v2.md`. It was built by Claude Opus subagents and
integrated by Fable in a cloud workspace that has no FastAPI, so only the
pure-Python tests were run (47 pass). `create_edition` against the real store
and the end-to-end test have not been run.

## Steps
1. Record both Git heads and dirty files. Do not reset or clean anything.
2. In the backend `.venv`, run:
   `python -m unittest test.test_turmeric_ingest test.test_turmeric_analysis
   test.test_turmeric_contracts test.test_turmeric_pilot
   test.test_fetch_turmeric_gis test.test_research_runs -v`
3. If `test.test_turmeric_pilot` fails, report the first failing assertion and
   traceback with file and line. Likely places: `create_edition` in
   `app/repository/turmeric_pilot/editions.py` (registry merge for the
   augmented edition, the `check_references` call, reconstructions in the
   source-family loop) and any assertion on the analysis `method` string.
   Do not fix it in this packet unless the fix is a one-line test expectation;
   report it to Fable instead.
4. Review `git show c2bcd54` against `CONTRACT-v2.md`: does every bound record
   and report key match the specification, do v1 payloads still validate, and
   is the GIS layer list unchanged? Check the "Implementation notes" section
   for choices you disagree with.
5. Confirm the staged local run `793f1251…` still opens (its ontology is
   unchanged, so it should).

## Receipt
Use the standard template. Include the exact test counts, the actual model,
findings with file and line, and whether TUR-02, TUR-07 and TUR-08 may start.
