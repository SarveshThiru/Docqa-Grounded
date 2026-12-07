from __future__ import annotations

from docqa.eval.metrics import hit_at_k, mrr_at_k, percentile, summarise, wilson
from docqa.retrieve import rrf
from docqa.models import Hit


def _hit(chunk_id: str, doc: str = "d", page: int = 1) -> Hit:
    return Hit(chunk_id, doc, page, "s", "text", "c", 0.0)


def test_wilson_bounds_are_a_confidence_interval() -> None:
    low, high = wilson(0, 10)
    assert low == 0.0 and 0.0 < high < 0.35
    low, high = wilson(10, 10)
    assert high == 1.0 and 0.65 < low < 1.0
    low, high = wilson(5, 10)
    assert low < 0.5 < high


def test_hit_at_k_respects_the_cutoff() -> None:
    gold = [("d", 3)]
    assert hit_at_k(gold, [("d", 1), ("d", 3)], 2)
    assert not hit_at_k(gold, [("d", 1), ("d", 3)], 1)
    assert not hit_at_k(gold, [("d", 1), ("other", 3)], 5)


def test_mrr_at_k_is_reciprocal_rank() -> None:
    gold = [("d", 3)]
    assert mrr_at_k(gold, [("d", 3)], 5) == 1.0
    assert mrr_at_k(gold, [("x", 1), ("d", 3)], 5) == 0.5
    assert mrr_at_k(gold, [("x", 1)], 5) == 0.0


def test_rrf_favours_items_found_by_both_legs() -> None:
    a = [_hit("both"), _hit("only-a")]
    b = [_hit("only-b"), _hit("both")]
    fused = [h.chunk_id for h in rrf([a, b])]
    assert fused[0] == "both"
    assert set(fused) == {"both", "only-a", "only-b"}


def test_rrf_weights_can_suppress_a_leg() -> None:
    a = [_hit("vec")]
    b = [_hit("lex")]
    assert [h.chunk_id for h in rrf([a, b], weights=[1.0, 1.0])][0] == "vec"
    assert [h.chunk_id for h in rrf([a, b], weights=[0.0, 1.0])][0] == "lex"


def test_summary_reports_n_and_intervals() -> None:
    records = [
        {"gold": [("d", 1)], "retrieved": [("d", 1)], "latency_ms": 10.0},
        {"gold": [("d", 2)], "retrieved": [("x", 9)], "latency_ms": 20.0},
    ]
    summary = summarise(records, k=10)
    assert summary["n"] == 2
    assert summary["hit@5"] == 0.5
    assert summary["hit@10"] == 0.5
    assert summary["hit@5_ci"][0] < 0.5 < summary["hit@5_ci"][1]
    assert summary["mrr@10"] == 0.5
    assert percentile([10.0, 20.0], 0.95) == 20.0
