# K2010, claim by claim: report (TUR-K10-AUDIT, Phase 7)

7 Dec 2026, Claude Code. Draft for the owner's review. Plan and verdict scale: [PLAN.md](PLAN.md).

Every sentence, footnote, table note, figure and table of Kikusawa (2010), *The Movement of People and Plants in the Pacific* (unpublished manuscript, Library `ab4bb80f`), is an item here. Each item has a verdict, a reason in plain language, and links to the evidence behind it. Statements are our restatements. The paper's wording appears only as each item's opening words, used as a locator, and each source excerpt is at most 300 characters. **Every verdict is a proposal, not a finding.** All items are drafts. The hosted inquiry is public, by the owner's decision of 7 Dec 2026.

## At a glance

| | Items |
|---|---|
| Sentence-level items (body sentences split where they make two assertions, plus footnotes and table notes) | 148 |
| Figures | 16 |
| Tables | 6 |
| **Total** | **170** |
| Evidence links (`trace.csv`) | 578 |
| Source extracts (`source_extracts.csv`): 56 from sources held in the Library, 21 from open databases and publications | 77 |
| Works in the reference list or cited, mapped to their holdings (`references.csv`) | 49 |
| Discrepancies found in this audit (`discrepancies.csv`, KD-01–22), plus DX-01–11 from the findings package | 22 + 11 |
| Computed checks (`checks.py` → `checks.json`) | 7 |

### Verdicts, 148 sentence-level items

| Verdict | Items | Meaning |
|---|---|---|
| framing | 36 | A question, signpost or summary; nothing to check |
| partly_supported | 29 | Part holds; the part that does not is named |
| follows_if | 20 | A reasonable inference, given a stated condition |
| supported_external | 19 | An open database or publication says it |
| supported_held | 12 | A source we hold says it; the passage is recorded |
| not_checkable | 11 | Rests on something we do not hold |
| leap | 8 | Goes further than the evidence shown |
| differs | 6 | A source, or the paper itself, says otherwise |
| supported_paper_data | 4 | The paper's own tables show it, and a computed check agrees |
| author_speculation | 3 | The author marks it "I speculate" or "may" |

Of the 112 items that make a checkable assertion, 35 are supported outright, 49 are partly supported or follow only on a condition, and 14 go beyond the evidence or are contradicted by it.

- **Figures** (16): partly_supported 6, not_checkable 3, framing 3, leap 2, supported_held 1, supported_paper_data 1.
- **Tables** (6): partly_supported 4, supported_external 2.

## The sentence named in the request (p. 6)

The sentence splits into three items:

| Item | What it asserts | Verdict | Why |
|---|---|---|---|
| K10-p06-03 | Some reflexes of \*biRaq do not mean the plant. | **supported_held** | Li 1994 (held) §3.3 and fn. 45 give the shift 'Alocasia' > 'leaf' in most Formosan languages; set #21 lists the 'leaf' forms. The ACD adds Amis 'leaf used to wrap betel nut', Paiwan 'leaf used in rites', and Philippine meanings 'oversexed' and 'aphrodisiac'. |
| K10-p06-04a | Such forms need a change of meaning. | **follows_if** | Holds only if each form is a regular reflex of \*biRaq₁ and not of the homonym \*biRaq₂ 'semen'. Amis and Paiwan sit in the ACD's \*biRaq₁ set. |
| K10-p06-04b | The change "often" reflects cultural or historical facts. | **partly_supported** | Culture is the motive in the Formosan cases: Li ties 'leaf' to wrapping groceries in Alocasia leaves (Wolff repeats this). Amis 'betel wrapping' and Paiwan 'rites' fit too. But other shifts in the same set come from a property of the plant: its itch gives 'sexual itch', 'oversexed', 'aphrodisiac'. For most Formosan languages the new meaning is plain 'leaf'. "Often" rests on three cases. **What would settle it:** classify every non-plant gloss in the ACD \*biRaq₁ set by its motive. |

