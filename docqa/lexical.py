"""Lexical retrieval: BM25 over data/chunks.jsonl.

Postgres full-text was measured first and lost to BM25 by a wide margin
(hit@10 0.438 vs 0.625): ts_rank_cd has no IDF, so a dense premium table
containing "premium" fifty times outranks the page that answers the question.
The index builds from the same chunks.jsonl in under a second, so there is no
second store to keep in sync -- it is a derived cache, not a service.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from rank_bm25 import BM25Okapi

from .models import Hit

ROOT = Path(__file__).resolve().parents[1]
_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@lru_cache(maxsize=1)
def _index() -> tuple[list[dict], BM25Okapi]:
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return rows, BM25Okapi([_tokens(row["content"]) for row in rows])


def search(query: str, k: int) -> list[Hit]:
    rows, bm25 = _index()
    scores = bm25.get_scores(_tokens(query))
    order = scores.argsort()[::-1][:k]
    return [
        Hit(
            chunk_id=rows[i]["chunk_id"],
            doc_id=rows[i]["doc_id"],
            page=rows[i]["page"],
            section=rows[i]["section"],
            content_type=rows[i]["content_type"],
            content=rows[i]["content"],
            score=float(scores[i]),
        )
        for i in order
    ]
