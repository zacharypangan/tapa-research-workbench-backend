"""Locate every audit item on the pages of the K2010 PDF and write anchors.json.

    python anchor_paper.py <paper.pdf> [--qa <folder>]    # needs PyMuPDF (fitz)

Each item gets highlight rectangles on its page, as fractions of that page's width and height (top-left origin;
page 3 is landscape), so a reader can draw them over the rendered PDF at any size:
- statements, footnotes and table notes: the text from the item's opening words up to the next item's;
- figures and tables: the region of the figure or table and its caption.

The output holds only coordinates, labels and verdicts, never the paper's text. It is pinned to the PDF's
sha256. `python -m app.inquiry attach-paper` puts them into the inquiry, and the next edition carries them
as `paper` for the Explorer's annotated-paper view. anchor_overrides.csv fixes items the text layer cannot place by their opening words (search text,
or a region in PDF points). --qa draws the rectangles on page images for checking by eye.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

import fitz  # PyMuPDF

HERE = Path(__file__).resolve().parent
BODY_SIZE = 9.8
COLUMN_RIGHT = 450        # comment balloons from tracked changes sit right of this
FULL_LINE = 250           # a body paragraph line is at least this wide (points)
VERDICT_COLOURS = {       # for the QA images only; the reader has its own palette
    "supported_held": (0.13, 0.55, 0.13), "supported_external": (0.13, 0.55, 0.13),
    "supported_paper_data": (0.13, 0.55, 0.13), "partly_supported": (0.85, 0.65, 0.0),
    "follows_if": (0.2, 0.4, 0.9), "leap": (0.85, 0.1, 0.1), "differs": (0.6, 0.0, 0.6),
    "not_checkable": (0.45, 0.45, 0.45), "author_speculation": (0.0, 0.6, 0.6), "framing": (0.7, 0.7, 0.7)}


def rows(name):
    with (HERE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def norm_char(ch: str) -> str:
    ch = unicodedata.normalize("NFKC", ch).lower()
    return ch if re.match(r"[\w*]", ch) else ""


def norm(text: str) -> str:
    return "".join(norm_char(c) for c in text)


def page_number(value: str) -> int:
    return int(re.match(r"\d+", value).group())


class Line:
    def __init__(self, page, bbox, chars, size, bold):
        self.page, self.bbox, self.chars, self.size, self.bold = page, bbox, chars, size, bold
        self.text = "".join(c[0] for c in chars)

    @property
    def width(self):
        return self.bbox[2] - self.bbox[0]


def read_lines(doc) -> list[Line]:
    lines = []
    for pno, page in enumerate(doc, start=1):
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                chars, sizes, bold = [], [], True
                for span in line["spans"]:
                    for c in span["chars"]:
                        chars.append((c["c"], tuple(c["bbox"]), span["size"]))
                    if span["text"].strip() if "text" in span else any(c["c"].strip() for c in span["chars"]):
                        sizes.append(span["size"])
                        bold = bold and bool(span["flags"] & 16)
                if not any(c[0].strip() for c in chars):
                    continue
                if line["bbox"][0] > COLUMN_RIGHT:
                    continue  # tracked-change balloons
                size = max(sizes) if sizes else 0
                lines.append(Line(pno, tuple(line["bbox"]), chars, size, bold and bool(sizes)))
    return lines


def regions(doc, lines, figures, tables, overrides):
    """Figure and table regions in PDF points: {item_id: [(page, x0, y0, x1, y1)]}."""
    out = {}
    for row in figures + tables:
        item = row["item_id"]
        if item in overrides and overrides[item].get("region"):
            out[item] = overrides[item]["region"]
            continue
        word = "Figure" if item.startswith("K10-F") else "Table"
        number = item.rsplit("-F" if word == "Figure" else "-T", 1)[1]
        pno = page_number(row["page"])
        caption = next((l for l in lines if l.page == pno and re.match(rf"\s*{word}\s*{number}\s*[:.]", l.text)), None)
        if caption is None:
            caption = next((l for l in lines if re.match(rf"\s*{word}\s*{number}\s*[:.]", l.text)), None)
        if caption is None:
            print(f"  ! {item}: caption not found", file=sys.stderr)
            continue
        pno = caption.page
        page_lines = [l for l in lines if l.page == pno]
        if word == "Figure":
            above = [l for l in page_lines if l.bbox[3] <= caption.bbox[1] + 1 and l.width >= FULL_LINE and l.size >= 9]
            top = max((l.bbox[3] for l in above), default=40)
            for l in sorted(page_lines, key=lambda l: l.bbox[1]):   # the paragraph's short last line(s)
                if l.size >= 9 and l.bbox[0] < 75 and 0 <= l.bbox[1] - top < 4 and l.bbox[3] < caption.bbox[1]:
                    top = l.bbox[3]
            band = [b for b in (img["bbox"] for img in doc[pno - 1].get_image_info())
                    if b[1] >= top - 2 and b[3] <= caption.bbox[3] + 2]
            bottom = caption.bbox[3]
            for l in sorted(page_lines, key=lambda l: l.bbox[1]):   # caption lines that wrap
                if l.size >= 9 and 0 <= l.bbox[1] - bottom < 4 and (l.bbox[0] > 75 or l.bbox[2] < 430):
                    bottom = l.bbox[3]
            x0 = min([caption.bbox[0]] + [b[0] for b in band]) if band else 70
            x1 = min(max([min(caption.bbox[2], COLUMN_RIGHT)] + [b[2] for b in band]) if band else COLUMN_RIGHT,
                     doc[pno - 1].rect.width - 20)
            out[item] = [(pno, x0, top + 2, x1, bottom)]
        else:
            spans, page, start = [], pno, caption.bbox[1]
            while page <= doc.page_count:
                below = sorted((l for l in lines if l.page == page and l.bbox[1] >= start - 1 and l is not caption),
                               key=lambda l: l.bbox[1])
                end = None
                for n, l in enumerate(below):
                    nxt = below[n + 1] if n + 1 < len(below) else None
                    if page > pno and l.size >= 9 and l.bbox[0] < 75 and l.text.rstrip().endswith(".") \
                            and nxt is not None and nxt.bbox[0] > 85 and nxt.size >= 9:
                        end = l.bbox[1]; break           # a paragraph ends here: the table stopped on the page before
                    if l.size < 9 and re.match(r"\s*\d\)", l.text):
                        end = l.bbox[1]; break           # table notes are their own items
                    if l.size >= 9 and l.width >= 300 and l.bbox[2] >= 430 and not re.match(r"\s*(Table|Figure)", l.text):
                        end = l.bbox[1]; break           # body text resumes: justified to the right margin
                body = [l for l in below if end is None or l.bbox[1] < end]
                body = [l for l in body if not re.fullmatch(r"\s*\d+\s*", l.text)]  # page number
                if (body or page == pno) and not (page > pno and end is not None and not body):
                    xs = [l.bbox[0] for l in body] + ([caption.bbox[0]] if page == pno else [])
                    xe = [l.bbox[2] for l in body] + ([caption.bbox[2]] if page == pno else [])
                    ye = max([l.bbox[3] for l in body], default=caption.bbox[3])
                    top = start if page == pno else min(l.bbox[1] for l in body)
                    spans.append((page, min(xs), top, max(xe), ye))
                if end is not None:
                    break
                page, start = page + 1, 0
            out[item] = spans
    return out


def inside(line, regs):
    cx, cy = (line.bbox[0] + line.bbox[2]) / 2, (line.bbox[1] + line.bbox[3]) / 2
    return any(r[0] == line.page and r[1] - 1 <= cx <= r[3] + 1 and r[2] - 1 <= cy <= r[4] + 1
               for spans in regs.values() for r in spans)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--qa")
    args = ap.parse_args()
    pdf = Path(args.pdf)
    doc = fitz.open(pdf)
    claims, figures, tables = rows("claims.csv"), rows("figures.csv"), rows("tables.csv")
    verdicts = {r["item_id"]: r["verdict"] for r in rows("verdicts.csv")}
    verdicts.update({r["item_id"]: r["verdict"] for r in figures + tables})
    overrides = {}
    if (HERE / "anchor_overrides.csv").exists():
        for r in rows("anchor_overrides.csv"):
            entry = overrides.setdefault(r["item_id"], {})
            if r.get("find"):
                entry["find"] = r["find"]
            if r.get("region"):
                entry.setdefault("region", []).append(tuple([int(r["page"])] + [float(v) for v in r["region"].split()]))

    lines = read_lines(doc)
    regs = regions(doc, lines, figures, tables, overrides)

    # Streams: body text, footnotes, table notes. Each is a list of (char, page, bbox, line_index).
    fn_items = [c for c in claims if c["id"].startswith("K10-fn")]
    note_items = [c for c in claims if re.match(r"K10-T\d+-n", c["id"])]
    body_items = [c for c in claims if c not in fn_items and c not in note_items]
    fn_pages = {}
    for line in lines:   # footnote area: from the first line that opens with a small marker digit at the margin
        first = next((c for c in line.chars if c[0].strip()), None)
        if first and first[2] < 7.5 and first[0].isdigit() and line.bbox[0] < 80 and line.bbox[1] > 300:
            fn_pages[line.page] = min(fn_pages.get(line.page, 1e9), line.bbox[1])
    references_at = next(((l.page, l.bbox[1]) for l in lines if l.text.strip().lower() in ("references", "reference")), None)

    def kind(line):
        if inside(line, regs):
            return None
        if re.fullmatch(r"\s*\d+\s*", line.text) and line.bbox[1] > 600:
            return None   # page number
        if references_at and (line.page, line.bbox[1]) >= references_at:
            return None
        if line.page in fn_pages and line.bbox[1] >= fn_pages[line.page] - 1:
            return "footnote"
        if line.size < 9 and re.match(r"\s*\d\)", line.text) or (line.size < 9 and line.bbox[1] < 600):
            return "note"
        return "body"

    streams = {"body": [], "footnote": [], "note": []}
    for i, line in enumerate(sorted(lines, key=lambda l: (l.page, round(l.bbox[1]), l.bbox[0]))):
        k = kind(line)
        if k is None:
            continue
        for ch, bbox, _ in line.chars:
            n = norm_char(ch)
            streams[k].append((n, line.page, bbox, id(line), line.bold))
        streams[k].append(("", line.page, None, id(line), line.bold))  # line break marker

    def locate(stream, items):
        text = "".join(s[0] for s in stream)
        index, pos_of = [], []
        for k, s in enumerate(stream):
            if s[0]:
                index.extend([k] * len(s[0]))
        found, last, by_needle = {}, -1, {}
        for c in items:
            needle = norm(overrides.get(c["id"], {}).get("find") or c["starts_with"])[:40]
            if needle in by_needle:   # one sentence split into two items (…a, …b): same place
                found[c["id"]] = by_needle[needle]
                continue
            pno = page_number(c["page"])
            hits = [m.start() for m in re.finditer(re.escape(needle), text)] if needle else []
            hits = [h for h in hits if stream[index[h]][1] in (pno, pno - 1, pno + 1)]
            if not hits:
                continue
            after = [h for h in hits if h > last]
            h = min(after or hits, key=lambda h: (stream[index[h]][1] != pno, h))
            found[c["id"]] = by_needle[needle] = index[h]
            last = h
        return found

    spans = {}
    missing = []
    for name, items in (("body", body_items), ("footnote", fn_items), ("note", note_items)):
        stream = streams[name]
        starts = locate(stream, items)
        missing += [c["id"] for c in items if c["id"] not in starts]
        order = sorted(starts.items(), key=lambda kv: kv[1])
        positions = sorted(set(starts.values()))
        for item, start in order:
            following = [p for p in positions if p > start]
            end = following[0] if following else len(stream)
            start_line = stream[start][3]
            limit = end
            for k in range(start, end):   # a span never runs into a heading line it did not start on
                if stream[k][4] and stream[k][3] != start_line and stream[k][0]:
                    limit = k; break
                if name != "body" and stream[k][3] != start_line and k > start and stream[k - 1][0] == "" and name == "note":
                    # a table note ends with its own line(s); the next note starts a new line
                    pass
            rects = {}
            for k in range(start, limit):
                ch, page, bbox, lid, _ = stream[k]
                if not ch or bbox is None:
                    continue
                r = rects.get(lid)
                rects[lid] = [page, min(r[1], bbox[0]), min(r[2], bbox[1]), max(r[3], bbox[2]), max(r[4], bbox[3])] if r \
                    else [page, bbox[0], bbox[1], bbox[2], bbox[3]]
            spans[item] = list(rects.values())

    for item, region in regs.items():
        spans[item] = [list(r) for r in region]
    order = [c["id"] for c in claims] + [r["item_id"] for r in figures + tables]
    missing += [i for i in order if not spans.get(i) and i not in missing]

    sizes = [(pg.rect.width, pg.rect.height) for pg in doc]   # page 3 is landscape

    def frac(r):
        w, h = sizes[r[0] - 1]
        return [r[0], round(r[1] / w, 4), round(r[2] / h, 4), round(r[3] / w, 4), round(r[4] / h, 4)]

    anchors = {
        "version": 1,
        "document": json.loads((HERE / "paper.json").read_text(encoding="utf-8"))["short"],
        "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "page_count": doc.page_count, "page_sizes": [[round(w, 2), round(h, 2)] for w, h in sizes],
        "coordinates": "fractions of page width and height, origin top left",
        "items": {i: {"kind": ("figure" if i.startswith("K10-F") else "table" if re.fullmatch(r"K10-T\d+", i) else "statement"),
                      "verdict": verdicts.get(i, ""),
                      "rects": [frac(r) for r in spans.get(i, [])]}
                  for i in order},
    }
    (HERE / "anchors.json").write_text(json.dumps(anchors, indent=1) + "\n", encoding="utf-8")
    placed = sum(1 for i in order if anchors["items"][i]["rects"])
    print(f"anchors.json: {placed}/{len(order)} items placed; missing: {missing or 'none'}")

    if args.qa:
        qa = Path(args.qa); qa.mkdir(parents=True, exist_ok=True)
        for pno, page in enumerate(doc, start=1):
            w, h = sizes[pno - 1]
            for item, entry in anchors["items"].items():
                colour = VERDICT_COLOURS.get(entry["verdict"], (0, 0, 0))
                for k, (p, x0, y0, x1, y1) in enumerate(entry["rects"]):
                    if p != pno:
                        continue
                    r = fitz.Rect(x0 * w, y0 * h, x1 * w, y1 * h)
                    page.draw_rect(r, color=colour, width=0.8)
                    if k == 0:
                        page.insert_text((r.x0, r.y0 - 0.5), item.replace("K10-", ""), fontsize=4.5, color=colour)
            page.get_pixmap(dpi=110).save(qa / f"qa-{pno:02d}.png")
        print("QA pages in", qa)
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
