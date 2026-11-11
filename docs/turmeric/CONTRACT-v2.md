# Turmeric pilot contract v2 (`turmeric-pilot/2`)

Owner: Fable (coordinator). Implemented by packets TUR-05 (input contract,
edition binding, GIS properties) and TUR-06 (analysis). This file is the shared
interface between the two packets: TUR-05 produces exactly the bound record
shapes below, and TUR-06 consumes exactly those shapes. Change this file first
if either side needs something different.

Use only synthetic forms, places and citations in tests, fixtures and prompts.

## Why v2

Reading the study showed what v1 cannot express:

- The hypothesis is stated per etymological set (the study's Sets A–E), not
  per sense class alone.
- Every row of the study's table is a second-hand citation of another source
  and has to be checked against it.
- The table's location column mixes islands, languages and areas, and the
  argument depends on island type (high island or atoll).
- A set is "limited" only if the sources also looked elsewhere, so absence
  needs a recorded basis.
- Reconstructed forms are scholars' proposals, not attestations.

## Compatibility rules

1. Every new input field is optional. A v1 payload validates unchanged.
2. Every v1 key in a bound record, in the analysis report and in a GIS feature
   keeps its name and meaning. v2 only adds keys.
3. `CONTRACT_VERSION` becomes `turmeric-pilot/2`; the analysis `METHOD` becomes
   `turmeric-evidence-comparison/3`. Edition IDs therefore change, and reports
   of different methods cannot be compared (existing behaviour).
4. The GIS layer list stays `attestations, cultivation, trade, archaeology`.
   The reference client and the end-to-end test depend on it.
5. The ontology in `extraction.py` and the pinned legacy pipeline files do not
   change. A staged research run must stay usable.

## Input contract (`contracts.py`)

New key types: `SetKey = ^[a-z0-9][a-z0-9_-]{0,31}$`. `LocalKey`, `Text`,
`Identifier`, `DateBounds`, `ReviewedGeometry` exist already.

`ReviewedGeometry.precision` gains `"language_point"` (a language's
representative point; never to be presented as an island).

### Registries on `EditionInput` (all default to an empty list)

| Field | Item | Fields |
| --- | --- | --- |
| `sets` (max 50) | `SetInput` | `key: SetKey`, `label: Text`, `assigned_by: Text` (who grouped the forms, for example the study and table), `note: Text \| None` |
| `references` (max 200) | `ReferenceInput` | `key: LocalKey`, `citation: Text` (as cited), `fieldwork: DateBounds \| None` (observation period, never the publication year), `note: Text \| None` |
| `places` (max 500) | `PlaceInput` | `key: LocalKey`, `name: Text`, `kind: "island" \| "island_group" \| "settlement" \| "language_area" \| "region"`, `island_type: "high_island" \| "atoll" \| "raised_coral" \| "mixed" \| "unknown"` (default `unknown`), `island_type_source: Text \| None`, `location: ReviewedGeometry \| None`, `glottocode: ^[a-z0-9]{4}[0-9]{4}$ \| None`, `geonames_id: int >= 1 \| None`, `match_status: "proposed" \| "reviewed"` (default `proposed`), `reviewed_by: Identifier \| None` |
| `coverage` (max 2000) | `CoverageInput` | `reference: LocalKey`, `place_id: LocalKey`, `sense_class: "plant" \| "processed_product"`, `status: "form_recorded" \| "asked_none_recorded" \| "not_covered" \| "unknown"`, `checked_by: Identifier`, `locator: Text \| None`, `note: Text \| None` |
| `reconstructions` (max 200) | `ReconstructionInput` | see below |

Item rules:

- Registry keys are unique within their registry.
- `PlaceInput`: `island_type != "unknown"` requires `island_type_source`;
  `match_status == "reviewed"` requires `reviewed_by`. A place `location` may
  not be a line and may not use precision `documented_route`.
- `CoverageInput` is unique on `(reference, place_id, sense_class)`.

### Record fields

`ReviewedRecord` (attestations and contexts) gains:

- `cited_references: list[LocalKey]` (default empty, max 10)
- `verification: Verification | None` with `status: "not_checked" |
  "confirmed" | "differs" | "not_found"`, `reference: LocalKey | None`,
  `checked_by: Identifier | None`, `locator: Text | None`, `note: Text | None`.
  A status other than `not_checked` requires `checked_by` and `reference`;
  `differs` also requires `note`. `reference` must be one of the record's
  `cited_references`.

`AttestationInput` gains `etymological_set: SetKey | None`.

`ReconstructionInput` (new, extends `Contract`): `evidence_id`,
`assertion_ids`, `row_slot`, `source_family`, `cited_references`,
`original_form: Identifier` (the starred form as printed), `proto_language:
Text`, `gloss: Text`, `etymological_set: SetKey | None`. It has no date,
location, place or GIS fields.

### Hypothesis

- `TensionRule` gains `etymological_set: SetKey | None`. When set, the rule
  applies only to attestations in that set.
- `Hypothesis.set_claims: list[SetClaim]` (default empty, max 20):
  `etymological_set`, `expected_sense: SenseClass`, `note: Text`.
- `Hypothesis.extent_claims: list[ExtentClaim]` (default empty, max 20):
  `narrow_set`, `wide_set` (different), `note: Text`. Reads: the narrow set
  occurs at fewer places than the wide set and inside its extent.

### Cross-reference validation on `EditionInput`

- Any `etymological_set`, `narrow_set`, `wide_set` used must be declared in
  `sets`.
- Any `cited_references` entry, `verification.reference` and
  `coverage.reference` must be declared in `references`.
- If `places` is non-empty, every `place_id`, `place_ids`,
  `origin_place_ids`, `destination_place_ids` and `coverage.place_id` must be
  declared in `places`. If `places` is empty, undeclared place keys stay
  allowed (v1 behaviour).

## Bound edition (`editions.py`)

`edition.json` gains top-level `sets`, `references`, `places`, `coverage`
(each a list of plain dicts sorted by key; coverage sorted by
`(reference, place_id, sense_class)`) and `reconstructions` (bound records
sorted by `id`). All five are part of the hashed edition core.

Every bound attestation and context additionally carries:

| Key | Value |
| --- | --- |
| `cited_references` | sorted unique list |
| `verification` | always a dict; `{"status": "not_checked", "reference": None, "checked_by": None, "locator": None, "note": None}` when not supplied |
| `date_basis` | `"record"` when the row supplied a date; `"reference_fieldwork"` when the row had no date, cites exactly one reference and that reference has `fieldwork` (the date is then copied into `date`); otherwise `None` |
| `etymological_set` | attestations only; `None` when not assigned |

A bound reconstruction carries `id` (`"reconstructions-" + digest`, built like
other record IDs), `original_form`, `proto_language`, `gloss`,
`etymological_set`, `cited_references`, `source_family`, `assertion_ids`,
`row_slot`, `evidence`. Binding uses the attestation rule: the exact form must
occur in the anchored evidence text and an accepted, anchored lexical
assertion about that `WordForm` must exist.

Augmented editions inherit the baseline's five registries. New entries may be
added. An entry whose key already exists must be identical, otherwise the
request is rejected. Inherited records are unchanged. The 500-record limit
also applies to reconstructions.

`create_edition` calls:

```python
analyze(attestations, contexts, hypothesis,
        places=places, coverage=coverage, sets=sets, reconstructions=reconstructions)
```

## GIS (`gis.py`)

- Effective geometry: the record's own `location` if present; otherwise, when
  the record names exactly one place and that place is declared with a
  `location`, the place's location. New exclusion reason
  `place_not_reviewed` when the geometry would come from a place whose
  `match_status` is not `reviewed`. `gis_cleared` is still required.
- `build_layers` gains a keyword argument `places=None` (list of place dicts).
- Feature properties gain `geometry_basis` (`"record"` or `"place"`),
  `verification_status`, `cited_references`, and for attestations
  `etymological_set`; when the record names exactly one declared place, also
  `island_type` and `place_kind`.
- Reconstructions never enter a layer.

## Analysis (`inference.py`, method `turmeric-evidence-comparison/3`)

Signature:

```python
def analyze(attestations, contexts, hypothesis=None, *,
            places=None, coverage=None, sets=None, reconstructions=None) -> dict
```

All keyword arguments accept `None` or lists of the dict shapes above. Every
key of the `/2` report stays. Additions:

**Independence.** `families(record) = record["cited_references"]` if
non-empty, else `[record["source_family"]]`. In an overlap finding,
`source_families` is the sorted union of both records' families and
`independent_sources` is true only when the two family sets are disjoint.

**Tension rules** with `etymological_set` match only attestations in that set.

**`by_set`**: one entry per declared set key plus `"unassigned"` (only when
some attestation has no set):

```text
attestation_ids, attestation_count,
sense_class_counts {sense: n},
place_ids, place_count, place_ids_by_sense {sense: [place ids]},
island_type_place_ids {island_type or "undeclared": [place ids]},
verification_counts {status: n},
cited_references [sorted union],
reconstruction_ids [ids of reconstructions in the set]
```

**`island_types`**: `{"by_sense": {sense: {island_type or "undeclared":
[place ids]}}}` over attested places.

**`verification`**: `{"counts": {status: n}, "unverified_ids": [...]}` over
attestations and contexts. `unverified_ids` lists records whose status is not
`confirmed`.

**`source_coverage`**: `{"entry_count": n, "by_status": {status: n}}`.

**`set_sense_exceptions`**: for each `set_claim`, each attestation in the set
whose `sense_class` is not the expected one:
`{etymological_set, expected_sense, attestation_id, sense_class, kind, note,
premise_ids}` with `kind = "unclear"` when the sense is `unclear`, else
`"differs"`.

**`extent_checks`**: for each `extent_claim`:

```text
narrow_set, wide_set, note,
narrow_place_ids, wide_place_ids, shared_place_ids, narrow_only_place_ids,
wide_only: [ {place_id, island_type, sense_class, other_sets_with_sense,
              coverage: [{reference, status}], absence_basis} ],
absence_basis_counts {basis: n},
holds  (true when narrow_only_place_ids is empty and the narrow set has
        fewer places than the wide set)
```

`sense_class` for a `wide_only` row is the narrow set's expected sense from
its `set_claim` if there is one, otherwise the most frequent non-`unclear`
sense among the narrow set's attestations (ties broken by the order of
`SENSE_CLASSES`), otherwise `None`. `other_sets_with_sense` lists other sets
that have an attestation of that sense at the place. `coverage` lists the
coverage entries for that place and sense. `absence_basis`, first match wins:

