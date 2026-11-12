# Turmeric pilot board

Maintained by Fable. One row per packet. Before writing, claim the packet with
a plain `mkdir tmp/turmeric-coordination/claims/<packet>` at the workspace root
and write `receipt.md` there (template in
`SampleReports/turmeric_source_intake_2026-11-10/COORDINATION.md`).

**Working branch:** `turmeric-pilot-wt` in the isolated worktree
`tmp/turmeric-instance/stling_backend` (dedicated storage
`tmp/turmeric-instance/storage`). **Verified code revisions:** backend
`7cdd7fa` (119/119 on the Mac), frontend `8aa89c6`. Commits after `7cdd7fa`
that touch only `docs/turmeric/` do not change the verified code. The main
checkout's `turmeric-pilot` is still at `e4b496d`; fast-forward it when that
checkout is free. Contract: [CONTRACT-v2.md](CONTRACT-v2.md).

Last updated: 2026-11-12 12:00 JST.

## Done

| Packet | Result |
| --- | --- |
| TUR-00 (local part) | Dedicated local instance; baseline run `5bc92f7f…` at `awaiting_annotations`. |
| TUR-03a, TUR-03 | Panel audited, then updated to contract v2 (`8aa89c6`); nine display items verified in a browser check. |
| TUR-05, TUR-06 | Contract `turmeric-pilot/2` and analysis `/3` (`c2bcd54`); reserved set key fixed (`2aeb4e0`). |
| TUR-07, TUR-07-fix | Catalog export (`5cc9b5e`); parquet file names and distinct reviewed locations corrected (`7cdd7fa`). A synthetic export loaded through the local catalog routes. |
| TUR-08b, TUR-08a | Pre-filled edition draft and review CSV; proposals from table rows and draft routes (`48a5a83`). Proposals for all 53 rows generated locally, not submitted. |
| TUR-R1, TUR-R2 | Full suite on the Mac: 77/77, then 119/119 at `7cdd7fa`. |
| TUR-09, TUR-10, TUR-12 | 47 references registered (10 PDFs, the dissertation complete); request list; place proposals for the 35 printed labels. |

## Open

| Packet | Task | Owner | Status | Depends on |
| --- | --- | --- | --- | --- |
| TUR-00h | Hosting: third Railway service and Vercel preview from `7cdd7fa` and `8aa89c6` (settings in the TUR-00 receipt). Open access for now. | Project owner | Ready | — |
| TUR-01a | Transcription gate on the real baseline: submit the 53-row proposals, accept the claims whose quote matches the printed row, release the graph (card in `cards/`). | Owner decides who; Codex operates | Needs the owner's go | — |
| TUR-01b | Judgment review by the study lead on the draft CSV, the 17 rows of the two hypothesis sets first (card in `cards/`). | Study lead; Fable prepares | After TUR-01a | TUR-01a |
| TUR-01c | Register the "as printed" edition: registries, reviewed places, export, first maps. | Fable prepares; Codex operates | After TUR-01b | TUR-01b |
| TUR-14 | Small follow-ups from the cross-review (card in `cards/`). | Codex · Terra | Ready | — |
| TUR-13 | Compare the five set maps with the study's figures; list differences. | Codex · Terra; Fable reviews | Waiting | TUR-01c |
| TUR-15 | Ask Phan: how a dataset reaches his deployed data folder; whether a local label in `Concepticon_Gloss` is acceptable; which extra columns his map shows; gloss index, Combined queries and tiles. | Project owner | Ready | — |
| TUR-11 | Compare the ChatGPT lexical workbook with the Table 5 transcription. | Haiku via Fable | Blocked | workbook not yet received |
| TUR-02 | Registered document supplements in the augmented edition (D–E); runs on the Mac. | Opus 5.5 locally; Terra reviews | Phase 4 | TUR-01c |
| TUR-04 | Remaining backlog: match-review carryover, blind ranking evaluation, per-island summary layer. | Fable assigns later | Later | — |

Rules:

1. One packet, one branch or isolated copy, one owner. Do not start two
   implementations in the same file.
2. Only packets owned by Opus or Fable change `contracts.py` or the edition
   format.
3. Nothing is handed over uncommitted. The receipt names the commit.
4. The other model family reviews each diff before the next packet builds on it.
5. Synthetic data only in code, tests, prompts and commits. Real rows,
   proposals and review files stay in the local intake and claim folders.