## Where the paper goes further than the evidence (leap, 8 items + 2 figures)

| Item | Claim (restated) | Missing step | What would settle it |
|---|---|---|---|
| K10-p01-07 | Reconstructed plant words show when and where people began to *use* a plant. | A name shows that people recognised the plant, not that they used it. The paper's own data name plants that were little used (Ifugao 'food for pigs', Chamorro 'inedible taro'). | Reconstructed words for planting, harvesting or preparing the plant, or dated starch grains and plant remains |
| K10-p02-04 | Either way, word histories show how plants moved. | A word can move without its plant (Malagasy via moved to a native aroid), and a plant can move without its name. | Archaeobotanical or cultivar-genetic data |
| K10-p10-09 (and K10-F9, K10-F10) | pʷulaka went from Micronesia to the Admiralties, not the reverse. | Most Admiralty languages lose final vowels (Ross 1988), so an inherited \*pulaka would become pulak anyway. The missing vowel therefore says nothing about direction. Aua fuula and Mussau ulaa keep the vowel (DX-06). | The Admiralty data in Kikusawa 2003, and whether Proto-Admiralty kept final vowels |
| K10-p12-02 | Cyrtosperma cultivation let people settle the atolls. | No dates are given for atoll settlement or for the start of pit cultivation. | Archaeological dates for both |
| K10-p12-07 | Turmeric came with the first Austronesian settlers of Micronesia. | Turmeric is a sterile cultigen from India, so someone carried it, but the paper gives no evidence of who or when. | Early turmeric remains in Micronesia, or proof that the Set D words come from the first settlers |
| K10-p15-11 | Set B (the plant) stayed near Chuuk; Set C (products) spread from Chuuk. | Set B plant words occur on atolls where the plant hardly grows. Set C may be inherited (PCK \*daiko), not spread with a product. The extent of the sawei network is not sourced. | Regular Chuukic correspondences for Set C (Bender et al. 2003), and the history of the turmeric trade (Alkire 1978, Krämer) |
| K10-p16-07 | Set A was already established in the west before Set D could replace it. | The order of events is read from where the words are found; no dates are given. | Dating of the loanwords, or archaeological dates for Palau–Yap contact |
| K10-Pi | Principle i: regular correspondences reflect the initial migration. | A regular reflex shows inheritance within its own subgroup, not that the word dates to the initial migration. The paper's own \*kape is regular in Polynesian yet a later word (KD-13). | A condition that the correspondence holds across primary branches |

## Where a source, or the paper itself, says otherwise (differs, 6 items)

| Item | The paper | The evidence |
|---|---|---|
| K10-p08-13 | No Proto-Oceanic word for Cyrtosperma can be reconstructed. | Ross 1996a (held) reconstructs POc \*bulaka, and POLLEX puts PULAKA at Oceanic. K2010's argument (PMc \*pʷ against \*p elsewhere, and the Admiralty final vowel) is in Kikusawa 2003, which we do not hold. (KD-20) |
| K10-p12-01 | Cyrtosperma cultivation developed on the Micronesian *high islands*. | KR2007 (same first author, p. 339) says *atolls* (DX-09). |
| K10-p17-01 | Atolls without turmeric lost their yango-like words. | Table 5 itself shows that Woleai, Ifaluk and Mokil keep yango-like forms. KR2007 p. 351 says turmeric grows, if poorly, on atolls. (KD-05, KD-14) |
| K10-fn09 | The "Proto-Micronesian" form is really Proto-Chuukic-Ponapeic. | Bender et al. 2003 give PMc \*pʷulaka₂ at Proto-Micronesian level. (KD-21) |
| K10-fn10 | "Proto-Lovongai-Nalik network" is attached to Proto-Polynesian. | Lovongai and Nalik are New Ireland languages; the note looks attached to the wrong subgroup (DX-07). |
| K10-fn12 | Turmeric is not used as a condiment in Micronesia or Polynesia. | Pohnpei: used to flavour soups (Glassman; Lessa), and leaves are cooked with meat (Lee Ling). Yap: grown as a spice (Falanruw). Tikopia: edible flour. |

