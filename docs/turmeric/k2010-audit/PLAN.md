# K2010, claim by claim: a reverse-engineering inquiry (TUR-K10-AUDIT)

4 Dec 2026, Claude Code. Owner request: "add another inquiry but this time just reverse engineer this paper alone, make sure that each figure, each claim can be traced and checked … based on the sources that we have in the system … if it is not possible or too much of a jump, we must also indicate that." Plan first, then execute in phases.

## The paper

Kikusawa, R. *The Movement of People and Plants in the Pacific: Reconstructing Culture-History Based on Linguistic Data.* Supplied manuscript, Library material `ab4bb80f` (20 pp., with Word tracked-change marks). It is unpublished, so the inquiry was built **private**. On 7 Dec 2026 the owner made the hosted inquiry public.

## How it differs from the existing inquiries

`turmeric-findings` holds 33 findings summarised across three papers (K2010, the 2009 slides, KR2007). This inquiry holds **one paper only**, broken down to the **sentence**: every assertive sentence, figure, table, table row and footnote becomes an item. Each item is traced to its evidence and given a verdict. The existing transcriptions and checks are reused as evidence, and each reused item says where it came from. The baseline inquiries are not changed.

## Unit of analysis and identifiers

| Item | ID | Example |
|---|---|---|
| Sentence-level claim | `K10-p<page>-<n>` (page of the PDF where the sentence starts; n = order on the page) | `K10-p06-03` = "Among the reflexes of \*biRaq …" |
| Footnote | `K10-fn<n>` | `K10-fn06` (Wolff 1994) |
| Figure | `K10-F<n>` | `K10-F15` |
| Table, row | `K10-T<n>`, `K10-T<n>-<row>` | `K10-T1-17` (Roti) — existing IDs kept |
| Concluding principle | `K10-P<i>` | `K10-Pii` |

A sentence with two separate assertions is split (`K10-p06-04a`, `-04b`). Questions and signposting ("What can be inferred from this fact?") are kept as `framing`, so the inventory is complete, but they are not checked.

## What each item records

1. **Where:** page, paragraph, the first words of the sentence (to find it in the PDF), and the PDF page image.
2. **Kind:** `observation` (data the paper shows) · `cited_fact` (attributed to a named source) · `method_premise` · `author_inference` · `author_speculation` (flagged by the author: "I speculate", "probably", "may have") · `generalisation` · `framing`.
3. **What it rests on:** the paper's own tables, figures and earlier sentences (`depends_on`), and its cited sources.
4. **Where the evidence is in the system:** the Library material (and whether we hold the file and its text layer), records in the findings package (K2010 transcription, Table 5 dataset, figure checks, ACD comparison), and earlier source checks.
5. **Checks run** (below), each with its inputs, so it can be re-run.
6. **Verdict**, with a reason in plain language and the evidence used.

## Verdicts

| Verdict | Meaning |
|---|---|
| `supported_held` | A source held in the system says it, and the passage is recorded. |
| `supported_external` | An open database or publication outside the system says it (URL, date, short snippet). |
| `supported_paper_data` | The paper's own tables or figures show it, and a computed check agrees. Source not yet checked. |
| `partly_supported` | Part holds; the part that does not is named. |
| `follows_if` | A reasonable inference from checked premises, given a stated assumption. The assumption is recorded. |
| `leap` | It goes beyond what the evidence shows ("too much of a jump"). We record the missing step and what evidence would close it. |
| `differs` | A source or the paper itself says something different. |
| `not_checkable` | It rests on something we do not hold or cannot see (p.c., fieldnotes, an in-prep paper, a source not in the Library). We record what would be needed. |
| `author_speculation` | The author marks it as speculation. Only whether it is plausible is noted. |
| `framing` | Nothing to check. |

A verdict is a draft judgement for the owner to review, not a finding. Every item stays `draft`. Model or search output is a lead until a source page is read.

## Phases

### Phase 0 — Set-up
Plan (this file), coordination claim `TUR-K10-AUDIT`, and the package folder `docs/turmeric/k2010-audit/`. Work is in the live backend line (`tmp/linguist-phase1/backend`, eb58ffd). Files are added only; the Codex edits in `tmp/turmeric-instance` are not touched.

**Done when:** the plan and claim exist.

### Phase 1 — Inventory
- `claims.csv`: every sentence of pages 1–18, and every footnote, with its ID, page, locator, kind, short restatement, `depends_on` and cited sources.
- `figures.csv`: Figures 1–16, with their captions, what each shows and its source. It also says whether we can rebuild the figure and from what.
- `tables.csv`: Tables 1–6, with their row counts and the IDs of the existing transcriptions.
- `references.csv`: each work in the reference list mapped to its Library material and its holding state (file and text layer, citation only, or not in the Library). It also lists citations in the text that are missing from the list, and references the text never cites.

**Done when:** every sentence on pp. 1–18 has an ID (checked by a script that splits the text layer), and every figure, table and footnote is listed.

### Phase 2 — Trace
`trace.csv`: one row per link from an item to its evidence. A link may point to:
- a paper table or row;
- an existing package record (`k2010/forms.csv`, `protoforms.csv`, `table5_dataset`, `figure_checks`, `k2010_t1_vs_acd.csv`, `discrepancies.csv`, `context_facts.csv`);
- a held source page;
- an external record.

Each link has a role: `data`, `cited_source`, `premise`, `counterpoint` or `caveat`.

