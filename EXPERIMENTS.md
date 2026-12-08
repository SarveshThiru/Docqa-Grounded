# Experiments

Every experiment is a run directory. A run is immutable once written. Numbers in the
README are generated from runs; they are never typed by hand.

## Run identity

```
runs/2026-12-09T10-15_bge-m3_c800_rr-on_llm-gemini/
  run.json         config + environment, written before the run starts
  records.jsonl    one line per question, appended as the run progresses
  metrics.json     computed from records.jsonl, never edited
```

`run_id = <UTC timestamp>_<embed>_<chunk>_<rerank>_<llm>`. A re-run of the same
config gets a new timestamp; it never overwrites an old run.

`run.json` must contain: `git_sha`, `corpus_hash` (SHA-256 of the sorted document
SHA-256 list), `n_questions`, `question_set_hash`, model IDs (the provider's versioned
tag is the version), prompt file hashes, top_k, and the machine (CPU/GPU, RAM). Answer
runs add `temperature` and `seed`; `seed` is `null` where the provider does not accept
one. A run missing any of these is invalid and cannot feed the table.

## `records.jsonl`

```json
{"qid":"ta-fin-007","lang":"ta","question":"…",
 "gold_pages":[{"doc":"…","page":12,"span":"…"}],
 "translated_query":"…",
 "retrieved":[{"doc":"…","page":12,"chunk_id":"…","rrf":0.031,"rerank":0.87}],
 "answer":"…","citations":[{"doc":"…","page":12,"verified":true}],
 "judge":{"correctness":2,"grounded":true,"rationale":"…"},
 "latency_ms":{"translate":210,"retrieve":95,"rerank":180,"generate":2100},
 "tokens":{"in":3100,"out":280},"cost_usd":0.0041,"refused":false}
```

Rules:
- `retrieved` is the full ranked list that the generator saw, not a sample. Each
  entry is one page carrying all of its chunks, ordered; `chunk_id` is the best
  matching chunk of that page.
- `gold_pages` is written by the question author before the run. It is never edited
  after seeing results; a bad question is retired and a new `qid` is created.
- `answer` is the raw model output. Citation rendering happens later.
- Failures are recorded, not dropped (`"error": "..."`). A run with silently missing
  questions is invalid.

Retrieval-only runs (Phase 2, `kind: "retrieval"`) write the same file with the
answer-side keys absent: `gold` is a `[doc, page]` pair list, `retrieved` holds
`doc`, `page`, `chunk_id`, `score`, `section`, and `latency_ms` is a number.
Adding answer-side keys later does not change the retrieval fields.

Answer runs (`kind: "answers"`) add `answerable`, `answer`, `citations`, `out_of_range`,
`refused`, `gold_retrieved`, `usage` (prompt/completion tokens) and, for answerable
questions only, `grade` (`correctness`, `unsupported`, `reason`). `latency_ms` is
retrieval plus generation; the judge call is not in it. The judge model and both prompt
hashes are in `run.json`, and the judge is always a different model from the generator.
A question with `answerable: false` has no `gold`, is never graded, and is scored only
by whether it was refused.

Multilingual runs (`kind: "answers_multilingual"`, produced by
`python -m docqa.eval.answers_multilingual` from `eval/questions_multilingual.yaml`)
add `lang`, `query_english`, `mismatch` (dropped citation numbers), `english` (the
English answer before translation), and translation usage in `usage`. The generator
and judge are unchanged — the judge grades the English answer — so correctness is
comparable with the English run; only the translation prompts and their hashes are
added to `run.json`.

What these metrics do and do not measure yet:

- `citation_precision` is counted per citation and includes invented citation numbers
  as unsupported; `citation_n` is in `metrics.json`. Citations cluster within a
  question, so its interval is optimistic.
- `citation_recall` is "the gold page was cited", not "the gold span was cited": spans
  are not annotated, pages are.
- `hallucination_rate` is the judge's unsupported-citation list, not a span-level
  entailment check.
- `refusal_accuracy` is measured only on the six unanswerable questions in the set.
  Answerable refusals are reported as `refused_rate` and are not counted as correct; a
  refusal there means retrieval did not supply the gold page, which
  `refused_with_gold_retrieved` separates and is not the same thing.
- `cost_per_query_usd` is not recorded: the NVIDIA NIM endpoint reports tokens, not
  charges. Tokens per query are in `metrics.json`.

## Metrics (definitions fixed before Phase 3)

| Metric | Definition |
|---|---|
| `hit@k` | ≥1 gold page appears among the top-k retrieved pages (chunks of a page are collapsed first) |
| `gold_retrieved_rate` | share of answerable questions whose gold page was in the top-k the generator saw (the CI gate's retrieval proxy) |
| `mrr@k` | mean of 1/rank of the first gold page |
| `citation_precision` | fraction of cited (doc,page) that contain a gold span |
| `citation_recall` | fraction of gold spans that are cited |
| `answer_correctness` | judge score 0/1/2 vs gold answer, rationale required |
| `hallucination_rate` | answers with ≥1 claim unsupported by retrieved chunks |
| `refusal_accuracy` | correct refusals on the unanswerable subset |
| `false_refusal_rate` | refusals on the answerable subset |
| `p50/p95_latency_ms` | wall clock, per query, including translation |
| `cost_per_query_usd` | provider-reported cost, summed across calls |

Report every proportion with **n** and a **Wilson 95% interval**. A difference whose
intervals overlap is reported as "not distinguishable at this n", not as an improvement.

## Ablation grid (Phase 3)

| Axis | Values | Constant |
|---|---|---|
| chunk size | 500 / 800 / 1200 chars | best embed, rerank off (P2-b) |
| reranker | off / MiniLM-L6 | measured in Phase 2 (P2-b): off, revisit on GPU |
| embedding | `BAAI/bge-base-en-v1.5` / `intfloat/multilingual-e5-large` | best chunk, rerank off |
| LLM | 2 providers, different families | best retrieval config |
| translation | English→Tamil/Hindi via dedicated prompts | best retrieval config |

One axis changes at a time. The final table includes the baseline and the winner, plus
every run directory. Negative results stay in the table.

## CI gate (Phase 4)

`docqa/eval/ci_gate.py` compares the latest answer run against `runs/baseline/`. A gate
fails if the **lower bound** of the current Wilson interval falls below the baseline's
lower bound minus half the baseline's interval width — i.e., a drop larger than the
measurement uncertainty at the baseline sample size.

```bash
uv run python -m docqa.eval.ci_gate --bootstrap   # create baseline from latest run
uv run python -m docqa.eval.ci_gate               # exit 1 on regression, 0 on pass
```

Gates:

| Metric | Baseline n | Condition |
|---|---:|---|
| `gold_retrieved_rate` | answerable questions (97) | current lower bound < baseline lower - baseline half-width |
| `citation_precision` | cited passages (75) | same |
| `refusal_accuracy` | unanswerable questions (6) | same |

`hit@5` is a retrieval-run metric. An answer run only knows whether the gold page
reached the generator, so the gate uses `gold_retrieved_rate` at the run's `top_k`.

Tolerance is **not a constant** — it is the Wilson half-width from the baseline run,
so it shrinks as the question set grows. The baseline run directory is committed,
so the gate is reproducible and the numbers are auditable.
