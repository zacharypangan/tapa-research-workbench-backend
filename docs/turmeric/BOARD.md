# Turmeric pilot board

Maintained by Fable. One row per packet. Before writing, claim the packet with
a plain `mkdir tmp/turmeric-coordination/claims/<packet>` at the workspace root
and write `receipt.md` there (template in
`SampleReports/turmeric_source_intake_2026-11-10/COORDINATION.md`).
Base branch: `turmeric-pilot`. Contract: [CONTRACT-v2.md](CONTRACT-v2.md).

Last updated: 2026-11-11 JST.

| Packet | Task | Owner | Status | Depends on | Files owned |
| --- | --- | --- | --- | --- | --- |
| TUR-00 | Dedicated instance: backend and frontend worktrees on `turmeric-pilot`, turmeric storage root, commit the intake scripts and notes, hosted service (open access for now). | Codex · Terra with the owner | Ready | — | deployment notes only |
| TUR-01 | Review the baseline (modules A–C), the 17 hypothesis rows first. | Fable with the study lead | Waiting | TUR-05, TUR-08 | none (review data) |
| TUR-02 | Registered document supplements in the augmented edition (D–E). | Opus 5.5; Terra reviews | Ready once the full test run passes | TUR-05 (landed) | `editions.py`, `augmentation.py`, tests |
| TUR-03a | Read-only audit of panel against backend contract (`TERRA-START.md`). | Codex · Terra | Ready | — | none |
| TUR-03 | Panel matches contract v2: distribution, by-set report, semantic fallback reason, trade roles, verification status. | Codex · Terra | Waiting | TUR-05, TUR-06, TUR-03a | frontend pilot files |
| TUR-05 | Contract v2: sets, cited references, verification, places, coverage, reconstructions. | Opus 5.5 via Fable | Committed; needs the full test run on the Mac and Terra's review | — | `__init__.py`, `contracts.py`, `editions.py`, `gis.py`, `test_turmeric_contracts.py` |
| TUR-06 | Analysis by set, verification, island type, absence basis (method `/3`). | Opus 5.5 via Fable | Committed; needs the full test run on the Mac and Terra's review | — | `inference.py`, `test_turmeric_analysis.py` |
| TUR-R1 | Run the full pilot suite in the backend `.venv` and review commit `c2bcd54` against the contract (card in `cards/`). | Codex · Terra | Ready | TUR-05, TUR-06 | none (review) |
| TUR-07 | Catalog export for Phan's app: CLDF Wordlist tables and parquet from an approved edition; local load test in the legacy catalog. | Sonnet builds; Terra verifies on the Mac | Waiting | TUR-05 | new `export.py`, script, tests |
| TUR-08 | Reviewed-table column mapping (with a SET column) to proposed claims, and a pre-filled edition draft. | Sonnet 5.5 | Waiting | TUR-05 | `ingest.py`, new draft module, tests |
| TUR-09 | Register B01–B47 in Sources; fetch the 20 linked texts; record access status. | Codex · Terra | Ready | TUR-00 | none (data) |
| TUR-10 | Request list for the study lead: no-link references ranked by dependent rows. | Fable | Ready | — | none (document) |
| TUR-11 | Compare the ChatGPT lexical workbook with the Table 5 transcription. | Haiku via Fable | Blocked | workbook not yet received | none (report) |
| TUR-12 | Import the coordinates workbook as place proposals (`match_status: proposed`). | Sonnet 5.5 | Waiting | TUR-05 | new import script, tests |
| TUR-13 | Compare the five set maps with the study's figures; list differences. | Codex · Terra; Fable reviews | Waiting | TUR-01, TUR-07 | none (report) |
| TUR-04 | Remaining backlog: match-review carryover, blind ranking evaluation, per-island summary layer. | Fable assigns later | Later | TUR-01–03 | — |

Rules:

1. One packet, one branch or isolated copy, one owner. Do not start two
   implementations in the same file.
2. Only TUR-05-style packets owned by Opus or Fable change `contracts.py` or
   the edition format.
3. Nothing is handed over uncommitted. The receipt names the commit.
4. The other model family reviews each diff before the next packet builds on it.
5. Synthetic data only in code, tests, prompts and commits.
