"""Extract page text and raster artifacts locally without changing the input PDF."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from batch_graph import digest, save


def extract_pdf(source: Path, destination: Path, expected_sha256: str, ocr_rows: list[dict] | None = None):
    import fitz  # PyMuPDF is already present in the Workbench extraction environment.

    with source.open("rb") as handle:
        before = hashlib.file_digest(handle, "sha256").hexdigest()
    if before != expected_sha256:
        raise ValueError("Source changed before extraction")
    ocr_rows = ocr_rows or []
    ocr = {row["pdf_page"]: row for row in ocr_rows}
    if len(ocr) != len(ocr_rows):
        raise ValueError("Duplicate OCR page locator")
    ocr_digest = digest(ocr_rows)
    output = destination / "manifest.json"
    if output.is_file():
        old = json.loads(output.read_text())
        if old.get("source_sha256") == before and old.get("ocr_digest") == ocr_digest and old.get("schema") == "tapa-pdf-extraction/1":
            files = [*old["pages"], *old["images"]]
            if all((destination / row["artifact"]).is_file() and
                   hashlib.sha256((destination / row["artifact"]).read_bytes()).hexdigest() == row["sha256"]
                   for row in files):
                return old
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for child in ("pages", "images"):
        (destination / child).mkdir(mode=0o700, exist_ok=True)
    seen: dict[int, dict] = {}
    pages = []
    with fitz.open(source) as document:
        if not document.is_pdf or document.is_encrypted or document.is_repaired or not len(document):
            raise ValueError("PDF is encrypted, corrupt, or has no pages")
        if any(type(page) is not int or page < 1 or page > len(document) for page in ocr):
            raise ValueError("OCR input has an out-of-bounds original page")
        for page in document:
            page_number = page.number + 1
            data = page.get_text(sort=True).encode("utf-8")
            status = "native_text" if data.strip() else "ocr_required"
            extra = {}
            if status == "ocr_required" and page_number in ocr:
                row = ocr[page_number]
                proposed = row["text"].encode("utf-8")
                if hashlib.sha256(proposed).hexdigest() != row["sha256"]:
                    raise ValueError(f"OCR transcription hash differs on original page {page_number}")
                if proposed.strip():
                    data, status = proposed, "ocr_text_pending_review"
                    extra = {"page_render_sha256": row.get("image_sha256")}
            text_path = f"pages/{page_number:04d}.txt"
            (destination / text_path).write_bytes(data)
            pages.append({"pdf_page": page_number, "artifact": text_path, "sha256": hashlib.sha256(data).hexdigest(),
                          "status": status, "image_xrefs": [], **extra})
            for image in page.get_images(full=True):
                xref, _, width, height = image[:4]
                if not xref or min(width, height) < 48 or width * height > 80_000_000:
                    continue
                prior = seen.get(xref)
                if prior:
                    if page_number not in prior["pdf_pages"]:
                        prior["pdf_pages"].append(page_number)
                    pages[-1]["image_xrefs"].append(xref)
                    continue
                recovered = document.extract_image(xref)
                if not recovered or len(recovered["image"]) > 16 * 1024 * 1024:
                    continue
                binary = recovered["image"]
                extension = recovered["ext"]
                if not extension.isascii() or not extension.isalnum():
                    continue
                path = f"images/xref-{xref}.{extension}"
                (destination / path).write_bytes(binary)
                seen[xref] = {"artifact": path, "sha256": hashlib.sha256(binary).hexdigest(), "pdf_pages": [page_number],
                              "xref": xref, "width": width, "height": height}
                pages[-1]["image_xrefs"].append(xref)
    record = {"schema": "tapa-pdf-extraction/1", "source_sha256": before, "ocr_digest": ocr_digest, "pages": pages, "images": list(seen.values()),
              "text_pages": sum(p["status"] != "ocr_required" for p in pages),
              "native_text_pages": sum(p["status"] == "native_text" for p in pages),
              "ocr_text_pages": sum(p["status"] == "ocr_text_pending_review" for p in pages),
              "ocr_required_pages": [p["pdf_page"] for p in pages if p["status"] == "ocr_required"],
              "notice": "Raster objects may include full-page scans; they do not count standalone figures. Imported OCR remains pending visual review."}
    save(output, record)
    return record
