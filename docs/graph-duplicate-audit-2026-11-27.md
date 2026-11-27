# Duplicated concepts in the document graphs: audit and integration (27 Nov 2026)

TUR-G5. This is a read-only audit of the 30 graphs the site shows: one chosen run per attached file, with 3,349 concepts and 2,038 relationships. It led to matcher changes in `app/repository/concept_matching.py`. The script is `scripts/audit_graph_duplicates.py`.

## What was found

| Kind | Extent | Examples |
|---|---|---|
| **Repeats inside one document** (the extractor makes one node per passage) | 584 extra nodes, 17% of all concepts | Safford 1905: "Guam" (language) ×57, "Philippines" ×48. K2010: sense "turmeric (plant)" ×18. Tryon: "Poro" and "Kokota" ×9. Lessa: Truk ×8, Ifaluk ×7. |
| Shared across documents, already joined by the live matcher | 58 groups | Yap across 9 documents, Ponape 8, Woleai 6, the sense "turmeric" 7, POc 4 |
| Word-form spelling artefacts across documents | 9 pairs | OCR `ga1owA`/`galowa`, `goco1`/`gocol`, `b1ab1anga`; hyphens `damu-damu`/`damudamu`; homonym number `rang1` |
| `ng` versus `ŋ` | 3 pairs | `raang`/`raaŋ`, `gaang`/`gaaŋ`, `kuning`/`kuniŋ` (Quackenbush or Wolff against K2010 and Table 5) |
| Same name, different type | 29 names | Yap: language ×13, place ×3. "turmeric": sense, referent and word form. Malay, Truk, Woleai, Philippines. |
| Plural or variant names | 8 pairs | Palau/Palaus, Philippine/Philippines, fruit/fruits, seed/seeds |
| Same spelling, different languages (correctly kept apart) | 17 | `ango` (Tongan ≠ Samoan), `kape`, `uto` |
| Reconstruction against attested form (correctly kept apart) | — | `*aŋo` ≠ `aŋo` |

## Changed in this commit

1. **Repeated mentions inside one document become one node.** The match must be exact: same type, same name and compatible scope. Word forms also need the same language. Fuzzy matches still need two different sources. Such a node says "Repeated mentions · Mentioned N times in this source". It counts as one account and is never shown as corroboration. Two runs over one document also count as one account.
2. **Word-form spelling artefacts no longer split a form.** Hyphens and spaces are ignored. A trailing digit is read both as a homonym number (`rang1` = `rang`) and as an OCR `l` (`goco1` = `gocol`). OCR digits between letters read as letters (`b1ab1anga` = `blablanga`). Accents, length, glottals, `ŋ` and the asterisk still distinguish forms, and the same-language rule still applies.
3. The view reports the two counts separately: `shared_groups` (across documents) and `repeat_groups` (within a document). The page states each.

**Effect on the real graphs:**
- single-document views: 3,349 → 2,808 nodes (−541). Safford 728 → 522, Tryon 176 → 97, Lessa 162 → 113, K2010 146 → 102.
- all documents together: 3,349 → 2,701 nodes, against 3,011 with the previous matcher; 60 groups span several documents.

**Tests:** the full backend suite passes (823). One earlier expectation changed on purpose: two runs over one document now merge for viewing, as one account.

## Decisions for the owner (not implemented)

1. **`ŋ` = `ng`?** It would join the set E powder forms `raang`/`raaŋ` and `gaang`/`gaaŋ` (Quackenbush against Table 5), and `kuning`/`kuniŋ`. Codex kept them apart because some transcriptions write [ŋg] as `ng`. A per-source rule ("this source writes ŋ as ng") would be safer than a global one.
2. **A place and the language named after it** (Yap, Truk, Woleai, Malay). Merging would mix two kinds of thing. A visible "same name" link between them would let the views meet without merging.
3. **Plural or variant names** (Palau/Palaus, fruit/fruits). Easy to add for places and meanings, at a small risk of false matches.
4. **English words mistyped as word forms** ("turmeric", "bark", "dye", "turmeric root" as WordForm). This is an extraction issue. These stay unjoined, which is correct, but the graphs show them as foreign words.
5. **Language abbreviations specific to one source** (Sakiyama's "Mer.", "Betsil", "Tandr."; Ross's "PNS", "NNG", "MM"). They join within each document now. Joining them across documents needs a curated abbreviation table for each source.
EOF
echo ok