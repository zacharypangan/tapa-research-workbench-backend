# Saved networks and the document database

## Document views on demand (27 November 2026)

The normal Knowledge graph workspace reads a current graph for each selected
document. These routes compose saved evidence in memory, without provider calls,
new extraction runs or saved network snapshots. The snapshot API documented below
remains available for explicit network management and export.

Paths are relative to `/api/v1`:

- `GET /graph-networks/documents` returns all registered materials, their files,
  concept counts and current graph status (`ready`, `partial`, `processing`,
  `no_graph`, `no_text` or `no_document`). Selection is independent per attached
  file: choose the newest non-cancelled, integrity-checked run with validated
  concepts that retains at least half the concept count of that file's largest
  usable graph. This prevents a small test or stalled newer run from hiding a
  fuller account. Counts exclude rejected concepts; ready candidates still
  require review.
- `GET /graph-networks/documents/view?material_id=ID&material_id=ID&join=true`
  accepts 1–80 distinct material IDs. `join` defaults to true. `limit` defaults
  to 1,000 and accepts 50–1,000 concepts. `entity_id` opens a two-hop neighborhood;
  an oversized overview uses the bounded graph-view helper. Bounded responses
  retain at most 2,000 statements and report totals and truncation in `view`.
  A full composition within the concept limit is returned without that bounded
  statement cap. Responses include `documents`, `runs_used`, `runs_skipped`,
  `read_only`, `composed`, partial-extraction state and joined-group counts.
- `GET /graph-networks/documents/search` uses the same repeated `material_id`
  parameters and `join` choice. Required `q` accepts 1–200 characters; `limit`
  defaults to 20 and accepts 1–50 hits. It searches original labels, English
  labels and aliases throughout the composition before view truncation, with
  exact normalized matches first. Results identify a concept for the view's
  `entity_id` parameter.

The loader retains only the files selected from each run, namespaces original
identifiers and preserves source evidence and original review provenance.
Rejected entities, rejected statements and records depending on excluded context
entities are omitted. It validates saved inputs and registered originals through
the existing saved-graph loader. An unreadable or integrity-invalid run is
reported in `runs_skipped`; selection falls back to another usable saved account
rather than concealing the whole document behind a broken newer run. An
authoritative published release does not fall back to that run's draft.

Inventory summaries and saved graphs use process-local caches keyed by loader
input signatures. Signatures cover state, inputs, decisions, previews, processed
and validated checkpoints, batch/source metadata, registered snapshots, released
graphs and original-file registration/stat identity. Changes trigger another
integrity check, including replacements preserving size and modification time
through inode/ctime checks. The saved-graph cache holds at most 96 runs;
composition caches at most 16 selections keyed by documents, join choice,
skipped-run reasons and input signatures. Responses are copied before returning;
caches create no persistent artifacts. A failed run is skipped only while its
input signature remains unchanged.

### Suggested concept joins

Joining is deterministic and read-only. Nodes from different source accounts
may share a displayed node when their type, recorded scope and labels are
compatible. Ordinary name matching normalizes case, diacritics and punctuation;
known language names/codes have explicit aliases. Near-identical spellings are
considered only for place, language, person and organization names (minimum six
characters, similarity at least 0.92). Taxonomic ranks, namespaces and typology
schemes remain distinct when their recorded values conflict. Instance, record,
physical-object and event types are excluded from name-based joins.

Word forms use a more conservative key: exact NFC/case-folded spelling with
phonemic marks, glottals, length and reconstruction markers retained, plus the
same recorded language. Forms in different known languages stay separate. A
missing-language form may join a spelling of at least four characters only when
the known accounts agree on one language; unknown-only accounts are not joined
by spelling. An unscoped account cannot bridge two incompatible known accounts.

Conflicting shared scope fields (including language, place, time, case, rank and
scheme) and explicit negative/non-identity relationships block a join. All
members of a group must remain mutually compatible. Joined nodes retain
`joined_from`, original IDs/types/labels/scopes, evidence and `join_reasons`.
Statements retain their original endpoints when remapped for display; remapped
scope references retain `origin_scope`. This suggestion layer does not merge
stored entities, approve candidates or assert historical identity.

