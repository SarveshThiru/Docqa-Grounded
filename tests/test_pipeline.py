"""Tests for the translation and multilingual pipeline."""

from __future__ import annotations

import os

import pytest

from docqa.translate import LANGUAGES, REFUSALS, answer_to, to_english
from docqa.pipeline import ask

_HAS_KEY = bool(os.environ.get("NVIDIA_API_KEY"))


def test_refusal_is_fixed_and_not_model_generated():
    # The English generator says "Not found in the document." - the translations
    # are fixed here so a model never gets to paraphrase a refusal.
    assert REFUSALS["ta"] == "இந்த ஆவணத்தில் இல்லை."
    assert REFUSALS["hi"] == "दस्तावेज़ में नहीं मिला."
    # The languages are the three we support
    assert set(LANGUAGES.keys()) == {"en", "ta", "hi"}


def test_pipeline_en_is_identity():
    result = ask("What is the annual premium under PMJJBY?", "en", k=1)
    assert result.query_english == "What is the annual premium under PMJJBY?"
    assert result.english == result.answer.text
    assert result.mismatch == []


@pytest.mark.skipif(not _HAS_KEY, reason="NVIDIA_API_KEY not set; LLM-dependent")
def test_pipeline_refusal_is_not_translated_by_model():
    # The question targets a scheme not in the corpus
    for lang in ("ta", "hi"):
        result = ask("What is the lock-in period for PPF?", lang, k=1)
        assert result.answer.refused
        assert result.answer.text == REFUSALS[lang]
        # English answer is still the English refusal
        assert result.english == REFUSALS["en"]


@pytest.mark.skipif(not _HAS_KEY, reason="NVIDIA_API_KEY not set; LLM-dependent")
def test_pipeline_citations_survive_translation():
    # The probe earlier showed [1] -> [1] in both languages; this is a regression test
    # that the translator prompt keeps citation markers.
    result = ask("What is the annual premium under PMJJBY?", "ta", k=8)
    assert "[1]" in result.answer.text
    assert result.mismatch == []

    result = ask("What is the annual premium under PMJJBY?", "hi", k=8)
    assert "[1]" in result.answer.text
    assert result.mismatch == []
