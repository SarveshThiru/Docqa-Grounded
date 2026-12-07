"""Retrieval-only CLI, used to sanity-check the index before generation exists.

    uv run python -m docqa "what is the premium for PMJJBY"
"""

from __future__ import annotations

import argparse

from .retrieve import search


def main() -> int:
    parser = argparse.ArgumentParser(description="Retrieve cited chunks for a question")
    parser.add_argument("question")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--mode", default="hybrid", choices=["hybrid", "vector", "text"])
    parser.add_argument("--rerank", action="store_true")
    args = parser.parse_args()

    hits = search(args.question, k=args.k, mode=args.mode, reranked=args.rerank)
    for rank, hit in enumerate(hits, start=1):
        print(
            f"\n[{rank}] {hit.doc_id} p{hit.page} | {hit.section[:60]} "
            f"| {hit.content_type} | score={hit.score:.4f}"
        )
        print("   ", " ".join(hit.content.split())[:280])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
