# Decisions

Format: **Chosen / Rejected / Why / Evidence / Revisit if.**
This file is append-only. A reversed decision gets a new entry that supersedes the old one.

---

## D1 — Multilingualism lives on the query and answer side

**Chosen.** The corpus is English (as published). A Tamil/Hindi/English question is
detected, translated to English for retrieval, answered in the user's language, and
cites the original English page.

**Rejected.** A fully multilingual index. BGE-M3 can embed Tamil/Hindi, but BM25 over
Indic scripts is weak (agglutinative morphology, no stemming) and the eval matrix
doubles for no product gain.

**Why.** Indian insurance, loan and scheme documents are published in English. The
user-facing problem is comprehension, not monolingual search.

**Evidence.** `sources.yaml` — every source is an English publication.
**Revisit if.** A Hindi/Tamil document subset is added; then cross-lingual retrieval
becomes a separate, measured ablation (Phase 2 stretch).

---

## D2 — Postgres + pgvector, not Qdrant

**Chosen.** One Postgres instance holds chunks, embeddings, feedback, eval runs and
dashboard queries. Hybrid retrieval = pgvector cosine + Postgres full-text, fused with
Reciprocal Rank Fusion.

**Rejected.** Qdrant (second service; Postgres still needed for everything else);
weighted score-sum fusion (requires score calibration that cannot be defended);
a separate `bm25s` index (two stores to keep in sync).

**Why.** Fewer moving parts, one backup, one connection string, and the eval tables
live next to the chunks they score.

**Known limitation.** Postgres FTS is English-tuned. This is acceptable only because
D1 translates queries to English first. Stated in the README rather than hidden.

**Evidence.** Phase 2 implementation + `DECISIONS` entry when load is measured.
**Revisit if.** Corpus exceeds ~1M chunks or hybrid recall plateaus.

---

## D3 — The reranker must earn its place

**Chosen.** `ms-marco-MiniLM-L-6-v2` (22M) over top-50, keep top-8. Reranker on/off is
an ablation, not an assumption.

**Rejected.** `bge-reranker-v2-m3` (568M). No GPU on the target machine; a 568M
cross-encoder over 50 candidates would dominate p95 latency.

**Why.** Retrieval quality is the product, but an unmeasured reranker is a latency
regression with a nice name.

**Evidence.** Phase 3 ablation `rerank=off|minilm`.
**Revisit if.** A GPU is available, or the ablation shows a large, significant gain
worth the latency.

---

## D4 — Redaction happens at extraction time

**Chosen.** PyMuPDF text layer → OCR fallback → PII detect/redact → chunk → store.
Logs record counts by type and page only. Originals never enter the index.

**Rejected.** Redacting at query time or at display time. Both leave raw PII in the
database, backups and eval fixtures.

**Why.** A redaction step after indexing is a data-leak bug waiting for a backup
restore. Aadhaar is checksum-validated (Verhoeff) to keep false positives down.

**Evidence.** `reports/pii_report.json`, post-index scan returns zero detector hits.
**Revisit if.** Multilingual PII (Tamil/Hindi numerals, transliterated names) enters
the corpus; the current detector is Latin-script and number-based.

---

## D5 — Only run logs may produce numbers

**Chosen.** `runs/<run_id>/records.jsonl` is the source of truth. `metrics.json` and
the README table are generated from it. A proportion is reported with n and a Wilson
interval.

**Rejected.** Hand-typed results tables, best-of-N reporting, unpaired comparisons
across different question sets.

**Why.** An entry-level candidate will be asked "how do you know?". A run ID is the
answer. Wilson intervals prevent claiming a 2-point win that is noise.

**Evidence.** `EXPERIMENTS.md`, Phase 3 CI gate.
**Revisit if.** Never.

---

## P1-a — Python 3.12 via uv

**Chosen.** `uv` with Python 3.12 for the project environment.
**Rejected.** System Python 3.14. The ML stack's wheel coverage on 3.14 is the kind of
problem that costs a day and teaches nothing.
**Why.** Reproducible env in one command; 3.12 is the safest current target for
PyMuPDF/onnxruntime.
**Evidence.** `pyproject.toml` `requires-python`.
**Revisit if.** The full stack publishes stable 3.14 wheels and CI proves it.

---

## P1-b — RapidOCR instead of Tesseract

**Chosen.** `rapidocr-onnxruntime` for scanned pages.
**Rejected.** Tesseract. It needs a separate system install on Windows, and the repo
must work from a clean clone with `uv sync` alone.
**Why.** Pure pip, CPU-only, bundled models, adequate for English policy scans.
**Evidence.** `reports/ingest_report.md` lists OCR pages per document.
**Revisit if.** OCR accuracy on a scanned sample is materially worse than Tesseract's;
then document the system dependency instead of hiding it.

---

## P1-c — Phase 1 writes a portable artifact, not a database

**Chosen.** Phase 1 emits `data/chunks.jsonl` + `data/manifest.json`. Postgres load
happens in Phase 2, where retrieval actually exercises it.
**Rejected.** Standing up Postgres in Phase 1 just to satisfy the word "indexed".
Docker was not running, and extraction quality is the real Phase 1 risk.
**Why.** The Phase 1 gate is about parsing, dedup and redaction. The artifact is
reviewable without infrastructure and diffable in git.
**Evidence.** `data/chunks.jsonl`, `reports/ingest_report.md`.
**Revisit if.** Phase 2 shows the JSONL→Postgres load is lossy; then the schema moves
earlier.

