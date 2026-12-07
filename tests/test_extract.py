from __future__ import annotations

from docqa.ingest.extract import normalize


def test_ligatures_are_folded() -> None:
    # PDFs encode "benefit" as "bene\ufb01t"; unfixed it never matches the query.
    assert normalize("bene\ufb01t and \ufb02ow") == "benefit and flow"


def test_invisible_characters_are_removed() -> None:
    assert normalize("pre\u00admium\u00a0paid") == "premium paid"


def test_ordinary_text_is_untouched() -> None:
    assert normalize("Section 3 - Exclusions") == "Section 3 - Exclusions"
