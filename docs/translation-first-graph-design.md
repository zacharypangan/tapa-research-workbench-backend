# English-first analysis with original-language evidence

Translation can precede concept and relationship extraction. The safe order is
**extract/OCR original text → translate bounded source units → extract candidate
graph in English → align every retained candidate to original-language evidence
→ specialist review → cross-document comparison**. English is the analysis and
display language; the original paper remains the evidence authority.

## Current Workbench state

- [`translations.py`](../app/repository/translations.py) already produces
  reviewable English reading copies in units of at most 2,000 original
  characters. Each unit retains its original text, hash, page locator, offsets,
  translation, model and prompt version. These copies are deliberately separate
  from original text, embeddings and graph quotation units.
- [`registered_extraction.py`](../app/repository/knowledge_pipeline/registered_extraction.py)
  feeds original extracted segments to graph runs created through
  `POST /api/v1/research-runs/from-extraction`. The current graph provider
  therefore does **not** consume a translation artifact before extraction.
- [`processing.py`](../app/repository/knowledge_pipeline/processing.py)
  requires `label_original` and exact original-source evidence. A proposed
  `label_en` can help display and comparison but is not evidence. Cross-source
  label/translation matches remain reviewable alignment candidates, not
  automatic entity identity.

Four saved local paper translation artifacts were complete (74 translated
units in total: 16, 23, 24 and 11). The Guangxi excerpt used in the graph
diagnosis is an exact substring of the original first-page unit in its saved
translation artifact at offset 117. Its English abstract preserves the 14
beaters, 11 sites and author conclusion about bark cloth. This supports a
local pilot but does not establish correctness across every page. Another
saved paper renders `石拍` as “stone hammer,” while the Guangxi paper uses
“stone beater”; English translation alone does not solve term alignment.

## Small controlled probe

On the saved Guangxi English abstract, local `qwen2.5:7b` with two preselected
entities and narrow, required-field schemas returned one `reported_at` entity
link and a plausible attributed bark-cloth function in about 19 seconds. It
also incorrectly assigned `reported_count` to “11 sites” and “different
types.” This was a one-off probe, not a full graph run or accuracy estimate.
The Chinese-source control with preselected entities and three predicates had
already produced a place link and count; one additional function claim needed
an exact source line break restored before source validation. Thus translating
first may ease mention reading, but typed targets, exact alignment and
predicate-specific checks are still necessary.

## Proposed service contract

1. **Original representation.** Pin the original file hash, OCR/text method,
   page/segment IDs and original unit hashes. Stop or flag unreadable units;
   translation must not invent their content.
2. **Bilingual analysis representation.** Translate short paragraphs or
   sentences with stable original-unit IDs, rather than relying on an
   unaligned 2,000-character page chunk. Store each English piece and its
   translation model/prompt/hash beside its exact original range. The
   existing completed reading copy can seed a pilot, but sentence-level
   mappings require a new derived representation and explicit validation.
3. **English candidate extraction.** Use a paper-specific predicate menu and
   two output lanes: entity links with required `object`, literal attributes
   with required `value`. Extract English mentions and claims within each
   paired unit. Keep function assignments as author interpretations, not
   observed tool use. The previous local V2 audit showed that `oneOf` alone
   allowed all 50 relation proposals to omit both target fields.
4. **Original-language grounding.** Resolve each English mention and evidence
   quote to exact original offsets in the paired unit. The model may propose
   an alignment; deterministic matching and a second original-language check
   must confirm it. If an original label or supporting quote cannot be
   located uniquely, retain an unresolved translation candidate outside the
   semantic graph. Final `label_original` and evidence come from original
   text; `label_en` records the reviewed or provisional translation.
5. **Interoperability.** Normalize terms through a versioned bilingual
   archaeological glossary and source-specific concept IDs. “Stone hammer,”
   “stone beater,” `石拍`, and “tapa beater” may be proposed as related labels,
   but matching English words alone cannot merge artifacts, typology
   categories or traditions. Cross-document links need two-sided source
   evidence, type/scope compatibility and review.
6. **Presentation and evaluation.** Display English labels and claims with a
   one-click original quote/page view. Keep literal attributes adjacent to
   entities; draw lines only for supported entity links. Compare
   original-language and translation-first pipelines on the same expert-
   labelled passages: original-span alignment rate, entity boundary accuracy,
   claim precision/recall by predicate, attribution errors, missing-page
   coverage, model calls and latency.

The translation job should be a dependency of an English-analysis graph run,
with its artifact hash and model version pinned in that run. A translation
update must produce a new graph run rather than silently changing a prior
graph. Reusing completed translations avoids duplicate model work. The
existing backend jobs can run translation and graph extraction sequentially
on a shared GPU worker; simultaneous loading should be governed by worker
capacity, not by the frontend request.

The subsequent [implemented pilot](english-first-kg-implementation.md) adds an
opt-in English-first adapter and UI method selection, while preserving original
evidence and existing saved translation jobs. A full evaluation should cover
reviewed pages from all four papers before adopting it as the default.
