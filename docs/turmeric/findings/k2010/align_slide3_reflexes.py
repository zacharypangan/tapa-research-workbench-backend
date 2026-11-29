"""Name the 48 unlabelled reflexes on K2009 slides 3 and 5 ('Reflexes of PAn *biRaq').

No model. The slides list the reflexes in four columns of twelve without language names. This script:
1. reads the 48 items in slide order from the slide PDF's text layer (columns by x, rows by y);
2. pairs items with K2010 Table 1 and text forms (k2010/forms.csv, etymon biRaq) by normalised form;
3. lists every ACD reflex of PAN *biRaq / POC *piRaq (acd.clld.org/cognatesets/25504, read once and cached)
   whose normalised form equals the item.
An item with one K2010 row or one ACD language is 'named'; several candidates stay 'ambiguous'; none is 'no_candidate'.
It also compares each K2010 Table 1 row with the ACD entry for the same language.

Usage: python align_slide3_reflexes.py <K2009 slides.pdf> [--cache DIR]
Writes slide3_reflex_alignment.csv and k2010_t1_vs_acd.csv beside this script. draft_awaiting_review.
"""
import argparse, csv, html, re, sys, unicodedata, urllib.request
from pathlib import Path
import fitz

HERE = Path(__file__).resolve().parent
ACD_URL = "https://acd.clld.org/cognatesets/25504"
UA = "TAPA-Research-Workbench/1.0 (research inquiry source checks)"
# K2010 language names that the ACD writes differently
ALIASES = {"Ifugao": "Ifugaw", "Dumagat": "Casiguran Dumagat", "Ngadju Dayak": "Ngaju Dayak", "Sangil": "Sangir",
           "Makassar": "Makassarese", "Bima": "Bimanese", "Roti": "Rotinese", "Buru": "Buruese"}

def norm(form):
    """Compare spellings: the slides mark stress with an apostrophe after the vowel (bi'xa), the ACD with an acute
    accent (bíxa); other diacritics are dropped, Ɂ is ʔ and ə is written e."""
    f = unicodedata.normalize("NFD", form.replace("Ɂ", "ʔ").replace("ə", "e").lower().strip())
    out = []
    for ch in f:
        if ch == "\u0301": out.append("'")
        elif not unicodedata.combining(ch): out.append(ch)
    return "".join(out)

def slide_items(pdf):
    page = fitz.open(pdf)[2]
    words = [w for w in page.get_text("words") if w[4] not in ("Reflexes", "of", "PAn", "*biRaq")]
    # the slide's text is stored rotated: a list column shares a y band (split at gaps over 60), rows run along x
    ys = sorted(w[1] for w in words); bands, start = [], ys[0]
    for a, b in zip(ys, ys[1:] + [10 ** 9]):
        if b - a > 60: bands.append((start, a)); start = b
    items = []
    for c, (lo, hi) in enumerate(sorted(bands, reverse=True), 1):   # the first visual column has the largest y
        col = sorted((w for w in words if lo <= w[1] <= hi), key=lambda w: w[0])
        items += [{"column": c, "row": r, "label": w[4]} for r, w in enumerate(col, 1)]
    assert len(items) == 48 and {i["column"] for i in items} == {1, 2, 3, 4}, "unexpected slide layout"
    return items