### Verification

Check the inventory, view and search routes with several documents and multiple
attachments. Verify fallback from a broken or cancelled newer run, protection of
the fuller account, rejected-context filtering, source-original replacement and
cache invalidation after decisions/checkpoints change. Search should reach a
concept outside the bounded overview, and selected neighborhoods should retain
their evidence and context. Check joined and separate views, conservative word
forms, scope conflicts and explicit non-identity. Browsing should leave run and
saved-network inventories unchanged. Record actual test and paired-browser
results in the task receipt; these are expected checks, not a result claim.

## Library preparation and bounded views (26 November 2026)

- `GET /graph-networks/library/preparation` accounts for every material and
  attachment. Preparation, graph passage processing, attention stops and review
  have separate states. Reference-only and URL-only records remain visible with
  a document/snapshot requirement.
- `POST /graph-networks/library/preparation` requires the existing owner token
  (`X-Workbench-Admin-Token`) and queues or reuses durable server jobs.
  Readable text is reused; missing extraction/OCR runs first. Each eligible file
  gets an independent immutable graph run, including materials with more than
  twenty attachments. Graph-only job identities include registered text hashes.
  This uses the configured provider without changing model routing, worker
  credentials or Slurm allocations. It does not publish or approve candidates.
- New `graph-network/3` library snapshots select current saved accounts per file,
  preserving independently processed attachments. Old snapshots remain readable.
- `GET /graph-networks?scope=library&limit=1` finds the latest library snapshot.
- `GET /graph-networks/{id}/view?limit=500&hops=2` returns a bounded overview;
  add `entity_id` for a selected neighborhood. Limits are 1–1,000 entities, one
  or two hops and 2,000 statements. Original evidence, polarity and source
  accounts are preserved; rejected accounts are omitted. The `view` response
  records scope/truncation. Search and full export retain access to other records.
  The backend still reads the complete stored snapshot; persistent indexed
  composition is a later scaling step.

Focused checks: `python -m unittest test.test_graph_library test.test_graph_views
test.test_graph_networks test.test_document_graph_preparation test.test_processing_jobs`.
No new dependencies or database schema are needed. The production integration
reuses the existing owner sign-in and reports GPU-worker availability. Queued
graph runs can wait for a disconnected worker without discarding checkpoints.

The explicit snapshot service combines existing saved candidates without making extraction/provider requests. It stores a derived JSON snapshot under the existing persistent storage root (`graph_networks/`). Existing runs, their input hashes, approvals and published releases stay intact. A combined network is a draft requiring review. Normal document browsing uses the on-demand routes above instead.

## Replicable calls

Use the same API base as the Workbench (paths below are relative to `/api/v1`).

1. List available saved research runs using `GET /research-runs?limit=100&offset=0`; read every page. Inspect a run's extraction coverage rather than treating saved candidates as full extraction.
2. `POST /graph-networks` with `{"title":"Paper comparison","run_ids":["RUN_UUID_1","RUN_UUID_2"],"scope":"selected","infer_connections":true}`. One run is also valid: this creates an enriched draft of that run.
3. `GET /graph-networks/{network_id}/graph` returns the standard graph plus separate `inferences`, original-run provenance and original review decisions. Reported assertions, analytical alignments and derived inferences remain separate.
4. `GET /graph-networks/{network_id}/export` downloads the network metadata, coverage register and graph as JSON.
5. For an entire-library document database snapshot, `POST /graph-networks` with `{"title":"Document database","scope":"library","infer_connections":true}`. Library scope rejects manually supplied run IDs. It reads all material records, all run pages and every safe candidate checkpoint, prioritizes completed graphs and validated passage coverage, and includes documents lacking a graph in the register.
6. `POST /graph-networks/{network_id}/refresh` builds a current successor snapshot. [Pilot methods](pilot-graph-methods.md) describes relationship-focused generation, source-relationship recovery and source-cluster visualization.

