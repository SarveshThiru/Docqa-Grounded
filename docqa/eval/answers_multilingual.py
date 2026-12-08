"""Multilingual answer evaluation: the English pipeline, asked in Tamil or Hindi.

    uv run python -m docqa.eval.answers_multilingual

Each entry in `eval/questions_multilingual.yaml` is a question in a target language
(machine-translated from the English set with `docqa.translate.question_to`; the
prompt hash is in run.json) plus the `qid` of its English original. Gold pages and
answerability come from the English question at run time.

Every record goes through `docqa.pipeline.ask`: query to English, retrieve, generate
in English, translate the answer back. The judge grades the English answer with the
same prompt as the English run, so correctness is directly comparable. What this run
adds is `mismatch`: citation markers the answer translation dropped, which a user in
that language cannot see.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ..generate import SYSTEM as GENERATE_SYSTEM
from ..llm import MODEL
from ..pipeline import ask
from ..translate import ANSWER_SYSTEM, QUERY_SYSTEM, QUESTION_TO_SYSTEM
from .answers import JUDGE_SYSTEM, ROOT, TOP_K, _git_sha, _metrics, _pages, _write_metrics, grade_all


def _multilingual_metrics(records: list[dict], run_id: str) -> dict:
    metrics = _metrics(records, run_id)
    metrics["kind"] = "answers_multilingual"
    asked = [r for r in records if "mismatch" in r]
    metrics["mismatch_count"] = sum(1 for r in asked if r["mismatch"])
    metrics["mismatch_rate"] = (
        metrics["mismatch_count"] / len(asked) if asked else None
    )
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Multilingual answer evaluation")
    parser.add_argument("--questions", type=Path, default=ROOT / "eval" / "questions_multilingual.yaml")
    parser.add_argument("--english-questions", type=Path, default=ROOT / "eval" / "questions.yaml")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--judge-model", default="stepfun-ai/step-5-preview")
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--judge-workers", type=int, default=4)
    args = parser.parse_args()

    entries = yaml.safe_load(args.questions.read_text(encoding="utf-8"))["questions"]
    english = {
        q["qid"]: q
        for q in yaml.safe_load(args.english_questions.read_text(encoding="utf-8"))["questions"]
    }
    missing = sorted({e["qid"] for e in entries} - set(english))
    if missing:
        raise SystemExit(f"no English original for: {', '.join(missing)}")

    pages = _pages()
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    sha, dirty = _git_sha()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")
    model_slug = MODEL.split("/")[-1].replace(".", "")
    judge_slug = args.judge_model.split("/")[-1].replace(".", "")
    run_id = f"{stamp}_{model_slug}_hybrid_k{args.k}_multilingual_judge-{judge_slug}"
    run_dir = args.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    run_json = {
        "run_id": run_id,
        "kind": "answers_multilingual",
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": sha,
        "git_dirty": dirty,
        "corpus_hash": manifest["corpus_hash"],
        "n_questions": len(entries),
        "question_set_hash": hashlib.sha256(args.questions.read_bytes()).hexdigest(),
        "english_question_set_hash": hashlib.sha256(args.english_questions.read_bytes()).hexdigest(),
        "config": {
            "retrieval": "hybrid",
            "top_k": args.k,
            "generator_model": MODEL,
            "generator_prompt_sha": hashlib.sha256(GENERATE_SYSTEM.encode()).hexdigest()[:16],
            "judge_model": args.judge_model,
            "judge_prompt_sha": hashlib.sha256(JUDGE_SYSTEM.encode()).hexdigest()[:16],
            "query_translation_prompt_sha": hashlib.sha256(QUERY_SYSTEM.encode()).hexdigest()[:16],
            "answer_translation_prompt_sha": hashlib.sha256(ANSWER_SYSTEM.encode()).hexdigest()[:16],
            "question_translation_prompt_sha": hashlib.sha256(QUESTION_TO_SYSTEM.encode()).hexdigest()[:16],
            "judge_workers": args.judge_workers,
            "temperature": 0.0,
            "seed": None,
        },
        "machine": {
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
    }
    (run_dir / "run.json").write_text(json.dumps(run_json, indent=2), encoding="utf-8")

    records = []
    for index, entry in enumerate(entries, start=1):
        src = english[entry["qid"]]
        gold = [(g["doc"], g["page"]) for g in src.get("gold", [])]
        started = time.perf_counter()
        try:
            result = ask(entry["question"], entry["lang"], k=args.k)
        except Exception as exc:
            records.append({
                "qid": entry["qid"],
                "lang": entry["lang"],
                "question": entry["question"],
                "answerable": src.get("answerable", True),
                "gold": gold,
                "error": f"{type(exc).__name__}: {exc}"[:300],
            })
            print(f"{index:>2}/{len(entries)} {entry['qid']:<24} ERROR {str(exc)[:70]}", file=sys.stderr, flush=True)
            continue
        elapsed = (time.perf_counter() - started) * 1000
        hits = result.hits
        records.append({
            "qid": entry["qid"],
            "lang": entry["lang"],
            "question": entry["question"],
            "answerable": src.get("answerable", True),
            "gold": gold,
            "retrieved": [{"doc": h.doc_id, "page": h.page} for h in hits],
            "answer": result.answer.text,
            "english": result.english,
            "query_english": result.query_english,
            "citations": [list(pair) for pair in result.answer.citations],
            "out_of_range": result.answer.out_of_range,
            "refused": result.answer.refused,
            "mismatch": result.mismatch,
            "gold_retrieved": any(
                pair in {(h.doc_id, h.page) for h in hits} for pair in gold
            ),
            "usage": result.answer.usage,
            "latency_ms": round(elapsed, 1),
            "_english_question": src["question"],
            "_cited": [
                (number, h.content)
                for number, h in enumerate(hits, start=1)
                if (h.doc_id, h.page) in result.answer.citations
            ],
            "_hits": [(h.doc_id, h.page) for h in hits],
        })
        print(
            f"asked     {index:>2}/{len(entries)} {entry['lang']} {entry['qid']:<22} "
            f"refused={result.answer.refused!s:<5} mismatch={result.mismatch}",
            file=sys.stderr,
            flush=True,
        )

    grade_all(records, pages, args.judge_model, args.judge_workers)

    with (run_dir / "records.jsonl").open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    _write_metrics(run_dir, _multilingual_metrics(records, run_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
