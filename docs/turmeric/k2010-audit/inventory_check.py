"""Check that claims.csv covers every sentence of K2010 and that each item points at real text.

Usage (from the backend repository root):
    python3 -I docs/turmeric/k2010-audit/inventory_check.py <path to the K2010 PDF>

Needs pdftotext (poppler). The paper's text is read at run time and never written to the
repository, because the manuscript is unpublished. Exit status 1 if any body sentence has no
inventory item, or any inventory item's `starts_with` is not found in the text.
"""
from __future__ import annotations

import csv
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent

# The layout map of this text layer: lines that are not running body text.
HEADINGS = (
    r"THE MOVEMENT OF PEOPLE AND PLANTS", r"RECONSTRUCTING CULTURE-HISTORY", r"KIKUSAWA RITSUKO",
    r"Abstract$", r"Introduction$", r"Concluding Remarks$", r"REFERENCES$",
)
SECTION_HEADINGS = (r"Alocasia Taro \(", r"Environment Reflected in Lexical", r"Cyrtosperma Taro \(",
                    r"Initial Settlement$", r"Turmeric \(Curcuma domestica Valeton\) in Micronesia",
                    r"Networks11$")
TABLE_START = re.compile(r"^\s*Table \d+: ")
TABLE_END = (  # last line of each table block, including its notes
    "Probably borrowed from a Polynesian language", "Boiteau, Boiteau & Allorge-Boiteau 1997.",
    "1) The meaning is not specified", "2) A newly innovated form",
    "Satawal         raaŋ", "Proto-Polynesian                *reŋa",
)
FIGURE_CAPTION = re.compile(r"^\s*Figure \d+: ")
PAGE_NUMBER = re.compile(r"^\s{20,}\d{1,2}\s*$")
FOOTNOTE_MARK = re.compile(r"^\d{1,2}\s*$")
MARGIN_NOTE = re.compile(r"\s{3,}(削除|書式変更)[:：].*$")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("“", "\"").replace("”", "\"").replace("‘", "'").replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


def text_lines(pdf: Path) -> list[str]:
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True,
                         text=True).stdout
    return [MARGIN_NOTE.sub("", line) for line in out.splitlines()]


def split_body(lines: list[str]) -> tuple[list[str], str]:
    body: list[str] = []
    everything = norm(" ".join(lines))
    in_table = in_footnote = in_caption = in_refs = False
    for line in lines:
        s = line.strip()
        if in_refs:
            continue
        if re.match(r"REFERENCES$", s):
            in_refs = True
            continue
        if in_footnote:
            if PAGE_NUMBER.match(line):
                in_footnote = False
            continue
        if FOOTNOTE_MARK.match(line):
            in_footnote = True
            continue
        if in_table:
            if any(end in line for end in TABLE_END):
                in_table = False
            continue
        if TABLE_START.match(line):
            in_table = True
            continue
        if in_caption:
            if not s:
                in_caption = False
            continue
        if FIGURE_CAPTION.match(line):
            in_caption = True
            continue
        if PAGE_NUMBER.match(line) or not s:
            continue
        if any(re.match(h, s) for h in HEADINGS + SECTION_HEADINGS):
            continue
        # Labels of the tree figures (pp. 2 and 11): short or spaced-out lines that end no sentence.
        if (re.search(r"\S\s{3,}\S", s) or len(s) < 50) and not re.search(r"[.?!]\d*$", s):
            continue
        body.append(s)
    return body, everything


def sentences(body: list[str]) -> list[str]:
    text = norm(" ".join(body))
    # A footnote number printed straight after the full stop ("paper.2") ends the sentence too.
    parts = re.split(r"(?<=[.?!])\d{0,2}[)\"']?\s+(?=[A-Z*])|(?<=\.\))\s+(?=[A-Z])|\s+(?=i{1,3}\) [A-Z])", text)
    return [p.strip() for p in parts if p and p.strip()]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    lines = text_lines(Path(sys.argv[1]))
    body, everything = split_body(lines)
    claims = list(csv.DictReader(open(HERE / "claims.csv", encoding="utf-8")))
    starts = [(c["id"], norm(c["starts_with"])) for c in claims]
    problems = 0
    body_text = norm(" ".join(body))
    for cid, start in starts:
        if start not in everything and start not in body_text:
            print(f"NOT IN TEXT  {cid}: {start}")
            problems += 1
    body_ids = {c["id"] for c in claims if c["section"] not in ("Footnotes", "Table notes")}
    used: set[str] = set()
    sents = sentences(body)
    for sent in sents:
        hits = [cid for cid, start in starts if cid in body_ids and sent.startswith(start)]
        if not hits:
            print(f"NO ITEM      {sent[:110]}")
            problems += 1
        used.update(hits)
    unused = sorted(body_ids - used - {c["id"] for c in claims if c["id"].endswith(("-h1", "-h2", "-h3"))})
    for cid in unused:
        print(f"NOT A BODY SENTENCE START  {cid}")
        problems += 1
    print(f"{len(sents)} body sentences; {len(claims)} inventory items "
          f"({len(body_ids)} body, {len(claims) - len(body_ids)} footnotes and table notes); {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
