# docqa-india

Multilingual (English / Tamil / Hindi) question answering over Indian financial and
government documents — insurance policy wordings, loan terms, and scheme guidelines —
with page-level citations and a reproducible evaluation pipeline.

**Status: Phase 4 (grounded answers + CI gate).** Retrieval, page-level citations and
grounded answering are built and measured on the 103-question set; the CI regression
gate compares every new answer run with the committed baseline. The multilingual path
(query→English→answer→Tamil/Hindi) is measured on a 38-question Tamil/Hindi subset:
refusal accuracy 12/12, citation markers lost to translation 0/38, fully correct 64%
(16/25 graded) against 63.5% on the English run — not distinguishable at this n.
Retrieval results live in `reports/retrieval_report.md` and answer results in
`reports/answers_report.md`, both generated from `runs/<run_id>/`. No
number appears anywhere in this repo without a run directory behind it; see
`EXPERIMENTS.md`.

## The problem

A citizen holding an insurance policy or a loan agreement cannot easily answer
"is this treatment excluded?", "what is the foreclosure charge?", or "am I eligible
for this subsidy?" — the answer is buried on page 37 of a PDF, in English. A generic
chat model will answer confidently and sometimes wrongly. This project retrieves the
actual clause, cites the document and page, and refuses when the clause is absent.

## Design in one paragraph

Documents are parsed page by page, scanned pages fall back to OCR, and PII (Aadhaar,
PAN, phone, account numbers) is redacted **before** anything is indexed. A question is
answered from the retrieved pages only, with page-level citations; a Tamil or Hindi
question is translated to English for retrieval, answered, then translated back
(`docqa/pipeline.py`). Retrieval is hybrid: pgvector cosine plus in-process BM25, fused
with RRF. A cross-encoder reranker is implemented and measured but off by default,
because it misses the 200 ms retrieval budget on CPU by more than an order of magnitude
(`DECISIONS.md` P2-b). Evaluation is a first-class component: a pre-registered question
set, run directories, and a CI gate that fails on regression.

## Architecture

`sources.yaml` → `docqa.ingest` (fetch, page-wise extraction, OCR fallback for scanned
pages, PII redaction before indexing, section-aware chunking) → `data/chunks.jsonl` →
`docqa.index` loads chunks and embeddings into Postgres+pgvector (`sql/schema.sql`,
`docker-compose.yml`). At query time `docqa.retrieve` fuses pgvector cosine with
in-process BM25 via RRF (the cross-encoder reranker exists but is off by default,
`DECISIONS.md` P2-b); `docqa.generate` answers only from the numbered passages, cites
them as `[n]`, and refuses with a fixed string when they do not contain the answer;
`docqa.translate` + `docqa.pipeline` translate a Tamil/Hindi question to English and
the answer back. Evaluation is first-class: `eval/questions*.yaml`, `runs/<run_id>/`,
generated `reports/`, and a regression gate that CI runs on every push
(`.github/workflows/ci.yml`).

## Repository layout

```
sources.yaml            corpus provenance: URL, publisher, category
data/manifest.json      what was downloaded, SHA-256, page counts (generated)
data/chunks.jsonl       section-aware chunks with page metadata (generated)
docqa/ingest/           fetch, extract, OCR fallback, PII redaction, chunking
docqa/retrieve.py       pgvector + BM25, RRF fusion, optional rerank
docqa/generate.py       grounded answer with passage-number citations
docqa/translate.py      query→English, answer→Tamil/Hindi
docqa/pipeline.py       multilingual end-to-end path
docqa/llm.py            NVIDIA NIM client (OpenAI-compatible)
docqa/eval/             question set runner, metrics, report generators
eval/questions.yaml     pre-registered questions with gold pages
runs/<run_id>/          run.json, records.jsonl, metrics.json (committed)
reports/                generated ingest, PII, retrieval and answer reports
sql/schema.sql          Postgres + pgvector schema
docker-compose.yml      the single Postgres service
agents/agency/          vendored specialist role definitions (pinned)
DECISIONS.md            what was chosen, rejected, and why
EXPERIMENTS.md          run schema, metric definitions, ablation grid
```

## Setup

```bash
uv sync
docker compose up -d                                  # Postgres + pgvector
uv run python -m docqa.ingest.pipeline --sources sources.yaml
uv run python -m docqa.index                          # load + embed chunks
uv run python -m docqa "What is the annual premium under PMJJBY?"
```

Answer generation needs an LLM key. Copy `.env.example` to `.env` and set
`NVIDIA_API_KEY` (NVIDIA NIM, OpenAI-compatible); `LLM_MODEL` overrides the default
model. Then:

```bash
uv run python -m docqa "What is the annual premium under PMJJBY?" --answer
```

Regression gate:

```bash
uv run python -m docqa.eval.ci_gate --bootstrap   # create baseline from latest run
uv run python -m docqa.eval.ci_gate               # fails if gold_retrieved_rate, citation_precision or refusal_accuracy regress
```

CI runs the test suite and this gate on every push (`.github/workflows/ci.yml`); the
gate compares the latest committed answer run with `runs/baseline/`, so it needs no
services. Rollback is `git revert` — every number in the repo comes from a committed
run directory.

Requires Python 3.12 (managed by `uv`) and Docker. No system OCR binary is needed.

## Non-goals

- Not a chatbot over the open web. The corpus is fixed and every answer is traceable.
- Not a legal or financial advisor. The output cites the clause; the user decides.
- Not a benchmark of model knowledge. If the document does not say it, the system says
  "not found in the document".

## Licence and data

Source PDFs are **not** committed: they are third-party documents and may contain
personal data. `sources.yaml` and `data/manifest.json` make the corpus reproducible.
