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
