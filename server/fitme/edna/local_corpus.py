"""Embedded local corpus store (local-first RAG).

The hermetic default for Edna retrieval: a SQLite store on the data volume
(`EDNA_LOCAL_CORPUS_DB`, default `<cwd>/edna/corpus.db` — set it under the
`/data` volume in Docker) holding corpus documents chunked into ~900-char
pieces, each with a deterministic 128-dim hashed embedding (the same
`hash128-v1` features as episodic memory) plus its token set. Search blends
token overlap (0.45) with dense cosine (0.55) — morphological variants and
Telugu/English mixed queries rank without keyword equality, no embedding
model download and no Postgres required.

Supabase/pgvector remains the scale-out adapter: `rag_agent.rag_store()`
picks Supabase when `SUPABASE_DB_URL` is set (or `FITME_RAG_STORE=supabase`)
and this store otherwise (`FITME_RAG_STORE=local` forces local). Populate
with `server/tools/ingest_corpus.py <corpus-dir>` (markdown/text trees);
the store is the runtime half of the offline-Edna-repo corpus where the
compose deployment has no Supabase.

Rows returned by `search()` match the rag_agent row shape:
`(slug, lang, heading, content, similarity)`.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from pathlib import Path

from fitme.agent.memory import EMBED_MODEL, _cosine, _pack, _tokens, _unpack, embed_features

TOKEN_WEIGHT = 0.45
DENSE_WEIGHT = 0.55
CHUNK_CHARS = 900


def local_corpus_path() -> Path:
    raw = (os.environ.get("EDNA_LOCAL_CORPUS_DB") or "").strip()
    if raw:
        return Path(raw)
    root = (os.environ.get("FITME_DATA_ROOT") or ".").strip() or "."
    return Path(root) / "edna" / "corpus.db"


def chunk_text(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Paragraph-aware chunking: never splits mid-paragraph unless huge."""
    paragraphs = [p.strip() for p in str(text or "").split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > max_chars:  # hard-split oversized paragraphs on sentences
            pieces = [para[i:i + max_chars] for i in range(0, len(para), max_chars)]
        else:
            pieces = [para]
        for piece in pieces:
            if current and len(current) + 1 + len(piece) > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = f"{current}\n{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks


class LocalCorpusStore:
    """SQLite-backed embedded corpus (thread-safe via one connection+lock)."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else local_corpus_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # SQLite WAL + busy-timeout, matching the catalog/jobs stores: safe
        # under the split topology's concurrent readers on one volume.
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL DEFAULT '',
                    lang TEXT NOT NULL DEFAULT 'en', source TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    heading TEXT NOT NULL DEFAULT '', content TEXT NOT NULL,
                    lang TEXT NOT NULL DEFAULT 'en',
                    tokens TEXT NOT NULL DEFAULT '',
                    embedding BLOB, embedding_model TEXT NOT NULL DEFAULT '');
                CREATE INDEX IF NOT EXISTS idx_chunks_lang ON chunks(lang);
                """)
            self._conn.commit()

    # -- ingestion ---------------------------------------------------------

    def ingest_document(self, slug: str, text: str, *, title: str = "",
                        lang: str = "en", source: str = "") -> int:
        """Replace one document's chunks; returns the chunk count."""
        chunks = chunk_text(text)
        with self._lock:
            # Explicit chunk purge first (FK cascade needs the pragma; be explicit).
            self._conn.execute(
                "DELETE FROM chunks WHERE doc_id IN "
                "(SELECT id FROM documents WHERE slug = ?)", (slug,))
            self._conn.execute("DELETE FROM documents WHERE slug = ?", (slug,))
            cur = self._conn.execute(
                "INSERT INTO documents (slug, title, lang, source) VALUES (?, ?, ?, ?)",
                (slug, title or slug, lang, source))
            doc_id = cur.lastrowid
            for chunk in chunks:
                tokens = _tokens(chunk)
                vec = embed_features(tokens)
                self._conn.execute(
                    "INSERT INTO chunks (doc_id, heading, content, lang, tokens,"
                    " embedding, embedding_model) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (doc_id, title or slug, chunk, lang, " ".join(sorted(set(tokens))),
                     _pack(vec), EMBED_MODEL))
            self._conn.commit()
        return len(chunks)

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])

    def documents(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])

    # -- retrieval ---------------------------------------------------------

    def search(self, query: str, k: int = 6, lang: str | None = None) -> list[tuple]:
        """Hybrid token+dense ranking; rows = (slug, lang, heading, content, sim)."""
        q_tokens = set(_tokens(query))
        q_vec = embed_features(sorted(q_tokens))
        with self._lock:
            if lang:
                rows = self._conn.execute(
                    "SELECT d.slug, c.lang, c.heading, c.content, c.tokens, c.embedding"
                    " FROM chunks c JOIN documents d ON d.id = c.doc_id"
                    " WHERE c.lang = ?", (lang,)).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT d.slug, c.lang, c.heading, c.content, c.tokens, c.embedding"
                    " FROM chunks c JOIN documents d ON d.id = c.doc_id").fetchall()
        scored: list[tuple[float, tuple]] = []
        for row in rows:
            chunk_tokens = set(str(row["tokens"]).split())
            union = q_tokens | chunk_tokens
            token_score = (len(q_tokens & chunk_tokens) / len(union)) if union else 0.0
            dense = 0.0
            if row["embedding"]:
                dense = max(0.0, _cosine(q_vec, _unpack(row["embedding"])))
            sim = TOKEN_WEIGHT * token_score + DENSE_WEIGHT * dense
            if sim > 0:
                scored.append((sim, (row["slug"], row["lang"], row["heading"],
                                     row["content"], round(sim, 4))))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [row for _sim, row in scored[:max(1, int(k))]]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
