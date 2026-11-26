# Research inquiry contract v1 (`research-inquiry/1`), draft

Draft, 26 Nov 2026. Phase 1 is implemented (see §9); the owner's review is still pending. Plan: `docs/research-inquiry-platform-plan.md` in the GIS workspace.

**Owner decisions applied:**
- storage is files on the repository volume (26 Nov);
- review is by the owner only, for now (20 Nov).

**Defaults used where a decision is still open** (marked ⚑):
- the object is called "Inquiry";
- inquiries that hold unpublished material are private;
- web augmentation stores URLs and short snippets only.

## 1. Principles

1. **A generic core with domain packs.** The core knows inquiries, claims, evidence, links, checks, reviews and releases. A pack (first: `linguistics/1`) defines the record types, checks and exports of a field.
2. **Every value carries its provenance:** where it came from, how it was obtained, and its review status.
3. **Model output is a proposal.** It becomes part of the inquiry only when a person accepts it.
4. **Expert judgements are recorded, not made.** Regularity, cognacy and borrowing direction are stored as cited judgements. Checks only apply explicit rules.
5. **Releases are immutable snapshots.** The explorer, exports and shared links read releases, never live working state.

## 2. Storage layout (repository volume)

The layout follows the `knowledge_pipeline` `RunStore` pattern:
- the organisation is hashed into the path;
- writes are atomic (`write_json`: a temporary file, then `os.replace`);
- each inquiry has a `flock` lock;
- an idempotency index prevents duplicate creates.

```
<REPOSITORY_STORAGE_ROOT>/inquiries/<sha256(org)[:32]>/
  idempotency.json
  <inquiry_id>/
    .lock
    inquiry.json            # metadata, status, revision
    claims.json             # {claim_id: Claim}
    requirements.json       # {requirement_id: EvidenceRequirement}
    records.json            # {record_id: EvidenceRecord}  (split per type if > 5 MB)
    links.json              # {link_id: EvidenceLink}
    source_checks.json      # {source_check_id: SourceCheck}
    check_runs.json         # {check_run_id: CheckRun}
    proposals/<proposal_id>.json   (phase 2)
    events.jsonl            # append-only: creates, edits, reviews, accept/reject
    releases/<release_id>/snapshot.json   # immutable, with digest
    releases/latest.json    # pointer {release_id, digest}
```

**Concurrency.** `inquiry.json` holds a `revision` integer. Writes send `If-Match: <revision>` and get `409` on a mismatch. One lock per inquiry covers every write.

## 3. Identifiers

- IDs are prefixed short random strings: `inq_`, `clm_`, `req_`, `rec_`, `lnk_`, `src_`, `chk_`, `prp_` and `rel_`, followed by 12 hex characters.
- Imported or human-meaningful IDs are kept as `label` (e.g. `TM4`, `KR-T2-09`, `CF-11`). Labels are unique per inquiry and type, and the API accepts them in place of IDs.

## 4. Entities

### Inquiry
| Field | Type | Notes |
|---|---|---|
| `inquiry_id`, `label` | str | |
| `type` | `replicate` \| `question` \| `explore` | |
| `title`, `question` | str | For `replicate`, `question` says what is being rebuilt |
| `anchors` | list of `{material_id, role: anchor\|context, label}` | Library materials |
| `scope` | str | Free text, e.g. "all three plants" |
| `pack` | str | `linguistics/1` |
| `reviewers` | list of str | ⚑ owner only for now |
| `visibility` | `private` \| `link` \| `public` | ⚑ default `private` |
| `status` | `active` \| `archived` | |
| `revision`, `created_at`, `updated_at`, `created_by` | | |

