# docqa-india

Multilingual (English / Tamil / Hindi) question answering over Indian financial and
government documents — insurance policy wordings, loan terms, and scheme guidelines —
with page-level citations and a reproducible evaluation pipeline.

**Status: Phase 1 (ingestion). No results are reported yet.** Every number that will
appear below is generated from a logged run; see `EXPERIMENTS.md`.

## The problem

A citizen holding an insurance policy or a loan agreement cannot easily answer
"is this treatment excluded?", "what is the foreclosure charge?", or "am I eligible
for this subsidy?" — the answer is buried on page 37 of a PDF, in English. A generic
chat model will answer confidently and sometimes wrongly. This project retrieves the
actual clause, cites the document and page, and refuses when the clause is absent.

## Design in one paragraph

Documents are parsed page by page, scanned pages fall back to OCR, and PII (Aadhaar,
PAN, phone, account numbers) is redacted **before** anything is indexed. A question in
Tamil, Hindi or English is translated to English for retrieval, answered from retrieved
chunks only, and returned in the user's language with page-level citations. Retrieval
is hybrid (pgvector + Postgres full-text, fused with RRF) and reranked. Evaluation is a
first-class component: a 100+ question set, ablations, and a CI gate that fails on
regression.

Architecture diagram and results table: **added in Phase 6, from the actual system.**

## Repository layout

```
sources.yaml            corpus provenance: URL, publisher, category
data/manifest.json      what was downloaded, SHA-256, page counts (generated)
data/chunks.jsonl       section-aware chunks with page metadata (generated)
reports/                generated ingest and PII reports
agents/agency/          vendored specialist role definitions (pinned)
DECISIONS.md            what was chosen, rejected, and why
EXPERIMENTS.md          run schema, metric definitions, ablation grid
```

## Setup

```bash
uv sync
uv run python -m docqa.ingest.pipeline --sources sources.yaml
```

Requires Python 3.12 (managed by `uv`). No system OCR binary is needed.

## Non-goals

- Not a chatbot over the open web. The corpus is fixed and every answer is traceable.
- Not a legal or financial advisor. The output cites the clause; the user decides.
- Not a benchmark of model knowledge. If the document does not say it, the system says
  "not found in the document".

## Licence and data

Source PDFs are **not** committed: they are third-party documents and may contain
personal data. `sources.yaml` and `data/manifest.json` make the corpus reproducible.
