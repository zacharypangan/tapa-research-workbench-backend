# Micronesian turmeric pilot runbook

The pilot asks whether terms for the living plant and for processed turmeric
have different geographic distributions. Workbench keeps attestations, web
captures, linguistic judgments, and GIS layers traceable to the reviewed
evidence. An unresolved result is valid. Use the synthetic fixture for software
replay. The supplied starting documents, Table 5 transcription, and curated
augmentation candidates are private operator inputs kept outside this
repository. The underlying source dataset and specialist review are still
pending.

## Code map and data flow

The pilot package is `app/repository/turmeric_pilot`. It uses the existing
[research-run API and scheduler](../app/repository/knowledge_pipeline/README.md)
for source snapshots, evidence, annotation, graph review, and collection.
It adds no database or provider. The legacy pipeline's pinned files are not
changed. The browser entry is the Micronesian turmeric profile in Knowledge
workspace. Its pilot panel reads editions, ranks related records, records
reviews, and exposes GIS feed links.

| Module | File | Input → output |
| --- | --- | --- |
| A. Ingest | `ingest.py` | Reviewed CSV and original file → exact row units, source manifest, and preserved transcription. Existing Sources handles regular documents. |
| B. Extract | `extraction.py` | Pinned source units → source-local forms, senses, referents, observations, and explicit relations through existing manual or atomic extraction. |
| C. Connect | `connection.py` | Reviewed sense descriptions → separate keyword and optional embedding rankings plus reviewed hit counts. The original graph is untouched. |
| D. Augment | `augmentation.py` | Frozen baseline and approved seed URLs → separate child run, capture audit, and newly reviewed web evidence. |
| E. Analyze | `inference.py` | Specialist attestations and context → coverage, linked observations and baseline/augmentation differences. Researchers record the hypothesis decision. |
| F. GIS | `gis.py` | Reviewed, cleared records and geometry → immutable GeoJSON layers and checksummed manifest. |

`contracts.py` defines the specialist inputs; `editions.py` checks them against
an accepted graph release and seals the edition. A graph inclusion decision
does not approve the research reading, identify a place, or clear a record for
GIS. Pair reviews and hypothesis assessments are appended separately and do
not modify an edition or the underlying graph.

## Local intake of the supplied starting documents

From the backend worktree, use a Python environment with the backend dependencies
installed and supply absolute paths to the private inputs and a new, isolated
storage directory. The PDF directory must contain exactly one PDF for each
filename prefix `1a `, `1b `, and `2 `. The storage directory must not exist.
Replace each placeholder with an absolute path; no documents are needed inside
the repository. The scripts perform the intake and write to that storage.

```sh
cd /absolute/path/to/stling_backend
PYTHONPATH="$PWD" /absolute/path/to/python scripts/turmeric_intake/stage_baseline.py \
  /absolute/path/to/pdf-directory /absolute/path/to/new-storage \
  --table5-review /absolute/path/to/table5-review.csv
PYTHONPATH="$PWD" /absolute/path/to/python scripts/turmeric_intake/stage_leads.py \
  /absolute/path/to/new-storage \
  --augmentation-candidates /absolute/path/to/augmentation-candidates.json
```

The first command creates the local baseline and stops at manual annotation;
the second registers citation-only leads in the same isolated storage.

## 1. Prepare and review the source baseline

1. In Sources, register the draft, bibliography, and original file(s) under
   **TAPA / Micronesian Turmeric**. Select the registered file IDs for each run.
   If the wordlist exists only inside the draft, cite the actual draft pages.
2. For a spreadsheet or PDF table, compare the transcription against the
   original before preparing it. Save UTF-8 CSV. Its first two columns must be
   `source_row,source_cells`; all remaining headers and values are transcribed
   from the original. Use one row per attestation, with the original row and
   cell/range locators. For example, a synthetic row might be:

   ```csv
   source_row,source_cells,Form,Gloss,Locality
   7,A7:C7,ála,living plant,Test Island
   ```

   From the backend, use a fresh output directory:

   ```sh
   .venv/bin/python -m app.repository.turmeric_pilot.ingest \
     reviewed.csv original.pdf /tmp/turmeric-table-v1 \
     --source-locator 'workbench:material/MATERIAL_ID/file/FILE_ID' \
     --table-locator 'p. 2, table 1' --reviewed-by 'Reviewer name'
   ```

   Register `table.json` as the derived graph input; keep `transcription.csv`
   and `table-manifest.json` with the source as provenance. Each JSON leaf is
   one source row. Its pointer carries the original file and transcription
   hashes and the original table, row, and cell locations. The quote is exact
   within the **derived transcription**: inserted header labels and separators
   are not words from the PDF. Input is bounded to 500 rows, 2 MiB, and 1,000
   prepared characters per row. The command refuses to replace an output folder.