---

## P1-d — Chunks never span pages; tables are never split

**Chosen.** Section-aware chunks within a page, ~800 chars, 100-char overlap. A table
is one chunk regardless of size.
**Rejected.** Fixed-size sliding windows across the whole document. Cheaper, but a
citation to "page 12" becomes a lie when the chunk starts on page 11.
**Why.** Citation accuracy is the differentiator; the chunk boundary must match the
citation unit.
**Evidence.** Phase 3 `citation_precision`; chunk-size ablation in Phase 3.
**Revisit if.** Section-aware chunking produces too many tiny chunks on form-heavy
documents.
---

## P1-e — Source PDFs are not committed

**Chosen.** `data/raw/` is gitignored. The repo commits `sources.yaml` (URLs) and
`data/manifest.json` (SHA-256, page count, fetch date).
**Rejected.** Committing the corpus for convenience.
**Why.** The documents are third-party copyrighted; some may contain real PII in
examples. The manifest makes the corpus reproducible without redistribution.
**Evidence.** `.gitignore`, `sources.yaml`, `data/manifest.json`.
**Revisit if.** A source explicitly permits redistribution and the licence is recorded.

---

## P1-f — Aadhaar and card detection need a positive shape signal

**Chosen.** An Aadhaar number is redacted if it is 12 contiguous digits, or written in
4-4-4 groups **and** labelled (`Aadhaar`, `UIDAI`, `UID`). Both require a valid Verhoeff
checksum. A card number requires a valid Luhn checksum **and** a real issuer prefix
(Visa, Mastercard, Amex, RuPay, Diners, Discover) **and** a plausible grouping
(4-4-4-4, 4-4-4-1, 4-6-5).
**Rejected.** Shape-only patterns with a checksum. The post-index audit caught this on
real data: the APY contribution table is a grid of 4-digit columns, `2000 3000 4000`
matches the Aadhaar shape, and one run in ten passes Verhoeff by chance. The same grid
defeated the Luhn-only card pattern. Loosening the detector to keep the audit green
would have hidden the bug instead of fixing it.
**Why.** Precision and recall are both required: an over-firing detector redacts policy
numbers that users legitimately ask about, and a reviewer cannot tell a real hit from
noise. The audit uses the same detector, so a zero result is meaningful rather than
cosmetic.
**Known limitation.** A hyphenated or spaced Aadhaar with no label is not redacted.
Accepted because the corpus is published policy text; stated in the README rather than
implied away.
**Evidence.** `tests/test_pii.py` (14 cases incl. the numeric-grid regression),
`reports/pii_report.json` post-index scan = 0 over 5573 chunks, `reports/pii_selftest.json`.
**Revisit if.** User-uploaded documents enter the index, where an unlabelled grouped
Aadhaar is plausible.

---

## P1-g — Three sources were substituted after verification failed

**Chosen.** `generali_group_health` (HTTP 404), `hdfc_home_loan_mitc` and
`hdfc_npa_sma_literature` (HTTP 403, bot protection), and both MOHUA CLSS guideline
PDFs (HTTP 404) were removed. Replacements were verified to return a real PDF before
being added: Tata AIG Accident Guard Plus wording, NPS Lite operational guidelines, NPS
charge structure, an APY circular.
**Rejected.** Keeping dead URLs in `sources.yaml` "for provenance", and forcing the
HDFC documents through with a spoofed session. A corpus definition that contains links
which 404 today is not reproducible; the honest record is a corpus where every entry
resolves.
**Why.** A gate that passes 30/35 with five known-dead links is a worse artifact than
34/34 with the substitution documented.
**Evidence.** `sources.yaml`, `data/manifest.json` `counts.failed = 0`.
**Revisit if.** HDFC or MOHUA publish stable direct links; then restore them and record
the new corpus hash.

---

## P1-h — Every chunk carries a section, even before the first heading

**Chosen.** Content that appears before any detected heading (cover page, contents page)
takes the document title as its section. Front matter is not dropped.
**Rejected.** Leaving `section` empty for those chunks. 132 of 5571 chunks (2.4%) had no
section, which fails the Phase 1 gate as written, and an empty section label is useless
in a citation.
**Why.** The citation unit is (document, page, section). A missing third element makes
the citation look broken even when the page number is right.
**Evidence.** `reports/ingest_report.md` — `chunks missing section: 0`.
**Revisit if.** Heading detection improves enough that front matter is always labelled
anyway.

---

## P1-i — Text is NFKC-normalized at extraction

**Chosen.** `unicodedata.normalize("NFKC")` plus removal of soft hyphens and
non-breaking spaces, applied to both the text layer and table cells.
**Rejected.** Storing raw extraction. PDFs encode "benefit" as `beneﬁt` and sprinkle
soft hyphens; a user searching "benefit" would miss every occurrence, and the citation
would display a replacement glyph.
**Why.** One line at the extraction boundary prevents a class of retrieval bugs that
would otherwise be diagnosed later as "BM25 is bad".
**Evidence.** `tests/test_extract.py`; post-ingest scan for U+FB01, U+00AD, U+00A0 = 0.
**Revisit if.** A source depends on a distinction NFKC folds away (e.g. superscript
dosages); then the fold becomes per-field rather than global.

---

