"""Tests for the CI regression gate."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from docqa.eval.ci_gate import _latest_answer_run, _regressed, _wilson


def test_wilson_interval():
    # Known values: 28/45 -> Wilson 95% is approximately 0.47-0.75
    low, high = _wilson(28, 45)
    assert 0.45 < low < 0.5
    assert 0.73 < high < 0.79


def test_regressed_detects_drop():
    baseline = {"gold_retrieved_rate": 0.622, "answerable_n": 45}
    # Current drops to 0.45, well below baseline lower bound
    current = {"gold_retrieved_rate": 0.45, "answerable_n": 45}
    assert _regressed(baseline, current, "gold_retrieved_rate", "answerable_n")

    # Current within Wilson margin - should not regress
    current = {"gold_retrieved_rate": 0.58, "answerable_n": 45}
    assert not _regressed(baseline, current, "gold_retrieved_rate", "answerable_n")


def test_regressed_missing_metrics():
    assert not _regressed({}, {"gold_retrieved_rate": 0.5}, "gold_retrieved_rate", "answerable_n")
    assert not _regressed({"gold_retrieved_rate": 0.5}, {}, "gold_retrieved_rate", "answerable_n")
    assert not _regressed({"gold_retrieved_rate": 0.5, "answerable_n": 0}, {"gold_retrieved_rate": 0.5, "answerable_n": 0}, "gold_retrieved_rate", "answerable_n")


def test_latest_answer_run_finds_correct_kind(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "2026-01-01T00-00_retrieval").mkdir(parents=True)
    (runs / "2026-01-01T00-00_retrieval" / "metrics.json").write_text(
        json.dumps({"kind": "retrieval"})
    )
    (runs / "2026-01-02T00-00_answers").mkdir(parents=True)
    (runs / "2026-01-02T00-00_answers" / "metrics.json").write_text(
        json.dumps({"kind": "answers", "gold_retrieved_rate": 0.5})
    )
    (runs / "2026-01-03T00-00_answers").mkdir(parents=True)
    (runs / "2026-01-03T00-00_answers" / "metrics.json").write_text(
        json.dumps({"kind": "answers", "gold_retrieved_rate": 0.6})
    )

    import docqa.eval.ci_gate as mod
    original = mod.RUNS
    mod.RUNS = runs
    try:
        result = mod._latest_answer_run()
        assert result is not None
        assert result[0] == "2026-01-03T00-00_answers"
        assert result[1]["gold_retrieved_rate"] == 0.6
    finally:
        mod.RUNS = original


def test_latest_answer_run_ignores_the_baseline(tmp_path):
    runs = tmp_path / "runs"
    (runs / "2026-01-02T00-00_answers").mkdir(parents=True)
    (runs / "2026-01-02T00-00_answers" / "metrics.json").write_text(
        json.dumps({"kind": "answers", "gold_retrieved_rate": 0.5})
    )
    (runs / "baseline").mkdir(parents=True)
    (runs / "baseline" / "metrics.json").write_text(
        json.dumps({"kind": "answers", "gold_retrieved_rate": 0.9})
    )

    import docqa.eval.ci_gate as mod
    original = mod.RUNS
    mod.RUNS = runs
    try:
        result = mod._latest_answer_run()
        assert result is not None
        assert result[0] == "2026-01-02T00-00_answers"
    finally:
        mod.RUNS = original