## What we could not check (not_checkable, 11 items + 3 figures)

| Item | Rests on | To settle it |
|---|---|---|
| K10-p04-09 | Geraghty (p.c.): \*kape from a word for 'string' | A published etymology; POLLEX KAPE.1 has no such note |
| K10-p05-04, K10-T3-n2 | Kiribati kapi, kabe are loans | The Kiribati columns in Table 3 do not match the forms (KD-12). **We can do this ourselves:** take the regular Kiribati reflexes of POc \*k and \*p from Bender et al. 2003 (held) and test the two forms. |
| K10-p10-04 | Other sounds such as \*r and \*l mismatch too | None of the three proto-forms has an r (KD-10); needs Kikusawa 2003 |
| K10-p15-03 | Ross: Yapese guchol is from an older Palauan | Ross 1996b. KR2007 p. 351 repeats it, but shares an author. |
| K10-fn01 | Earlier version given at the 2009 Taitung symposium | The symposium programme; the 2009 slides do not name it |
| K10-fn03 | \*R is perhaps a uvular r | Ross 1992 |
| K10-fn07 | Beaujard 2003 and Sakiyama 2009 make similar comments | Beaujard 2003. The Sakiyama 2009 we hold has no such passage, so it may be a different Sakiyama work (1991, 1999). |
| K10-fn08 | Near and Remote Oceania (Kirch 2000: 5–6) | Kirch 2000; its reference-list entry is cut off |
| K10-T3-n1 | Tongan via is borrowed from Fijian | Whistler 1991: 58. Neither the ACD nor POLLEX has Tongan via. |
| K10-T4-n2 | Merina kira varies with vira | Beaujard 1998: 62 |
| K10-F1, K10-F2, K10-F6 | The tree, the NME 2007 map, Barrau's map | A published tree to compare with; NME 2007; Barrau 1956 |

## What follows only on a condition (follows_if, 20 items)

These are reasonable inferences. Each holds only if its condition does, and the condition is recorded as an assumption in the item's reasoning. The conditions come in three kinds:

- **Inheritance versus borrowing** (K10-p02-01, -02, -03, K10-p10-05, K10-Pii): an irregular form points to borrowing only once sporadic change, analogy, taboo replacement and a wrong correspondence set are ruled out. A regular form shows inheritance only within the subgroup where it is regular.
- **Word and plant** (K10-p01-06, K10-p04-02, K10-p07-10b, K10-p08-09, K10-p12-03, K10-p15-04): naming a plant shows that people recognised it, not that they grew or carried it. The ACD glosses \*biRaq₁ only to genus.
- **Particular histories** (K10-p04-08b, K10-p07-11, K10-p08-03, K10-p10-02/-03, K10-p16-06, K10-p17-03, K10-p06-04a, K10-p01-13): for example, whether PMc \*pʷ can arise from \*p before \*u. If it can, the Cyrtosperma argument (K10-p10-02/-03) loses its basis.

## Figures and tables

- **Figures 12–16** (the turmeric maps) were checked circle by circle against Table 5 (TUR-13, reused as check C6):
  - Figure 13 lacks a circle at Satawal.
  - Figures 13 and 14 place some atolls only roughly.
  - The captions of Figures 15 and 16 name Table 6 where they mean Table 5 (KD-06).
  - Figure 16 circles Pohnpei and Mokil, which have no Set E row.
  - Figure 16 also confuses Fais and Faraulep.
