# TUR-03 — Panel matches contract v2

Owner: Codex · GPT-6.1 Terra. Base: frontend `fe2f65b` on `turmeric-pilot` in
`tmp/turmeric-instance/stling_frontend`. Input: the TUR-03a audit
(`tmp/turmeric-coordination/claims/TUR-03a/`). Backend contract:
`docs/turmeric/CONTRACT-v2.md` (edition `turmeric-pilot/2`, analysis `/3`).
Owned files: `src/components/knowledge/TurmericPilotPanel.tsx` and the pilot
part of `src/components/KnowledgeWorkspace.tsx` only.

## Show, in this order of importance
1. **Distribution**: places with only plant terms, only processed-product
   terms, both, and other or unclear only (`analysis.distribution`).
2. **By set** (`analysis.by_set`): per set the attestation count, places by
   sense, island types and verification counts; `unassigned` last.
3. **Extent checks** (`analysis.extent_checks`): for each claim, whether it
   holds, and for every place where the wide set occurs without the narrow
   one, the basis of that absence in plain words (another term recorded;
   asked and none recorded; not covered; unknown).
4. **Set-sense exceptions** and **counterexamples**, each linking to its
   premise records.
5. **Verification** on every attestation and context (not checked, confirmed,
   differs, not found) with the cited references, and the overall count of
   unconfirmed records.
6. **Trade roles**: origin and destination places named as such.
7. **Semantic fallback**: when `semantic_status` is `unavailable`, say why
   (`semantic_reason`) and keep the keyword results usable.
8. **Geometry basis**: say whether a point comes from the record or from the
   reviewed place, and never present `language_point` precision as an island.
9. **Context citations** in the read-only overlap view.

## Rules
- Every optional field may be absent (editions sealed under contract 1).
- No research judgment is made by the panel; it displays and records.
- Fixtures: one synthetic edition response covering exclusive, shared and
  unresolved places, by-set and verification fields, cited trade endpoints,
  reviewed place geometry, absent optional fields, and a semantic timeout
  that still yields keyword results.

## Done when
Focused ESLint and the production build pass; a browser check with the
synthetic fixture shows items 1–9; the receipt lists what was verified.
