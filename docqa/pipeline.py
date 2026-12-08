"""The user-facing path: a question in any supported language, answered from pages.

English is the working language inside the system (D1). A Tamil or Hindi question is
translated, retrieval and generation run in English exactly as measured, and only then
is the answer translated back. A refusal is not translated by a model: it is a fixed
sentence per language, so the model never gets a chance to blur "not in this corpus"
into an answer.

Citations are re-parsed on the translated text. If the translator drops [2], the user
cannot see that citation, so it must not count as one; the dropped numbers are returned
in `mismatch` and reported per run.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .generate import Answer, answer, parse
from .retrieve import search
from .translate import LANGUAGES, REFUSALS, answer_to, to_english

TOP_K = 8


@dataclass
class AskResult:
    answer: Answer
    english: str
    query_english: str
    mismatch: list[int] = field(default_factory=list)
    hits: list = field(default_factory=list)


def _add_usage(left: dict, right: dict) -> dict:
    return {
        "prompt_tokens": left.get("prompt_tokens", 0) + right.get("prompt_tokens", 0),
        "completion_tokens": left.get("completion_tokens", 0)
        + right.get("completion_tokens", 0),
    }


def ask(question: str, lang: str = "en", k: int = TOP_K) -> AskResult:
    if lang not in LANGUAGES:
        raise ValueError(f"unsupported language: {lang}")
    if lang == "en":
        english, usage = question, {}
    else:
        english, usage = to_english(question)

    hits = search(english, k=k)
    result = answer(english, hits)
    result.usage = _add_usage(result.usage, usage)

    if lang == "en":
        return AskResult(answer=result, english=result.text, query_english=english, hits=hits)
    if result.refused:
        # The English answer is the English refusal; the user-facing one is the translation.
        english_text = REFUSALS["en"]
        result.text = REFUSALS[lang]
        return AskResult(
            answer=result, english=english_text, query_english=english, hits=hits
        )

    translated, usage = answer_to(result.text, lang)
    final = parse(translated, hits)
    final.usage = _add_usage(result.usage, usage)
    final.refused = False
    mismatch = [
        number
        for number in range(1, len(hits) + 1)
        if (f"[{number}]" in result.text) != (f"[{number}]" in translated)
    ]
    return AskResult(
        answer=final, english=result.text, query_english=english, mismatch=mismatch, hits=hits
    )
