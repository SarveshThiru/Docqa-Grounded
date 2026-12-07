from __future__ import annotations

from docqa.ingest.pii import redact, verhoeff_valid


def _valid_aadhaar() -> str:
    for last in range(10):
        candidate = f"23456789012{last}"
        if verhoeff_valid(candidate):
            return candidate
    raise AssertionError("no valid checksum found")


def test_aadhaar_is_redacted() -> None:
    aadhaar = _valid_aadhaar()
    out, counts = redact(f"Aadhaar number: {aadhaar} is on file.")
    assert aadhaar not in out
    assert "[REDACTED:AADHAAR]" in out
    assert counts["AADHAAR"] == 1


def test_invalid_aadhaar_is_not_touched() -> None:
    out, counts = redact("Reference 123456789012 in the annexure.")
    assert "123456789012" in out
    assert counts.get("AADHAAR", 0) == 0


def test_pan_phone_email() -> None:
    out, counts = redact("PAN ABCDE1234F, phone 9876543210, mail a.b@gmail.com")
    assert "ABCDE1234F" not in out
    assert "9876543210" not in out
    assert "a.b@gmail.com" not in out
    assert counts["PAN"] == 1
    assert counts["PHONE"] == 1
    assert counts["EMAIL"] == 1


def test_published_contact_email_is_kept() -> None:
    out, counts = redact("For claims write to care@insurer.example.co.in")
    assert "care@insurer.example.co.in" in out
    assert counts.get("EMAIL", 0) == 0


def test_grouped_aadhaar_with_label_is_redacted() -> None:
    aadhaar = _valid_aadhaar()
    grouped = f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}"
    out, counts = redact(f"Aadhaar No: {grouped}")
    assert aadhaar not in out.replace(" ", "")
    assert counts["AADHAAR"] == 1


def test_real_card_shape_is_redacted() -> None:
    out, counts = redact("Card 4111 1111 1111 1111 was used.")
    assert "4111" not in out
    assert counts["CARD"] == 1


def test_numeric_columns_are_not_mistaken_for_aadhaar() -> None:
    # Real APY contribution table: 4-digit columns separated by spaces. The shape
    # matches Aadhaar, so an unlabelled grouped number must not be redacted.
    grid = "1000 2000 3000 4000 5000 6000"
    out, counts = redact(grid)
    assert out == grid
    assert counts == {}


def test_amounts_and_clause_numbers_survive() -> None:
    text = "Premium is Rs. 436/- per annum. Cover of 1,25,000 applies. See Section 5.2."
    out, counts = redact(text)
    assert out == text
    assert counts == {}