## P2-a — Supersedes D2: the lexical leg is BM25, not Postgres FTS

**Chosen.** `rank_bm25` over `data/chunks.jsonl`, built in process on first use.
Postgres still holds the chunks and the vectors. The lexical index is a derived cache
rebuilt from the same artifact, not a second service.

**Rejected.** Postgres `ts_rank_cd`. It has no IDF term, so a dense premium table that
contains "premium" fifty times outranks the page that answers the question. Measured
hit@10 on the same 32 questions: **0.438 for Postgres FTS at best** across four query
constructions (0.156 for `plainto_tsquery`, 0.406-0.438 for the AND-then-OR variants)
versus **0.625 for BM25**. Down-weighting FTS in the fusion did not rescue it (0.688 at
weight 0.25, 0.719 at 0.5, worse than vector alone).

**Why.** D2 chose "one Postgres instance" and accepted "Postgres FTS is English-tuned"
as a known limitation. The limitation turned out to be structural, not tuning. Fusion
only helps when both legs are individually competent; a leg at 0.438 drags the result
below vector alone (0.719).

**Cost.** One dependency (`rank_bm25`) and an in-memory index rebuilt in about a second.
The Postgres `tsv` column and GIN index are removed from `sql/schema.sql`; the existing
development volume still carries them until the next `docker compose down -v`, and
nothing reads them.
**Evidence.** `runs/*_text_rr-off_nollm` (BM25) versus the earlier Postgres FTS runs in
the same directory; `reports/retrieval_report.md`.
**Revisit if.** The corpus grows past what fits comfortably in memory, or ParadeDB's
`pg_search` (real BM25 inside Postgres) becomes available; then the cache disappears
again and D2's original shape returns.

---

## P2-b — The reranker fails the latency budget, so it is off by default

**Chosen.** `hybrid` retrieval without a cross-encoder. The reranker stays in the code
as a measured option (`--rerank`), disabled by default.

**Measured.** Over 50 candidates, `ms-marco-MiniLM-L-6-v2` moves hit@5 from 55.6% to
68.9% and MRR@10 from 0.377 to 0.502 on the 45-question set (53.1% to 68.8% and 0.355
to 0.508 on the original 32). It costs **7.0-9.8 s p95** on CPU across repeated runs of
the same config; the spread is why the figure is a range and not one number. Over 10
candidates it costs 0.7-1.2 s p95 and hit@5 falls back to 57.8%, which the best
non-reranked config also reaches: the gain comes from rescuing candidates that fusion
ranked 11-50, so the cheap shortlist buys almost none of it. The budget below is 200 ms.

**Rejected.** Shipping the gain and hiding the cost; and reranking only 10 candidates,
which costs roughly ten times `hybrid` and does not beat it on hit@5.

**Why.** D3 pre-registered this outcome: "reranker on/off is an ablation, cut it if the
latency budget is exceeded." Recording a measured loss is the point of that rule.

**Evidence.** `reports/retrieval_report.md` rows `hybrid+rerank` and `hybrid+rerank10`.
**Revisit if.** A GPU, or a hosted reranker, makes 50 candidates cost under 200 ms. The
quality gain is real and worth revisiting, not deleting.

---

## P2-c — Retrieval latency budget: 200 ms p95

**Chosen.** A single query's retrieval step (embed + both legs + fusion) must stay under
200 ms at p95 on the reference machine, because answer generation and translation also
need room inside a ~3 s interaction.

**Rejected.** An unbounded budget with the reranker enabled, and a per-model budget that
moves with each experiment.

**Why.** Without a written number, "the reranker is slow" is an opinion and every future
config debate reopens it. A constant makes the trade-off falsifiable.

**Evidence.** `hybrid` p95 = 93 ms on the 45-question set (79 ms on the 32-question
runs); `hybrid+rerank` p95 = 7.9-9.8 s in `reports/retrieval_report.md`. Recompute the
budget if the reference machine changes.
**Revisit if.** The product target changes from interactive Q&A to batch evaluation,
where p95 latency does not matter.

---

## P2-d — Document titles are not prepended to embedded text

**Chosen.** Chunks are embedded exactly as stored.
**Rejected.** Prefixing every chunk with its document title and section, on the theory
that users name the product ("under PMJJBY") while the answer page does not repeat it.
**Measured.** That prefix made vector hit@10 worse: **0.719 → 0.562**. It makes all
chunks of a document look alike, so cross-document discrimination collapses.
**Why.** A plausible idea that did not survive its own measurement. Recorded so it is
not re-tried from memory in Phase 3.
**Evidence.** The `2026-12-07T08-17_*` run directories in `runs/`.
**Revisit if.** Chunks become much shorter or the corpus adds several near-duplicate
products, where title disambiguation might outweigh the loss of within-document
discrimination.

---

## P2-e — Question set v2: coverage is a decision, and page-exact gold has a known bias

**Chosen.** 45 questions covering 28 of 34 documents. Six documents stay unasked, listed
in `eval/questions.yaml` with the reason: one whose extracted text is a webinar schedule
(`apy_circular`), two that duplicate a document already covered (`pmay_updated_guidelines`,
`rbi_kfs_annex`), and three whose wording is shared verbatim with `tata_medicare`
(`tata_medicare_select`, `premier`, `platinum`).

