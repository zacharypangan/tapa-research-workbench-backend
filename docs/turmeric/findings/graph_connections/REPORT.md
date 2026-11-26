# Connections between the document graphs and the turmeric findings

Draft, 27 Nov 2026 (TUR-F6). Every row is `draft_awaiting_review`. Nothing here was accepted in the Workbench, and no saved graph was changed.

## What was done

1. Downloaded every saved graph from the turmeric Workbench that has candidates: **37 runs, 3,284 entities, 2,021 relations**. Most come from the 15–16 Nov GPU pass. The graphs link word forms to languages, senses and plants.
2. Matched every word form against the findings' own data:
   - Table 5 sets A–E (TM);
   - the KR2007 forms for `*kúnij` and `*temu` (KU);
   - the K2010 *Alocasia* and *Cyrtosperma* forms (AL, CY).
   It also picked out forms whose senses mention turmeric, dye, yellow, powder, taro or ginger, and every borrowing or trade relation.
3. Read the source text around each hit, using the page and passage recorded with it. A text search of the same sources then found entries the graphs had missed.

The results are in `connections.csv` (40 connections, each with a source, page and finding) and `quackenbush_table5_check.csv` (22 Table 5 rows checked against Quackenbush 1968). Page numbers are PDF page indexes in the Workbench extraction, not printed page numbers.

## The main results

### 1. Quackenbush 1968 is now checkable: 22 Table 5 rows

All 22 Table 5 rows that cite Quackenbush 1968 are `not_checked` in `table5_dataset/corroboration.json`, because the appendix word list could not be read during the 16 Nov check. The Workbench extraction of B34 contains that appendix (PDF pp. 202–203: item 470 *Cyrtosperma*, 471 sweet potato, 472 turmeric plant, 473 turmeric powder). The dialect key is on pp. 43, 55 and 93: 1 Sonsorol, 2 Tobi, 3 Ulithi, 4 Mogmog, 5 Woleai, 6 Ifaluk, 7 Satawal, 8 Saipan, 9 Pulawat, 10 Pulusuk, 11 Pullap, 12 Namonuito, 13 Murilo, 14 Nama, 16 Fanapanges, 17 Moen.

Results for the 22 rows:
- **8 rows match by dialect:** Sonsorol `galowa`, Pulawat/Pullap/Satawal `jafan`, Nama `jafen`, Pulawat `tajiko`, Tobi `gaaŋ`, and Woleai `jangoshig`.
- **10 rows have the form present** but an unclear row: the OCR flattened the table columns of item 473.
- **4 rows need the page image:**
  - T5-14 Sonsorol `teik` is not visible.
  - T5-15 Woleai `taig` is not visible, but Sohn and Tawerilmang give it independently.
  - T5-22 Chuuk `teik`: Quackenbush seems to read `tejuk`.
  - T5-25: Table 5 prints `jango[shing]`, while Quackenbush and Sohn both have `-shig`.

Not in Table 5: **Tobi `cawyrijong` 'turmeric plant'** (item 472, row 2). It does not look cognate with any of sets A–E.

### 2. TM4 (set C and exchange) gains a reconstruction and an ethnographic statement

- **Bender et al. 2003 (B06, p. 18)** reconstruct **PCK `*daiko` 'turmeric'**. Reflexes: Chuukese `teyuk`/`teyik` 'cosmetic made from turmeric', Pulawat `tayk` 'prepared turmeric', Woleaian `taigo`. Set C is therefore a Proto-Chuukic word for the prepared product. That fits TM4: the product term starts in Chuuk and spreads west.
- **Lessa 1977 (B28, p. 20)**, on Ulithi: the root is made into turmeric "employed as a dye and a cosmetic", and the powder is "valuable as an offering to ancestral ghosts and as tribute to Yapese chiefs". This is first-hand support for linking the product's spread to the tribute and exchange system (sawei).
- **Sohn and Tawerilmang 1976 (B42, p. 336):** Woleaian `taig` means 'turmeric' and also 'to apply turmeric on one's body', with the note "rang in Faraulep dialect". This is a second source for T5-15 and T5-42.

### 3. TM6 (set D `*yaŋo`) survives in Woleaian colour words

- Sohn and Tawerilmang give `yangoshig` 'a kind of swamp plant (curcuma)', which supports T5-25.
- They also give **`yangoyang` '(to be) yellow, of ginger color'** and **`geyangoyango` 'make it yellow, dye it in yellow dye'**.
- So in the western Central Carolines the `*yaŋo` root lives on as colour and dyeing vocabulary as well as the plant name. That strengthens TM6 ("came with the settlers as far as the western Central Carolines").
- Ross 1996a (B38, p. 54) lists Woleai `yaŋa` glossed **'ginger'**: a third meaning to account for.
- More set D attestations: Pohnpei `ong` (Lessa; Glassman 1952 p. 109, with variety names in `ong-`), Mokilese `oang` (Harrison and Albert 1977), and Samoan `Ango` (Safford 1905 p. 251).
- **Check:** Bender et al. 2003 (pp. 52, 89) appear to give a PMc etymon for 'curcuma, turmeric, ginger, yellow', which the OCR shows as `*aro`. If the page image reads `*aŋo`, set D is reconstructed at PMc level with a 'yellow' meaning. Read the image before using it.

### 4. TM7 and TM8 (set E `*deŋ(w)a`): powder, colour and Yap

