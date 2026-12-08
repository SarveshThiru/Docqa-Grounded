from __future__ import annotations

import json
import sys

from docqa.eval import answers
from docqa.eval.answers import citation_scores, gold_text, judge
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



def _fake_chat(monkeypatch, failures: int, payload: str = '{"correctness": 2, "unsupported": [], "reason": "ok"}'):
    calls = []

    def chat(messages, model=None, max_tokens=0):
        calls.append(1)
        if len(calls) <= failures:
            raise TimeoutError("Request timed out.")
        return payload, {"prompt_tokens": 1, "completion_tokens": 1}

    monkeypatch.setattr("docqa.eval.answers.chat", chat)
    monkeypatch.setattr("docqa.eval.answers.time.sleep", lambda seconds: None)
    return calls


def test_judge_retries_a_transient_timeout(monkeypatch) -> None:
    calls = _fake_chat(monkeypatch, failures=2)
    assert judge("q", "gold", "answer", [], "judge")["correctness"] == 2
    assert len(calls) == 3


def test_judge_stops_after_three_failed_attempts(monkeypatch) -> None:
    calls = _fake_chat(monkeypatch, failures=9)
    assert "error" in judge("q", "gold", "answer", [], "judge")
    assert len(calls) == 3


def test_recompute_rewrites_metrics_without_model_calls(tmp_path, monkeypatch) -> None:
    run_dir = tmp_path / "runs" / "2026-01-01T00-00_test"
    run_dir.mkdir(parents=True)
    records = [
        {
            "qid": "graded",
            "answerable": True,
            "gold": [["doc", 1]],
            "refused": False,
            "gold_retrieved": True,
            "citations": [["doc", 1]],
            "unsupported_pages": [],
            "out_of_range": [],
            "latency_ms": 10.0,
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            "grade": {
                "correctness": 2,
                "unsupported": [],
                "reason": "",
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        },
        {
            "qid": "missing",
            "answerable": False,
            "gold": [],
            "refused": True,
            "citations": [],
            "out_of_range": [],
            "latency_ms": 10.0,
            "usage": {},
        },
    ]
    (run_dir / "records.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
    )
    monkeypatch.setattr(sys, "argv", ["answers", "--recompute", str(run_dir)])

    assert answers.main() == 0
    metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["n"] == 2
    assert metrics["graded"] == 1
    assert metrics["judge_errors"] == 0
    assert metrics["gold_retrieved_rate"] == 1.0
    assert metrics["refusal_accuracy"] == 1.0
