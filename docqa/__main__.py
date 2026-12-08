"""Retrieval and grounded answering CLI.

    uv run python -m docqa "what is the premium for PMJJBY"
    uv run python -m docqa "what is the premium for PMJJBY" --answer
"""

from __future__ import annotations

import argparse
import sys

from .retrieve import search


def main() -> int:
    parser = argparse.ArgumentParser(description="Retrieve cited chunks and optionally answer")
    parser.add_argument("question")
    parser.add_argument("--k", type=int, default=None)
    parser.add_argument("--mode", default="hybrid", choices=["hybrid", "vector", "text"])
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--answer", action="store_true", help="generate a cited answer (needs NVIDIA_API_KEY)")
    args = parser.parse_args()

    k = args.k or (8 if args.answer else 5)
    try:
        hits = search(args.question, k=k, mode=args.mode, reranked=args.rerank)
    except Exception as exc:
        print(
            f"error: cannot reach the index ({type(exc).__name__}): {exc}\n"
            "is Postgres up? `docker compose up -d` and `uv run python -m docqa.index`",
            file=sys.stderr,
        )
        return 2
    for rank, hit in enumerate(hits, start=1):
        print(
            f"\n[{rank}] {hit.doc_id} p{hit.page} | {hit.section[:60]} "
            f"| {hit.content_type} | score={hit.score:.4f}"
        )
        print("   ", " ".join(hit.content.split())[:280])

    if args.answer:
        from .generate import answer

        try:
            result = answer(args.question, hits)
        except Exception as exc:
            # Missing key, provider timeout, quota: all are user-facing errors,
            # not tracebacks.
            print(f"\nerror: answer generation failed ({type(exc).__name__}): {exc}", file=sys.stderr)
            return 2
        print("\n--- answer")
        print(result.text)
        if result.citations:
            pages = ", ".join(f"{doc} p{page}" for doc, page in result.citations)
            print(f"\ncited pages: {pages}")
        if result.out_of_range:
            warned = ", ".join(str(n) for n in result.out_of_range)
            print(f"\nWARNING: cited passage numbers not in context: {warned}")
        if result.usage:
            print(
                f"\ntokens in/out: {result.usage['prompt_tokens']}/"
                f"{result.usage['completion_tokens']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