1. `other_term_recorded`: `other_sets_with_sense` is non-empty.
2. `asked_none_recorded`: some coverage entry has that status.
3. `not_covered`: there is at least one coverage entry and all are
   `not_covered`.
4. `unknown`.

**`reconstructions`**: `{"count": n, "by_set": {set or "unassigned": [ids]},
"by_proto_language": {name: [ids]}}`.

**`limitations`** gains one sentence when any attestation is not `confirmed`:
`"<n> of <m> attestations are not confirmed against their cited source."`

**`compare`** additionally returns `by_set`: `{set: {attestation_count_delta,
added_place_ids, removed_place_ids}}` over the union of set keys, and
`verification_counts_delta: {status: n}`.

Determinism: the report must not depend on input order; every list is sorted.

## Implementation notes (TUR-05 and TUR-06, 11 November)

Choices made where this specification was open. They are now part of the
contract.

- **Counts.** Count maps over a fixed vocabulary (sense classes, verification
  statuses, coverage statuses, absence bases) list every value, including
  zeros. Maps keyed by island type, set or proto-language list only keys that
  occur.
- **`by_set` keys** are the declared sets plus any set used by an attestation
  or reconstruction. The key `unassigned` is reserved: the contract rejects
  it wherever a set key is accepted, and `analyze` raises if it meets one
  (found in the TUR-R1 review).
