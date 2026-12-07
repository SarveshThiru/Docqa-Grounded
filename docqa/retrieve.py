"""Retrieval: pgvector cosine + BM25, fused with Reciprocal Rank Fusion.

RRF is used instead of a weighted score sum because cosine similarity and BM25
scores live on different, uncalibrated scales. RRF only needs the ranks.
"""

from __future__ import annotations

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
    """mode: vector | text | hybrid. pool is the candidate depth before reranking."""
    own = conn is None
    if own:
        conn = connect()
    try:
        if mode == "vector":
            candidates = vector_search(query, k if not reranked else pool, conn)
        elif mode == "text":
            candidates = text_search(query, k if not reranked else pool)
        elif mode == "hybrid":
            candidates = rrf(
                [
                    vector_search(query, pool, conn),
                    text_search(query, pool),
                ],
                weights=[1.0, text_weight],
            )[: (pool if reranked else k)]
        else:
            raise ValueError(f"unknown mode {mode!r}")
        if reranked:
            return rerank(query, candidates[:rerank_pool], k)
        return candidates[:k]
    finally:
        if own:
            conn.close()