### Claim
| Field | Type | Notes |
|---|---|---|
| `claim_id`, `label`, `section` | str | Sections give the explorer its order |
| `statement` | str | |
| `origin` | `{kind: paper\|hypothesis\|sub_question\|method, anchor?: Anchor}` | |
| `reasoning` | list of `R1`\|`R2`\|`R3`\|`R4`\|`method`\|`framing`\|`synthesis`\|`hypothesis`\|`open` | R1–R4 as in the pilot |
| `depends_on` | list of claim ids | Must not form a cycle |
| `competes_with` | list of claim ids | For `question` inquiries (rival hypotheses) |
| `evidence_summary`, `cited_sources` | str | As stated in the paper |
| `review` | Review | |

### EvidenceRequirement
`{requirement_id, claim_id, description, record_types[], status: missing|proposed|gathered|verified|reviewed, notes}`

### EvidenceRecord
| Field | Type | Notes |
|---|---|---|
| `record_id`, `label`, `type` | str | `type` comes from the pack (§5) |
| `fields` | object | Validated against the pack's schema for `type` |
| `provenance` | Provenance | Required |
| `review` | Review | |

**Provenance**

```
{ anchor: {material_id, document_label, page, locator},            # locator e.g. "Table 5 row 17", "slide 21"
  cited_source: str | null,                                         # e.g. "Quackenbush 1968"
  method: as_printed | text_layer_match | read_from_image | model_proposal | source_checked | manual,
  verification: {status: matched | mismatch | not_checked | read_by_eye, detail} }
```

### EvidenceLink
`{link_id, claim_id, record_id | check_run_id | requirement_id, role: data|key_example|premise|caveat|counterpoint|figure|check|route|shift, note, review}`

### Check definition (in the pack) and CheckRun (in the inquiry)
- **Definition:** `{check_id, version, title, params_schema, inputs: {record_types, selector}}`. It is a pure function from records and parameters to a result.
- **Run:** `{check_run_id, claim_id, check_id, version, params, inputs_digest, result, reading, caveats[], ran_at, code_version, stale}`.
  - `stale` becomes true when any input record changes after the run.
  - `reading` is plain language and states only what the data shows.

### SourceCheck
`{source_check_id, record_id, source: {kind: cited_reference|database|web, name, url, accessed_at}, found_value, verdict: supports|differs|not_found|not_checked, snippet (≤ 300 chars) ⚑, review}`

### Proposal (model output)
`{proposal_id, step: claims|evidence_plan|transcribe|figures|gazetteer|link|augment, model, worker_job_id, items[], created_at, status: open|accepted|rejected|partly_accepted}`. Accepting an item creates the real entity, with `provenance.method = model_proposal` and the review status set to `draft`.

### Review (embedded) and events
- **Review:** `{status: draft|owner_reviewed|author_confirmed|rejected, by, at, note}`.
- **Allowed transitions:**
  - `draft → owner_reviewed | rejected`;
  - `owner_reviewed → author_confirmed | draft`;
  - any status → `rejected`, with a note.
- **Events:** every change appends `{at, actor, action, target, before_digest, after_digest, note}` to `events.jsonl`.

### Release
`{release_id, created_at, created_by, include_drafts: bool, digest, counts}` plus `snapshot.json`.
- `snapshot.json` is the explorer view.
- Its schema is `findings_bundle` v2: today's `public/findings/findings_bundle.json` (v1) plus `review` on every item, `inquiry` metadata and `requirements`.
- The pilot releases use `include_drafts: true`, and every item shows its status.

## 5. Domain pack `linguistics/1`

**Record types.** Each type lists its required fields (`*`) and optional ones; field names follow the transcriptions already made.