`GET /graph-networks?limit=20&offset=0` lists snapshots. Repeating the same semantic inputs creates the same stable network ID; processing more source passages or changing selection produces a new snapshot. Snapshots do not update automatically.

## What is preserved

All graph identifiers and identity reference fields receive the full original run UUID namespace, including nested scope/seed bindings, source versions, unit IDs and evidence/entity version-map keys. Global Workbench material/file IDs, source locators, literal attribute values, quotation text, hashes and Unicode quotation offsets remain intact. Each record carries its original run and record ID. Sources still open their original Workbench material records.

Original input hashes and current registered file hashes are verified before composition. Deleted, replaced or modified originals cannot silently contribute a new network. Library mode records excluded runs and reasons; selected mode rejects the request. Independently validated candidates from partially rejected batches remain partial candidates; rejected batch outputs are never accepted as complete checkpoints.

A published run contributes its authoritative release only. Draft checkpoints cannot add omitted candidates to that release, and a missing release cannot silently fall back to drafts. Draft runs can still combine every independently validated checkpoint.

Origin review history is retained only as provenance. Active combined decisions are empty; upstream approvals do not certify this new draft or inferred edges. The latest valid original rejection is retained for inference eligibility. No physical entity identity merge, accepted historical transmission, semantic fact transfer or scientific publication occurs.

## Inference rules

The optional inference layer uses three deterministic rules over saved evidence:

1. **Typed label match:** normalized original labels, recorded aliases or proposed English labels match and concept types agree. A translation-based match is labelled as such. Source-local IDs remain separate; the proposal is a possible concept comparison.
2. **Shared reported endpoint:** two concepts have positive source-reported links to the same concept. The proposal cites both original assertions and their evidence. It describes a navigation path, not a direct, causal, geographic, chronological or historical claim.
3. **Shared quotation context:** concepts cite an identical quotation record, or quotations no more than 400 Unicode code points apart within the same source text unit. The proposal is contextual association and does not become a reported relationship.

Conflicting recorded contexts and upstream rejections suppress proposals. Existing reported/analytical connections are not duplicated. Every proposal retains its rule, rationale, evidence, available premise IDs and `needs_review` status. Defaults cap output at 2,000 connections, 12 per entity and 100,000 considered pairs; the service reports `truncated`, `considered_pairs` and per-rule counts. The internal inference helper permits explicit output limits of 1–5,000 connections and 1–50 per entity. This API currently uses the defaults. No provider requests occur.

## Coverage and limits

The database register includes every current material and its attached files, extraction segment counts, graph participation and pending batch counts. A file contributes graph coverage only when it has at least one actual concept, not merely because it was attached to a multi-file run. Missing text, missing graphs, unprocessed passages and partial file coverage remain visible. The database is a combined saved graph and document register, not a promise of exhaustive extraction or validated scientific content.

Selected composition accepts 1–200 unique run IDs. Library scope has no 200-document truncation. Lists paginate; graph loading does not use the 20-checkpoint listing hint as a completeness boundary. Inference has its own explicit connection limits and report; a capped proposal list does not imply every possible connection was considered.

Library selection prioritizes completed graphs, accepted-passage coverage, partially validated coverage, reported connections and concept count. If a chosen run contains several documents, its full source-preserving graph can bring an additional saved account for another document. Those source-local accounts keep distinct IDs; the register reports `saved_account_count` and explains this case rather than silently merging them.

New snapshots use the existing storage reserve, atomic checkpoint save and a per-network lock. Concurrent identical requests reuse one snapshot. A failed write cleans up its temporary file and returns a sanitized HTTP 503; unreadable cached networks are excluded from listings with `unavailable_count`, and direct reads/exports return 503 without filesystem details.

Run the offline checks with `.venv/bin/python -m unittest test.test_graph_networks -q`. No new dependencies, database schema, authentication or deployment configuration are required.
