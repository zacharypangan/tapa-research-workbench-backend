# K2010 Figures 12–16 against Table 5 (TUR-13)

30 Nov 2026, Claude Code. Draft awaiting the owner's review; nothing here is accepted.

**Question.** Do the five set maps in Kikusawa (2010), pp. 15–17, show the same places as the Table 5 rows of each set? This was the acceptance test of the 16 Nov milestone ("the five set maps match the study's figures island by island; differences listed"), and it had not been run.

**Method** (`compare_set_figures.py`, no model):
- The five figure images are read from the K2010 PDF; their sha256 is stored per row.
- The shared map frame is georeferenced from eight island dots: rms 2.55 px, about 0.3°.
- Each circle's centre and legend colour were read from the enlarged figure (`set_figure_circles.csv`, 36 circles) and cross-checked against a Hough vote on the coloured pixels (`--detect`).
- Each set's places are paired one-to-one with that figure's circles by minimum total distance. Pairs within 8 px (about 0.9°) are matches; pairs within 24 px are "displaced".
- The figures are 431 × 204 px, so the readings carry that limit. A person should look at the overlays (made locally with `--overlay`; not committed, because they reproduce the unpublished figures).

## Result

| Figure | Set | Table 5 places in the drawn area | Circles | Outcome |
| --- | --- | --- | --- | --- |
| 12 | A | 6 | 6 | All six match. The Woleai-area circle sits at Woleai, while Table 5 has Ifaluk (FC-04, low weight). |
| 13 | B | 6 | 6 | Five match. **Satawal is not circled.** The Puluwat group has one circle more than Table 5 has places there (FC-01). |
| 14 | C | 11 | 11 | All eleven match. Murilo and Nama are drawn east of Chuuk (FC-06). |
| 15 | D | 5 | 5 | All five match; Mariana Is. is drawn on Guam. 10 places lie outside the drawn area (FC-07). |
| 16 | E | 7 positions (8 rows) | 9 | Six positions match. **Pohnpei and Mokil are circled with no Set E row** (FC-02). A circle at Fais has no row, and Faraulep has no circle (FC-03). 7 places lie outside the drawn area. |

**Island types.** The legend has two classes, volcanic island and atoll. It draws Fais and Tobi as atolls; the dataset says raised coral. Sonsorol and Nama, unknown in the dataset, are drawn as atolls. Palau is volcanic, where the dataset says mixed. TM4's argument depends on this premise (FC-05).

## For the author

1. **FC-02:** Does Fig. 16 mean to show Pohnpei and Mokil in Set E? If so, which forms? This connects with the open question of which source gives Pohnpei *ong* its powdered-dye sense.
2. **FC-01:** Should Satawal *jafan* be circled in Fig. 13, and which island is the fourth circle in the Puluwat group?
3. **FC-03:** Is the circle by Ulithi in Fig. 16 meant for Faraulep *rang*?

Files: `differences.csv` (FC-01 to FC-07), `set_figures_comparison.csv` (one row per figure and place or circle), `set_figure_circles.csv` (the readings), `compare_set_figures.py`. `figures.csv` is unchanged, because it feeds the published bundle; its rebuild statuses for F12–F16 remain as they were.

## The sawei outline (CF-08)

Figs. 13 and 14 draw a dotted outline for the area of the sawei exchange network. Until now it was not digitised, which kept both figures at "partial" in `figures.csv`. `digitise_sawei_extent.py` isolates the outline by differencing against Fig. 12, which has the same base map. It fits an ellipse, then converts the ellipse to longitude and latitude with the same georeference. The result is in `sawei_extent.geojson`.

- **Fig. 13:** 787 of 792 outline pixels used; mean residual 3% of the radius. The outline spans about 137.5°E–152.8°E and 6.0°N–12.7°N, from west of Yap to east of Chuuk, with its northern edge near Guam.
- **Fig. 14:** the same outline, but only 105 pixels survive once the denser circles are removed. The two fits differ by at most 1.7°. Use Fig. 13's polygon; Fig. 14's is a check.

The polygon is the outline as drawn, not a surveyed boundary.

## Figure data added (same session)

These were the remaining "needs_data" items in `figures.csv`. All are draft, read by Claude from the figures, and await the owner's check.

| Figure | Was | Now | File |
| --- | --- | --- | --- |
| K2010-F1, family tree (p. 2) | needs_data | encoded as drawn: 20 nodes, with edge styles. The dotted, grey "(Western Malayo–Polynesian)" is kept as drawn; Chamorro hangs on an arrow. "South H West New Guinea" is printed so. The root has one unlabelled branch and Oceanic two unlabelled daughters | `k2010/fig1_tree.csv` |
| K2010-F2, migration routes (p. 3) | needs_data | 18 routes, using the legend's evidence classes (red: linguistic; yellow: linguistic and archaeological; dashed: no clear route), and 6 dated areas. The 2500–2000 BC outline seems to enclose the Marianas: confirm | `k2010/fig2_routes.csv` |
| K2010-F11, settlement routes (p. 12) | needs_data | the four red settlement arrows the text names ("at least four"), the two blue arrows of spread within Micronesia, and the grey dispersal chain for context | `k2010/fig11_routes.csv` |
| K2010-F13/F14, sawei outline | partial | digitised (see above) | `figure_checks/sawei_extent.geojson` |
| K2009s-S03/S05, *biRaq reflexes | needs_data ("read the map") | **The slides are a four-column list, not a map.** The 48 items are matched to K2010 Table 1 and to the ACD entry for PAN *biRaq: 21 named, 22 ambiguous (the same spelling appears more than once, e.g. five *birah*), 1 named from the ACD's note (Woleaian *file*), 4 with no candidate (*vilava*, *vilaga*, *fine*, *filee*) | `k2010/slide3_reflex_alignment.csv`, `k2010/align_slide3_reflexes.py` |

**Found along the way: K2010 Table 1 against the ACD** (`k2010/k2010_t1_vs_acd.csv`). 22 of 26 *biRaq rows give the same form as the ACD.
- **T1-17 "Roti *wiraʔ*":** the ACD has *wiraʔ* under **Rembong** (Flores) and gives Rotinese *fia*. The slide's third column follows the ACD's order for these languages: *wia* (Bimanese), *wiraʔ* (Rembong), *fia* (Tetun), *fia* (Rotinese), *bire* (Yamdena), *vira* (Fordata), *hila* (Asilulu), *fiha* (Buruese). This suggests the label "Roti" is a slip. It also explains why "Roti is unresolved in the coordinate workbook" (AL caveat). **Ask the author.**
- **Malagasy:** *viha* is in the ACD's note, not among the cognates. *vihana* is not in the entry.
- **Tongan (*via*):** a borrowing in K2010 Table 3, so it is not in the cognate list.

The ACD page was read once on 30 Nov 2026 (https://acd.clld.org/cognatesets/25504, CC BY 4.0).

**Proposed `figures.csv` updates, for when the bundle is next rebuilt:**
- F1, F2 and F11: `data_ready (as drawn; needs the owner's check)`.
- F13 and F14: `data_ready (sawei outline approximate)`.
- K2009s-S03: `data_ready (list, not map; 26 of 48 still ambiguous or unnamed)`.

The file is unchanged here because it feeds the published findings bundle.
