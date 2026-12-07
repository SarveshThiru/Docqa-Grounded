from __future__ import annotations

from docqa.generate import REFUSAL, answer, build_context, parse
from docqa.models import Hit


def _hits() -> list[Hit]:
    return [
        Hit("pmjjby_faq:p1:t1", "pmjjby_faq", 1, "FAQs", "text", "Rs.2 lakh is payable.", 0.9),
        Hit("pmjjby_rules:p2:t1", "pmjjby_rules", 2, "Benefits", "text", "Rs.436 per annum.", 0.8),
    ]


def test_context_numbers_the_passages_the_citation_refers_to() -> None:
    context = build_context(_hits(), {"pmjjby_faq": "PMJJBY — FAQs"})
    assert context.startswith("[1] PMJJBY — FAQs | pmjjby_faq p1")
    assert "[2] pmjjby_rules | pmjjby_rules p2" in context


def test_a_citation_maps_to_the_retrieved_page() -> None:
    result = parse("The cover is Rs.2 lakh [1]. The premium is Rs.436 [2].", _hits())
    assert result.citations == [("pmjjby_faq", 1), ("pmjjby_rules", 2)]
    assert result.out_of_range == []


def test_a_citation_beyond_the_context_is_flagged_not_accepted() -> None:
    result = parse("The premium is Rs.436 [7].", _hits())
    assert result.citations == []
    assert result.out_of_range == [7]


def test_duplicate_citations_are_reported_once() -> None:
    result = parse("[1] and again [1]", _hits())
    assert result.citations == [("pmjjby_faq", 1)]


def test_refusal_is_detected_with_or_without_the_final_period() -> None:
    for text in (REFUSAL, "Not found in the document", "not found in the document."):
        result = parse(text, _hits())
        assert result.refused, text
        assert result.citations == []


def test_empty_retrieval_refuses_without_calling_the_model() -> None:
    def explode(_):
        raise AssertionError("model must not be called with no context")

    result = answer("anything", [], titles={}, chat_fn=explode)
    assert result.refused and result.text == REFUSAL


def test_usage_is_passed_through() -> None:
    usage = {"prompt_tokens": 10, "completion_tokens": 5}
    result = answer("q", _hits(), titles={}, chat_fn=lambda _: ("Rs.2 lakh [1]", usage))
    assert result.usage == usage
    assert not result.refused
