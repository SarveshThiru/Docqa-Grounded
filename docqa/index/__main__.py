"""Load data/chunks.jsonl into Postgres and compute embeddings.

Run:
    uv run python -m docqa.index
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastembed import TextEmbedding

from ..db import connect

ROOT = Path(__file__).resolve().parents[2]
MODEL = "BAAI/bge-base-en-v1.5"
BATCH = 64


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _vector(values) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def main() -> int:
    manifest = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    chunks = [
        json.loads(line)
        for line in (ROOT / "data" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    _log(f"loading {len(manifest['documents'])} documents, {len(chunks)} chunks")

    with connect() as conn, conn.cursor() as cur:
        cur.execute("TRUNCATE chunks, documents")
        cur.executemany(
            "INSERT INTO documents (doc_id, title, category, publisher, source_url, sha256, pages)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    d["doc_id"],
                    d["title"],
                    d["category"],
                    d["publisher"],
                    d["source_url"],
                    d["sha256"],
                    d["pages"],
                )
                for d in manifest["documents"]
            ],
        )
        cur.executemany(
            "INSERT INTO chunks (chunk_id, doc_id, page, section, content_type, content)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            [
                (c["chunk_id"], c["doc_id"], c["page"], c["section"], c["content_type"], c["content"])
                for c in chunks
            ],
        )
        _log(f"inserted {len(chunks)} chunks; embedding with {MODEL}")

        # Chunks are embedded as-is. Prefixing every chunk with its document title
        # was measured and made vector hit@10 worse (0.719 -> 0.562): it makes all
        # chunks of a document look alike. Kept in the run history as a negative result.
        model = TextEmbedding(MODEL)
        done = 0
        while done < len(chunks):
            batch = chunks[done : done + BATCH]
            vectors = list(model.embed([c["content"] for c in batch]))
            cur.executemany(
                "UPDATE chunks SET embedding = %s::vector WHERE chunk_id = %s",
                [(_vector(v), c["chunk_id"]) for v, c in zip(vectors, batch)],
            )
            done += len(batch)
            _log(f"  embedded {done}/{len(chunks)}")

    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), count(embedding) FROM chunks")
        total, embedded = cur.fetchone()
    _log(f"done: {embedded}/{total} chunks have embeddings")
    return 0 if embedded == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
