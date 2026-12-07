"""Grounded answer generation over retrieved chunks.

The contract is the project's core claim: answer only from the retrieved passages,
cite the passage, and refuse when the passages do not contain the answer.

Citations are passage numbers, not document ids: the model writes [3], and this
module maps it back through the retrieved list. Small models copy a number
reliably and cannot invent a document id, so the page in the answer is always one
we actually retrieved. That is structural verification, not semantic: whether the
passage supports the claim is the judge's job, not this parser's.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .llm import chat
from .models import Hit

ROOT = Path(__file__).resolve().parents[1]
REFUSAL = "Not found in the document."
SYSTEM = (
    "You answer questions about Indian financial and government documents: insurance "
    "policy wordings, loan terms, and government scheme guidelines.\n"
    "Rules:\n"
    "1. Use only the numbered context passages. Do not use outside knowledge.\n"
    "2. Cite the one passage that states the fact, as [2]. Cite only what you used; do "
    "not list several passages for one sentence. Do not repeat a citation.\n"
    f"3. If the passages do not contain the answer, reply exactly: {REFUSAL}\n"
    "4. Answer in the language the question is asked in.\n"
    "5. Be specific: quote the limit, amount, period or exclusion the document states."
)

_CITE = re.compile(r"\[(\d{1,2})\]")
_REFUSAL_CORE = "not found in the document"


@dataclass
class Answer:
    text: str
    citations: list[tuple[str, int]] = field(default_factory=list)
    out_of_range: list[int] = field(default_factory=list)
    refused: bool = False
    usage: dict = field(default_factory=dict)


def titles_by_doc() -> dict[str, str]:
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    return {d["doc_id"]: d["title"] for d in manifest["documents"]}


def build_context(hits: list[Hit], titles: dict[str, str]) -> str:
    blocks = []
    for number, hit in enumerate(hits, start=1):
        title = titles.get(hit.doc_id, hit.doc_id)
        blocks.append(
            f"[{number}] {title} | {hit.doc_id} p{hit.page} | {hit.section}\n{hit.content}"
        )
    return "\n\n".join(blocks)


def parse(text: str, hits: list[Hit]) -> Answer:
    citations: list[tuple[str, int]] = []
    out_of_range: list[int] = []
    for raw in _CITE.findall(text):
        number = int(raw)
        if 1 <= number <= len(hits):
            pair = (hits[number - 1].doc_id, hits[number - 1].page)
            if pair not in citations:
                citations.append(pair)
        elif number not in out_of_range:
            out_of_range.append(number)
    stripped = text.strip()
    return Answer(
        text=stripped,
        citations=citations,
        out_of_range=out_of_range,
        # The model reproduces the sentence with or without the final period;
        # requiring the period turned a refusal into an "answer" with no citation.
        refused=stripped.lower().startswith(_REFUSAL_CORE),
    )


def answer(question: str, hits: list[Hit], titles: dict[str, str] | None = None, chat_fn=chat) -> Answer:
    if not hits:
        return Answer(text=REFUSAL, refused=True)
    titles = titles if titles is not None else titles_by_doc()
    messages = [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": f"Context passages:\n\n{build_context(hits, titles)}\n\nQuestion: {question}",
        },
    ]
    text, usage = chat_fn(messages)
    result = parse(text, hits)
    result.usage = usage
    return result
