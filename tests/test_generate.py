from __future__ import annotations

from docqa.generate import REFUSAL, answer, build_context, parse
from docqa.models import Hit


def _hit(doc: str = "pmjjby_rules", page: int = 2) -> Hit:
    return Hit(f"{doc}:p{page}:t1", doc, page, "Benefits", "text", "Rs.2 lakh is payable on death.", 0.9)


def test_context_carries_the_header_the_citation_must_copy() -> None:
    context = build_context([_hit()], {"pmjjby_rules": "PMJJBY — Revised Rules"})
    assert "PMJJBY — Revised Rules | pmjjby_rules p2" in context
    assert "Rs.2 lakh" in context


def test_citations_are_split_into_verified_and_unverified() -> None:
    hits = [_hit(page=2)]
    result = parse("The cover is Rs.2 lakh [pmjjby_rules p2]. The premium is Rs.436 [pmjjby_rules p9].", hits)
    assert result.citations == [("pmjjby_rules", 2)]
    assert result.unverified == [("pmjjby_rules", 9)]


def test_duplicate_citations_are_reported_once() -> None:
    result = parse("[pmjjby_rules p2] and again [pmjjby_rules p2]", [_hit(page=2)])
    assert result.citations == [("pmjjby_rules", 2)]


def test_refusal_is_detected_and_carries_no_citations() -> None:
    hits = [_hit()]
    result = answer("What is the surrender value?", hits, titles={}, chat_fn=lambda _: (REFUSAL, {}))
    assert result.refused
    assert result.citations == []


def test_empty_retrieval_refuses_without_calling_the_model() -> None:
    def explode(_):
        raise AssertionError("model must not be called with no context")

    result = answer("anything", [], titles={}, chat_fn=explode)
    assert result.refused and result.text == REFUSAL


def test_usage_is_passed_through() -> None:
    usage = {"prompt_tokens": 10, "completion_tokens": 5}
    result = answer("q", [_hit()], titles={}, chat_fn=lambda _: ("Rs.2 lakh [pmjjby_rules p2]", usage))
    assert result.usage == usage
    assert not result.refused
