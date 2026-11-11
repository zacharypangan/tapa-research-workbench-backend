# Turmeric pilot board

Maintained by Fable. One row per packet. Before writing, claim the packet with
a plain `mkdir tmp/turmeric-coordination/claims/<packet>` at the workspace root
and write `receipt.md` there (template in
`SampleReports/turmeric_source_intake_2026-11-10/COORDINATION.md`).

**Working branch:** `turmeric-pilot-wt`, checked out in the isolated worktree
`tmp/turmeric-instance/stling_backend` (dedicated storage
`tmp/turmeric-instance/storage`). The main checkout still has `turmeric-pilot`
at `e4b496d` with unrelated uncommitted work; fast-forward it to
`turmeric-pilot-wt` once that checkout is free. Frontend: branch
`turmeric-pilot` in `tmp/turmeric-instance/stling_frontend`.
Contract: [CONTRACT-v2.md](CONTRACT-v2.md).

Last updated: 2026-11-12 JST.

## Done

| Packet | Result |
| --- | --- |
| TUR-00 (local part) | Dedicated local instance: worktrees, storage, run `5bc92f7f…` at `awaiting_annotations`. Hosting remains with the owner (see below). |
| TUR-03a | Panel audit; findings feed TUR-03. |
| TUR-05, TUR-06 | Contract `turmeric-pilot/2` and analysis `/3` (`c2bcd54`). |
| TUR-R1 | 77/77 on the Mac at `19a3020`; one finding (reserved set key), fixed in `2aeb4e0`. |
| TUR-09 | 47 references registered, 10 PDFs attached; the dissertation with its word-list appendix is complete (appendix from PDF p. 119). |
| TUR-12 | Place proposals for the 35 printed labels of the study's table (29 proposed, 6 unresolved; nothing reviewed): `SampleReports/turmeric_source_intake_2026-11-10/place-proposals.json`. |
| TUR-10 | Request list: `SampleReports/turmeric_source_intake_2026-11-10/reference-requests.md`. |

## Open

| Packet | Task | Owner | Status | Depends on | Files owned |
| --- | --- | --- | --- | --- | --- |
| TUR-00h | Hosting: third Railway service and Vercel preview from the verified revisions (receipt of TUR-00). Open access for now. | Project owner | Ready | — | none |
| TUR-07 | Catalog export for Phan's app: CLDF Wordlist tables and archaeology table from an approved edition's GIS layers. | Sonnet via Fable | Committed; needs TUR-R2 on the Mac | — | `export.py`, `scripts/export_turmeric_catalog.py`, `test_turmeric_export.py` |
| TUR-08b | Pre-filled edition draft from the accepted graph, with a review CSV round trip. | Sonnet via Fable | Committed; needs TUR-R2 on the Mac | — | `draft.py`, `test_turmeric_draft.py` |
| TUR-R2 | On the Mac: rerun the full suite at the new head; run the export with `--parquet` on a synthetic edition and load it through the local catalog routes; review TUR-07 and TUR-08b. | Codex · Terra | Ready (card in `cards/`) | TUR-07, TUR-08b | none (review) |
| TUR-08a | Proposed annotations from the reviewed Table 5 rows (column mapping, set from the row label) so the 53 rows need review, not typing; draft and review-CSV routes in `app/api/turmeric_pilot.py`. Needs the pipeline runtime. | Codex · Terra | Ready after TUR-R2 (card in `cards/`) | TUR-08b | `ingest.py` additions, API routes, tests |
| TUR-03 | Panel matches contract v2 (card in `cards/`). | Codex · Terra | Ready | — | frontend pilot files |
| TUR-01 | Review the baseline: the 17 rows of the two hypothesis sets first, against the dissertation appendix. | Fable with the study lead | After TUR-08a | TUR-08a | none (review data) |
| TUR-11 | Compare the ChatGPT lexical workbook with the Table 5 transcription. | Haiku via Fable | Blocked | workbook not yet received | none (report) |
| TUR-13 | Compare the five set maps with the study's figures; list differences. | Codex · Terra; Fable reviews | Waiting | TUR-01, TUR-07 | none (report) |
| TUR-02 | Registered document supplements in the augmented edition (D–E). Needs the store, so run it on the Mac (Claude Code with Opus, or Codex). | Opus 5.5 locally; Terra reviews | Phase 4 | TUR-01 | `editions.py`, `augmentation.py`, tests |
| TUR-04 | Remaining backlog: match-review carryover, blind ranking evaluation, per-island summary layer. | Fable assigns later | Later | — | — |

Rules:

1. One packet, one branch or isolated copy, one owner. Do not start two
   implementations in the same file.
2. Only packets owned by Opus or Fable change `contracts.py` or the edition
   format.
3. Nothing is handed over uncommitted. The receipt names the commit.
4. The other model family reviews each diff before the next packet builds on it.
5. Synthetic data only in code, tests, prompts and commits.
