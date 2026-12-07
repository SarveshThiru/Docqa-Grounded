"""Section-aware chunking.

Invariant: a chunk never spans pages, so a citation to page N is always true.
Tables are emitted as single chunks; splitting a table destroys its meaning.
"""

from __future__ import annotations

import re

_HEAD = re.compile(
    r"^(?:section|part|chapter|annexure|annex|schedule|article)\s+[0-9ivxlc]+", re.I
)
_NUM_HEAD = re.compile(r"^\d{1,2}(?:\.\d{1,2}){0,3}[.)]\s+[A-Z]")
_MAX_NUM_HEAD = 70
_LETTER_HEAD = re.compile(r"^[A-Z][.)]\s+[A-Z][A-Za-z ]{2,60}$")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")

_NAMED_HEADINGS = {
    "preamble",
    "definitions",
    "exclusions",
    "scope of cover",
    "general conditions",
    "claims",
    "claim procedure",
    "introduction",
    "policy schedule",
    "table of benefits",
    "waiting periods",
}


def is_heading(block: str) -> bool:
    line = block.strip()
    if not line or "\n" in line or len(line) > 110 or len(line) < 4:
        return False
    if line[-1] in ".,;:":
        return False
    # Table cells and numeric rows (e.g. "23328709 I 23325325") read as uppercase
    # but are not headings; requiring letters to dominate removes them.
    if sum(ch.isalpha() for ch in line) / len(line) < 0.6:
        return False
    if line.lower().strip(" :") in _NAMED_HEADINGS:
        return True
    if _HEAD.match(line) or _LETTER_HEAD.match(line):
        return True
    if _NUM_HEAD.match(line):
        return len(line) <= _MAX_NUM_HEAD
    letters = [ch for ch in line if ch.isalpha()]
    if not letters or sum(ch.isupper() for ch in letters) / len(letters) < 0.7:
        return False
    # A single all-caps word is usually a table cell ("CHANDIGARH"); named
    # headings are matched above.
    return len(line.split()) >= 2


def _split_blocks(text: str) -> list[str]:
    """Paragraph blocks, with headings promoted to their own block.

    PDF text extraction uses a single newline between a heading and its body, so
    splitting on blank lines alone merges headings into paragraphs and loses the
    section metadata citations depend on.
    """
    blocks: list[str] = []
    buf: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if buf:
                blocks.append("\n".join(buf))
                buf = []
            continue
        if is_heading(line):
            if buf:
                blocks.append("\n".join(buf))
                buf = []
            blocks.append(line)
        else:
            buf.append(line)
    if buf:
        blocks.append("\n".join(buf))
    return blocks


def _tail(text: str, size: int) -> str:
    if size <= 0 or not text:
        return ""
    tail = text[-size:]
    match = re.search(r"[.!?]\s", tail)
    if match:
        tail = tail[match.end() :]
    elif " " in tail:
        tail = tail[tail.index(" ") + 1 :]
    return tail.strip()


def _pieces(block: str, target: int) -> list[str]:
    if len(block) <= target * 2:
        return [block]
    out, buf = [], ""
    for sentence in _SENTENCE.split(block):
        if buf and len(buf) + len(sentence) + 1 > target:
            out.append(buf.strip())
            buf = sentence
        else:
            buf = f"{buf} {sentence}".strip()
    if buf:
        out.append(buf.strip())
    return out


def chunk_page(
    text: str, page: int, section: str, target: int = 800, overlap: int = 100
) -> list[tuple[str, str]]:
    """Return (section, content) pairs for one page."""
    chunks: list[tuple[str, str]] = []
    buf, buf_section = "", section

    for block in _split_blocks(text):
        if is_heading(block):
            if buf.strip():
                chunks.append((buf_section, buf.strip()))
            section = block.strip()
            buf, buf_section = block.strip(), section
            continue

        for piece in _pieces(block, target):
            if not buf.strip():
                buf, buf_section = piece, section
            elif len(buf) + len(piece) + 2 <= target:
                buf = f"{buf}\n\n{piece}"
            else:
                chunks.append((buf_section, buf.strip()))
                buf = f"{_tail(buf, overlap)}\n\n{piece}".strip()
                buf_section = section

    if buf.strip():
        chunks.append((buf_section, buf.strip()))
    return chunks


def table_duplicates_page(table: str, page_text: str) -> bool:
    """True when the table is already present in the flowing text."""
    def norm(value: str) -> str:
        return re.sub(r"\W+", "", value.lower())

    needle = norm(table)
    if not needle:
        return True
    return needle[:400] in norm(page_text)
