from __future__ import annotations

from docqa.eval.answers_multilingual import _multilingual_metrics
from docqa.translate import question_to


def _record(qid: str, mismatch: list[int]) -> dict:
    return {
        "qid": qid,
        "lang": "ta",
        "question": "...",
        "answerable": True,
        "gold": [["doc", 1]],
        "retrieved": [],
        "answer": "a",
        "english": "a",
        "query_english": "...",
        "citations": [["doc", 1]],
        "out_of_range": [],
        "refused": False,
        "mismatch": mismatch,
        "gold_retrieved": True,
        "usage": {},
        "latency_ms": 1.0,
        "grade": {"correctness": 2, "unsupported": [], "reason": "", "usage": {}},
        "unsupported_pages": [],
    }


def test_multilingual_metrics_add_mismatch_and_kind() -> None:
    metrics = _multilingual_metrics([_record("a", [2]), _record("b", [])], "run")
    assert metrics["kind"] == "answers_multilingual"
    assert metrics["mismatch_count"] == 1
    assert metrics["mismatch_rate"] == 0.5
    assert metrics["graded"] == 2


def test_question_to_uses_the_target_language_prompt() -> None:
    seen = {}

    def fake_chat(messages, model=None, max_tokens=0):
        seen["system"] = messages[0]["content"]
        return "DIM ", {"prompt_tokens": 1, "completion_tokens": 1}

    text, _ = question_to("What is PMJJBY?", "ta", chat_fn=fake_chat)
    assert text == "DIM"
    assert "Tamil" in seen["system"]
