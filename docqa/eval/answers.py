"""Answer evaluation: generate one grounded answer per question, then grade it.

Two models, two jobs. The generator sees only the retrieved pages. The judge sees the
gold page and the cited passages, so it can tell a correct answer from a plausible
one, and a supported citation from an invented support. They are separate models on
purpose: a model grading itself is not evidence.

    uv run python -m docqa.eval.answers
    uv run python -m docqa.eval.answers --recompute runs/<run_id>   # no model calls
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ..generate import SYSTEM as GENERATE_SYSTEM
from ..generate import answer
from ..llm import MODEL, chat
from ..retrieve import search
from .metrics import percentile, wilson

ROOT = Path(__file__).resolve().parents[2]
TOP_K = 8

JUDGE_SYSTEM = """You grade answers about Indian financial and government documents.

You receive: the question, the gold page that contains the answer, the answer under
test, and the text of every passage the answer cited.

Return JSON only, no prose and no code fence:
{"correctness": 0, "unsupported": [], "reason": ""}

correctness:
  2 = states the fact the gold page states, with the right figure, limit or condition.
  1 = partially correct, or correct but missing the specific detail the question asks for.
  0 = wrong, or a refusal although the gold page answers the question.
unsupported: the passage numbers whose cited sentence the passage does not support.
  A refusal cites nothing, so its list is empty.