def acd_reflexes(cache):
    path = Path(cache) / "acd_25504.html" if cache else None
    if path and path.is_file():
        page = path.read_text(encoding="utf-8")
    else:
        page = urllib.request.urlopen(urllib.request.Request(ACD_URL, headers={"User-Agent": UA}), timeout=20).read().decode("utf-8")
        if path: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(page, encoding="utf-8")
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", "", page, flags=re.S))).split())
    main = page.split("Reconstructions")[0]
    rows = re.findall(r'<tr>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>', main, re.S)
    out, lang = [], ""
    for l, f, g in rows:
        cell = [x.strip() for x in html.unescape(re.sub(r"<[^>]+>", "\n", l)).split("\n") if x.strip()]
        name = cell[-1] if cell else lang   # the first row of a subgroup also carries the subgroup label
        lang = name
        form = html.unescape(re.sub(r"<[^>]+>", "", f)).strip()
        out.append({"language": name, "form": form, "gloss": " ".join(html.unescape(re.sub(r"<[^>]+>", "", g)).split())[:90]})
    return out, text

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pdf"); ap.add_argument("--cache"); a = ap.parse_args()
    items = slide_items(a.pdf); acd, page_text = acd_reflexes(a.cache)
    k10 = [r for r in csv.DictReader(open(HERE / "forms.csv", encoding="utf-8")) if r["Etymon"] == "biRaq"]
    rows = []
    from collections import Counter
    repeats = Counter(norm(it["label"]) for it in items)
    for it in items:
        n = norm(it["label"])
        krows = [r for r in k10 if norm(r["Value"].strip("()")) == n]
        cands = sorted({c["language"] for c in acd if norm(c["form"]) == n})
        if repeats[n] > 1 and (krows or cands):
            status, named = "ambiguous", ""   # the same spelling appears more than once on the slide
        elif len(krows) == 1 and cands and ALIASES.get(krows[0]["Language_Printed"], krows[0]["Language_Printed"]) not in cands:
            status, named = "k2010_and_acd_differ", ""   # K2010 names one language, the ACD gives this form to another
        elif len(krows) == 1: status, named = "named_by_k2010", krows[0]["Language_Printed"]
        elif len(cands) == 1: status, named = "named_by_acd", cands[0]
        elif krows or cands: status, named = "ambiguous", ""
        else:
            m = re.search(r"([A-Z][\w'ʻĀāĒēĪīŌōŪū()/-]+)\s+" + re.escape(it["label"]) + r"\s*[‘',]", page_text)
            status, named = ("named_in_acd_note", m.group(1)) if m else ("no_candidate", "")
        rows.append({"slide_column": it["column"], "slide_row": it["row"], "label_as_printed": it["label"],
                     "k2010_rows": "; ".join(f'{r["ID"]} {r["Language_Printed"]}' for r in krows),
                     "acd_languages": "; ".join(cands), "status": status, "language_proposed": named,
                     "source": ACD_URL, "status_review": "draft_awaiting_review"})
    with open(HERE / "slide3_reflex_alignment.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    t1 = []
    for r in k10:
        lang = ALIASES.get(r["Language_Printed"], r["Language_Printed"])
        hits = [c for c in acd if c["language"] == lang or c["language"].startswith(lang + " (")]
        same = [c for c in hits if norm(c["form"]) == norm(r["Value"].strip("()"))]
        other = sorted({c["language"] for c in acd if norm(c["form"]) == norm(r["Value"].strip("()"))} - {lang})
        verdict = "same" if same else ("differs" if hits else "language_not_in_acd_entry")
        if verdict != "same" and re.search(rf"{re.escape(r['Language_Printed'])}\s+{re.escape(r['Value'].strip('()'))}\b", page_text):
            verdict = "in_acd_note"   # listed in the entry's note ('Also ...'), not among the cognates
        t1.append({"k2010_row": r["ID"], "language_printed": r["Language_Printed"], "form_printed": r["Value"],
                   "acd_language": lang if hits else "", "acd_forms": "; ".join(c["form"] for c in hits),
                   "verdict": verdict, "same_form_in_acd_under": "; ".join(other), "source": ACD_URL,
                   "status": "draft_awaiting_review"})
    with open(HERE / "k2010_t1_vs_acd.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(t1[0])); w.writeheader(); w.writerows(t1)
    print(len(items), "slide items", dict(Counter(r["status"] for r in rows)))
    print(len(t1), "K2010 rows", dict(Counter(r["verdict"] for r in t1)))

if __name__ == "__main__":
    main()
