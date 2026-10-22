"""Bounded, parser-neutral structure hints with immutable original text offsets.

These hints never execute TeX, fetch HTML resources, perform OCR, or assert that
PDF reading order/table structure has been reconstructed reliably.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import re

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 40
MAX_WINDOWS = 2000
_HEADING = re.compile(r"^(?:#{1,6}\s+\S.{0,100}|(?:\d+(?:\.\d+)*[.)]?\s+|[一二三四五六七八九十]+[、.．])\S.{0,90}|(?:摘要|关键词|引言|结论|参考文献|Abstract|Introduction|Conclusion|References))$", re.I)


def _page(unit):
    locator = unit.get("locator") or unit.get("source_locator") or {}
    for _ in range(8):
        if not isinstance(locator, dict):
            break
        for key in ("pdf_page", "page_number", "page"):
            if locator.get(key) is not None:
                return str(locator[key])
        locator = locator.get("parent_locator")
    return None


def _lines(text):
    return [(m.start(), m.end(), m.group().strip()) for m in re.finditer(r"[^\n]*(?:\n|$)", text) if m.group().strip()]


def chunk_contexts(units, max_chars=600, overlap_chars=100):
    """Return source-exact overlapping windows; marginal noise is annotation only.

    Section heuristics are conservative hints. Units are never combined, so
    registered page/section boundaries and each unit's Unicode offsets survive.
    """
    if type(max_chars) is not int or not 64 <= max_chars <= 4000:
        raise ValueError("max_chars must be between 64 and 4000")
    if type(overlap_chars) is not int or not 0 <= overlap_chars < max_chars // 2:
        raise ValueError("overlap_chars must be nonnegative and less than half max_chars")
    windows, exclusions, accepted, unreadable, seen_pages = [], [], [], [], set()
    marginal = defaultdict(list)
    total_bytes = 0
    limitations = ["Heading detection is heuristic; marginal repeats are annotated, not removed."]
    truncated = False
    for index, unit in enumerate(units):
        if index >= 2000:
            truncated = True
            break
        text = unit.get("text")
        if not isinstance(text, str):
            unreadable.append(unit.get("unit_id", str(index)))
            continue
        size, page = len(text.encode("utf-8")), _page(unit)
        source = unit.get("source_version_id", unit.get("source_id", ""))
        page_key = (source, page)
        if total_bytes + size > MAX_BYTES or (page is not None and page_key not in seen_pages and len(seen_pages) >= MAX_PAGES):
            truncated = True
            break
        total_bytes += size
        if page is not None:
            seen_pages.add(page_key)
        accepted.append((unit, text))
        if not text.strip() or "\ufffd" in text or unit.get("unreadable"):
            unreadable.append(unit.get("unit_id", str(index)))
        if page is not None:
            lines = _lines(text)
            for start, end, value in {row for row in lines[:2] + lines[-2:]}:
                if 3 <= len(value) <= 120:
                    marginal[(source, value)].append((unit, page, start, end))
    for rows in marginal.values():
        pages = sorted({row[1] for row in rows})
        if len(pages) >= 3:
            exclusions.extend({"unit_id": unit["unit_id"], "start_char": start, "end_char": end,
                               "text": unit["text"][start:end], "reason": "repeated_marginal_line",
                               "observed_pages": pages, "excluded_from_model": False}
                              for unit, _, start, end in rows)
    covered = 0
    for unit, text in accepted:
        lines = _lines(text)
        boundaries = [(0, list(unit.get("section_path") or []))]
        for start, _, value in lines:
            if _HEADING.fullmatch(value):
                if start == 0:
                    boundaries[0] = (0, [value])
                else:
                    boundaries.append((start, [value]))
        boundaries.append((len(text), []))
        for (section_start, path), (section_end, _) in zip(boundaries, boundaries[1:]):
            start, previous_end = section_start, section_start
            while start < section_end:
                if len(windows) >= MAX_WINDOWS:
                    truncated = True
                    break
                hard = min(start + max_chars, section_end)
                ends = [start + m.end() for m in re.finditer(r"[。！？!?]|\.(?=\s|$)|\n\s*\n", text[start:hard])
                        if m.end() >= max_chars // 2]
                end = max(ends) if hard < section_end and ends else hard
                windows.append({"window_id": f"S{len(windows) + 1}", "unit_id": unit["unit_id"],
                                "start_char": start, "end_char": end, "text": text[start:end],
                                "section_path": path, "overlap_chars": max(0, previous_end - start),
                                "source_locator": unit.get("locator", unit.get("source_locator", {}))})
                covered += end - max(start, previous_end)
                previous_end = end
                start = end if end == section_end else max(start + 1, end - overlap_chars)
            if len(windows) >= MAX_WINDOWS:
                break
        if len(windows) >= MAX_WINDOWS:
            break
    return {"windows": windows, "exclusions": exclusions,
            "coverage": {"input_units": len(accepted), "input_characters": sum(len(t) for _, t in accepted),
                         "covered_characters": covered, "windows": len(windows), "complete": not truncated,
                         "unreadable_units": unreadable, "limits": {"bytes": MAX_BYTES, "pages": MAX_PAGES, "windows": MAX_WINDOWS},
                         "limitations": limitations}}


class _HTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text, self.elements, self.stack, self.sections = text, [], [], []
        self.line_starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            self.stack = self.stack[:len(self.stack) - 1 - self.stack[::-1].index(tag)]

    def handle_data(self, data):
        if not data.strip() or any(t in {"script", "style", "noscript", "template"} for t in self.stack):
            return
        line, column = self.getpos()
        start = self.line_starts[line - 1] + column
        heading = next((t for t in reversed(self.stack) if re.fullmatch("h[1-6]", t)), None)
        if heading:
            level = int(heading[1])
            self.sections = self.sections[:level - 1] + [data.strip()]
        self.elements.append({"text": data, "start_char": start, "end_char": start + len(data),
                              "kind": "heading" if heading else "text", "section_path": list(self.sections),
                              "source_locator": {"kind": "html_source_span", "start_char": start, "end_char": start + len(data)}})

    def handle_entityref(self, name):
        self._reference(f"&{name}")

    def handle_charref(self, name):
        self._reference(f"&#{name}")

    def _reference(self, raw):
        line, column = self.getpos()
        start = self.line_starts[line - 1] + column
        self.handle_data(raw + (";" if self.text.startswith(raw + ";", start) else ""))


def parse_elements(path):
    """Extract bounded native layout hints without new parser dependencies.

    PDF character offsets address returned per-page text. HTML/TeX offsets
    address UTF-8-decoded original source, with entities/macros left literal.
    """
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Document exceeds 10 MiB pilot limit")
    data = path.read_bytes()
    result = {"elements": [], "source_sha256": hashlib.sha256(data).hexdigest(), "truncated": False,
              "parser": "native-structure/1", "limitations": []}
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import fitz
        result["limitations"] = ["Native PDF text only; no OCR. Font/title detection and reading order are heuristic; tables are not reconstructed."]
        result["pages"] = []
        extracted_bytes = 0
        with fitz.open(stream=data, filetype="pdf") as document:
            result["truncated"] = len(document) > MAX_PAGES
            for number in range(min(len(document), MAX_PAGES)):
                page, offset, fragments = document[number], 0, []
                blocks = [b for b in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]
                          if b.get("type") == 0]
                sizes = [s["size"] for b in blocks for line in b.get("lines", []) for s in line.get("spans", []) if s.get("text", "").strip()]
                median = sorted(sizes)[(len(sizes) - 1) // 2] if sizes else 0
                section = []
                for block in blocks:
                    spans = [s for line in block.get("lines", []) for s in line.get("spans", [])]
                    text = "\n".join("".join(s["text"] for s in line.get("spans", [])) for line in block.get("lines", []))
                    if not text.strip():
                        continue
                    extracted_bytes += len(text.encode("utf-8"))
                    if extracted_bytes > MAX_BYTES or len(result["elements"]) >= 20000:
                        result["truncated"] = True
                        break
                    heading = len(text) < 160 and median > 0 and max(s["size"] for s in spans) > median * 1.2
                    if heading:
                        section = [text.strip()]
                    locator = {"kind": "pdf_page_text_span", "pdf_page": number + 1, "start_char": offset,
                               "end_char": offset + len(text), "bbox": list(block["bbox"])}
                    result["elements"].append({"text": text, "start_char": offset, "end_char": offset + len(text),
                                               "kind": "heading" if heading else "text", "section_path": list(section),
                                               "source_locator": locator, "page": number + 1, "bbox": list(block["bbox"])})
                    fragments.append(text)
                    offset += len(text) + 1
                result["pages"].append({"page": number + 1, "text": "\n".join(fragments), "unreadable": not fragments})
                if extracted_bytes > MAX_BYTES or len(result["elements"]) >= 20000:
                    break
    else:
        text = data.decode("utf-8", errors="strict")
        result["source_text"] = text
        if suffix in {".html", ".htm"}:
            parser = _HTML(text)
            parser.feed(text)
            result["elements"] = parser.elements
            result["limitations"] = ["Static HTML only; no JavaScript, external resources or browser layout. Entity references remain literal for exact source offsets."]
        elif suffix in {".tex", ".latex"}:
            result["limitations"] = ["Static TeX source only; macros/includes are never executed or expanded. Tables and rendered mathematical layout are unsupported."]
            section, offset = [], 0
            for line in text.splitlines(keepends=True):
                comment = next((m.start() for m in re.finditer(r"(?<!\\)%", line)), len(line))
                content = line[:comment]
                heading = re.search(r"\\(?:sub)*section\*?\{([^{}]+)\}", content)
                if heading:
                    section = [heading.group(1)]
                if content.strip():
                    result["elements"].append({"text": content, "start_char": offset, "end_char": offset + len(content),
                                               "kind": "heading" if heading else "text", "section_path": list(section),
                                               "source_locator": {"kind": "tex_source_span", "start_char": offset, "end_char": offset + len(content)}})
                offset += len(line)
        elif suffix in {".txt", ".md"}:
            result["elements"] = [{"text": text, "start_char": 0, "end_char": len(text), "kind": "text", "section_path": [],
                                   "source_locator": {"kind": "text_file", "start_char": 0, "end_char": len(text)}}]
        else:
            raise ValueError("Unsupported pilot document format")
    return result
