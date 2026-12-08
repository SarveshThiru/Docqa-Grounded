"""Query and answer translation. English is the index language.

A question in Tamil or Hindi is translated to English for retrieval and generation, and
the grounded English answer is translated back. Translating the answer, not generating
it in the target language, keeps the measured English answer path unchanged and means a
translation cannot introduce a page: every citation was already verified against the
retrieved list before the translator sees the text.

The prompts are pinned here and their hashes go into `run.json`, like the generator's.
"""

from __future__ import annotations

from .llm import chat

LANGUAGES = {"en": "English", "ta": "Tamil", "hi": "Hindi"}

# The exact sentence a user sees when the corpus does not answer the question. The
# English one is what the generator emits; the others are fixed here so a refusal is
# never a model call that might paraphrase it into an answer.
REFUSALS = {
    "en": "Not found in the document.",
    "ta": "இந்த ஆவணத்தில் இல்லை.",
    "hi": "दस्तावेज़ में नहीं मिला.",
}

QUERY_SYSTEM = (
    "Translate the user's question into English. It is about Indian government schemes, "
    "insurance policies or bank loans. Keep scheme names and acronyms such as PMJJBY, "
    "PMSBY, APY, NPS, PMAY, KYC and UPI unchanged. Do not answer the question and do "
    "not explain it. Return only the English translation, with no quotes and no preamble."
)

ANSWER_SYSTEM = (
    "Translate the answer into {language}. Keep every citation marker such as [1] "
    "exactly where it is. Do not add, drop or reword any fact. Return only the translation."
)


QUESTION_TO_SYSTEM = (
    "Translate the user's question into {language}. It is about Indian government "
    "schemes, insurance policies or bank loans. Keep scheme names and acronyms such "
    "as PMJJBY, PMSBY, APY, NPS, PMAY, KYC and UPI unchanged. Do not answer the "
    "question and do not explain it. Return only the translation, no quotes and no "
    "preamble."
)


def to_english(text: str, chat_fn=chat) -> tuple[str, dict]:
    translated, usage = chat_fn(
        [
            {"role": "system", "content": QUERY_SYSTEM},
            {"role": "user", "content": text},
        ],
        max_tokens=200,
    )
    return translated.strip(), usage


def answer_to(text: str, lang: str, chat_fn=chat) -> tuple[str, dict]:
    translated, usage = chat_fn(
        [
            {"role": "system", "content": ANSWER_SYSTEM.format(language=LANGUAGES[lang])},
            {"role": "user", "content": text},
        ],
        max_tokens=600,
    )
    return translated.strip(), usage


def question_to(text: str, lang: str, chat_fn=chat) -> tuple[str, dict]:
    translated, usage = chat_fn(
        [
            {"role": "system", "content": QUESTION_TO_SYSTEM.format(language=LANGUAGES[lang])},
            {"role": "user", "content": text},
        ],
        max_tokens=200,
    )
    return translated.strip(), usage
