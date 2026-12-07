from __future__ import annotations

from docqa.models import Hit
from docqa.retrieve import group_by_page


def _hit(chunk_id: str, page: int, content: str, score: float) -> Hit:
    return Hit(chunk_id, "doc", page, "s", "text", content, score)


def test_chunks_of_one_page_become_one_hit_ordered_by_chunk_number() -> None:
    hits = [
        _hit("doc:p3:c10", 3, "tenth", 0.5),
        _hit("doc:p3:c2", 3, "second", 0.9),
        _hit("doc:p4:c1", 4, "other page", 0.7),
    ]
    merged = group_by_page(hits)
    assert [(h.page, h.content) for h in merged] == [
        (3, "second\ntenth"),
        (4, "other page"),
    ]


def test_the_highest_scoring_chunk_ranks_the_page() -> None:
    hits = [
        _hit("doc:p1:c1", 1, "a", 0.2),
        _hit("doc:p1:c2", 1, "b", 0.8),
        _hit("doc:p2:c1", 2, "c", 0.5),
    ]
    merged = group_by_page(hits)
    assert [h.page for h in merged] == [1, 2]
    assert merged[0].score == 0.8


def test_a_page_is_not_duplicated() -> None:
    hits = [_hit("doc:p1:c1", 1, "a", 0.2), _hit("doc:p1:c2", 1, "b", 0.3)]
    assert len(group_by_page(hits)) == 1
