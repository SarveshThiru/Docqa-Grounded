"""The question set is data, and the metrics depend on its shape."""

from pathlib import Path

import pytest
import yaml

QUESTIONS = Path(__file__).resolve().parents[1] / "eval" / "questions.yaml"


@pytest.fixture(scope="module")
def questions():
    data = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    return [q for q in data["questions"] if not q.get("retired")]


def test_every_question_is_answerable_or_marked_unanswerable(questions):
    # hit@k, recall and correctness divide by answerable questions only; a question
    # with no gold and no flag would be scored as a retrieval miss forever.
    for q in questions:
        if q.get("answerable", True):
            assert q.get("gold"), q["qid"]
        else:
            assert not q.get("gold"), q["qid"]


def test_qids_are_unique(questions):
    qids = [q["qid"] for q in questions]
    assert len(qids) == len(set(qids))
