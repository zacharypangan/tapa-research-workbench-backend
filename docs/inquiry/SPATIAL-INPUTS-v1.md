# Sourced environment and pre-model inputs

Local implementation, 1 December 2026, under TUR-LING-REVIEW. This adds data preparation, not a model or causal estimate. It reuses existing language/place registry records and inquiry metadata, with no database migration, new package, deployment or source-accuracy claim.

## Place environment

`GET /api/v1/inquiries/{ref}/spatial` returns the inquiry revision, stable place record identities, coordinates and location notes, environment annotations, researcher-authored approximate areas and unmatched form IDs. Co-located language/place records remain distinct.

`PATCH /api/v1/inquiries/{ref}/spatial/places/{place_id}` accepts `{environment, note, by?}`. The full environment annotation has:

- `island_type`: `volcanic`, `high_island`, `atoll`, `raised_limestone`, `mixed` or `unknown`. High island is not treated as volcanic. Source classification may be uncertain; retain that qualification in the source note.
- `island_source`: citation, page/entry, HTTP(S) URL, observation/date wording as reported, and source/uncertainty note. A known type needs a citation or URL.
- `elevation_m`: a finite number or null. Zero is valid. A value needs its separate `elevation_source`, `elevation_datum` and `elevation_scope`; an island maximum is not a collection-site exposure.
- `elevation_source`: the same source fields as the island source; these may come from different evidence.
- `note`: qualifications applying to the annotation.

Fields are stored under `fields.environment` on the existing language-ref record; previous annotations and attributed revision reasons are retained in a bounded readable history. Existing name and coordinate fields are preserved. A revision reopens the record review. No values are filled from plant names or geographic guesses. Unrecorded environment stays unknown.

`PUT /api/v1/inquiries/{ref}/spatial/areas` accepts `{areas, note, by?}`. Each area retains an ID, label, latitude/longitude, radius in kilometres, inspectable basis, optional group and uncertainty. These are researcher-drawn approximate envelopes, not inferred species ranges, language boundaries or migration events. The current areas and twenty previous versions are held in inquiry metadata.

The read and write routes use existing inquiry access and revision checks. Source URLs are validated as HTTP(S); coordinates and radii are bounded, and all source/annotation strings are bounded.

## Model-input table

`GET /api/v1/inquiries/{ref}/spatial/model-table?basis=primary|all_working|paper` returns rows and a manifest. `GET .../spatial/export?basis=...` downloads a ZIP with `place-set-inputs.csv` and `manifest.json`. The three explicit scenarios are:

- `primary`: primary provisional working assignments only.
- `all_working`: primary plus alternative assignments, with membership roles preserved. Alternative placements are not additional independent observations.
- `paper`: the original source classification, kept separate from analyst assignments.

A row has a stable place/lect identity and one set, coordinates/location precision, island type and elevation with their sources, input record identities, printed forms, glosses, interpreted senses, coverage notes, review statuses and dataset revision. Source labels are deduplicated but do not establish independence. Reviewed source-family IDs and unassigned-source record IDs remain available for later dependence-aware model design; singleton source units remain distinct from reviewed derivation groups. The manifest explains these clusters without treating them as independent samples. An unassigned form has an explicit empty set and `group_assigned: false`.

Only an explicitly attested record produces `attestation_status: observed`. An explicit negative record produces `documented_absence` only when all selected coverage for that cell says documented absence; mixed observations retain a conflict flag and the original coverage statuses. `not_elicited`, `not_searched`, `source_unavailable`, `no_equivalent_elicited` and `unclear` remain distinct. A cell with no selected records is `unobserved`, with `coverage_statuses: ["not_recorded"]`; it does not imply absence or that anyone searched.

Place matching uses exact registry identity/label/name and preserves ambiguities rather than guessing from nearby coordinates. Unmatched and ambiguous record IDs are included in the manifest. The manifest also states the denominator (registry places, input form records and exported rows), grouping scenario, elevation caveats and model status. It does not supply an estimand, adjustment set, phylogeny, causal effect, sampling weights or independence assumption. Those remain choices to settle with Phan and the linguistic researcher before modelling.

## Validation

`python -m unittest test.test_inquiry_spatial` passes 13 tests: source requirements, zero coordinates/elevation, high-island distinction, missing versus absent/unelicited coverage, polysemy and alternative scenarios, duplicated citations and reviewed source families, unresolved/ambiguous places, ZIP manifest/revision, authored approximate areas, owner/If-Match guards and a real imported turmeric-package resolution check (160 distinct registry places).
