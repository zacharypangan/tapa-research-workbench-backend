# Why the local paper graphs have no visible links

This diagnosis uses the saved V1/V2 candidate audits for a 1,500-character
Taiwan-paper OCR passage and a 550-character native-text excerpt from the
Guangxi paper. It is a local extraction diagnosis, not a claim that the four
complete papers or the hosted database have been adjudicated.

## Observed failure chain

1. **Mention selection is incomplete and often misaligned.** On the Guangxi
   excerpt the 12-mention allowance was reached, and the furthest selected
   mention ended at character 116 of 550. Labels such as
   `内容提要：石拍是中国南方及东` and `发现了14` are exact substrings but poor
   archaeological entities. The function statement near the end has no
   properly registered endpoint. Taiwan OCR similarly produced line-broken
   fragments. Exact-substring validity alone does not establish a meaningful
   entity boundary.
2. **All observed V2 relation rows omitted the required target.** Across both
   saved V2 runs, 50 model-proposed relation rows had neither `object` nor
   `value`: 46 Taiwan, 4 Guangxi. The validator correctly rejected them as
   `relation_endpoint_or_value_invalid`. The submitted Ollama JSON schema has
   a `oneOf` constraint for those alternatives, but the relation item's base
   `required` list does not include either field. The local structured-output
   path did not make the model satisfy that `oneOf` in these runs. Do not
   silently fill the missing field from a rationale; it may change the claim.
3. **The prompt presents too many choices for this model.** The tapa ontology
   has 33 entity types and 44 predicates. Its Guangxi relation/recall requests
   presented 15, 22 and 37 predicates; one returned duplicate JSON keys and
   another timed out. Partitioning reduced prompt overflows but did not fix
   entity selection or relation shape. V1 had relation/recall prompt-budget
   failures. All examined runs were incomplete.
4. **A valid statement is not necessarily a visual line.** The graph drawing
   code connects two entity IDs only when an assertion has `object_id` (or a
   declared entity context reference). Counts, dimensions, material wording,
   and function descriptions stored as literal `value` assertions appear as
   text descriptions, not invented nodes/lines. Therefore distinguish zero
   assertions from many literal assertions but few entity-to-entity links.

Run the reproducible structural audit with:

```sh
cd stling_backend
.venv/bin/python scripts/audit_document_graph_links.py \
  ../SampleReports/graphify_local_compare_2026-10-22/guangxi/v2.json
```

It reports counts, stage errors, predicate-menu sizes and the furthest mention
offset without printing source text or provider prompts.

## Does the ontology need new relationships?

**Not as the first repair.** The existing tapa roster already includes
`reported_count`, `reported_at`, `has_feature`, `reported_material`,
`reported_alias`, `assigned_type_by_source`, and `proposed_function`. In a
structural fit test against the exact Guangxi excerpt, three manually anchored
entities and seven source-quoted candidate claims passed the unchanged
validator, including two entity-to-entity assertions. This proves the current
schema can express representative paper statements; it does not certify the
research interpretation or extraction accuracy.

A controlled local `qwen2.5:7b` request with correct `石拍` and `广西地区`
entity boundaries and only three relevant predicates returned a count, a
place link and a proposed-function candidate in 13 seconds. Two passed the
current exact-quote validator. Its function quotation omitted a source line
break; replacing it with the original text's exact contiguous offset made
all three pass. In a separate eight-second request, a simple schema with
`object` explicitly in `required` returned a valid `reported_at` entity link.
These are single controlled probes, not measured generalization.

The ontology is broad because it also covers ethnographic production,
linguistic observations and project hypotheses. Show an archaeology-paper
*prompt profile* with perhaps 8–12 relevant predicates while keeping the full
validated ontology available. Add a new predicate only when a labelled paper
claim cannot be represented without distorting its subject, object,
attribution or scope. Use reviewer-approved examples to decide that, rather
than creating edges to hit a graph-density target.

## Recommended implementation order

1. Build a small expert-labelled evaluation set spanning each paper's abstract,
   methods, catalogue, typology, dating and interpretation sections. Mark
   exact entity spans and source-supported triples/attributes, including
   explicit negatives and uncertainty.
2. For Chinese text, choose short source sections with per-section mention
   budgets. Have the model propose surface strings and nearby context; resolve
   exact offsets deterministically against the unchanged source. Reject
   ambiguous/unmatched strings. This avoids asking a small model to choose
   positions from hundreds of one-character CJK tokens.
3. Split relation extraction into two typed lanes: entity links with a schema
   that **requires `object`**, and literal attributes with one that **requires
   `value`**. Apply a short paper-specific predicate menu based on validated
   entity types and section purpose. Retain full ontology and exact-source
   validation. A bounded repair request may address malformed output, but
   never convert missing targets into facts automatically.
4. Anchor claims to exact source offsets, including OCR line breaks. Show
   literal attributes as chips or table rows beside their entity, and keep
   entity-to-entity lines for evidenced relations. Preserve source-specific
   identities and researcher review before cross-document alignment.
5. Compare V1 against a new versioned method on the labelled set. Promote only
   after measuring mention boundary accuracy, accepted claim precision,
   recall by predicate, link count per source section, incomplete coverage,
   and time/model calls. A higher raw entity or edge count is not a success
   criterion.

No ontology schema, provider version, deployment configuration or production
graph was changed by this diagnosis. Existing V1/V2 run identities remain
immutable.
