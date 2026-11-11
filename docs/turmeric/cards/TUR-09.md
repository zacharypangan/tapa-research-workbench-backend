# TUR-09 — Register the reference list and fetch linked texts

Owner: Codex · GPT-6.1 Terra. Phase 1. Depends on TUR-00 (turmeric storage).

## Input
`Kikusawa_2010_References_with_URLs.xlsx` in the owner's turmeric source
folder: 47 entries, IDs B01–B47, columns for the citation as printed, a text
URL (20 entries), an access status and a verification URL.

## Steps
1. In the turmeric instance, create one Sources record per entry in the
   collection **TAPA / Micronesian Turmeric / References**. Keep the B-ID in
   the record's key or tags, the citation exactly as printed, and the access
   status and both URLs as metadata. Do not correct the printed citation;
   record differences in a note.
2. For the 20 entries with a text URL, open the link. Where the full text is
   openly downloadable, attach the PDF to the record. Where access is
   conditional (login, purchase, viewer only), do not work around it: record
   what the page offers. Capture availability does not grant permission to
   redistribute; record the licence statement where one is shown.
3. Priority order: the 13 sources cited in the study's Table 5 first (the
   dissertation with the word-list appendix above all; note precisely which
   pages the public scan contains), then the sources of the reconstruction
   table, then the rest.
4. Write `references-status.csv` beside the intake notes: B-ID, in Workbench
   (yes/no), file attached (yes/no), pages present, access note, next step.

## Done when
Every B-ID has a Sources record and a row in `references-status.csv`; each of
the 20 links has an outcome; nothing behind an access wall was bypassed.

## Out of scope
Interlibrary loan requests, scanning paper copies, extraction or annotation.