| Type | Fields |
|---|---|
| `form` | `language_label*`, `language_ref`, `value_printed*`, `form*`, `gloss`, `concept`, `group` (set or etymon), `etymon_status`, `formation`, `source_printed`, `page` |
| `reconstruction` | `protolanguage*`, `form*`, `meaning`, `status` (reconstruction\|proposed_earlier\|innovation\|borrowed\|no_form), `correspondence_columns`, `source_printed` |
| `correspondence` | `proto_segment*`, `reflex*`, `languages[]`, `status` (regular\|irregular), `basis` |
| `cognate_set` | `set_label*`, `description`, `etymon` |
| `language_ref` | `label*`, `glottocode`, `iso`, `lat`, `lon`, `point_type`, `identification_status`, `region`, `area`, `group`. The gazetteer is resolved from the reference tables |
| `fact` | `kind` (premise\|cited_judgement), `statement*`, `cited_sources` |
| `route` | `item*`, `from*`, `to[]`, `kind`, `basis` |
| `meaning_change` | `from_item`, `from_sense*`, `to_item`, `to_sense*`, `places`, `kind` |
| `map_label` | `label*`, `figure`, `approx_area`, `count`, `judgement` |
| `discrepancy` | `item*`, `value_a*`, `where_a`, `value_b*`, `where_b`, `note` |
| `figure` | `caption*`, `shows`, `rebuild_from`, `rebuild_status` |

**Checks (v1).** These are generalised from the pilot's 33 checks:

| Check | What it does |
|---|---|
| `distribution_by_attribute` | Counts places by island type, region or area |
| `presence_by_group` | Finds gaps by subgroup |
| `distance_from_place` | Measures how far forms spread from a centre |
| `cooccurrence` | Lists places that have both set X and set Y |
| `concept_split` | Counts sense classes per set |
| `correspondence_rules` | Applies the stated rules to forms and flags deviations |
| `columns_fit` | Tests a reconstruction against its correspondence columns |
| `pattern_fit` | Tests forms against a pattern, e.g. `(k\|ʔ)ape` |
| `gloss_by_source` | Shows how glosses depend on the source |
| `final_segment_direction` | The borrowing-direction heuristic, with the stated premises |
| `version_discrepancy` | Lists differences between two versions of the same work |
| `label_coverage` | Counts how many map labels are transcribed |

**Exports:**
- CLDF Wordlist (FormTable, LanguageTable, CognateTable, BorrowingTable) for Phan's catalog;
- GeoJSON;
- the explorer snapshot.

## 6. API (`/api/v1/inquiries`)

**Access.** Reads need nothing for `public` inquiries. For `private` and `link` inquiries they need the admin token, or `?key=` with the link key. Every write needs `X-Workbench-Admin-Token`; this is the existing owner-only pattern, used until the site has accounts. Send calls one at a time: the hosted backend stalls under parallel requests.

| Method and path | Purpose |
|---|---|
| `GET /` · `POST /` | List inquiries; create one (`Idempotency-Key` supported) |
| `GET /{id}` · `PATCH /{id}` | Read or update metadata (`If-Match`) |
| `GET/POST /{id}/claims` · `PATCH/DELETE /{id}/claims/{cid}` | Claims |
| `GET/POST /{id}/requirements` · `PATCH /{id}/requirements/{rid}` | Evidence plan |
| `GET/POST /{id}/records` · `PATCH /{id}/records/{rid}` | Evidence records (`?type=`, `?claim=`) |
| `GET/POST /{id}/links` · `DELETE /{id}/links/{lid}` | Links |
| `POST /{id}/checks` · `GET /{id}/checks/{run}` | Run a check for a claim; read a result |
| `POST /{id}/checks/rerun-stale` | Re-run every stale check |
| `GET/POST /{id}/source-checks` | Source checks |
| `POST /{id}/review` | Batch review: `[{target, status, note}]` |
| `POST /{id}/assist/{step}` | Queue a model step on the GPU worker; returns the job and the proposal id |
| `GET /{id}/proposals` · `POST /{id}/proposals/{pid}/decide` | Accept or reject proposal items |
| `POST /{id}/releases` · `GET /{id}/releases/latest/view` | Make a release; read the explorer snapshot (served with an ETag and cached) |
| `GET /{id}/exports/{format}` | `cldf.zip`, `geojson`, `report.md` |
| `GET /{id}/gaps` | Missing requirements, failed or stale checks, unresolved discrepancies, open claims |
| `POST /import` | Import a package directory or archive (the turmeric migration) |

## 7. Turmeric migration (Inquiry #1), with parity criteria

