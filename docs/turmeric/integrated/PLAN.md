# Turmeric: one integrated, provenance-based inquiry

27 November 2026. The owner asked for the confirmatory inquiry (`turmeric-findings`, which rebuilds the
findings of Kikusawa 2010, the 2009 slides and Kikusawa & Reid 2007) and the exploratory inquiry
(`turmeric-exploration`) to be joined into one enriched inquiry, based on provenance, that adds value for
descriptive and historical linguistics, and for it to be deployed like the others.

## Why join them

The two inquiries share one source package but say different things about it:

- The confirmatory inquiry shows what each of the 33 findings rests on: data points, checks and the
  differences between the documents. It does not say how far that data has been checked against the
  sources the documents cite.
- The exploratory inquiry asks six questions with twelve rival explanations. It has also started the
  source work: 17 readings of original sources (Quackenbush 1968, Glassman 1952, Sohn & Tawerilmang
  1976). Four Table 5 rows read differently in Quackenbush 1968. Those readings currently sit only under
  the exploratory candidates. The findings built on the same rows don't show them.

Kept apart, a reader of a finding can't see that its data was checked against the source, and a reader
of a question can't see which finding it comes from. Joined, each finding carries its source trail and
each question is tied to the findings it questions.

## What the integrated inquiry is

`turmeric-integrated`, type `question`, built by `app/inquiry/integration.py` from the two live
inquiries in the same store. Neither input is written.

1. **Findings.** All claims, records, links, check runs, requirements and source checks of the
   confirmatory inquiry, copied with new IDs. Every copy carries `derived_from` (input inquiry, its
   revision, the original item ID).
2. **Agenda.** The exploration's questions, candidates, evidence needs, research leads, external
   context and source readings, with the same `derived_from`. Their links to baseline records point to
   the confirmatory copies, matched on record type and label. Before copying, the builder refuses if the
   two inputs disagree about a shared claim or record.
3. **Bridges.** These are the joins the integration adds:
   - each question `depends_on` the findings it was drawn from;
   - each finding whose data includes a row read against its cited source gets that reading linked as a
     `caveat`, with the verdict in the note (concluded readings only: `supports` or `differs`).
4. **Integration metadata.** `meta.integration` records the inputs (label, ID, revision, a digest of
   each collection), the counts of what was copied and bridged, and the policy: all items stay drafts,
   and source independence is not established.

## What a release adds (view_extras.py, only for integrated inquiries)

- `provenance` per finding: its lexical data points (forms, reconstructions, correspondences, sets,
  meaning changes); the sources they cite and how many cite each; the documents they were transcribed
  from; how many were read from page images; and the source checks on them (supports, differs,
  provisional) with labels.
- `source_checks` on each evidence row that has one.
- `integration` at the top level, so the reader knows the inputs and their revisions.

## What the reader gets (frontend)

- **Synthesis** (`release-synthesis/3`): the findings first, each step with a "Sources:" line and the
  questions that take it up. Then a chapter "How far the sources carry the findings": the most-cited
  sources, findings resting mostly on one source, and every source reading that matches or differs.
  Then the agenda chapters, the differences between documents, and what remains open.
- **Data with sources (CSV):** one row per attested form or reconstruction. Columns follow the CLDF
  FormTable where one fits (`ID`, `Language_Name`, `Form`, `Value`, `Parameter`, `Cognateset`,
  `Source`) and add the document, page, transcription method, source-check verdicts and the findings
  that use the row. Historical linguists can reuse the data and see where each form came from and
  whether it has been checked.

## Why this matters for the field

- Comparative data is often copied from one source to the next (Quackenbush 1968 lies behind many
  Table 5 rows). The source profile shows how much of a finding rests on a single cited source, and the
  readings show where the transmitted form differs from the original.
- Findings, open questions and rival explanations sit in one argument graph, so a later reader can see
  which finding a new piece of evidence would bear on.
- Nothing is judged automatically. A matching reading is not cognacy, and agreement between citing
  papers is not independent confirmation.

## Deploy

Backend: `integration.py`, `view_extras.py` and tests, overlaid on the live tree. Frontend: synthesis
v3 and the CSV download. Then, in the container, run the builder on the two live inquiries. Visibility
is public, like the other two. Then make the first release (drafts included). Everything stays a draft
for the owner's review.

## Later

- Source-family grouping (which citations go back to one collection) needs owner-reviewed lineage
  records; until then independence stays "not established".
- ~~A full CLDF package~~ Built 28 Nov: `app/inquiry/cldf.py` turns any saved release into a CLDF Wordlist
  (languages with Glottocodes from `reference_data/` and the Table 5 dataset, glosses, forms and
  reconstructions, the documents' cognate sets, `sources.bib`) plus provenance tables (findings,
  finding_forms, checks, differences, source_readings, evidence_needs). Served at
  `GET /inquiries/{ref}/releases/{release_id}/cldf` (same read rules as the view), from the CLI
  (`python -m app.inquiry cldf <ref> --out file.zip`) and from the Synthesis view. `cldf validate` passes.
  Same release and reference files give the same bytes.
- Re-running the builder after either input changes: new label or a versioned rebuild, never an
  in-place overwrite.
