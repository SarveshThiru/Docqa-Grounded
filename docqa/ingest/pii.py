"""PII detection and redaction.

Runs before chunking, so raw identifiers never reach the index, logs or fixtures.
Only counts are returned and logged; matched values are discarded.

Scope is deliberately stated rather than implied: this covers structured Indian
identifiers (Aadhaar, PAN, phone, personal email, IFSC, voter/passport, card numbers)
and keyword-anchored account numbers. Names and postal addresses are NOT detected --
the corpus is published policy text, and a regex name detector would produce more
false positives than protection. Corporate contact addresses published for claims
and grievances are kept, because they are the answer to a legitimate question;
only free-mail (personal) addresses are redacted. Recorded in DECISIONS.md; revisit
if user-uploaded documents enter the index.
"""

from __future__ import annotations

import re

_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def _aadhaar_ok(match: re.Match, group: int = 0) -> str:
    raw = re.sub(r"[\s-]", "", match.group(group))
    return raw if len(raw) == 12 and raw[0] in "23456789" and verhoeff_valid(raw) else ""


def _luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _card_ok(match: re.Match) -> str:
    text = match.group(0)
    seps = {ch for ch in text if ch in " -"}
    if len(seps) > 1:
        return ""
    groups = [len(part) for part in re.split(r"[ -]", text)] if seps else []
    if groups and tuple(groups) not in {(4, 4, 4, 4), (4, 4, 4, 1), (4, 6, 5)}:
        return ""
    raw = re.sub(r"[ -]", "", text)
    if not (13 <= len(raw) <= 19 and _luhn_ok(raw) and _card_iin_ok(raw)):
        return ""
    return raw


def _card_iin_ok(digits: str) -> bool:
    """Card numbers start with an issuer prefix. A column of amounts does not.

    Without this, "1000 2000 3000 4000" is card-shaped and passes Luhn one time in ten.
    """
    head2, head3, head4 = digits[:2], digits[:3], digits[:4]
    return (
        digits[0] == "4"
        or head2 in {"34", "37", "36", "60", "65", "81", "82"}
        or (head2.isdigit() and 51 <= int(head2) <= 55)
        or (head4.isdigit() and 2221 <= int(head4) <= 2720)
        or head3 in {"300", "301", "302", "303", "304", "305"}
        or head4 == "6011"
        or head3 == "508"
    )


_FREEMAIL = re.compile(
    r"@(?:gmail|googlemail|yahoo|ymail|rediffmail|hotmail|outlook|live|aol|protonmail|icloud)\.[a-z.]{2,}$",
    re.I,
)


def _personal_email(match: re.Match) -> str:
    return match.group(0) if _FREEMAIL.search(match.group(0)) else ""


# (name, pattern, token, optional validator). Order matters: specific before generic.
_PATTERNS: list[tuple[str, re.Pattern, str, object | None]] = [
    (
        "EMAIL",
        re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b"),
        "[REDACTED:EMAIL]",
        _personal_email,
    ),
    (
        "AADHAAR",
        re.compile(r"(?<!\d)\d{12}(?!\d)"),
        "[REDACTED:AADHAAR]",
        _aadhaar_ok,
    ),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[REDACTED:PAN]", None),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), "[REDACTED:IFSC]", None),
    ("VOTER_ID", re.compile(r"\b[A-Z]{3}\d{7}\b"), "[REDACTED:VOTER_ID]", None),
    ("PASSPORT", re.compile(r"\b[A-Z]\d{7}\b"), "[REDACTED:PASSPORT]", None),
    (
        "CARD",
        re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"),
        "[REDACTED:CARD]",
        _card_ok,
    ),
    (
        "PHONE",
        re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"),
        "[REDACTED:PHONE]",
        None,
    ),
]

_ACCOUNT = re.compile(
    r"(?i)((?:\ba/c\b|\baccount\b)\s*(?:no\.?|number)?\s*[:\-]?\s*)(\d{9,18})(?!\d)"
)
_DOB = re.compile(
    r"(?i)((?:date\s+of\s+birth|\bdob\b)\s*[:\-]?\s*)(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"
)
# Aadhaar printed in 4-4-4 groups is only redacted when the document labels it,
# because insurance and scheme tables are full of 4-digit columns: "2000 3000 4000"
# matches the Aadhaar shape and one run in ten passes Verhoeff by chance.
_AADHAAR_LABELLED = re.compile(
    r"(?i)((?:\baadhaar\b|\buidai\b|\buid\b)[^\d\n|]{0,20})"
    r"(\d{4}[ -]?\d{4}[ -]?\d{4})(?!\d)"
)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return redacted text and counts by type. Counts only -- no values."""
    counts: dict[str, int] = {}

    def bump(name: str) -> None:
        counts[name] = counts.get(name, 0) + 1

    def repl_group(m: re.Match, name: str) -> str:
        bump(name)
        return m.group(1) + f"[REDACTED:{name}]"

    def repl_labelled_aadhaar(m: re.Match) -> str:
        if not _aadhaar_ok(m, group=2):
            return m.group(0)
        bump("AADHAAR")
        return m.group(1) + "[REDACTED:AADHAAR]"

    text = _AADHAAR_LABELLED.sub(repl_labelled_aadhaar, text)

    for name, pattern, token, validator in _PATTERNS:

        def repl(m: re.Match, _v=validator, _t=token, _n=name) -> str:
            if _v is not None and not _v(m):
                return m.group(0)
            bump(_n)
            return _t

        text = pattern.sub(repl, text)

    text = _ACCOUNT.sub(lambda m: repl_group(m, "ACCOUNT"), text)
    text = _DOB.sub(lambda m: repl_group(m, "DOB"), text)
    return text, counts


def scan(text: str) -> dict[str, int]:
    """Detection only, for the post-index audit."""
    _, counts = redact(text)
    return counts