- **`other_sets_with_sense`** lists every set other than the narrow one that
  has an attestation of that sense at the place, the wide set included, and
  `"unassigned"` when such an attestation has no set.
- **`holds`** is false when the narrow set has no attested place.
- **Several `set_claims` for one set:** the first in hypothesis order gives
  the expected sense for `extent_checks`. With no usable sense the row's
  `sense_class` is `None` and its basis is `unknown`.
- **Order.** `extent_checks` sorts by (narrow, wide, note);
  `set_sense_exceptions` by (set, attestation id, expected sense, note).
- **Families in overlaps.** `source_families` is the union of both records'
  families and may hold more than two entries.
  `by_sense[...].source_families` and `coverage.source_families` still use
  `source_family`.
- **A date counts as supplied** only when at least one year is set.
- **Augmented requests** are validated against their own registries first, so
  a request must repeat, identically, any set or reference its new rows use.
  After the merge the new rows are checked again against the merged
  registries, which also enforces declared places once the baseline has them.
- **Reconstructions** are inherited like the registries, keyed by `id`.
- **GIS exclusion order:** no place, no geometry, `place_not_reviewed`, not
  cleared. `island_type` and `place_kind` appear whenever the record names
  exactly one declared place, whatever the geometry came from.
- **Records sealed under contract 1** that lack the new keys read as
  `not_checked`, with no cited references and no set.

Not yet run: `create_edition` against the real store and
`test.test_turmeric_pilot`, which need FastAPI. `EditionAssemblyTests` in
`test/test_turmeric_contracts.py` walks the same steps without the store.