- **Table 1:** 19 of 20 forms match the ACD. Roti wiraʔ differs (ACD fia).
- **Table 3:** all 7 Polynesian forms match POLLEX \*kape. Tongan via is in neither the ACD nor POLLEX.
- **Table 4:** all six Malagasy compounds are built on a Colocasia word. Richardson 1885 glosses saombia as Typhonodorum, not Alocasia (KD-17).
- **Table 5:** rows from held sources were checked (Quackenbush, Woleaian, Pohnpei earlier; Lessa, Sohn & Tawerilmang, Sauchomal, Tryon & Hackman, Müller here), with spelling and citation slips (KD-07–09). The Philippine 'thango' is the Fijian name in Safford 1905 (KD-16). Rows from Barrau 1961, Gifford, Christiansen, Hijikata, McManus and Workman rest on sources held only as citations.
- **Table 6:** Ross reconstructs the second word only for Proto-Eastern Oceanic (KD-19). The ACD glosses PMP \*leŋa as 'sesame', not 'name of a plant' (KD-22).

## Discrepancies

`discrepancies.csv` (KD-01–22) adds to DX-01–11 in `findings/k2010/discrepancies.csv`:

- **Typos:** KD-01, -02, -04, -09.
- **Internal inconsistencies:** KD-03, -05, -06, -10, -11, -12, -13, -14.
- **Citations:**
  - Hijikata is printed 'Hidikata'.
  - The Mokilese co-author is misspelled ('Adbert' for Albert).
  - Three works are cited but not in the reference list: Geraghty p.c., Rehg p.c., Kikusawa & Intoh in prep.
  - Takayama 1993 is listed but never cited.
  - The Kirch 2000 entry is cut off (KD-07, -08, -15).
- **Against sources:** KD-16–22.

## Sources to obtain

The table is ranked by how many items each source would settle. Only 13 of the 49 works are held with text; 29 are held as citations only.

| Source | Settles |
|---|---|
| **Kikusawa 2003** (the Cyrtosperma study) | K10-p01-03, -p08-13, -p08-14, -p10-01, -p10-04, -p10-09, -p12-01; Figures 8–10. The whole Cyrtosperma section summarises it. |
| Bender et al. 2003 correspondence tables (**held**, not yet computed) | K10-p05-04, K10-T3-n2, K10-p15-11 (Set C as a regular Chuukic reflex) |
| Archaeology: dates for atoll settlement, pit cultivation and turmeric remains since 2010 | K10-p01-07, -p02-04, -p12-02, -p12-07, -p12-09, -p16-07 |
| Ross 1996b | K10-p15-03 |
| Beaujard 1998, 2003 | K10-fn07, K10-T4-n2, Table 4 |
| Boiteau et al. 1997; Bown 2000 | K10-p07-06/-08, K10-T4-n1, K10-F4 |
| Alkire 1978; Krämer (Chuuk volumes) | K10-p15-11, -p15-12 (sawei and the turmeric trade) |
| Whistler 1991 | K10-T3-n1 |
| Luomala 1974 | K10-p05-03 |
| McManus 1977 | K10-p17-05 |
| Barrau 1956, 1961 | K10-F6, Table 5 Set D rows |
| Kirch 2000; Ross 1992; NME 2007 | K10-fn08, K10-fn03, K10-F2 |
| French-Wright 1983; Geraghty 1990; Clark 1986 | Table 6, K10-p16-02. We read them only as reported in POLLEX and Ross 1996a. |

Geraghty's and Rehg's personal communications cannot be obtained in print. They stay not_checkable unless the owner knows of a published version.

## What was checked, and how

- **Held texts.** We read each passage a claim needs, in the Library text layer, OCR or page image. The 56 extracts cover:
  - Li 1994; Wolff 1994; Ross 1996a; Ross 1988; Bender et al. 2003;
  - Glassman 1952; Lessa 1977; Sohn & Tawerilmang 1976; Sauchomal et al. 2018; Müller 1917;
  - Intoh 2007, 2017; KR2007; the 2009 slides; Karakita 2016;
  - Safford 1905; Richardson 1885 (one entry); Sakiyama 2009;
  - Tryon & Hackman 1983; Lee Ling; Falanruw 2015; Kitalong et al. 2011; Farley et al. 2018;
  - the NTBG herbarium record.