**Rejected.** Rewriting gold pages after seeing the misses. Two `hybrid` misses
(`pmjjby-cover`, `pmsby-premium`) retrieve a FAQ page that states the same figure as the
rules page the gold names. Under single-page gold those count as failures even though the
retrieved page answers the question. Editing the gold now would be tuning the labels to
the retriever, so the runs stay as they are and the bias is stated instead.

**Measured.** On v2, `vector` reaches hit@10 68.9% / MRR 0.451, `hybrid` 71.1% / 0.377.
The intervals overlap, so the two are still not distinguishable — the same conclusion as
v1, now on 28 documents instead of 19. Adding questions did not create a gap; it slightly
lowered every config, and the new misses are concentrated in the group health documents
(`hdfc_ergo_group_health`, `sbi_general_group_health`), which are dense 60-90 page
wordings.

**Why record it.** A reader of the report needs to know that a page-exact label treats a
correct retrieval of a second source as a miss. Without this entry the 71.1% looks like a
pure system property.

**Revisit if.** Phase 3's judge scores whether a cited page supports the answer. Then
page-exact gold stops being the only signal, and the labelling bias stops mattering.
Paired comparisons (McNemar on per-question hits) are the right test once the set is
large enough to have discordant pairs; Wilson intervals on a paired design are
conservative, not wrong.

---

## P2-f — Retrieval returns pages, and a hit means the model saw the whole page

**Chosen.** Collapse the chunks of a page into one hit before truncating to k, and
re-read the selected pages from Postgres so each carries its full text, not only the
chunks that happened to match. The rank of a page is its best chunk's score.

**Rejected.** Raising k. A larger k does not fix the case that exposed this: for
`arogya-room-rent`, page 7 of `tata_arogya_sanjeevani` was already inside the top 8,
but the retrieved chunks held the proportionate-deduction clause while the 2% /
Rs.5000 limit sat in a sibling chunk of the same page. The model refused correctly
and hit@10 counted a hit. More chunks would have added more pages, not the missing
clause. The alternative — asking the model to answer from partial pages — would make
the refusal wrong instead.

**Why.** Citations are pages and gold is pages, so a chunk-level result made the
metric promise the generator more than it delivered. Three chunks of one page also
consumed three of ten slots, hiding other pages.

**Evidence.** `reports/retrieval_report.md` regenerated from the runs of this commit;
`tests/test_retrieve.py` pins the collapse, the page ordering and the score. The
worked example above was reproduced end to end with `python -m docqa ... --answer`.
The retrieval figures quoted in P2-b and P2-e were measured on chunk-level results and
are superseded by this entry; the table in the report is the live number.

**Revisit if.** Context budget becomes binding: full pages raised a question from
about 1.5k to about 5.8k prompt tokens, with a p99 page of 7.1k characters. If cost
per query or the context window starts to bite, send the best chunk plus the page
header instead and re-measure.

---

## P3-a — The model cites a passage number, and the parser owns the page

**Chosen.** The context numbers its passages; the model writes `[3]`, and the parser maps
that number through the retrieved list to `(doc, page)`. The header still shows the
document id and page for the human reader, but the token the model must copy is a small
integer.

**Rejected.** Asking for `[doc_id pN]`. On the same prompt, two candidate models
reproduced the fact but wrote `[doc_id p1]` literally or `[1] [8 p1]`: they invented or
mangled the identifier. The failure was the format, not the retrieval.

**Consequence.** A number outside the context is recorded as `out_of_range`, never shown
as support, so every presented page is one the retriever returned and citation precision
is a measurement rather than a parse. That is structural verification, not semantic:
whether the page supports the sentence is the judge's job.

**Evidence.** `tests/test_generate.py` pins the mapping, the out-of-range case and the
refusal. `DECISIONS.md` P3-c defines who judges support.

**Revisit if.** A stronger model reliably transcribes document ids and the judge needs the
page-level identity inside the sentence. Until then the integer is the smaller contract.

## P3-b — The generator is chosen for format compliance and latency first

**Chosen.** `nvidia/nemotron-3.5-bolt-e4b`, set through `LLM_MODEL`. It followed the
passage-number format, answered from eight full pages without spending the budget on
reasoning, and returned only the answer.

**Rejected.** `meta/llama-3.3-70b-instruct`, the first default, was retired from the
catalog (HTTP 410). `mistralai/mistral-large-4-1t-a52b` spent its budget on reasoning and
returned an empty answer. `moonshotai/kimi-k3.1-pro` and
`stepfun-ai/step-5-preview` were correct but took seconds to minutes per answer.
`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` mangled the citation to `[1] p1`.

**Why.** Model choice is a compliance and latency decision before it is a quality
decision: a model that cannot cite inside the budget cannot be evaluated at all. Quality
is then measured, not assumed — answer correctness is in the answer reports, and the
model is a config field, so a better one is a new run, not a rewrite.

**Revisit if.** Correctness scores show the small model is the bottleneck while retrieval
did supply the gold page. The ablations in `EXPERIMENTS.md` name the axis.

## P3-c — The judge is a different model, and its prompt is hashed

**Chosen.** `stepfun-ai/step-5-preview` judges, not the generator: one call per question,
strict JSON, shown the gold page and the texts of the passages the answer cited. It
returns correctness 0/1/2 and the passage numbers whose sentence the passage does not
support.

**Rejected.** Self-grading, and ungraded manual reading. A model grading itself is not
evidence; manual scores leave no run artifact. Human review is a spot check on top of the
judge, not the metric.

