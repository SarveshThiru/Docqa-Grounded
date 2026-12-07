"""PDF text and table extraction, with OCR fallback for scanned pages."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf as fitz

_ocr = None


def _ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr = RapidOCR()
    return _ocr


@dataclass
class PageData:
    number: int
    text: str
    tables: list[str] = field(default_factory=list)
    ocr: bool = False


@dataclass
class DocData:
    pages: list[PageData]
    ocr_pages: int = 0
    boilerplate_removed: int = 0


def _alnum(text: str) -> int:
    return sum(ch.isalnum() for ch in text)


def normalize(text: str) -> str:
    """Fold ligatures and invisible characters.

    PDFs encode "benefit" as "bene\\ufb01t" and sprinkle soft hyphens; both break
    token matching in BM25 and look broken in a citation. NFKC fixes the ligature,
    the rest is removed or collapsed.
    """
    text = unicodedata.normalize("NFKC", text)
    return text.replace("\u00ad", "").replace("\xa0", " ")


def _ocr_page(page: fitz.Page) -> str:
    import numpy as np

    pix = page.get_pixmap(dpi=200, colorspace=fitz.csRGB)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if img.shape[2] == 4:
        img = np.ascontiguousarray(img[:, :, :3])
    result, _ = _ocr_engine()(img)
    if not result:
        return ""
    return "\n".join(line[1] for line in result)


def _tables(page: fitz.Page) -> list[str]:
    try:
        found = page.find_tables()
    except Exception:
        return []
    out: list[str] = []
    for table in found.tables:
        try:
            rows = table.extract()
        except Exception:
            continue
        grid = [
            [normalize(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows
        ]
        if not grid:
            continue
        width = max(len(row) for row in grid)
        grid = [row + [""] * (width - len(row)) for row in grid]
        keep = [i for i in range(width) if any(row[i] for row in grid)]
        lines = [
            " | ".join(row[i] for i in keep).strip(" |")
            for row in grid
            if any(row[i] for i in keep)
        ]
        if lines:
            out.append("\n".join(lines))
    return out


_PAGE_NUMBER = re.compile(r"^\s*(?:page\s*)?\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?\s*$", re.I)


def _clean_lines(text: str) -> str:
    keep = []
    for line in text.splitlines():
        if _PAGE_NUMBER.match(line):
            continue
        keep.append(line)
    return "\n".join(keep)


def _strip_boilerplate(pages: list[PageData]) -> int:
    """Drop short lines repeated on most pages (running headers/footers)."""
    if len(pages) < 5:
        return 0
    counts: Counter[str] = Counter()
    for page in pages:
        for line in {ln.strip() for ln in page.text.splitlines() if ln.strip()}:
            counts[line] += 1
    threshold = max(3, int(len(pages) * 0.6))
    boiler = {line for line, n in counts.items() if n >= threshold and len(line) < 100}
    if not boiler:
        return 0
    for page in pages:
        page.text = "\n".join(
            ln for ln in page.text.splitlines() if ln.strip() not in boiler
        )
    return len(boiler)


def extract(path: Path) -> DocData:
    pages: list[PageData] = []
    ocr_pages = 0
    with fitz.open(path) as doc:
        for index, page in enumerate(doc, start=1):
            text = _clean_lines(normalize(page.get_text("text")))
            used_ocr = False
            if _alnum(text) < 80:
                ocr_text = normalize(_ocr_page(page))
                if _alnum(ocr_text) > _alnum(text):
                    text, used_ocr = ocr_text, True
                    ocr_pages += 1
            pages.append(
                PageData(number=index, text=text, tables=_tables(page), ocr=used_ocr)
            )
    removed = _strip_boilerplate(pages)
    return DocData(pages=pages, ocr_pages=ocr_pages, boilerplate_removed=removed)


def text_sha(text: str) -> str:
    """Content hash used to catch the same document served from two URLs."""
    import hashlib

    normalized = re.sub(r"\W+", "", text.lower())[:20000]
    return hashlib.sha256(normalized.encode()).hexdigest()