- **Importer source:** `docs/turmeric/findings/findings_bundle.json`, exported from the package in this repo. The package includes the 16 Nov Table 5 dataset in `table5_dataset/`.
- **Parity, checked by a test:**
  - 33 claims, 31 of them with evidence;
  - 795 evidence links: the package's 1,098 link rows minus 303 place rows (places are reached through their forms);
  - 479 distinct evidence records, plus 160 places stored as `language_ref` records;
  - 33 check runs, whose readings equal `checks_{tm,ku,al,cy}.json`;
  - the 160 places resolved;
  - the release snapshot renders in the explorer, with the same content as the live Findings page (`c43fd18`).
- **Statuses:** every imported item starts as `draft`. The register's `draft_awaiting_review` maps to `draft`.

## 8. Not in v1

- user accounts;
- the `explore` type's sub-question generation;
- the tree, meaning-change graph and route-arrow visuals;
- database storage;
- the archaeology pack;
- live collaboration.

## 9. Phase 1 as built (26 Nov 2026)

- **Code:**
  - `app/inquiry/`: `models.py`, `store.py`, `packs.py`, `release.py`, `importer.py`, and `__main__.py` (the CLI: `import`, `release`, `list`);
  - `app/api/inquiries.py`, mounted in `main.py`.
- **Store root:** `INQUIRY_STORAGE_ROOT`, defaulting to `<REPOSITORY_STORAGE_ROOT>/inquiries`.
- **Built routes:**
  - `GET /packs`;
  - `GET`/`POST /`, and `GET`/`PATCH /{ref}`;
  - `GET` lists of `claims`, `records`, `links`, `check-runs`, `requirements` and `source-checks`, with `?type=` and `?claim=` filters;
  - `POST`/`PATCH` claims and records, `POST` and `DELETE` links, `POST` requirements;
  - `POST /review`, `POST /releases`, `GET /releases/{id|latest}/view` (ETag, `no-cache`);
  - `GET /gaps`, and `GET /events` (owner only).
- **Not built yet (phase 2):** running checks, source checks, the assist and proposal routes, exports, and `POST /import` over HTTP (use the CLI).
- **Pack validation:** `reconstruction` requires only `form`, because some cited forms (e.g. *tamu) name no proto-language.
- **Tests:**
  - `test_inquiry_store.py` (6 tests);
  - `test_inquiry_import_parity.py` (6 tests): the release reproduces the package bundle exactly, and the committed bundle equals a fresh export;
  - `test_inquiry_api.py` (5 tests).
  - The full suite: 669 tests pass.
- **Frontend:** the Findings view reads `/inquiries/turmeric-findings/releases/latest/view`, always revalidating. It falls back to the static bundle and says which one it shows. The review status chip comes from the release.

## 10. Phase 2, first part (26 Nov 2026)

- **Check library** (`app/inquiry/checks.py`, `runs.py`):
  - the checks are `count_by`, `crosstab`, `cooccurrence`, `distance_from_place`, `pattern_fit` (one pattern, or one per group for stated correspondences), `missing_values` and `label_coverage`;
  - they run over the records linked to a claim with the roles data, key_example or counterpoint;
  - caveats about the inputs are added automatically (read from images, not checked against the text, still drafts);
  - a run records its `input_ids` and `inputs_digest`. Changing an input record's fields or provenance marks the run `stale`, and the release adds an "Out of date" caveat;
  - imported runs (no `input_ids`) cannot be re-run.
- **New routes:** `GET /check-catalog`, `POST /{ref}/checks`, `POST /{ref}/check-runs/{run}/rerun` and `PATCH /{ref}/requirements/{id}`.
- **Release v2:** evidence items now also carry `provenance`, so the explorer can show document, page and cited source for records made in the app.
- **Tests** (`test_inquiry_checks.py`, 7 tests): the generic checks reproduce pilot results computed by hand:
  - `cooccurrence` gives CHK-TM4c (6 places with both B and C, 5 with C only);
  - `distance_from_place` gives CHK-TM4a (518 km and 2,169 km from Chuuk);
  - `pattern_fit` with `(k|ʔ)ape` finds exactly the borrowed AL3 forms.