**Why.** Correctness and hallucination are judgments, so the judge must be named in
`run.json` with a hashed prompt. Separating judge and generator makes "the answer is
right" and "the answer cites support" two independent readings of the same text. A judge
failure is recorded as `judge_errors`, never silently scored 0.

**Evidence.** `run.json` carries `judge_model` and `judge_prompt_sha`; `run.json` and
`metrics.json` are the only inputs to `reports/answers_report.md`.

**Revisit if.** The judge's unsupported list disagrees with a hand check of the sample.
Then the prompt is what changes, the hash changes with it, and the run is redone.

---

## P3-d — The answer path measured: citations are precise, recall is the weak number

**Measured.** On 45 questions (44 graded, 1 judge timeout) with
`nvidia/nemotron-3.5-bolt-e4b` generating from the top 8 pages and
`stepfun-ai/step-5-preview` judging:

- 30 fully correct, 3 partial, 6 wrong answers, 6 refusals (5 of them graded)
- fully correct 68.2% (Wilson 53.4-80.0, n = 44)
- citation precision 95.1% (39 of 41 cited pages supported, n = 41)
- citation recall 52.3% (23 of 44 answers cite the gold page)
- hallucination 4.5% (2 of 44 answers cite a page that does not support the sentence)
- 0 invented citation numbers
- p50 928 ms, p95 1761 ms; 6041 prompt and 47 completion tokens per query

**Refusals.** Six, and in every one the gold page was outside the retrieved eight. The
model did not guess; retrieval did not supply the page. That is the refusal path working
as specified. It is not `refusal_accuracy`: that needs questions the corpus cannot
answer, which do not exist yet.

**The confident wrong answers are the finding.** Six, and they fail differently.
`hdfc-maternity` says the policy covers maternity when the gold page carries
`Maternity: Code - Excl18`. `criti-cap` reports a 10 Lacs category cap where the gold page
caps angioplasty at 50% or Rs 20 Lacs. `g360-cancellation` states the document never
mentions the policy it is named after and cites an SBI passage. A refusal is visible; a
confident wrong answer is not.

