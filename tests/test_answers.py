from __future__ import annotations

from docqa.eval.answers import citation_scores, gold_text
from docqa.eval.metrics import percentile


def test_gold_text_joins_chunks_in_document_order() -> None:
    pages = {("doc", 2): [("doc:p2:c10", "tenth"), ("doc:p2:c2", "second")]}
    assert gold_text(pages, [("doc", 2)]) == "### doc p2\nsecond\ntenth"


def test_percentile_is_nearest_rank_not_interpolated() -> None:
    values = [float(n) for n in range(1, 21)]
    assert percentile(values, 0.50) == 11.0
    assert percentile(values, 0.95) == 19.0
    assert percentile([], 0.95) == 0.0


def test_citation_scores_count_invented_numbers_as_unsupported() -> None:
    graded = [
        {"citations": [["a", 1], ["b", 2]], "unsupported_pages": [["b", 2]], "out_of_range": [9]},
        {"citations": [["a", 1]], "unsupported_pages": [], "out_of_range": []},
    ]
    assert citation_scores(graded) == (2, 4, 1)

