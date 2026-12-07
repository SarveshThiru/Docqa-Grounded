"""Grounded answer generation over retrieved chunks.

The contract is the project's core claim: answer only from the retrieved passages,
cite the page, and refuse when the passages do not contain the answer. A citation
the retriever never returned is kept separately, never presented as support.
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
    "2. Cite the passage you used, inline, in the form [doc_id pN] exactly as the "
    "passage header shows it. A sentence without a citation is not allowed.\n"
    f"3. If the passages do not contain the answer, reply exactly: {REFUSAL}\n"
    "4. Answer in the language the question is asked in.\n"
    "5. Be specific: quote the limit, amount, period or exclusion the document states."
)

_CITE = re.compile(r"\[([a-z0-9_]+)\s+p(\d+)\]", re.IGNORECASE)


@dataclass
class Answer:
    text: str
    citations: list[tuple[str, int]] = field(default_factory=list)
    unverified: list[tuple[str, int]] = field(default_factory=list)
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
    retrieved = {(h.doc_id, h.page) for h in hits}
    seen: list[tuple[str, int]] = []
    unverified: list[tuple[str, int]] = []
    for doc, page in _CITE.findall(text):
        pair = (doc.lower(), int(page))
        bucket = seen if pair in retrieved else unverified
        if pair not in bucket:
            bucket.append(pair)
    stripped = text.strip()
    return Answer(
        text=stripped,
        citations=seen,
        unverified=unverified,
        refused=stripped.startswith(REFUSAL),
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