3. Start a **manual** run with the turmeric profile and augmentation disabled.
   For API use, obtain the ontology from
   `GET /api/v1/research-runs/ontologies/turmeric` and send it as `config.ontology`
   with `config.processing.mode: "manual"` and
   `config.augmentation.enabled: false` to `POST /api/v1/research-runs`.
   The returned run ID pins input snapshots. Annotate from the exact units at
   `awaiting_annotations`; inspect rejected outputs and coverage. Use
   `records_word_form` as a manual literal assertion when the word is clear but
   the sense, language, and locality are unstated. Its value is the exact word.
4. At `awaiting_review`, verify original form, reading, relation, source, and
   scope against the original. Accept only grounded claims and their endpoints.
   Publish a release with `allow_pending: false`. Download its `graph.json` and
   use actual assertion and evidence IDs when preparing the specialist edition.
5. For the assisted comparison, start a separate run with the same registered
   input bytes, turmeric ontology and no augmentation. Select
   `graph_method: "atomic_research_v4"` and `config.processing.mode: "ollama"`
   using the existing configured provider only when cleared for that source.
   Compare omissions, rejected claims, and evidence against the manual baseline.
   The atomic pass extracts entity relations; standalone `records_word_form`
   is manual. An unavailable provider or incomplete extraction leaves a gap,
   not evidence that an attestation does not exist.

## 2. Seal a specialist edition and review the hypothesis

Use the following route base:

```text
/api/v1/research-runs/{run_id}/turmeric/v1
```

In the panel, use **Register a specialist-reviewed edition** to load or
paste JSON. `POST /editions` accepts the same payload. For example, replace
the placeholder IDs with values from the accepted graph release:

```json
{
  "reviewed_by": "Fixture reviewer",
  "synthetic": true,
  "embedding_allowed": false,
  "hypothesis": {
    "statement": "Agreed wording of the study's prediction",
    "agreed_by": "Study lead",
    "tension_rules": [
      {"sense_class": "plant", "place_role": "trade_destination",
       "note": "Plant term where turmeric is documented only as an import"}
    ]
  },
  "attestations": [
    {
      "evidence_id": "EXACT_GRAPH_EVIDENCE_ID",
      "assertion_ids": ["ACCEPTED_LEXICAL_ASSERTION_ID"],
      "row_slot": 0,
      "source_family": "synthetic-study",
      "original_form": "ála",
      "language_variety": null,
      "sense_class": "plant",
      "sense_description": "living plant",
      "reported_place": "Test Island",
      "place_id": null,
      "date": null,
      "gis_cleared": false
    }
  ],
  "contexts": []
}
```

- Use the assertion's own evidence anchor and exact spelling. An attestation
  needs a positive source report with a lexical relation; context rows must
  anchor to a positive source report about the selected observation type.
  Keep different attestation rows at the same locator distinct with `row_slot`.
  Replaying the same evidence and review returns the same edition. Corrections
  create a new edition. No graph preview can serve as an edition. An edition
  can contain up to 500 attestations and 500 context records, including any
  inherited baseline (the same limit as a prepared table).
- Keep the reported name even if its identity is unclear. Use the same
  reconciled `place_id` across records only when they name the same island.
  Keep original descriptions, optional `use`, `referent`, and reviewed
  `english_gloss` separate. A generic gloss alone can remain `unclear`.
- Assign the same `source_family` to the study and sources that restate its
  data. Use distinct families only after checking attribution; different keys
  alone do not prove independence. Keep an unknown date empty and never copy a
  publication year into `date.start_year` or `date.end_year`.
- For cultivation, trade, and archaeology use a context row with `kind`,
  `label`, `place_ids`, and the same evidence/review fields. A documented trade
  route also needs `route_documented: true` and accepted `trade_from` and
  `trade_to` claims for the same observation. Do not draw a line between two
  locations just because their terms look alike.
- For trade, list the source's documented origins in `origin_place_ids` and
  destinations in `destination_place_ids`; both must also appear in
  `place_ids`. A place in neither list has the role `trade_unspecified`. The
  analysis never treats an exporting island like an importing one.
- `hypothesis` is optional and sealed with the edition. Write the statement
  and each `tension_rule` (a sense class at a documented place role:
  `cultivation`, `trade_origin`, `trade_destination`, `trade_unspecified`,
  `archaeology`) with the study lead before sealing the baseline. Without a
  hypothesis the report describes the evidence and runs no tension checks.
  An augmented edition inherits the baseline's hypothesis and rejects a
  different one; register a new baseline to change the predictions.

