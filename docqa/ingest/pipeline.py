"""Phase 1 ingestion: fetch -> extract/OCR -> redact -> chunk -> reports.

Run:
    uv run python -m docqa.ingest.pipeline --sources sources.yaml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import pii
from .chunk import chunk_page, table_duplicates_page
from .extract import extract, text_sha
from .fetch import Fetched, Source, fetch, load_sources
from .selftest import run as run_pii_selftest
from .selftest import run_ocr as run_ocr_selftest

ROOT = Path(__file__).resolve().parents[2]


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sections(chunks: list[dict]) -> list[str]:
    seen: list[str] = []
    for chunk in chunks:
        section = chunk["section"]
        if section and section not in seen:
            seen.append(section)
    return seen[:20]


def _fetch_all(sources: list[Source], raw_dir: Path, force: bool) -> tuple[list[Fetched], list[dict]]:
    fetched, failed = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch, source, raw_dir, force): source for source in sources}
        for future in as_completed(futures):
            source = futures[future]
            try:
                item = future.result()
                fetched.append(item)
                _log(f"  ok   {source.id:<32} {item.size // 1024:>6} KB")
            except Exception as exc:  # network, TLS, non-PDF, size cap
                failed.append({"doc_id": source.id, "stage": "fetch", "error": str(exc)[:300]})
                _log(f"  FAIL {source.id:<32} {str(exc)[:90]}")
    return fetched, failed


def _build_chunks(doc_id: str, title: str, pages) -> list[dict]:
    chunks: list[dict] = []
    section = ""
    for page in pages:
        if not page.text.strip() and not page.tables:
            continue
        # Content before the first heading (cover page, table of contents) is
        # labelled with the document title so every chunk carries a section.
        page_chunks = chunk_page(page.text, page.number, section or title)
        if page_chunks:
            section = page_chunks[-1][0]
        for idx, (chunk_section, content) in enumerate(page_chunks, start=1):
            chunks.append(
                {
                    "chunk_id": f"{doc_id}:p{page.number}:c{idx}",
                    "doc_id": doc_id,
                    "title": title,
                    "page": page.number,
                    "section": chunk_section,
                    "content_type": "text",
                    "content": content,
                }
            )
        for t_index, table in enumerate(page.tables, start=1):
            if table_duplicates_page(table, page.text):
                continue
            chunks.append(
                {
                    "chunk_id": f"{doc_id}:p{page.number}:t{t_index}",
                    "doc_id": doc_id,
                    "title": title,
                    "page": page.number,
                    "section": section,
                    "content_type": "table",
                    "content": table,
                }
            )
    return chunks


def run(sources_path: Path, raw_dir: Path, out_dir: Path, reports_dir: Path, limit: int | None, force: bool) -> int:
    sources = load_sources(sources_path)
    if limit:
        sources = sources[:limit]
    _log(f"fetching {len(sources)} documents -> {raw_dir}")
    fetched, failed = _fetch_all(sources, raw_dir, force)

    # Exact-file duplicates (same bytes served from different URLs).
    by_sha: dict[str, Fetched] = {}
    duplicates: list[dict] = []
    for item in fetched:
        if item.sha256 in by_sha:
            duplicates.append(
                {"doc_id": item.source.id, "duplicate_of": by_sha[item.sha256].source.id}
            )
            continue
        by_sha[item.sha256] = item
    unique = list(by_sha.values())
    _log(f"unique files: {len(unique)}  (exact duplicates removed: {len(duplicates)})")

    documents, all_chunks, pii_docs, text_hashes = [], [], [], {}
    totals: dict[str, int] = {}

    for item in sorted(unique, key=lambda f: f.source.id):
        source = item.source
        _log(f"parse  {source.id}")
        try:
            doc = extract(item.path)
        except Exception as exc:
            failed.append({"doc_id": source.id, "stage": "extract", "error": str(exc)[:300]})
            continue

        full_text = "\n".join(page.text for page in doc.pages)
        digest = text_sha(full_text)
        if digest in text_hashes:
            duplicates.append({"doc_id": source.id, "duplicate_of": text_hashes[digest]})
            continue
        text_hashes[digest] = source.id

        counts: dict[str, int] = {}
        for page in doc.pages:
            page.text, page_counts = pii.redact(page.text)
            page.tables = [pii.redact(table)[0] for table in page.tables]
            for name, n in page_counts.items():
                counts[name] = counts.get(name, 0) + n
        for name, n in counts.items():
            totals[name] = totals.get(name, 0) + n

        chunks = _build_chunks(source.id, source.title, doc.pages)
        all_chunks.extend(chunks)
        pii_docs.append({"doc_id": source.id, "counts": counts})
        documents.append(
            {
                "doc_id": source.id,
                "title": source.title,
                "category": source.category,
                "publisher": source.publisher,
                "source_url": source.url,
                "sha256": item.sha256,
                "size_bytes": item.size,
                "fetched_at": _now(),
                "pages": len(doc.pages),
                "ocr_pages": doc.ocr_pages,
                "chars": len(full_text),
                "chunks": len(chunks),
                "sections": _sections(chunks),
                "pii_counts": counts,
                "boilerplate_lines_removed": doc.boilerplate_removed,
                "insecure_tls": source.insecure_tls,
            }
        )
        _log(
            f"       pages={len(doc.pages):>4} ocr={doc.ocr_pages:>3} "
            f"chunks={len(chunks):>4} pii={sum(counts.values())}"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    chunks_path = out_dir / "chunks.jsonl"
    with chunks_path.open("w", encoding="utf-8") as fh:
        for chunk in all_chunks:
            fh.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    corpus_hash = hashlib.sha256(
        "".join(sorted(doc["sha256"] for doc in documents)).encode()
    ).hexdigest()

    # Post-index audit: the detector must find nothing in what we stored.
    audit_hits: dict[str, int] = {}
    for chunk in all_chunks:
        for name, n in pii.scan(chunk["content"]).items():
            audit_hits[name] = audit_hits.get(name, 0) + n

    manifest = {
        "generated_at": _now(),
        "corpus_hash": corpus_hash,
        "counts": {
            "requested": len(sources),
            "downloaded": len(fetched),
            "ingested": len(documents),
            "failed": len(failed),
            "duplicates_removed": len(duplicates),
            "chunks": len(all_chunks),
            "chunks_missing_section": sum(1 for c in all_chunks if not c["section"].strip()),
            "chunks_missing_page": sum(1 for c in all_chunks if not c.get("page")),
        },
        "documents": sorted(documents, key=lambda d: d["doc_id"]),
        "duplicates": duplicates,
        "failures": failed,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    pii_report = {
        "generated_at": _now(),
        "detector_scope": "Aadhaar (Verhoeff), PAN, phone, personal email, IFSC, voter ID, "
        "passport, card (Luhn), keyword-anchored account number and DOB. "
        "Published corporate contact emails are kept. Names and postal addresses "
        "are out of scope and stated as such.",
        "totals": totals,
        "documents": sorted(pii_docs, key=lambda d: d["doc_id"]),
        "post_index_scan": {"chunks_checked": len(all_chunks), "hits": audit_hits},
    }
    (reports_dir / "pii_report.json").write_text(
        json.dumps(pii_report, indent=2), encoding="utf-8"
    )

    selftest = run_pii_selftest(out_dir / ".cache" / "pii_selftest.pdf")
    (reports_dir / "pii_selftest.json").write_text(
        json.dumps(selftest, indent=2), encoding="utf-8"
    )
    ocr_selftest = run_ocr_selftest(out_dir / ".cache" / "ocr_selftest.pdf")
    (reports_dir / "ocr_selftest.json").write_text(
        json.dumps(ocr_selftest, indent=2), encoding="utf-8"
    )

    _write_report(
        reports_dir / "ingest_report.md",
        manifest,
        totals,
        audit_hits,
        len(all_chunks),
        selftest,
        ocr_selftest,
    )
    _log(f"wrote {chunks_path} ({len(all_chunks)} chunks)")
    _log(f"wrote {out_dir / 'manifest.json'}")
    if audit_hits:
        _log(f"PII AUDIT FAILED: {audit_hits}")
        return 1
    if not selftest["passed"]:
        _log(f"PII SELF-TEST FAILED: {selftest}")
        return 1
    if not ocr_selftest["passed"]:
        _log(f"OCR SELF-TEST FAILED: {ocr_selftest}")
        return 1
    return 0


def _write_report(
    path: Path,
    manifest: dict,
    pii_totals: dict,
    audit: dict,
    n_chunks: int,
    selftest: dict,
    ocr_selftest: dict,
) -> None:
    counts = manifest["counts"]
    lines = [
        "# Ingest report",
        "",
        f"Generated: `{manifest['generated_at']}`  ",
        f"Corpus hash: `{manifest['corpus_hash'][:16]}…`",
        "",
        "## Totals",
        "",
        f"- requested: {counts['requested']}",
        f"- downloaded: {counts['downloaded']}",
        f"- ingested: {counts['ingested']}",
        f"- failed: {counts['failed']}",
        f"- duplicates removed: {counts['duplicates_removed']}",
        f"- chunks: {counts['chunks']}",
        f"- chunks missing section: {counts['chunks_missing_section']}",
        f"- chunks missing page: {counts['chunks_missing_page']}",
        f"- post-index PII hits: {sum(audit.values())} across {n_chunks} chunks",
        f"- synthetic PII self-test: {'passed' if selftest['passed'] else 'FAILED'} "
        f"({sum(selftest['redacted'].values())} identifiers redacted)",
        f"- synthetic OCR self-test: {'passed' if ocr_selftest['passed'] else 'FAILED'} "
        f"(word recall {ocr_selftest['word_recall']:.0%} on an image-only page)",
        "",
        "## Documents",
        "",
        "| doc | category | pages | OCR pages | chunks | PII redactions |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for doc in manifest["documents"]:
        lines.append(
            f"| `{doc['doc_id']}` | {doc['category']} | {doc['pages']} | "
            f"{doc['ocr_pages']} | {doc['chunks']} | {sum(doc['pii_counts'].values())} |"
        )
    if manifest["failures"]:
        lines += ["", "## Failures", "", "| doc | stage | error |", "|---|---|---|"]
        for failure in manifest["failures"]:
            error = failure["error"].replace("|", "/")
            lines.append(f"| `{failure['doc_id']}` | {failure['stage']} | {error} |")
    lines += [
        "",
        "## Notes",
        "",
        "- Source PDFs are not committed (`data/raw/` is gitignored).",
        "- OCR runs only when a page's text layer has fewer than 80 alphanumeric characters.",
        "- A chunk never spans pages, so a page citation is always accurate.",
        "- PII is redacted before chunking; the post-index scan is a safety net, not the control.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 1 ingestion")
    parser.add_argument("--sources", type=Path, default=ROOT / "sources.yaml")
    parser.add_argument("--raw-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--out", type=Path, default=ROOT / "data")
    parser.add_argument("--reports", type=Path, default=ROOT / "reports")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--force", action="store_true", help="re-download existing files")
    args = parser.parse_args()
    return run(args.sources, args.raw_dir, args.out, args.reports, args.limit, args.force)


if __name__ == "__main__":
    raise SystemExit(main())
