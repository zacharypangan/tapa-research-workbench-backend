# TUR-00 — Dedicated turmeric instance

Owner: Codex · GPT-6.1 Terra, with the project owner for hosting. Phase 0.
Claim first (see BOARD.md). Do not reset or clean either main checkout.

## Goal
A turmeric-only instance of the Workbench: same code, own working folders, own
storage, own hosted URL. No copy of the codebase.

## Steps
1. **Backend worktree** on `turmeric-pilot` outside the tapa checkout, for
   example `git worktree add ../../turmeric/stling_backend turmeric-pilot`
   after the main checkout has moved back to its own branch. The main checkout
   currently has `turmeric-pilot` checked out with unrelated uncommitted work;
   stash nothing and delete nothing. If switching the main checkout is unsafe,
   create the worktree from a new branch `turmeric-pilot-wt` at the same commit
   and say so in the receipt.
2. **Commit the intake material** that belongs to the pilot: the runbook edit
   in `docs/micronesian-turmeric-pilot.md`. The intake scripts and notes in
   `SampleReports/turmeric_source_intake_2026-11-10/` are outside both
   repositories; copy `stage_baseline.py` and `stage_leads.py` to
   `scripts/turmeric_intake/` and commit them. Do not commit PDFs, the
   transcription CSV or run storage.
3. **Frontend branch** `turmeric-pilot` from the current frontend HEAD in a
   separate worktree, carrying only `src/components/KnowledgeWorkspace.tsx`
   changes that belong to the pilot and
   `src/components/knowledge/TurmericPilotPanel.tsx`. Leave GraphExplorer,
   shared types and the operator/pilot prototypes alone.
4. **Storage**: run the backend with `REPOSITORY_STORAGE_ROOT` pointing at a
   turmeric-only folder. Re-create the intake there with the staging scripts.
5. **Full test run** in the backend `.venv` after TUR-05 and TUR-06 land:
   `test.test_turmeric_ingest test.test_turmeric_analysis
   test.test_turmeric_contracts test.test_turmeric_pilot
   test.test_fetch_turmeric_gis test.test_research_runs`.
6. **Hosting** (needs the owner at the keyboard for Railway and Vercel): a
   third Railway service from branch `turmeric-pilot` with its own volume at
   `/app/storage`, `REPOSITORY_STORAGE_ROOT=/app/storage/repository`,
   `ALLOWED_ORIGINS` for the preview domain; a Vercel preview for the frontend
   branch with `VITE_API_BASE_URL` set to the new service. Open access for now
   (owner decision, 11 November). Do not touch the production or
   graph-staging services.

## Done when
- Both worktrees exist and build; the main checkouts are unchanged.
- The full test command passes; the result is in the receipt.
- The hosted URL opens and lists the turmeric collection; `/health` and
  `/api/v1/research-runs/capabilities` respond.

## Out of scope
Uploading the unpublished manuscript to the hosted instance (the owner does
this after telling the study lead that the site is open). Any code change.