| Method and suffix | Use |
| --- | --- |
| `GET /editions` | List reviewed editions for this run. |
| `GET /editions/{edition_id}` | Read records, coverage, inference, collection audit, GIS manifest, and review journals. |
| `GET /editions/{edition_id}/related/{record_id}` | Compare up to five keyword and semantic hits over the same reviewed sense descriptions. |
| `POST /editions/{edition_id}/match-reviews` | Send `left_id`, `right_id`, `label`, `reviewed_by`, `rationale`. Labels: `same_sense`, `related_use`, `unclear`, `unrelated`. |
| `POST /editions/{edition_id}/assessments` | Send `decision` (`supports`, `challenges`, `unresolved`), `reviewed_by`, `rationale`, `premise_ids`. Cite the relevant edition record IDs. |

Enable `embedding_allowed` only with permission to send the reviewed sense
descriptions to the configured provider. Keyword stays available when the
provider is off, unavailable, or over budget; semantic status remains
incomplete and `semantic_reason` says why (`disabled`, `no_candidates`,
`over_budget`, `timeout`, `provider_error`, `invalid_response`). The
interactive budget is 120 vectors per request, so a large edition reports
`over_budget` until vectors are precomputed. Have the study lead adjudicate a set of pairs and compare reviewed
top-five counts and plant/product false matches. The scores rank suggestions;
they establish neither shared identity nor transmission.

The report counts unique reviewed island IDs by sense class and gives the
`distribution` the pilot question needs: islands with only plant terms, only
processed-product terms, both, or only other/unclear senses, plus the
documented context roles for each island. It links documented contexts with
their place role and flags conflicting readings. `counterexamples` lists only
matches to the registered tension rules where both date ranges are documented
and overlap; matches with an unknown date are listed in `undated_rule_matches`.
A pair is contemporaneous only if both dated ranges are fully known and
overlap. A one-sided range (only `start_year` or only `end_year`) can still
show that two records are disjoint; it is listed in `open_ended_date_ids`. Report
undated or unresolved records and shared source families rather than counting
them as confirmed corroboration. Do not read a blank layer or a corpus gap as
historical absence. An outlying result should be checked against its premises.

## 3. Augment without changing the baseline

1. `POST /editions/{edition_id}/augmentation` on the frozen source-only edition
   creates a separate child research run from the same pinned inputs. Poll its
   research-run status. If prompted, resume the existing annotation flow.
2. At `awaiting_frontier`, use `POST /leads` under the **child** pilot base for
   Crossref metadata leads, and use researcher-supplied sources where relevant.
   Check provenance, reuse permission and overlap with the original corpus.
   Leads are metadata; this request does not fetch the candidate pages. Select
   relevant document concepts before approving a lead.
3. Submit the selected public HTTPS URLs to the child's native `/frontier` and
   `/resume` endpoints. Use the child run's seed IDs from `seeds.json`. Include
   the query, discovery method and locator where available. Record
   `reuse_status` as `unverified`, `citation_only`, or `cleared`. The budget is
   five approved pages at depth zero. Existing static collection checks public
   addresses, redirects and robots rules. A successful capture is not permission
   to reuse or forward the page. Inspect hashes and skipped/error reasons.
4. Verify and publish the child graph, then submit its specialist edition with
   only the newly reviewed **web** attestations/contexts. Baseline rows are
   inherited, not re-entered. If all approved fetches failed or none yielded
   usable evidence, the new arrays can be empty and the audit records the gap.
   Compare the child `comparison` report against the frozen baseline.

