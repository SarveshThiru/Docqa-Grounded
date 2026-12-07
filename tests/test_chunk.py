from __future__ import annotations

from docqa.ingest.chunk import chunk_page, is_heading, table_duplicates_page


def test_heading_detection() -> None:
    assert is_heading("SECTION 3 - EXCLUSIONS")
    assert is_heading("1. Definitions")
    assert is_heading("Preamble")
    assert not is_heading("The policy covers the insured person during the policy period.")
    assert not is_heading("1. The Insured Person shall notify the Company.")
    # Table cell / numeric noise must not become a section label.
    assert not is_heading("CHANDIGARH")
    assert not is_heading("23328709 I 23325325")
    assert not is_heading(
        "2. Burning 500 calories or more in a day through activity as measured by "
        "fitness tracker"
    )


def test_section_follows_the_page() -> None:
    text = (
        "1. Definitions\n\nPolicy means this contract.\n\n"
        "2. Exclusions\n\nWar and nuclear risk are excluded."
    )
    chunks = chunk_page(text, page=1, section="")
    assert chunks[0][0] == "1. Definitions"
    assert chunks[-1][0] == "2. Exclusions"


def test_long_page_is_split_under_target() -> None:
    text = "\n\n".join(["word " * 120 for _ in range(5)])
    chunks = chunk_page(text, page=1, section="X", target=800, overlap=100)
    assert len(chunks) > 1
    assert all(len(content) <= 1400 for _, content in chunks)


def test_table_duplicate_detection() -> None:
    page = "Premium | Cover\n436 | 2 lakh"
    assert table_duplicates_page("Premium | Cover\n436 | 2 lakh", page)
    assert not table_duplicates_page("Age | Premium\n18 | 436", page)
