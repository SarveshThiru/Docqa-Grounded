-- Phase 2 schema. Chunks come from data/chunks.jsonl; nothing here is hand-written.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE documents (
    doc_id      text PRIMARY KEY,
    title       text NOT NULL,
    category    text NOT NULL,
    publisher   text NOT NULL,
    source_url  text NOT NULL,
    sha256      text NOT NULL,
    pages       integer NOT NULL
);

CREATE TABLE chunks (
    chunk_id     text PRIMARY KEY,
    doc_id       text NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    page         integer NOT NULL,
    section      text NOT NULL,
    content_type text NOT NULL,
    content      text NOT NULL,
    embedding    vector(768)
);

-- The lexical leg is BM25 in process, not Postgres full-text: see DECISIONS.md P2-a.
CREATE INDEX chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_doc_idx ON chunks (doc_id);