- **Frontend:**
  - an **Inquiries** tab (first in the navigation) with Home, owner sign-in (token kept for the tab only), Start an inquiry (type, question, Library anchors, scope and sharing);
  - an inquiry workspace with seven steps: question and anchors; claims; evidence plan; gather; link and check; review; present (gaps, release, explorer);
  - the explorer (renamed from Findings) opens any inquiry with `?view=findings&inquiry=<label>`.
- **Still to do (at the time):** database adapters with the source-check queue and the consistency scan (done in §11), and assisted steps (phase 3).

## 11. Phase 2, second part: one source-check path and the consistency scan (26 Nov 2026)

Following the revised order in the platform plan, one database path is complete before more adapters are added.

- **Path:** query → candidates → proposed comparison → saved source check (draft) → review.
  - `app/inquiry/sources.py` holds the ACD adapter: the Austronesian Comparative Dictionary, read through the CLLD DataTables JSON at acd.clld.org, licence CC BY 4.0.
  - It checks `reconstruction` records by form (a substring search on the bare shortest variant, e.g. `*(y)aŋo` → `aŋo`) and by a one-word meaning.
  - A form hit is kept only when the form is the same or the meaning also matched.
  - The comparison states the form (same, same apart from accent marks, or different), the level (proto-language names are mapped from ACD abbreviations) and the meaning (to flag homonyms such as *biRaq₂ 'semen'). It proposes a verdict; the researcher chooses the saved verdict.
  - Fetching uses one pause per host, respects robots.txt, and caches answers for 7 days under `<inquiry root>/_source_cache/` with the URL and the fetch date. Only snippets of up to 300 characters are kept.
  - A source check never edits its record, so it never resets the record's review.
- **SourceCheck as stored:**
  - identity: `label` (`SC-<record>-<n>`), `record_id`, `record_label`, `record_type`, `method` (database_lookup or manual), `adapter`;
  - the source: `source {kind, name, url, accessed_at, license}`, `query`, `requests[] {url, fetched_at, from_cache, matches}`;
  - the result: `found_value`, `found`, `comparison`, `proposed_verdict`, `verdict`, `detail`, `snippet`, `note`, `review`.
  - For a database check the server repeats the cached lookup, so the URL, date and found value come from the database, not the browser.
  - A manual check (a cited reference, or the database is down) needs `source` and `verdict`.
- **Consistency scan** (`app/inquiry/scan.py`), read-only:
  - It pairs records of one type from document A and document B, using `provenance.anchor.document_label`. A first word such as `K2010` selects the whole paper.
  - It pairs them by one or two key fields and lists values that differ, plus keys found in only one document.
  - The researcher records the real ones as `discrepancy` records (normal `POST /records`, draft).
- **New routes:**
  - `GET /source-adapters`;
  - `GET /{ref}/source-checks/queue` (the records an adapter can check, unchecked first);
  - `POST /{ref}/source-checks/lookup` (owner only; saves nothing; a 503 says to record by hand);
  - `POST /{ref}/source-checks` (owner only);
  - `GET /{ref}/consistency-scan/options`, `POST /{ref}/consistency-scan`.
  - `/gaps` adds `source_checks_by_verdict`, `source_checks_to_review` and `records_awaiting_source_check`.
  - Source checks are reviewed through `POST /{ref}/review`, using the collection `source_checks`.
- **Frontend:** Gather has three tabs: Records, Check against databases, Compare versions. Review lists source checks with their verdict.
- **Not yet:** source checks are not in releases or the explorer, because `release.py` has uncommitted Codex edits. POLLEX, ABVD and Glottolog adapters follow the same pattern.
- **Tests:** `test_inquiry_sources.py` has 12 tests; no network is used, and the fake answers follow the live ACD format.