- **Open databases.** We kept 21 snippets, with URL and date:
  - ACD \*biRaq₁ (cognate set 25504) and an ACD search;
  - POLLEX KAPE.1, PULAKA and AGO.A;
  - WCVP distributions through GBIF, and GBIF occurrences;
  - malagasyword.org;
  - Serva et al. 2012 and Crowther et al. 2016 (Madagascar settlement date).
- **Computed checks** (no model, no network):
  - C1: Table 1 against the ACD.
  - C2: reflexes in the text against the ACD.
  - C3: Table 3 shapes.
  - C4: Table 4 compounds.
  - C5: Sets A–E, with distances from Chuuk. Set B lies within 518 km; Sets A and C reach Sonsorol at 2,169 km.
  - C6: Figures 12–16 against Table 5.
  - C7: citations against the reference list.
- **Not checked:**
  - Table 2's PSES and PSCV rows;
  - the 'shiny, frilly leaves' description;
  - the identifications in the photographs (Figures 3–5);
  - Figure 1 against a published tree;
  - the Malagasy dialect correspondences behind viha and vihana;
  - Richardson 1885 beyond one entry;
  - the Kiribati correspondences (see above).

### Gaps on the outside

- **POWO** refused automated requests (403). It was not worked around; WCVP data came through GBIF instead.
- **pollex.eva.mpg.de** has an expired certificate, so pollex.org.nz (the same data) was used.
- **Crowther et al. 2016:** the full text was not available, so only the abstract was used.
- **Turmeric archaeobotany since 2010** was not searched systematically.

## Rebuild and tests

Run from the backend root (`tmp/linguist-phase1/backend`). Use a Python that has the backend dependencies; `stling_backend/.venv` works.

```bash
python3 -I docs/turmeric/k2010-audit/inventory_check.py "<path to the K2010 PDF>"
```

```bash
python3 -I docs/turmeric/k2010-audit/checks.py --check
```

```bash
python -m app.inquiry --root /tmp/k2010-audit-store audit-paper docs/turmeric/k2010-audit
```

```bash
python -m unittest test.test_inquiry_paper_audit
```

- **Inventory check:** 120 body sentences; 148 inventory items (129 body items, 19 footnotes and table notes); 0 problems.
- **Build:** `audit-paper` creates the private draft inquiry `k2010-claim-audit`, with:
  - 170 claims, 171 records, 409 links;
  - 132 reasoning analyses, all current.

  It never makes a release, and it refuses a label that already exists.
- **Save order:** the builder saves each premise's analysis before the claims that rest on it. Otherwise the explorer marks those claims "needs reconsideration".
- **Tests:** the 8 tests pass, and the related inquiry suites pass too.
- **Explorer check:** a local release (scratch store only) renders in the explorer, at `?view=findings&inquiry=k2010-claim-audit`. Each item shows its verdict, reason, conditions, open questions and linked excerpts, marked draft.

## Status

The audit is complete. On 7 Dec 2026, with the owner's go, it was imported privately into the hosted Workbench as `k2010-claim-audit` (`inq_31e2399a01ef`). The import is all draft and makes no saved edition; its content digest matches the local build. Later the same day the owner said "make it public": the hosted inquiry is now public (revision 3), with its notice reworded to drop "keep private". Its content did not change. The receipt and undo steps are in `tmp/turmeric-k2010-audit-import-2026-12-07/README.md`.

On the owner's go ("make it have a full explorer page presenting all the analysis"), the hosted inquiry now has 13 argument pages and one saved edition, `rel_fc4ace2f4953` (drafts included, revision 4).
- The pages restate this report, with every item grouped by verdict.
- Each reasoning block shows the item's full analysis and evidence.
- The explorer: https://tapa-turmeric-workbench.vercel.app/?view=findings&inquiry=k2010-claim-audit (add `&explorer=pages` for the pages).
- The pages are built by `tmp/turmeric-k2010-audit-import-2026-12-07/edition_pages.py`, outside the package.

Nothing is committed yet. The builder still creates the inquiry private, with no pages; visibility, pages and edition are added afterwards.
