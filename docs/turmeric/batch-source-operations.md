# Batch source operations

The command in `scripts/turmeric_intake/batch_runner.py` runs the intake and
draft work from a list of sources and a private checkpoint directory. It
calls the existing Workbench API and an existing Ollama service forwarded
to the local machine. It neither edits runner-pinned pipeline files nor
adds a hosted model, schema migration or deployment requirement.

From the backend worktree, use the existing backend Python environment.
Point the two variables in the example at the dedicated instance and a
private directory outside version control:

```sh
export TAPA_WORKBENCH_API=https://tapa-turmeric-backend-turmeric.up.railway.app/api/v1
export TAPA_BATCH_CACHE=/absolute/path/to/private/intake

python scripts/turmeric_intake/batch_runner.py audit
python scripts/turmeric_intake/batch_runner.py recover --manifest "$TAPA_BATCH_CACHE/recovery-manifest.json"
python scripts/turmeric_intake/batch_runner.py all --apply --label pilot-pass --per-source 7
```

For GPU work, use the existing `stl_workstation` Slurm allocation and
forward local loopback 11447 to the worker's loopback 11437. The extractor
and the second-pass verifier use `qwen3:8b` there. Keep provider access
private. If the VPN drops, continue with local validation or the hosted
submission checkpoint:

```sh
python scripts/turmeric_intake/batch_runner.py submit --label pilot-pass
python scripts/turmeric_intake/batch_runner.py submit --label pilot-pass --apply
```

A recovery manifest holds an array named `sources`. For each row give an
`id`, an exact `url`, and `url_approved: true` when an operator identified
and approved that URL. Optionally give the expected `sha256`. Use
`blocked_reason` for a citation without a viable authorized file. A
verified local file can be reused without a network request via
`verified_local_pdf` plus its `capture_receipt`. For scans, provide an
`ocr_receipt` that pins the original source hash and the hash and path of
the OCR page records. The text of each imported page is validated against
its recorded hash. The original PDF is kept intact. The workstation OCR
job runs separately, and its output can be picked up by a subsequent
recovery invocation.

For a hosted upload, the manifest additionally needs an existing dedicated
`material_id`, the original PDF's expected hash, `reuse: "cleared"`, a
`rights_note`, and the caller's `--apply`. Unlike a metadata or reader link,
a successful PDF capture has actual bytes and a recorded hash. Acquisition
records robots checks, rejects unsafe URLs and mismatched files, and never
conflates public reading with reuse. Acquisition receipts and extraction
files stay under `sources/<id>/`.

The graph command screens registered source units and schedules a bounded
set of relevant passages for the GPU. `--all-windows` permits multiple
windows per page and `--per-source` controls the per-source limit, up to
2,000. These are retrieval and extraction bounds, not a completeness
guarantee. Text/image artifacts, scoped PDF pages, raw model responses,
output rejections, and verifier decisions are persisted separately. A
contextual graph may be useful for a comparator even if it contains no
turmeric claim. The private-only `graph-local` subcommand accepts locally
pinned PDFs and saves graphs without Workbench writes. `source-rules`
replays narrowly nominated exact quotes through the same graph contract
when a model is unnecessary.

The verifier checks whether each edge is supported by its quote. Before
a machine draft is saved, all units in that annotation batch must have
been visited, actual offsets must still match the pinned evidence, and the
response must pass the Workbench ontology validator. Empty or incomplete
model batches do not get marked complete. Existing baseline and approved
edition decisions stay outside this workflow. Model checks are not
specialist approval, and the command never releases a graph or sends it to
GIS. After an interrupted submission, rerun the same label, inspect the
receipt, and confirm the live graph rather than treating an HTTP queue
receipt as a saved draft.

The November 16 pilot proved the path with 4,393 searchable units screened,
120 selected GPU windows dispatched for 18 preexisting source runs, 56
structurally valid draft links evaluated, and 18 surviving the second
screen. The fully covered batches saved 16 relationships in seven hosted
runs. Three other attached records were completed using verified exact
source rules. All 28 currently attached records have readable extraction
and saved graph candidates. The remaining 41 records' file-specific
blockers are listed in the private `remaining-source-queue.json`; the
1977 Palauan dictionary is a complete local recovery with OCR pending
reuse clearance. Sources with unverified reuse do not enter the hosted
write workflow. Some of the 28 current files were added by concurrent
Workbench activity during the pilot; the three public scans attached in
this batch have their own byte verification receipts.