reason: at most 25 words.
"""

_JSON = re.compile(r"\{.*\}", re.DOTALL)


def _git_sha() -> tuple[str, bool]:
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
        )
        return sha, dirty
    except Exception:
        return "unknown", True


def _pages() -> dict[tuple[str, int], list[tuple[str, str]]]:
    """Every chunk, grouped by page, ready to be joined in document order."""
    pages: dict[tuple[str, int], list[tuple[str, str]]] = {}
    with (ROOT / "data" / "chunks.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            pages.setdefault((row["doc_id"], row["page"]), []).append(
                (row["chunk_id"], row["content"])
            )
    return pages


def _suffix(chunk_id: str) -> int:
    return int(re.search(r"(\d+)$", chunk_id).group(1))


def gold_text(pages: dict, gold: list[tuple[str, int]]) -> str:
    blocks = []
    for doc, page in gold:
        body = "\n".join(
            content
            for _, content in sorted(pages[(doc, page)], key=lambda pair: _suffix(pair[0]))
        )
        blocks.append(f"### {doc} p{page}\n{body}")
    return "\n\n".join(blocks)


def judge(
    question: str,
    gold: str,
    answer_text: str,
    cited: list[tuple[int, str]],
    model: str,
) -> dict:
    cited_block = "\n\n".join(f"[{number}] {body}" for number, body in cited) or "(none)"
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {
            "role": "user",
            "content": (
                f"Question: {question}\n\n"
                f"Gold page:\n{gold}\n\n"
                f"Answer under test:\n{answer_text or '(empty)'}\n\n"
                f"Cited passages:\n{cited_block}"
            ),
        },
    ]
    # One timeout used to cost that question's grade for the whole run. Three tries
    # are cheaper than re-generating 100 answers to recover one.
    for attempt in range(3):
        try:
            raw, usage = chat(messages, model=model, max_tokens=2000)
            break
        except Exception as exc:
            if attempt == 2:
                return {"error": f"{type(exc).__name__}: {exc}"[:200], "usage": {}}
            time.sleep(5 * (attempt + 1))
    match = _JSON.search(raw)
    if not match:
        # The judge occasionally spends the whole budget and returns nothing; one
        # retry beats losing the grade for that question.
        try:
            raw, retry_usage = chat(
                messages + [{"role": "user", "content": "Return the JSON object now."}],
                model=model,
                max_tokens=2000,
            )
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"[:200], "usage": usage}
        usage = {
            "prompt_tokens": usage.get("prompt_tokens", 0)
            + retry_usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0)
            + retry_usage.get("completion_tokens", 0),
        }
        match = _JSON.search(raw)
    if not match:
        return {"error": f"no JSON: {raw[:120]!r}", "usage": usage}
    try:
        parsed = json.loads(match.group(0))
        return {
            "correctness": int(parsed["correctness"]),
            "unsupported": [int(n) for n in parsed.get("unsupported", [])],
            "reason": str(parsed.get("reason", ""))[:200],
            "usage": usage,
        }
    except (ValueError, KeyError, TypeError):
        return {"error": f"bad JSON: {raw[:120]!r}", "usage": usage}


def citation_scores(graded: list[dict]) -> tuple[int, int, int]:
    """(supported citations, all citations, invented numbers) across graded records.

    A page the judge flags in one answer counts as unsupported everywhere it is
    cited: the judge saw the sentence, and erring towards lower precision keeps
    the metric honest.
    """
    pairs = [tuple(pair) for r in graded for pair in r["citations"]]
    bad = {tuple(pair) for r in graded for pair in r["unsupported_pages"]}
    invented = sum(len(r["out_of_range"]) for r in graded)
    return sum(1 for pair in pairs if pair not in bad), len(pairs) + invented, invented


def _metrics(records: list[dict], run_id: str) -> dict:
    answerable_records = [r for r in records if r["answerable"]]
    unanswerable = [r for r in records if not r["answerable"]]
    graded = [r for r in answerable_records if "correctness" in r["grade"]]
    supported, citation_n, invented_citations = citation_scores(graded)
    recall_hits = sum(
        1
        for r in graded
        if any(tuple(pair) in set(map(tuple, r["citations"])) for pair in r["gold"])
    )
    unsupported = sum(1 for r in graded if r["unsupported_pages"])
    refused_rows = [r for r in answerable_records if r.get("refused")]
    return {
        "run_id": run_id,
        "kind": "answers",
        "n": len(records),
        "graded": len(graded),
        "errors": sum(1 for r in records if "error" in r),
        "judge_errors": sum(
            1 for r in records if "grade" in r and "correctness" not in r["grade"]
        ),
        "refused": len(refused_rows),
        "answerable_n": len(answerable_records),
        "unanswerable_n": len(unanswerable),
        "refused_rate": (
            len(refused_rows) / len(answerable_records) if answerable_records else None
        ),
        "refused_ci": list(wilson(len(refused_rows), len(answerable_records))),
        "refused_with_gold_retrieved": sum(
            1 for r in answerable_records if r.get("refused") and r.get("gold_retrieved")
        ),
        "correct_refusals": sum(1 for r in unanswerable if r.get("refused")),
        "refusal_accuracy": (
            sum(1 for r in unanswerable if r.get("refused")) / len(unanswerable)
            if unanswerable
            else None
        ),
        "refusal_accuracy_ci": list(
            wilson(sum(1 for r in unanswerable if r.get("refused")), len(unanswerable))
        ),
        "answered_unanswerable": [
            r["qid"] for r in unanswerable if not r.get("refused")
        ],
        # The gate's retrieval proxy: the gold page reached the generator, so a wrong
        # answer here is a generation failure, not a retrieval one.
        "gold_retrieved_rate": (
            sum(1 for r in answerable_records if r.get("gold_retrieved"))
            / len(answerable_records)
            if answerable_records
            else None
        ),
        "correctness_mean": (
            sum(r["grade"]["correctness"] for r in graded) / len(graded) if graded else None
        ),
        "fully_correct": sum(1 for r in graded if r["grade"]["correctness"] == 2),
        "fully_correct_rate": (
            sum(1 for r in graded if r["grade"]["correctness"] == 2) / len(graded)
            if graded
            else None
        ),
        "fully_correct_ci": list(
            wilson(sum(1 for r in graded if r["grade"]["correctness"] == 2), len(graded))
        ),
        "correctness_counts": {
            score: sum(1 for r in graded if r["grade"]["correctness"] == score)
            for score in (0, 1, 2)
        },
        "citation_precision": supported / citation_n if citation_n else None,
        "citation_n": citation_n,
        "citation_precision_ci": list(wilson(supported, citation_n)),
        "citation_recall": recall_hits / len(graded) if graded else None,
        "citation_recall_ci": list(wilson(recall_hits, len(graded))),
        "hallucination_rate": unsupported / len(graded) if graded else None,
        "hallucination_ci": list(wilson(unsupported, len(graded))),
        "invented_citation_count": invented_citations,
        "p50_latency_ms": percentile(
            [r["latency_ms"] for r in records if "latency_ms" in r], 0.50
        ),
        "p95_latency_ms": percentile(
            [r["latency_ms"] for r in records if "latency_ms" in r], 0.95
        ),
        "prompt_tokens": sum(
            r.get("usage", {}).get("prompt_tokens", 0) for r in records
        ),
        "completion_tokens": sum(
            r.get("usage", {}).get("completion_tokens", 0) for r in records
        ),
        "judge_tokens": sum(
            r.get("grade", {}).get("usage", {}).get("prompt_tokens", 0)
            + r.get("grade", {}).get("usage", {}).get("completion_tokens", 0)
            for r in records
        ),
    }


def _write_metrics(run_dir: Path, metrics: dict) -> None:
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in metrics.items() if k != "run_id"}, indent=2))
    print(f"\nrun: {run_dir}")


def grade_all(records: list[dict], pages: dict, judge_model: str, workers: int) -> None:
    """Grade every answerable record in place, concurrently.

    A multilingual record carries the user-facing answer in `answer` and the English
    one in `english`; the judge always sees the English pair (`english` plus
    `_english_question`) so its verdict is comparable with the English run.
    """

    def grade_one(record: dict) -> dict:
        grade = judge(
            record.get("_english_question", record["question"]),
            gold_text(pages, record["gold"]),
            record.get("english", record["answer"]),
            record["_cited"],
            judge_model,
        )
        record["grade"] = grade
        record["unsupported_pages"] = [
            list(record["_hits"][number - 1])
            for number in grade.get("unsupported", [])
            if 1 <= number <= len(record["_hits"])
        ]
        return record

    to_grade = [r for r in records if "_cited" in r and r["answerable"]]
    # Judging is one remote call per question and dominates wall time; the calls are
    # independent, so they run concurrently. Results are written in question order.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for done, record in enumerate(pool.map(grade_one, to_grade), start=1):
            grade = record["grade"]
            print(
                f"judged    {done:>2}/{len(to_grade)} {record['qid']:<24} "
                f"score={grade.get('correctness', '?')} "
                f"{grade.get('reason', grade.get('error', ''))[:60]}",
                file=sys.stderr,
                flush=True,
            )
    for record in records:
        record.pop("_cited", None)
        record.pop("_hits", None)
        record.pop("_english_question", None)
        if record["answerable"]:
            record.setdefault("grade", {"error": "no grade"})


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate and grade answers")
    parser.add_argument("--questions", type=Path, default=ROOT / "eval" / "questions.yaml")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / "runs")
    parser.add_argument("--judge-model", default="stepfun-ai/step-5-preview")
    parser.add_argument("--k", type=int, default=TOP_K)
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions")
    parser.add_argument("--judge-workers", type=int, default=4)
    parser.add_argument(
        "--recompute",
        type=Path,
        metavar="RUN_DIR",
        help="rewrite metrics.json from records.jsonl without calling a model",
    )
    args = parser.parse_args()

    if args.recompute:
        records = [
            json.loads(line)
            for line in (args.recompute / "records.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        _write_metrics(args.recompute, _metrics(records, args.recompute.name))
        return 0

    data = yaml.safe_load(args.questions.read_text(encoding="utf-8"))
    questions = [q for q in data["questions"] if not q.get("retired")]
    if args.limit:
        questions = questions[: args.limit]
    pages = _pages()
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    sha, dirty = _git_sha()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M")
    model_slug = MODEL.split("/")[-1].replace(".", "")
    judge_slug = args.judge_model.split("/")[-1].replace(".", "")
    run_id = f"{stamp}_{model_slug}_hybrid_k{args.k}_judge-{judge_slug}"
    run_dir = args.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    run_json = {
        "run_id": run_id,
        "kind": "answers",
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": sha,
        "git_dirty": dirty,
        "corpus_hash": manifest["corpus_hash"],
        "n_questions": len(questions),
        "question_set_hash": hashlib.sha256(args.questions.read_bytes()).hexdigest(),
        "config": {
            "retrieval": "hybrid",
            "top_k": args.k,
            "generator_model": MODEL,
            "generator_prompt_sha": hashlib.sha256(GENERATE_SYSTEM.encode()).hexdigest()[:16],
            "judge_model": args.judge_model,
            "judge_prompt_sha": hashlib.sha256(JUDGE_SYSTEM.encode()).hexdigest()[:16],
            "judge_workers": args.judge_workers,
            "temperature": 0.0,
            "seed": None,  # the NIM endpoint does not accept one; recorded as unused
        },
        "machine": {
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
    }
    (run_dir / "run.json").write_text(json.dumps(run_json, indent=2), encoding="utf-8")

    records = []
    for index, q in enumerate(questions, start=1):
        gold = [(g["doc"], g["page"]) for g in q.get("gold", [])]
        started = time.perf_counter()
        try:
            hits = search(q["question"], k=args.k)
            result = answer(q["question"], hits)
        except Exception as exc:
            # A provider hiccup must not throw away the questions already answered.
            record = {
                "qid": q["qid"],
                "question": q["question"],
                "answerable": q.get("answerable", True),
                "gold": gold,
                "error": f"{type(exc).__name__}: {exc}"[:300],
            }
            records.append(record)
            print(f"{index:>2}/{len(questions)} {q['qid']:<24} ERROR {record['error'][:70]}", file=sys.stderr, flush=True)
            continue
        elapsed = (time.perf_counter() - started) * 1000

        cited = [
            (number, hit)
            for number, hit in enumerate(hits, start=1)
            if (hit.doc_id, hit.page) in result.citations
        ]
        records.append(
            {
                "qid": q["qid"],
                "question": q["question"],
                "answerable": q.get("answerable", True),
                "gold": gold,
                "retrieved": [{"doc": h.doc_id, "page": h.page} for h in hits],
                "answer": result.text,
                "citations": [list(pair) for pair in result.citations],
                "out_of_range": result.out_of_range,
                "refused": result.refused,
                "gold_retrieved": any(
                    pair in {(h.doc_id, h.page) for h in hits} for pair in gold
                ),
                "usage": result.usage,
                "latency_ms": round(elapsed, 1),
                "_cited": [(number, hit.content) for number, hit in cited],
                "_hits": [(h.doc_id, h.page) for h in hits],
            }
        )
        print(
            f"generated {index:>2}/{len(questions)} {q['qid']:<24} "
            f"refused={result.refused!s:<5} tokens={result.usage.get('prompt_tokens', 0)}",
            file=sys.stderr,
            flush=True,
        )

    grade_all(records, pages, args.judge_model, args.judge_workers)

    with (run_dir / "records.jsonl").open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    _write_metrics(run_dir, _metrics(records, run_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