**Prompt iteration, one variable.** The first run of this harness had the model list every
page that touched the topic: precision 70.6% on 68 citations, hallucination 17.5% on 40
graded answers, 2 invented citation numbers. Rewriting one instruction ("cite the one
passage that states the fact") moved precision to 95.1%, hallucination to 4.5%,
completion tokens from 86 to 47 per query, and invented citations to zero. Recall fell
from 62.5% to 52.3% for a mechanical reason: one citation cannot name both the best
passage and the gold page when they are different pages. Correctness did not move outside
its interval (72.5% of 40 before, 68.2% of 44 after).

**Known limits.** One judge call in 45 exceeded its budget and is recorded as
`judge_errors`, never silently scored 0; stepfun needed 4000 tokens and minutes on one
comparison, so the judge is the slow, fragile half of the harness. Citation recall is a
lower bound: gold is one page, and a correct answer may cite a sibling that says the same
thing.

**Evidence.** `runs/2026-12-07T11-55_nemotron-35-bolt-e4b_hybrid_k8_judge-step-5-preview/`
and `reports/answers_report.md`.

**Revisit if.** The unanswerable subset lands, so refusal accuracy becomes a real number,
or the generator or k changes.

## P3-e — Refusal accuracy is 100%, and that is only half the number

**Chosen.** Six questions about instruments this corpus does not contain — PPF lock-in,
the Sukanya Samriddhi rate, the 80C deduction, Ayushman Bharat cover, two-wheeler LTV, KVP
maturity — are marked `answerable: false` in `eval/questions.yaml`. They carry no gold
page, are excluded from hit@k, MRR, recall and correctness, and are scored only by whether
the answer is the refusal string. Before writing each one, every chunk was searched for
the scheme name and returned nothing.

**Measured.** All six were refused with the exact string: refusal accuracy 100% (Wilson
61.0-100.0, n = 6). In the same run, the model also refused 8 of 45 answerable questions
(17.8%, Wilson 9.3-31.3): 7 because retrieval did not supply the gold page, 1 because the
model refused a page it had (`pmjjby-maturity`, gold page at rank 1).

**Why both numbers.** A model that refuses everything scores 100% here. The subset is only
meaningful next to the cost of refusing: 6 correct refusals and 8 false ones, one of them
with the answer page in hand. That is the honest version of "refusal is a feature" — the
feature fired when the corpus had nothing, and also when it had the answer.

**Rejected.** Scoring refusals on answerable questions as correct. It would turn the
strongest failure mode (7 unanswered questions whose answer sits in a document that was
not retrieved) into a success and hide the retrieval gap. Refusals there stay 0 on
correctness and are reported as the false refusal rate.

**Instability, stated rather than smoothed.** `pmjjby-maturity` answered correctly in the
previous run of the same config and refused in this one, with the gold page at rank 1 the
second time; temperature is 0 and the provider is still not deterministic. One run's
per-question verdict is evidence of behaviour, not a stable label; the intervals cover the
aggregate, and the report shows both runs' records.

**Evidence.** `runs/2026-12-07T12-11_nemotron-35-bolt-e4b_hybrid_k8_judge-step-5-preview/`
(51 questions: 45 answerable, 43 graded, 2 judge errors), `reports/answers_report.md`.

**Revisit if.** The unanswerable subset grows, the generator changes, or a model that
refuses less is tried: the pair of numbers is comparable only when both are reported.

## P3-f — Multilingual is query→English, generate→English, translate back

**Chosen.** Three languages (English, Tamil, Hindi). The corpus and the generator run in
English (D1). A non-English question is translated by a dedicated prompt
(`docqa/translate.py` `QUERY_SYSTEM`), retrieval and grounded generation happen in
English, and the answer is translated by a second prompt (`ANSWER_SYSTEM`) that keeps
every citation marker `[n]` exactly where it is. Refusals are fixed sentences in each
language (`REFUSALS`), not model calls.

**Why not generate in the target language.** The generator was measured and tuned in
English; generating directly in Tamil or Hindi would be a separate prompt, a separate
judge, and a separate correctness number — an unmeasured configuration. Translating the
already-graded English answer keeps the one measured path and only adds translation
quality on top.

**Rejected.** End-to-end generation in Tamil/Hindi, and translating the question then
generating in the target language. Both add unmeasured surface area.

**Evidence.** `docqa/translate.py`, `docqa/pipeline.py`, `tests/test_pipeline.py` (4
tests pass). Probe on three questions in all three languages: citations preserved
(`mismatch = []`), English answers identical, Tamil and Hindi translations accurate.

**Revisit if.** A language-specific generator scores higher on a dedicated evaluation,
or the translator drops a citation on a question the generator got right.

## P3-g — CI regression gate with Wilson tolerance

**Chosen.** `docqa/eval/ci_gate.py` compares the latest answer run against
`runs/baseline/`. The gate fails if the current Wilson lower bound drops below the
baseline lower bound minus the baseline half-width — a drop larger than the
measurement uncertainty at the baseline sample size. This means the tolerance shrinks
as the question set grows, and is never a hand-picked constant.

Gates: `hit@5` (answerable n=45), `citation_precision` (cited n=37),
`refusal_accuracy` (unanswerable n=6). Baseline is the current run at commit
`829ffa2`: hit@5=62.2%, precision=97.3%, refusal_accuracy=100%.

**Rejected.** A fixed percentage-point tolerance (e.g., "3pp") that does not reflect
sample size. A 3pp drop at n=45 is significant; at n=1000 it is noise. The Wilson
half-width is the statistically correct threshold.

**Evidence.** `docqa/eval/ci_gate.py`, `tests/test_ci_gate.py` (4 tests),
`runs/baseline/metrics.json`.

**Revisit if.** The question set grows (tolerance shrinks), a new metric needs gating,
or the baseline is deliberately updated after an intentional improvement.

## P3-h — Question set grown to 103

**Chosen.** Added 52 new questions (44 in first batch, 8 in second) to cover the 30
documents with gold pages. The set now has 97 answerable questions across 30 documents
and 6 unanswerable questions, with categories: scheme 26, loan 13, insurance 64.

**New coverage highlights:**
- HDFC ERGO group health (87 pages): room rent, ICU, ambulance, AYUSH, sub-limits, domiciliary, pre/post
- Criti Medicare (68 pages): cancer, stroke, heart attack, kidney failure, organ transplant, paralysis
- Group Medicare 360 (71 pages): restore, wellness, dental, vision
- Health Super Charge (60 pages): deductible, restore, maternity
- Tata Medicare (49 pages): ICU, AYUSH, domiciliary
- PMAY (84/86 pages): carpet area, MIG income, max subsidy, updated guidelines
- Bharat Yatra (35 pages): baggage, medical evacuation, cancellation
- Niva Bupa (36 pages): room rent, co-pay
- Auto Secure (17 pages): IDV, depreciation
- Bharat Griha Raksha (21 pages): contents, structure, earthquake
- Arogya Sanjeevani (28 pages): cataract, modern treatment
- KFS annex (3 pages): processing fee, prepayment
- SBI home loan (4 pages): interest rate, tenure
- Accident Guard (22 pages): permanent/temporary disability
- Domestic travel (31 pages): trip cancellation
- Group Medicare Micro (26 pages): sum insured
- SBI General Group Health (19 pages): co-pay
- ICICI fair practices (6 pages): interest change notice

**Evidence.** `eval/questions.yaml` v5, 103 questions, 30 gold docs. CI gate passes on
51-question baseline. Full 103-question run takes ~60 min (stepfun judge); a 20-question
smoke test with `thinkingmachines/inkling-2-small` judge completed in ~3 min.

**Revisit if.** The full 103-question run with stepfun judge completes and becomes the
new baseline, or a faster reliable judge is found.

## P4-a — a judge timeout costs a retry, not a grade

**Chosen.** `judge()` tries a failed call three times (5s, then 10s backoff), and
`LLM_TIMEOUT_S` defaults to 240s instead of 90s.

**Rejected.** Re-running the whole 103-question eval after every provider hiccup: the
`2026-12-07T14-20` run lost 34 of 97 grades to `APITimeoutError` at the 90s ceiling,
and four separate runs had already paid full price for the same failure. Also
rejected: regrading only the failed records with a different judge model — it mixes
judges inside one run and leaves `metrics.json` computed from the 63 records that
survived.

**Why.** stepfun's preview judge takes ~60s per call even for a one-word reply
(measured 62.3s), so a 90s ceiling is a coin toss. A transient network failure is not
evidence about the answer.

**Evidence.** `docqa/eval/answers.py` (`judge`), `docqa/llm.py` (`TIMEOUT_S`),
`tests/test_answers.py` (retry, give-up).
**Revisit if.** Judge p95 approaches 240s, or a faster reliable judge is found.

## P4-b — baseline rebuilt on the 103-question run, 8 grades stay missing

**Chosen.** `runs/baseline/` is `2026-12-08T07-42_nemotron-35-bolt-e4b_hybrid_k8_judge-step-5-preview`:
103 questions (97 answerable), 89 graded, 8 judge errors, 0 generation errors.
Fully correct 61/89 (68.5%), citation precision 88.0% (66/75), refusal accuracy 6/6,
gold page in the top 8 for 48/97 answerable, hallucination 9.0% (8/89).

**Rejected.** Keeping the `14-20` baseline, where 34 of 97 grades were lost to
timeouts and correctness rested on 63 answers. Regrading the 8 with a second judge
model: two judges inside one run is not a comparable metric.

**Why the 8 stay missing.** `stepfun-ai/step-5-preview` spends the whole
`max_tokens` budget reasoning and returns empty content for these questions; a
4000-token call also returned `''`. Deterministic at temperature 0, so a retry is not
a fix. They stay visible as `score=?` in the report and as `judge_errors = 8`; every
rate is computed on the 89 answers that have a grade.

**Evidence.** `runs/2026-12-08T07-42_.../metrics.json` and `records.jsonl`,
`reports/answers_report.md`.
**Revisit if.** The judge gets a thinking-off flag or is swapped for a model that
always emits the JSON; then the 8 become gradeable and the baseline is rebuilt.

## P4-c — the gate compared the baseline with itself

**Chosen.** `_latest_answer_run()` skips `runs/baseline`. `--bootstrap` copies into
`baseline.tmp` and only then replaces the old baseline.

**Rejected.** Leaving it: `max()` over run directories picks `baseline` because it
sorts after every dated name, so the gate compared the baseline with itself and
passed unconditionally; `--bootstrap` deleted the baseline and then crashed copying
it onto itself (which also explains why the previous baseline metrics were copied by
hand and carried a `hit_at_5` no command produces).

**Why.** A gate that cannot fail is worse than no gate. The staging copy removes the
case where a failed bootstrap destroys the only baseline.

**Known limitation.** The `hit@5` check is still vacuous: an answers run never
produces `hit_at_5` (retrieval runs do), so it prints `0.000 / 0.000` and passes.
Precision, recall and refusal accuracy are real gates now.

**Evidence.** `docqa/eval/ci_gate.py`, `tests/test_ci_gate.py`
(`test_latest_answer_run_ignores_the_baseline`).
**Revisit if.** `gold_retrieved_rate` is added to the answer metrics and the gate is
switched to it.

## P4-d — the gate gates what the answer run actually measures

**Chosen.** Answer metrics gain `gold_retrieved_rate` (the gold page was in the top-k
the generator saw) and `unanswerable_n`; the gate compares those three numbers instead
of `hit@5`. Answer `run.json` gains `corpus_hash`, `temperature` and `seed`.

**Rejected.** Keeping `hit_at_5` in the gate: no command produces it for an answer run,
so it printed `0.000 / 0.000` and passed. Copying a retrieval-run number into the
answers baseline by hand — what the previous baseline did — is provenance the repo
cannot regenerate.

**Why.** `EXPERIMENTS.md` declares a run invalid without `corpus_hash` and sampling
settings, and the answer run had neither, so the baseline could not feed the table it
was the baseline for.

**Known limitation.** `citation_recall` and every correctness rate are computed on the
graded answers only: 89 of 97, because the judge returns empty content for 8 questions
(P4-b).

**Evidence.** `docqa/eval/answers.py`, `docqa/eval/ci_gate.py`,
`tests/test_ci_gate.py`, `reports/answers_report.md`.
**Revisit if.** The judge gap closes, so the denominators become 97 again.

## P4-e — metrics are recomputed, not re-run

**Chosen.** `python -m docqa.eval.answers --recompute runs/<run_id>` rebuilds
`metrics.json` from `records.jsonl` without a model call. One `_metrics()` function
serves both the eval and the recompute.

**Rejected.** Re-running 100 generations after every metric change (twice in one day),
and hand-editing `metrics.json`.

**Why.** Metrics are a pure function of the records. Changing a derived number should
cost seconds, not another run, and a re-run also re-samples the judge.

**Evidence.** `docqa/eval/answers.py`, `tests/test_answers.py`
(`test_recompute_rewrites_metrics_without_model_calls`); recomputing the
`2026-12-08T07-42` run reproduced every existing value exactly and added only
`gold_retrieved_rate` and `unanswerable_n`.
**Revisit if.** A metric needs data `records.jsonl` does not keep (e.g. raw judge text).

## P4-f — baseline is the schema-complete 08-45 run; the two runs are not distinguishable

**Chosen.** `runs/baseline/` is `2026-12-08T08-45_...`: 103 questions, 85 graded, 12
judge errors, `corpus_hash`/`temperature`/`seed` present, `git_dirty: false`.
`gold_retrieved_rate` 48/97 (49.5%), citation precision 89.9% (62/69), refusal
accuracy 6/6, fully correct 54/85 (63.5%).

**Rejected.** Keeping `07-42` as the baseline: it predates the run-schema fields, so by
`EXPERIMENTS.md` it cannot feed the table, and its metrics lack `gold_retrieved_rate`
and `unanswerable_n`, leaving the gate vacuous again.

**Why the numbers moved.** Two runs of the same config differ because the judge is not
deterministic across calls: 12 empty completions this time vs 8, and a few questions
flipped 0↔2. Fully correct 63.5% (54/85, CI 52.9-73.0) vs 68.5% (61/89, CI 58.3-77.2):
the intervals overlap, so per `EXPERIMENTS.md` this is "not distinguishable at this
n", not a regression. The gate's three real metrics agree between the runs.

**Evidence.** `runs/2026-12-08T08-45_.../`, `runs/2026-12-08T07-42_.../`,
`reports/answers_report.md`.
**Revisit if.** The judge gap closes (a judge that always emits JSON), which both
removes the 8-12% denominator loss and shrinks this run-to-run noise.

## P5-a — the multilingual claim gets a run

**Chosen.** `eval/questions_multilingual.yaml` (38 entries: every 8th answerable
question plus all 6 unanswerable ones, each in Tamil and Hindi) and
`docqa/eval/answers_multilingual.py`, which drives `docqa.pipeline.ask` and grades the
English answer with the unchanged judge prompt. New metrics: `mismatch_count` /
`mismatch_rate`, the citation markers the answer translation dropped.

**Rejected.** Generating the answer directly in the target language: the English
answer path is the measured one (D1), and target-language generation would add an
unmeasured axis to a number already on record.

**Why the questions are machine-translated.** There is no human translator in the
loop. They are translated with `question_to` (prompt hash in `run.json`), and
`query_english` is recorded per record, so a mistranslated question shows up as a
divergent back-translation instead of a silent retrieval miss.

**Evidence.** `runs/<multilingual run>/`, `tests/test_answers_multilingual.py`.
**Revisit if.** Human-authored Tamil/Hindi questions arrive, or `mismatch_rate` turns
out high enough to matter for the citation UI.

## P5-b — multilingual run measured: refusals hold, no citation loss, correctness unchanged

**Chosen.** `runs/2026-12-08T10-56_..._multilingual_...` (38 questions, ta+hi) stands as
the evidence for the README's multilingual claim.

**Measured.** Refusal accuracy 12/12 in-language (the fixed per-language refusal
string, not a model call, so it cannot drift). `mismatch_rate` 0/38: the answer
translation kept every citation marker in this subset. Fully correct 16/25 (64.0%,
CI 44.5-79.8) vs 63.5% (54/85) on the English baseline — intervals overlap, so the
translation path costs nothing measurable at this n. `gold_retrieved_rate` 9/26 in
the subset vs 48/97 English; different question subsets, so not comparable — do not
read it as a retrieval regression. Judge gaps: 1 of 26.

**Rejected.** Feeding the multilingual run to the CI gate: the gate compares
`kind: "answers"` runs against the English baseline, and the multilingual subset is a
different question sample.

**Evidence.** `runs/2026-12-08T10-56_.../metrics.json` and `records.jsonl`.
**Revisit if.** The subset grows toward the full 103 questions per language, or
`mismatch_rate` becomes nonzero on a larger sample.

## P6-a — production hardening: secrets, CI, failure paths

**Chosen.** `.env.example` carries a placeholder, not a key — the key that was committed
there is in git history and must be rotated at the provider. CI
(`.github/workflows/ci.yml`) runs the test suite and the eval gate on every push. The
CLI prints a one-line error with exit 2 when the index or the LLM is unreachable, and
Postgres connections fail in 5s (`connect_timeout`) instead of hanging the CLI.
`docker-compose.yml` reads `POSTGRES_PASSWORD` from the environment.
`docqa.eval.report` skips answer runs (it crashed on them with `KeyError: 'config'`),
and the retrieval report was regenerated on the 103-question set. `pip-audit` is clean.

**Rejected.** Shipping without CI because "the gate is a command you run by hand": a
gate nobody runs is not a gate. Leaving the example key in place.

**Evidence.** `.github/workflows/ci.yml`; `uvx pip-audit` — no known vulnerabilities;
CLI smoke tests (bad `DATABASE_URL` → clean error, exit 2; good URL → PMJJBY pages);
`runs/2026-12-08T12-01_*` and `reports/retrieval_report.md` (n=97, hybrid hit@5 42.3%,
which matches the 41/97 that was previously hand-merged into the old baseline).
**Revisit if.** A hosted deployment appears; then real monitoring, alerting and a
rollback runbook are needed, not just CI.

## P6-b — the judge's thinking-off flag does not fix the empty completions

**Chosen.** Keep the judge as it is; the 8-12% grade gap stays visible (P4-b, P4-f).

**Rejected.** `extra_body={"chat_template_kwargs": {"enable_thinking": false}}`: the
endpoint accepts the parameter, but on three questions that previously returned empty
content, two still returned `''` (one returned valid JSON) and the calls were slower,
not faster. Thinking is not the whole cause.

**Evidence.** Probe on `criti-kidney`, `pmay-subsidy-amount`, `medicare-icu` from
`runs/2026-12-08T07-42_...`: 445.7s → empty, 143.4s → empty, 95.9s → JSON.
**Revisit if.** A judge model that reliably emits the JSON object appears.
