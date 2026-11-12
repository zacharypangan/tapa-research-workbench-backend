# TUR-14 — Small follow-ups from the cross-review of 48a5a83 and 7cdd7fa

Owner: Codex · GPT-6.1 Terra. Small, independent fixes; one commit each is
fine. Rerun the full suite afterwards and name the new verified revision.

1. **Language IDs in the export.** When one place has several reviewed
   locations the ID becomes `<base>~<hash>`. `~` is outside the CLDF
   identifier pattern (letters, digits, `_`, `-`). Use `<base>--loc-<hash>`.
2. **Reserved set key in direct analysis calls.** `analyze` rejects
   `unassigned` in declared and used sets but not inside a hypothesis passed
   by a non-API caller (tension rules, set claims, extent claims). Reject it
   there too.
3. **A gloss cell with two readings.** The table proposals create one sense
   per row. When the gloss cell lists two readings, do not split it
   automatically; list the row in the coverage output as "needs two senses"
   so the annotator handles it by hand, and make sure the draft and CSV round
   trip then carry both rows.
4. **Review CSV cannot add a row.** Confirm that a second reading added at
   annotation time appears as a second draft row with its own slot, and say
   so in the runbook, so reviewers do not try to duplicate CSV rows.
5. **Coordinates precision.** The export now writes full float precision.
   Keep it, but add one test that a place geometry given with six decimals
   round-trips unchanged into `languages.csv` and the parquet.
