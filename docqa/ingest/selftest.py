"""End-to-end PII proof on a synthetic page.

The public corpus may contain no real identifiers, so unit tests alone do not prove
that the PDF path redacts. This builds a one-page PDF with fake identifiers, runs the
real extract -> redact path, and reports what was removed. Values are generated, never
taken from a real person.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from . import pii
from .extract import extract


def _valid_aadhaar() -> str:
    for last in range(10):
        candidate = f"23456789012{last}"
        if pii.verhoeff_valid(candidate):
            return candidate
    raise AssertionError("no valid checksum found")


def run(path: Path) -> dict:
    aadhaar = _valid_aadhaar()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "\n".join(
            [
                "Synthetic redaction test - not a real person.",
                f"Aadhaar: {aadhaar}",
                "PAN: ABCDE1234F",
                "Phone: 9876543210",
                "Email: test.user@gmail.com",
                "Account No: 123456789012",
            ]
        ),
    )
    doc.save(path)
    doc.close()

    data = extract(path)
    before: dict[str, int] = {}
    for page_data in data.pages:
        page_data.text, counts = pii.redact(page_data.text)
        for name, n in counts.items():
            before[name] = before.get(name, 0) + n
    remaining = pii.scan("".join(p.text for p in data.pages))
    return {
        "synthetic_page": str(path),
        "redacted": before,
        "remaining_after_redaction": remaining,
        "passed": not remaining and bool(before),
    }


_SCAN_TEXT = "Exclusions: war and nuclear risk. Waiting period is 30 days."


def run_ocr(path: Path) -> dict:
    """Prove OCR recovers text from a page that has no text layer.

    The corpus has few scanned pages, so counting OCR pages in the manifest is not
    evidence that OCR works. This rasterises known text into an image-only PDF and
    runs the real extraction path.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    source = fitz.open()
    page = source.new_page()
    page.insert_text((72, 100), _SCAN_TEXT, fontsize=14)
    pix = page.get_pixmap(dpi=200)
    source.close()

    scanned = fitz.open()
    image_page = scanned.new_page(width=pix.width, height=pix.height)
    image_page.insert_image(image_page.rect, pixmap=pix)
    scanned.save(path)
    scanned.close()

    data = extract(path)
    recovered = "".join(p.text for p in data.pages)
    words = {w.strip(".,:").lower() for w in _SCAN_TEXT.split()}
    found = {w for w in words if w in recovered.lower()}
    return {
        "synthetic_scan": str(path),
        "ocr_pages": data.ocr_pages,
        "text_recovered": recovered.strip()[:300],
        "word_recall": round(len(found) / len(words), 3),
        "passed": data.ocr_pages == 1 and len(found) / len(words) >= 0.8,
    }
