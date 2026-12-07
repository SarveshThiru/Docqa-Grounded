"""Retrieval evaluation.

One run directory per configuration. Nothing is reported that is not in a run.

    uv run python -m docqa.eval.run                 # all configs
    uv run python -m docqa.eval.run --configs hybrid --k 10
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ..db import connect
from ..retrieve import EMBED_MODEL, RERANK_MODEL, search
from .metrics import summarise

ROOT = Path(__file__).resolve().parents[2]
TOP_K = 10

CONFIGS = {
    "vector": dict(mode="vector", reranked=False),
    "text": dict(mode="text", reranked=False),
    "hybrid": dict(mode="hybrid", reranked=False),
    "hybrid-w50": dict(mode="hybrid", reranked=False, text_weight=0.5),
    "hybrid-w25": dict(mode="hybrid", reranked=False, text_weight=0.25),
    "hybrid+rerank": dict(mode="hybrid", reranked=True),
    "hybrid+rerank10": dict(mode="hybrid", reranked=True, rerank_pool=10),
}


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _git_sha() -> tuple[str, bool]:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = bool(
            subprocess.check_output(
                # Untracked run directories and generated reports are outputs, not
                # source: including them would mark every run dirty after the first.
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
        return sha, dirty
    except Exception:
        return "unknown", True


def _run_id(stamp: str, label: str, reranked: bool) -> str:
    embed = EMBED_MODEL.split("/")[-1]
    return f"{stamp}_{embed}_c800_{label}_rr-{'on' if reranked else 'off'}_nollm"


def main() -> int:
    parser = argparse.ArgumentParser(description="Retrieval evaluation")
    parser.add_argument("--questions", type=Path, default=ROOT / "eval" / "questions.yaml")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--configs", nargs="*", default=list(CONFIGS))
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--pool", type=int, default=50)
    args = parser.parse_args()

    data = yaml.safe_load(args.questions.read_text(encoding="utf-8"))
    questions = [
        q for q in data["questions"]
        if not q.get("retired") and q.get("answerable", True)
    ]
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    question_hash = hashlib.sha256(args.questions.read_bytes()).hexdigest()
    sha, dirty = _git_sha()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")

    conn = connect()
    try:
        for name in args.configs:
            if name not in CONFIGS:
                _log(f"unknown config {name!r}")
                return 2
            config = CONFIGS[name]
            run_id = _run_id(stamp, name.replace("+", "-"), config["reranked"])
            run_dir = args.runs_dir / run_id
            run_dir.mkdir(parents=True, exist_ok=False)

            run_json = {
                "run_id": run_id,
                "kind": "retrieval",
                "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "git_sha": sha,
                "git_dirty": dirty,
                "corpus_hash": manifest["corpus_hash"],
                "question_set_hash": question_hash,
                "n_questions": len(questions),
                "config": {
                    "retrieval": name,
                    "mode": config["mode"],
                    "reranked": config["reranked"],
                    "text_weight": config.get("text_weight", 1.0),
                    "rerank_pool": config.get("rerank_pool", 50),
                    "top_k": args.k,
                    "pool": args.pool,
                    "embedding_model": EMBED_MODEL,
                    "reranker_model": RERANK_MODEL if config["reranked"] else None,
                },
                "machine": {
                    "platform": platform.platform(),
                    "cpu_count": os.cpu_count(),
                    "python": platform.python_version(),
                },
            }
            (run_dir / "run.json").write_text(json.dumps(run_json, indent=2), encoding="utf-8")

            records, retrieved_lists = [], []
            for q in questions:
                started = time.perf_counter()
                hits = search(
                    q["question"], k=args.k, pool=args.pool, conn=conn, **config
                )
                elapsed = (time.perf_counter() - started) * 1000
                retrieved = [(h.doc_id, h.page) for h in hits]
                retrieved_lists.append(
                    [
                        {
                            "doc": h.doc_id,
                            "page": h.page,
                            "chunk_id": h.chunk_id,
                            "score": round(h.score, 6),
                            "section": h.section,
                        }
                        for h in hits
                    ]
                )
                records.append(
                    {
                        "qid": q["qid"],
                        "lang": q.get("lang", "en"),
                        "question": q["question"],
                        "category": q["category"],
                        "gold": [(g["doc"], g["page"]) for g in q["gold"]],
                        "retrieved": retrieved,
                        "latency_ms": round(elapsed, 1),
                    }
                )

            with (run_dir / "records.jsonl").open("w", encoding="utf-8") as fh:
                for record, ranked in zip(records, retrieved_lists):
                    fh.write(json.dumps({**record, "retrieved": ranked}, ensure_ascii=False) + "\n")

            metrics = {
                "run_id": run_id,
                "config": name,
                **summarise([{"gold": r["gold"], "retrieved": r["retrieved"], "latency_ms": r["latency_ms"]} for r in records], args.k),
            }
            (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
            _log(
                f"{name:<14} hit@{args.k}={metrics[f'hit@{args.k}']:.3f} "
                f"mrr@{args.k}={metrics[f'mrr@{args.k}']:.3f} "
                f"p95={metrics['p95_latency_ms']:.0f}ms -> {run_dir.name}"
            )
    finally:
        conn.close()

    _log(f"runs written under {args.runs_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