- Woleaian `rang` 'turmeric, yellow or orange-colored baby powder' supports T5-41 and TM7's narrowing to a powder. The same dictionary has `rangerang` 'yellow' and `gerenga` 'make it yellow': set E also became a colour term. That is an Oceanic parallel to KU8 (`*kúnij` > 'yellow' in the west).
- **Bender et al. 2003 p. 52: PMc `*reŋa` 'turmeric color'** (OCR `*rerja`). TM8 derives Yapese `rɛːŋ` from exactly this.
- Kubary 1895 (p. 135) gives the Yapese name **"Ren"**, and in the same passage the Pohnpeian `Ceneon` 'leaf of the Eon (Curcuma)'. That puts set E in Yap and set D in Pohnpei in one 19th-century source.
- Ross 1996a p. 54: PEOc `*reŋ(w)a` 'prepared turmeric (?)', with Rennellese `ŋeŋa` 'prepared turmeric', Mota `rereŋa` 'yolk; yellow colour' and Tongan `eŋa`. Wolff 1994 (fn. 18) cites Tongan `enga` and Samoan `lenga` 'turmeric powder'. Both fit KU11 (French-Wright: `*deŋ(w)a` = the powdered product).

### 5. TM3 (set A): an 1895 attestation for Palau

Kubary 1895 (p. 258): `Kossöl` (Curcuma root) is rubbed on after coconut milk. This is an independent, early attestation of set A in Palau (T5-04 cites McManus 1977). Kubary also records turmeric powder prepared when a chiefly title is taken up (p. 260), and dance regalia rubbed with it by certain families (p. 271). These are status uses beyond the women's cosmetic use in TM7.

### 6. KU (`*kúnij`, `*temu`)

- **KU8:** Wolff 1994 (p. 3) says Malay `kuning` 'yellow' is not inherited. The colour word comes from the plant name (Malay `kunyit`). That is the same direction as KU8, from an independent author.
- **KU6:** Wolff (p. 11) lists `[temu]` 'Curcuma spp.' among plant names that spread through Indonesia into the Philippines with irregular reflexes.
- **KU7/KU12, check:** Wolff's `*temu` entry (p. 27, fn. 33) lists Malagasy `tamu-tamu` 'Curcuma' together with Fijian `damu-damu` 'red, brown' and Tongan `tamu-tamu` 'be red'. KR2007 treats the Oceanic forms as chance resemblances, so read fn. 33 to see how Wolff treats them.
- **KU9 (transfer to a similar plant):** there are two more ginger-to-turmeric cases. Panay `lampuyang` 'turmeric' comes from a ginger name (Wolff p. 21). Arosi `ria` and Kwaio `lia` 'turmeric' come from PSES `*ria` 'ginger' (Ross 1996a p. 54).
- **KU10:** Bennett 1840 (pp. 140, 328, 332) describes Society Islands tapa stained bright yellow with turmeric root, and Marquesan house plots and a yellow skin cosmetic.

### 7. AL and CY

- **AL4:** Wolff (p. 18) gives Puyuma `bira'` 'leaf' within the `*biRaq` set. This is a third Formosan plant-to-leaf shift, beside Amis and Paiwan.
- **AL1, AL5:** Wolff's `*biRaq` reflexes (Ilokano, Makassar, Toba Batak `bira`; Malagasy and Fijian `via`) independently match K2010 Table 1.
- **AL2:** Safford 1905 (p. 216) records `kape`/`'ape` for *Alocasia* in Samoa, Rarotonga, Tahiti, Hawaii and Easter Island, and `kap` for a yam in the Carolines.
- **CY2/CY4:** Quackenbush item 470 has *Cyrtosperma* `bwuragA`, `bwurdg`, `bwélog`, `bwulag`, `bwula`, `pwula`, `pwuna` from Sonsorol to Moen. These are pʷulaka-type forms across western and central Micronesia, and should be compared with `k2010/cy_*`.

## Open questions and limits

- **Chamorro:** Safford gives `Mango` (Guam) for *Curcuma longa*, and `Mango halom-tano` 'wild turmeric' for *Canna indica*. Chamorro is not in the findings, and a link to `*yaŋo` would need a specialist.
- **Source to obtain:** Intoh 2005, *Cultural significance of turmeric (Curcuma domestica Val.) in the traditional society of Micronesia* (cited in Intoh 2007).
- **The graphs are unreviewed machine candidates.** In Quackenbush they labelled sweet-potato words (`kamuuti`, `kémooti`, from Spanish *camote*) as turmeric, because the table columns are interleaved. Several forms are OCR-damaged (`goco1`, `*rerja`, `*aro`). Every connection above was re-read against the source text, but anything used in a finding should also be checked against the page image.
- **Coverage:** only the documents with saved graphs were analysed. 16 attached files still need a fresh graph, and 37 references have no attached document. Kitalong 2011, Odango 2012, Karakita 2016, Müller 1917 and the NTBG specimen have little or nothing in their graphs yet.
- **Typo:** Table 5 cites "Harrison and Adbert 1977"; the source is Harrison and Albert.

## Re-running after the library backfill

```sh
D=/path/to/scratch
python3 -I scripts/fetch_graphs.py $D/graphs
python3 -I scripts/connect_graphs.py $D/graphs .. $D/connections.json
python3 -I scripts/context_windows.py $D/graphs $D/connections.json $D/extracted $D/contexts.json
```

`fetch_graphs.py` reads the hosted API one request at a time and skips graphs it already has. The output lists new hits by finding. Add the ones that survive reading to `connections.csv` as new GC rows.
