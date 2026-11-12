# TUR-01 — Baseline review in three steps

The real baseline run is `5bc92f7f…` in the dedicated local instance. Real
rows, proposals and review files stay local; only counts go into receipts.

## TUR-01a — Transcription gate (needs the owner's go)
Purpose: get the 53 printed rows into an accepted graph without any
interpretation. The proposals copy printed cells only (form variants, gloss,
place label); they assign no sense class, language, island or date.

1. Submit the verified proposals in
   `tmp/turmeric-coordination/claims/TUR-08a/local-proposals-verified/`
   through the normal annotation route. Decide with Fable how the nine PDF
   batches are closed: they need no claims for the "as printed" baseline.
2. In graph review, accept a claim only when its quote is the printed row and
   the form, gloss and place label are exactly as printed. This is a
   transcription check, not a research judgment; the rows were already
   compared with the hash-checked transcription.
3. One printed row gives two readings in one gloss cell. Annotate it by hand
   as two senses so that the draft yields two rows.
4. Release with `allow_pending: false`. Record the graph hash.

## TUR-01b — Judgment review (study lead)
1. `GET …/turmeric/v1/draft.csv` gives one row per printed form and sense,
   with the printed set and printed source already copied.
2. Fable merges the suggestions from
   `SampleReports/turmeric_source_intake_2026-11-10/table5-review-prefill.csv`
   into empty judgment cells: a suggested sense class from the printed gloss,
   a proposed place key and proposed reference keys. They are suggestions and
   are marked as such; the study lead confirms or changes each one.
3. Review order: the 17 rows of the two sets the hypothesis compares, each
   against the dissertation's Appendix 1 (in the Workbench, from PDF p. 119):
   check status, page, and any difference in spelling, gloss or locality.
   Then the other three sets.
4. Places: confirm identity and kind for each proposed place and give its
   island type with a source. A language representative point keeps precision
   `language_point` and is not cleared as an island location.

## TUR-01c — "As printed" edition and first maps
1. Registries from `edition-registries-proposal.json` (sets, references) plus
   the reviewed places. Hypothesis wording and claims as agreed with the
   study lead; without them the edition is registered with no hypothesis.
2. `POST …/draft/apply`, then `POST …/editions`. Not synthetic.
3. Export with `scripts/export_turmeric_catalog.py --parquet`, load in the
   local catalog, then TUR-13.

Done when the edition is sealed, its analysis shows the five sets, and the
export loads with the same counts as the GeoJSON attestation layer.
