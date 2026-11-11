# Micronesian turmeric pilot: execution plan

Coordinator: Fable (Claude session of the project owner). Written 2026-11-11 JST.
The owner's full plan is a Claude Doc; this file is the copy that Codex and
Claude sessions on the repository read. Assignments live in [BOARD.md](BOARD.md).
The claim and receipt protocol is the one in
`SampleReports/turmeric_source_intake_2026-11-10/COORDINATION.md` (workspace
root); this folder does not replace it.

## Goal and dates

Run the Kikusawa turmeric study through the whole Workbench workflow and show a
mapped, source-checked result at the in-person meeting on **21 December**.
First milestone, **16 November**: the Workbench redraws the study's five
distribution maps (its Figures 12–16, Sets A–E) from Table 5, and every point
opens its source row.

## Owner decisions (11 November)

- One codebase with a **dedicated turmeric instance**, not a code copy: branch
  `turmeric-pilot` in both repositories, separate worktrees, its own
  `REPOSITORY_STORAGE_ROOT`, its own hosted service.
- The hosted turmeric instance is **open access for now**, like the existing
  shared Workbench frontend.
- Fable may create this folder and run Opus 5.5 subagents on the contract and
  analysis packets (TUR-05, TUR-06).
- The GIS target is **Phan's app**, `https://spatiotemporallinguistics.vercel.app/`.
  The owner's repositories were cloned from Phan's (`upstream` remotes), so the
  data protocol is the legacy catalog in this backend. See "Phan's app" below.

Still open: whether Kikusawa and Reid (2007) data waits until after 16 November
(recommended), and the study lead's answers listed at the end.

## What the study data requires

The dataset is small: 53 attested forms in five etymological sets (6, 6, 11,
15, 15 rows) and about 10 reconstructed forms. The work is mostly source
checking.

1. **The hypothesis is per set.** One set is plant terms near one high-island
   group; another is processed-product terms across the exchange area. Most of
   those 17 rows cite a single dissertation, whose word-list appendix is the
   most important source to obtain.
2. **Every row is a second-hand citation.** Each row links to its reference
   (B01–B47 in the reference workbook) and gets a check status.
3. **The location column mixes islands, languages and areas.** One reviewed
   place list per edition; the ChatGPT-made coordinates are proposals only. A
   language point is never shown as an island.
4. **Island type is a premise** (high island, atoll, raised coral).
5. **Missing is not absent.** Record, per source, which places and meanings it
   covers.
6. **Publication years are not observation dates.** Fieldwork dates live on the
   reference.
7. **Reconstructed forms are a separate record type** and never map points.

[CONTRACT-v2.md](CONTRACT-v2.md) turns these into fields and report keys.

## Phases

| Phase | Dates | Work | Done when |
| --- | --- | --- | --- |
| 0 Instance | 11–13 Nov | Worktrees, turmeric storage, both branches committed, full test run on the Mac, hosted URL. | The study lead opens the URL and sees the three papers. All pilot tests pass. |
| 1 Sources | 11–20 Nov | Register B01–B47 with access status. Fetch the 20 linked texts. Send the study lead the no-link list ranked by dependent rows. Compare the two transcriptions of Table 5. | Every row links to a reference; every reference is in the Workbench, requested, or marked unavailable. |
| 2 Baseline and maps | 12–16 Nov | Contract v2. Table columns to proposed claims and a pre-filled edition. Hypothesis wording agreed. Edition "as printed". Catalog export loads in the map app. | The five set maps match the study's figures island by island; differences listed. |
| 3 Check rows against sources | 17–27 Nov | Per row: page, original spelling and gloss, locality, fieldwork date. Coverage per source. Island types. Edition "as verified". | All 53 rows carry a check status; the 17 hypothesis rows first. |
| 4 New evidence | 24 Nov–4 Dec | Registered PDFs enter the augmented edition (TUR-02). Work through the 16 follow-up sources. Context layers. | Augmented edition sealed; change report by set. |
| 5 Analysis and related records | 1–11 Dec | Evidence report by set, sense, island type, exchange membership. Blind pooled keyword vs semantic ranking. Study lead records the assessment. | Every finding links to its rows. |
| 6 Handoff and presentation | 7–18 Dec | Dataset published to Phan's catalog. Dry run 14 Dec. One page on what tapa collection should copy. | Phan loads the dataset; counts match; a feature traces to its citation. |

## Phan's app

Phan's backend (the `upstream` of this repository) serves a dataset catalog
from `data/parquet/<data_type>/<dataset>/`:

- `spoken_language/<dataset>/languages.parquet`, `forms.parquet`,
  `parameters.parquet`, optional `cognates.parquet` (CLDF Wordlist tables;
  `languages` needs `ID`, `Glottocode`, `Latitude`, `Longitude`; `forms` joins
  on `Language_ID` and `Parameter_ID` and is read through `Value`;
  `parameters` carries `Concepticon_Gloss`).
- `archaeology/<dataset>/archaeology.parquet` with latitude and longitude.
- Routes: `/api/v1/catalog`, `/schema`, `/data`, `/full_data` (Arrow or JSON)
  and `/tiles/...pbf`. A gloss index parquet drives the gloss filter.
- `scripts/fetch_cldf_zenodo.py` and `scripts/migrate_to_parquet.py` turn CLDF
  CSV into those parquet files.

So the handoff to Phan is a **CLDF Wordlist export of an approved edition**
(packet TUR-07): languages = reviewed places or varieties with their geometry
basis, parameters = sense classes, cognate sets = the study's sets, sources =
the references. Documented cultivation, trade and archaeology go out as an
`archaeology`-type dataset. The GeoJSON feed stays as the audit and citation
route. Because this backend has the same routes, the export can be tested
locally before Phan sees it. To confirm with Phan: how a new dataset reaches
his deployed `data/` folder, and which extra columns his map can show.

## Who does what

| Agent | Work |
| --- | --- |
| Fable | Plan, contract specification, board, integration, phase checks. |
| Opus 5.5 (Claude subagents) | Contract and analysis code where an error spreads. |
| Sonnet / Haiku (Claude subagents) | Specified work and bulk checks. |
| Codex with GPT-6.1 Terra | Scanned-source reading, reference collection, the panel, and everything that must run on the Mac (full tests, local server, deployment). |
| People | Sense class, "confirmed" status, place identity, hypothesis wording, GIS clearance. |

Cross-review is always by the other model family. Claude sessions in the cloud
cannot run the backend `.venv`; a Claude change is not done until Codex has run
the full suite on the Mac.

## Questions for the study lead

- Hypothesis wording per set, and what pattern would count against it.
- The full dissertation appendix, and paper copies of the four cited sources
  without a link (see the request list, TUR-10).
- Is there a fuller dataset behind the 2006 presentation than Table 5?
- May sense descriptions be sent to an outside embedding service?
- Who adjudicates sense class and check status?
