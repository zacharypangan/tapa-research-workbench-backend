# Findings package (turmeric pilot, findings-first strategy)

Moved here from the GIS workspace (`docs/turmeric-findings/`) on 26 Nov 2026; this copy is canonical. The plans are in the GIS workspace: `docs/turmeric-findings-replication-plan.md` and `docs/research-inquiry-platform-plan.md`. This package is imported into the platform as Inquiry #1 by `app/inquiry/importer.py`. Every record here is `draft_awaiting_review` until the owner reviews it.

## Hand-made tables

| File | What |
|---|---|
| `findings_register.csv` | 33 findings from K2010, K2009s and KR2007 |
| `context_facts.csv` | Non-linguistic premises and cited judgements (CF-01 to CF-45) |
| `figures.csv` | Figures to rebuild (and new visuals marked "derived"), with the data each one needs |
| `routes.csv` | Borrowing, spread, replacement and migration routes (arrows on maps) |
| `semantic_shifts.csv` | Changes in meaning (including KR2007 Fig. 1) |
| `kr2007/forms.csv` | KR2007 transcription: Tables 2–5, example (3), and forms cited in the text and footnotes (136 rows; the printed value is kept beside a split `Form`) |
| `kr2007/protoforms.csv` | KR2007 examples (1), (2), (4), (5), \*temu / \*tamu, and the authors' own PEF \*kúnij |
| `kr2007/correspondences.csv` | Sound correspondences stated on KR2007 p. 344 (KC-01 to KC-09) |
| `kr2007/language_groups.csv` | Subgroup or region of each label, as the paper states it |
| `k2010/forms.csv`, `k2010/protoforms.csv` | K2010 Alocasia transcription: Tables 1–4 and text forms (45 rows); Table 2 interstage forms with their correspondence columns, and PPn \*kape |
| `k2010/language_regions.csv` | Geographic area of each label (not a subgroup) |
| `k2010/slide_map_labels.csv` | Reflex labels on the slide 3 map; no language names given |
| `k2010/cy_protoforms.csv`, `k2010/cy_correspondences.csv`, `k2010/cy_map_labels.csv` | Cyrtosperma: earlier POc proposals and the three subgroup forms; slide 21's consonant lines (read from the image); Barrau's word labels from Fig. 6 (areas read by eye) |
| `k2010/discrepancies.csv` | Differences between K2010, the slides and KR2007 (citations, forms, footnotes, glyphs) |
| `reference_data/` | CSV copies of the owner's coordinate and proto-language workbooks (see its README) |

## Builders and generated files

| File | What |
|---|---|
| `findings_lib.py` | Shared helpers |
| `build_tm_links.py` | TM1–TM8, from the 16 Nov Table 5 dataset (read-only) |
| `build_al_links.py` | AL1–AL6, from `k2010/` and `reference_data/` |
| `build_cy_links.py` | CY1–CY4, from `k2010/cy_*.csv` (summary evidence only; Kikusawa 2003 is not held) |
| `build_ku_links.py` | KU1–KU13, from `kr2007/`, `reference_data/`, and the Table 5 dataset for KU11 and KU13 |
| `export_bundle.py` | Resolves all links into one JSON bundle for the Workbench Findings view (default output: the frontend worktree's `public/findings/findings_bundle.json`) |
| `evidence_links_{tm,ku,al,cy}.csv` | One row per link from a finding to its evidence |
| `checks_{tm,ku,al,cy}.json` | Checks computed from the data |
| `{tm,ku,al,cy}_evidence_report.md` | Readable summary per finding |

Rebuild from the backend repository root:

```bash
python3 -I docs/turmeric/findings/build_tm_links.py
```

```bash
python3 -I docs/turmeric/findings/build_ku_links.py
```

```bash
python3 -I docs/turmeric/findings/build_al_links.py
```

```bash
python3 -I docs/turmeric/findings/build_cy_links.py
```

Then export the bundle for the Workbench:

```bash
python3 -I docs/turmeric/findings/export_bundle.py
```

The default output is `findings_bundle.json` here. The frontend's static fallback is `public/findings/findings_bundle.json`. The bundle holds transcriptions from the unpublished K2010 manuscript, so do not deploy it to the open-access instance until Kikusawa-sensei has been told.

**Link targets (`target_dataset`):**
- `kikusawa2010turmeric`: the CLDF dataset in `table5_dataset/cldf/` (a copy of the 16 Nov catalog release dataset).
- `kr2007`: the files in `kr2007/`.
- `k2010`: the files in `k2010/`.
- `reference_data/languages_and_regions`: the N-IDs of the coordinate workbook.
- `findings`: the hand tables in this folder.