[Intoh's turmeric note](https://www.chikyu.ac.jp/sato-project/news_letter/news_letter_28.pdf)
is a lead to check after the bibliography arrives. Its Fais example helps test
why a growing-conditions overlay cannot establish historical absence. The
static collector reads HTML, so register PDFs through Sources for document
review; a registry result or a PDF link is not a captured passage.

## 4. Connect a GIS client

Use `GET /editions/{edition_id}/gis/manifest.json` and the four named
`/gis/{layer}.geojson` links it returns: `attestations`, `cultivation`, `trade`,
and `archaeology`. URLs refer to one immutable edition. Resolve manifest links
against the API origin. Expect `application/geo+json` for layer responses and
verify each exact response SHA-256 against the manifest. Keep empty layers and
show their counts and exclusions. From the backend:

```sh
.venv/bin/python -m scripts.fetch_turmeric_gis "$MANIFEST_URL" /tmp/turmeric-gis-v1
```

For each eligible row, record independently reviewed geometry as
`location: {geometry, precision, source, reviewed_by}` on the record or on its
single reviewed place. Use a point or area with supported precision
(`site`, `locality`, `island`, `region`); use `language_point` for a language's
representative point and `documented_route` only for a documented trade line.
Supply WGS 84 longitude,
latitude pairs and split geometries crossing the antimeridian before review.
Set `gis_cleared: true` only when the row may be forwarded. Unmatched places,
missing geometry and uncleared records stay in the Workbench. Geometry and
attestation citations answer different questions and both remain visible.
The feed carries locators and source attribution, not full excerpts,
embeddings, tentative matches, or hypothesis conclusions.

The reference client exercises the HTTP contract. Phan's app also reads the
legacy dataset catalog. For a separate catalog import, give the export CLI an
approved edition artifact directory and a fresh output path:

```sh
.venv/bin/python -m scripts.export_turmeric_catalog "$EDITION_DIR" /tmp/turmeric-catalog --parquet
```

For a local synthetic check only, add `--allow-synthetic` and point a scratch
catalog at the resulting `parquet/` tree. Verify `/catalog`, `/schema`,
`/data?format=json`, and `/full_data`. The individual spoken-language route
returns form and sense fields with an explicit parameter filter; the
unfiltered route returns location rows. The parameter display labels are
local labels, so confirm their treatment with Phan before enabling shared
gloss search. Acceptance in Phan's map still requires checking locations,
layer counts, and citations in that app.

## Prepare the review sheet

Generate proposed annotations from an existing run's `primary_batches.json`
without submitting them. The output directory must be new; keep it in local
research storage.

```sh
.venv/bin/python scripts/turmeric_intake/propose_table.py "$PRIMARY_BATCHES" "$PROPOSAL_DIR" \
  --form-column FORM --gloss-column MEANING --place-column LANGUAGE --source-column SOURCE
```

`responses.json` is a proposal for table-only batches. Inspect
`coverage.json` for unmapped rows and batches that need separate review.
The study lead checks the original wording, verifies citations, and decides
what to submit to the manual annotation and graph review workflow.

Once the graph has an accepted release, use `GET /draft` or
`GET /draft.csv` under `/api/v1/research-runs/{run_id}/turmeric/v1`.
The CSV carries copied set labels and printed source cells; it leaves
reference IDs, sense classifications and place matches to the reviewer.
Submit the edited UTF-8 CSV to `POST /draft/apply` as `csv_text`, with
`reviewed_by`, an explicit `synthetic` boolean, and any needed edition
settings or registries. If the draft has context records, review those
separately; use `context_policy: "omit"` to apply only the attestation sheet.
This prepares the request body; a separate `POST /editions` registers the
approved edition.

## Replay and Codex/Claude handoff

From the backend, run the focused synthetic checks before testing a real
edition. The tests use controlled source and provider fixtures; they do not
measure scientific extraction accuracy or require the original study.
In the dedicated worktree, substitute the main backend virtual environment's
Python path for `.venv/bin/python` if the worktree has no virtual environment.

```sh
.venv/bin/python -m unittest test.test_turmeric_ingest test.test_turmeric_analysis test.test_turmeric_contracts test.test_turmeric_draft test.test_turmeric_export test.test_turmeric_pilot test.test_fetch_turmeric_gis test.test_research_runs -v
```

Implementation verification: the 12 pilot tests passed, including the synthetic
run from table preparation through baseline, augmentation, and GIS. The wider
56-test backend set and the 45 static collector tests in the existing collector
runtime passed. The Workbench changes passed focused ESLint, the production build,
and a Chromium smoke test with synthetic API responses. Repository-wide frontend
lint still reports existing failures outside the changed files.

Review fixes on branch `turmeric-pilot` (2026-11-10, Claude): trade records
keep origin/destination roles; tension checks come only from an explicit
hypothesis sealed with the edition (inference method
`turmeric-evidence-comparison/2`); the report adds the plant/product
`distribution`; open-ended dates can prove disjointness; the edition limit
matches the 500-row ingest; ranking responses add `semantic_reason`; the
`trade` GIS layer carries origin/destination IDs and attestation features
carry the reviewed gloss. Editions sealed with method `/1` cannot be
compared with `/2` editions; register them again. New and updated tests:
`test_turmeric_contracts`, `test_turmeric_analysis` (16 pass without
FastAPI) and the hypothesis assertions in `test_turmeric_pilot`, which must be
run in the backend `.venv`.

Remaining review items: augmentation with newly registered documents
(TUR-02); carrying match reviews into augmented editions; blind pooled
adjudication for the ranking evaluation; a per-island GIS summary layer;
and acceptance in Phan's catalog and map.

Coordinate changes in reviewable slices: A–C source-to-attestation, D–E
augmentation and analysis, and F plus the frontend pilot panel. The backend
and frontend are separate Git repositories; inspect each status, preserve
unrelated work and avoid changing the pinned pipeline. At handoff record
the repository/commit (or uncommitted diff), module and contract version,
test command and result, fixture or edition reference, and the next action.
Keep credentials and original study materials out of fixtures and handoffs.

Open decisions: confirm the original draft/dataset and bibliography with the
study lead, obtain permission for any external model calls and GIS use,
adjudicate the baseline and ranking evaluation, and verify Phan's direct
client connection. Rollback is to stop using the opt-in profile and its feed;
the existing Workbench routes and frozen evidence remain available.