**Done when:** every non-framing claim has at least one link, or is marked `not_checkable` with what is missing.

### Phase 3 — Checks against what we hold
- **Held source texts.** Read the passage each claim relies on. The held sources are Li 1994, Wolff 1994, Bender et al. 2003, Ross 1988, Lessa 1977, Quackenbush 1968, Sohn & Tawerilmang 1976, Glassman 1952, Harrison & Albert 1977, KR2007 and the 2009 slides. Record the page and a short excerpt (≤ 300 characters) in `source_extracts.csv`. Richardson 1885 has no text layer, so it is opened only if a claim needs it.
- **Computed checks** (`checks.py`, no model):
  - Table 1 reflexes against the stated \*b/\*R/\*q correspondences;
  - Table 2 correspondence columns;
  - Table 3 \*k/\*p;
  - Table 4 compounds against the Colocasia words in its note;
  - Sets A–E membership and counts ("five sets");
  - Figures 12–16 against Table 5 (reuse TUR-13);
  - the Set B "only around Chuuk" and Set C "much wider area" distances;
  - the claimed regular/irregular status of the Cyrtosperma subgroup forms.
- **Internal consistency:** citations against the reference list, table and figure cross-references (e.g. Figs. 15–16 say "Table 6" for Sets D and E), spelling of names and species, and footnote attachment. This extends `k2010/discrepancies.csv`.

**Done when:** every claim that a held source can test has a recorded passage or a recorded "not found", and the checks re-run with the same results.

### Phase 4 — Checks outside the system
Lookups are made one at a time, and only URLs, dates and short snippets are stored:
- the ACD (\*biRaq, \*piRaq, the Amis and Paiwan glosses);
- POLLEX (\*kape, \*aŋo, \*reŋa, \*pulaka);
- Glottolog (language identities);
- botanical databases (Typhonodorum lindleyanum range; Alocasia and Cyrtosperma origin and introduction);
- Malagasy dictionaries (via/viha/vihana, saonjo);
- recent literature on the settlement date of Madagascar.

Search results are leads until the page itself is read. A page we cannot reach is recorded as a gap, not as evidence.

**Done when:** each claim left `not_checkable` after Phase 3 has either an external record or a recorded attempt that names what is still missing.

### Phase 5 — Verdicts and reasoning
For each claim, write the verdict, a plain-language reason, the evidence and the missing step. The analysis is attached as a reasoning analysis (REASONING-v1), with:
- observations, in the roles support, counterevidence, premise and caveat;
- assumptions such as the tree, the correspondence rules, chronology or ecology;
- aligned correspondences, where the claim is about regularity;
- a conditional conclusion;
- unresolved questions;
- discriminating evidence.

The scientific `assessment` stays `unresolved` unless the evidence is direct. The audit verdict is kept separately.

**Done when:** every claim has a verdict, and each `leap` and `not_checkable` names the evidence that would settle it.

### Phase 6 — Build the inquiry
- **Builder:** `app/inquiry/paper_audit.py` builds a new draft inquiry `k2010-claim-audit` (private, type `replicate`) from the package, through the existing store and reasoning code, with sections in the paper's order. The CLI command is `python -m app.inquiry audit-paper <package>`. Nothing in the existing inquiries changes, and the builder refuses a label that already exists.
- **Tests:**
  - the inventory is complete;
  - every link resolves;
  - everything is draft;
  - a rebuild is reproducible;
  - a local release renders in the explorer.

**Done when:** a clean local build passes the tests. Importing it into the hosted Workbench waits for the owner's go.

### Phase 7 — Report
`REPORT.md` holds:
- the counts by verdict;
- the claims that are leaps or not checkable, with what would settle each one;
- the sources to obtain;
- the discrepancies;
- what was and was not checked.

The final step is an append to this claim.

## Worked example (the sentence named in the request)

"Among the reflexes of \*biRaq, we sometimes find forms the meanings of which do not directly refer to the taro plant. For such forms we need to assume that semantic change has taken place, often reflecting cultural or historical facts related to the referent."

This splits into three items:
- **`K10-p06-03`, observation:** some reflexes of \*biRaq do not mean the plant. This is tested against Li 1994 (held): §3.3 states "PAN \*biRaq 'Alocasia' > 'leaf'" for most Formosan languages, and set #21 lists Puyuma, Thao, Saisiyat, Kavalan, Yami and Babuza 'leaf'. The paper's own Table 1 has Ifugao 'wild taro for pigs' and Palauan 'wild taro'. The ACD gives the Amis and Paiwan glosses. Expected verdict: `supported_held`.
- **`K10-p06-04a`, method premise:** non-plant meanings require semantic change. This follows only if the forms are reflexes (regular correspondences) and not homonyms, such as ACD \*biRaq₂ 'semen'. Expected verdict: `follows_if` (regular reflex and not a homonym), checked form by form.
- **`K10-p06-04b`, generalisation:** the change "often" reflects cultural or historical facts. Li 1994 fn. 45 supports it for Taiwan ("People in Taiwan used to use Alocasia leaves to wrap up groceries"). For Madagascar it rests on the Typhonodorum identification, through Boiteau et al. and Bown. "Often" is wider than the three cases the paper shows, and Li gives a plain 'leaf' meaning for most Formosan languages, not the special-use leaves of Amis and Paiwan. Expected verdict: `partly_supported`, recording the cases checked and what "often" would need.
