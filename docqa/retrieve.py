"""Retrieval: pgvector cosine + BM25, fused with Reciprocal Rank Fusion.

RRF is used instead of a weighted score sum because cosine similarity and BM25
scores live on different, uncalibrated scales. RRF only needs the ranks.
"""

from __future__ import annotations

import re
from dataclasses import replace

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

from . import lexical
from .db import connect
from .models import Hit

EMBED_MODEL = "BAAI/bge-base-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
RRF_K = 60

_embedder: TextEmbedding | None = None
_reranker: TextCrossEncoder | None = None


def _embedder_instance() -> TextEmbedding:
    global _embedder
    if _embedder is None:
        _embedder = TextEmbedding(EMBED_MODEL)
    return _embedder


def _reranker_instance() -> TextCrossEncoder:
    global _reranker
    if _reranker is None:
        _reranker = TextCrossEncoder(RERANK_MODEL)
    return _reranker


def _vector(query: str) -> str:
    values = next(iter(_embedder_instance().query_embed([query])))
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def _row(row) -> Hit:
    return Hit(*row)


_COLUMNS = "chunk_id, doc_id, page, section, content_type, content"


def vector_search(query: str, limit: int, conn) -> list[Hit]:
    vec = _vector(query)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLUMNS}, 1 - (embedding <=> %s::vector) AS score"
            " FROM chunks WHERE embedding IS NOT NULL"
            " ORDER BY embedding <=> %s::vector LIMIT %s",
            (vec, vec, limit),
        )
        return [_row(r) for r in cur.fetchall()]


def text_search(query: str, limit: int, conn=None) -> list[Hit]:
    """Lexical leg. BM25, not Postgres FTS: measured 0.625 vs 0.438 hit@10."""
    return lexical.search(query, limit)


def rrf(lists: list[list[Hit]], k: int = RRF_K, weights: list[float] | None = None) -> list[Hit]:
    scores: dict[str, float] = {}
    hits: dict[str, Hit] = {}
    weights = weights or [1.0] * len(lists)
    for hits_list, weight in zip(lists, weights):
        for rank, hit in enumerate(hits_list, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + weight / (k + rank)
            hits.setdefault(hit.chunk_id, hit)
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    return [
        Hit(
            chunk_id=hits[cid].chunk_id,
            doc_id=hits[cid].doc_id,
            page=hits[cid].page,
            section=hits[cid].section,
            content_type=hits[cid].content_type,
            content=hits[cid].content,
            score=score,
        )
        for cid, score in ordered
    ]


def rerank(query: str, candidates: list[Hit], keep: int) -> list[Hit]:
    if not candidates:
        return []
    scores = list(_reranker_instance().rerank(query, [h.content for h in candidates]))
    order = sorted(range(len(candidates)), key=lambda i: scores[i], reverse=True)
    return [
        Hit(**{**candidates[i].__dict__, "score": float(scores[i])}) for i in order[:keep]
    ]


def group_by_page(hits: list[Hit]) -> list[Hit]:
    """Collapse chunks of the same page into one hit.

    Citations are pages, and gold is pages, so a chunk is the wrong unit: three
    chunks of one page occupy three of ten slots and hide other pages. The page's
    text is joined in document order, which also means a page counted as retrieved
    by hit@k actually hands the generator everything that page says.
    """
    pages: dict[tuple[str, int], Hit] = {}
    parts: dict[tuple[str, int], list[str]] = {}
    for hit in hits:
        key = (hit.doc_id, hit.page)
        parts.setdefault(key, []).append(hit.chunk_id)
        if key not in pages or hit.score > pages[key].score:
            pages[key] = hit
    by_id = {h.chunk_id: h for h in hits}
    order_of = {key: sorted(ids, key=_chunk_order) for key, ids in parts.items()}
    merged = [
        replace(hit, content="\n".join(by_id[cid].content for cid in order_of[key]))
        for key, hit in pages.items()
    ]
    return sorted(merged, key=lambda h: h.score, reverse=True)


def _chunk_order(chunk_id: str) -> int:
    """Numeric suffix of the chunk id, so c10 follows c9 instead of c1."""
    return int(re.search(r"(\d+)$", chunk_id).group(1))


def hydrate_pages(hits: list[Hit], conn) -> list[Hit]:
    """Replace each hit's text with the full page, not just the matched chunks.

    hit@k promises the generator the whole page; the retriever only matched some
    chunks of it. Without this a page can be a hit while the clause that answers
    the question is in a sibling chunk the model never sees.
    """
    if not hits:
        return []
    keys = list({(h.doc_id, h.page) for h in hits})
    placeholders = ",".join(["( %s, %s )"] * len(keys))
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT chunk_id, doc_id, page, content FROM chunks"
            f" WHERE (doc_id, page) IN ({placeholders})",
            [value for key in keys for value in key],
        )
        rows = cur.fetchall()
    by_page: dict[tuple[str, int], list[tuple[str, str]]] = {}
    for chunk_id, doc_id, page, content in rows:
        by_page.setdefault((doc_id, page), []).append((chunk_id, content))
    return [
        replace(
            hit,
            content="\n".join(
                content
                for _, content in sorted(
                    by_page[(hit.doc_id, hit.page)], key=lambda pair: _chunk_order(pair[0])
                )
            ),
        )
        for hit in hits
    ]


def search(
    query: str,
    k: int = 8,
    mode: str = "hybrid",
    reranked: bool = False,
    pool: int = 50,
    text_weight: float = 1.0,
    rerank_pool: int = 50,
    conn=None,
) -> list[Hit]:
    """mode: vector | text | hybrid. pool is the candidate depth before reranking.

    Results are pages, not chunks: fetch deeper than k, collapse the chunks of
    each page, then take the top k pages.
    """
    own = conn is None
    if own:
        conn = connect()
    try:
        depth = pool if reranked else max(k * 4, 32)
        if mode == "vector":
            candidates = group_by_page(vector_search(query, depth, conn))
        elif mode == "text":
            candidates = group_by_page(text_search(query, depth))
        elif mode == "hybrid":
            candidates = group_by_page(
                rrf(
                    [
                        vector_search(query, pool, conn),
                        text_search(query, pool),
                    ],
                    weights=[1.0, text_weight],
                )[:pool]
            )
        else:
            raise ValueError(f"unknown mode {mode!r}")
        if reranked:
            pool_hits = hydrate_pages(candidates[:rerank_pool], conn)
            return rerank(query, pool_hits, k)
        return hydrate_pages(candidates[:k], conn)
    finally:
        if own:
            conn.close()

