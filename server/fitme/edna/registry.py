#!/usr/bin/env python3
# Vendored from geektechnophile/Edna ingestion/registry.py for the unified
# fitme backend (2026-12-31); see docs/edna-consolidation.md.
"""Processing-state registry keyed by SHA-256 content hash.

Local backend: SQLite (stdlib) at $FITME_EDNA_REGISTRY_DB (default
registry.sqlite3 beside this module) — the pipeline's source of truth
for skip/resume decisions.
Supabase backend: ``corpus_ingestion_registry`` table (ingestion/
schema.sql, already migrated on meridian-poc). When SUPABASE_DB_URL is
set and psycopg2 is installed, every local write is mirrored there.

State machine per file:
  discovered -> downloaded -> extracted -> validated -> indexed -> completed
  any stage --error--> failed (with error text; file routed to FAILED)
A hash already in {indexed, completed} is a duplicate: skipped, never
re-ingested. A hash in {failed} is retried only when the file is moved
back to PENDING (see ingest.py --requeue-failed).
"""
import hashlib
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
# EDNA_REGISTRY_DB lets Docker point every consumer (one-off ingest
# passes, --requeue-failed, MCP ingestion_status) at one shared file —
# compose mounts the ingest-data volume there; without it each one-off
# container would start with an empty, throwaway registry.
DEFAULT_DB = Path(os.environ.get("EDNA_REGISTRY_DB") or HERE / "registry.sqlite3")

DONE_STATES = {"indexed", "completed"}


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS corpus_ingestion_registry (
  sha256 TEXT PRIMARY KEY,
  drive_file_id TEXT,
  filename TEXT NOT NULL,
  mime_type TEXT,
  size_bytes INTEGER,
  status TEXT NOT NULL DEFAULT 'discovered',
  attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  slug TEXT,
  chunks INTEGER NOT NULL DEFAULT 0,
  embedded INTEGER NOT NULL DEFAULT 0,
  visual_count INTEGER NOT NULL DEFAULT 0,
  visual_embedded INTEGER NOT NULL DEFAULT 0,
  ocr_status TEXT NOT NULL DEFAULT 'not_run',
  geometry_status TEXT NOT NULL DEFAULT 'not_run',
  validation_status TEXT NOT NULL DEFAULT 'not_run',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cir_status ON corpus_ingestion_registry(status);
"""


class Registry:
    def __init__(self, db_path: Path = None, supabase_url: str = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.executescript(SCHEMA)
            self._ensure_columns()
        self.supabase_url = supabase_url
        self._sb = None  # lazy psycopg2 connection

    def _ensure_columns(self):
        """Add visual columns to pre-existing registry.sqlite3 files."""
        cols = {r[1] for r in self._conn.execute(
            "PRAGMA table_info(corpus_ingestion_registry)")}
        wanted = {
            "visual_count": "INTEGER NOT NULL DEFAULT 0",
            "visual_embedded": "INTEGER NOT NULL DEFAULT 0",
            "ocr_status": "TEXT NOT NULL DEFAULT 'not_run'",
            "geometry_status": "TEXT NOT NULL DEFAULT 'not_run'",
            "validation_status": "TEXT NOT NULL DEFAULT 'not_run'",
        }
        for name, decl in wanted.items():
            if name not in cols:
                self._conn.execute(
                    f"ALTER TABLE corpus_ingestion_registry ADD COLUMN {name} {decl}")

    # ── supabase mirror (best effort) ────────────────────────────────
    def _sb_conn(self):
        if self._sb is None and self.supabase_url:
            try:
                import psycopg2
                self._sb = psycopg2.connect(self.supabase_url)
            except Exception:
                self._sb = False  # don't retry every write
        return self._sb or None

    def _mirror(self, sha, **fields):
        conn = self._sb_conn()
        if not conn:
            return
        cols = [c for c in fields if fields[c] is not None]
        if not cols:
            return
        sets = ", ".join(f"{c} = %s" for c in cols)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE corpus_ingestion_registry SET {sets} "
                    "WHERE sha256 = %s",
                    [fields[c] for c in cols] + [sha])
            conn.commit()
        except Exception:
            conn.rollback()

    # ── core API ─────────────────────────────────────────────────────
    def get(self, sha: str):
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM corpus_ingestion_registry WHERE sha256 = ?",
                (sha,)).fetchone()
        return dict(row) if row else None

    def is_done(self, sha: str) -> bool:
        row = self.get(sha)
        return bool(row and row["status"] in DONE_STATES)

    def upsert(self, sha: str, filename: str, drive_file_id: str = None,
               mime_type: str = None, size_bytes: int = None) -> dict:
        now = _now()
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO corpus_ingestion_registry
                     (sha256, drive_file_id, filename, mime_type, size_bytes, status,
                      created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'discovered', ?, ?)
                   ON CONFLICT(sha256) DO UPDATE SET
                     drive_file_id = COALESCE(excluded.drive_file_id, corpus_ingestion_registry.drive_file_id),
                     filename = excluded.filename,
                     mime_type = COALESCE(excluded.mime_type, corpus_ingestion_registry.mime_type),
                     size_bytes = COALESCE(excluded.size_bytes, corpus_ingestion_registry.size_bytes),
                     updated_at = excluded.updated_at""",
                (sha, drive_file_id, filename, mime_type, size_bytes, now, now))
        self._mirror(sha, drive_file_id=drive_file_id, filename=filename,
                     mime_type=mime_type, size_bytes=size_bytes, status="discovered")
        return self.get(sha)

    def set_status(self, sha: str, status: str, error: str = None,
                   slug: str = None, chunks: int = None, embedded: bool = None,
                   visual_count: int = None, visual_embedded: bool = None,
                   ocr_status: str = None, geometry_status: str = None,
                   validation_status: str = None,
                   bump_attempts: bool = False):
        fields = {"status": status, "updated_at": _now()}
        if error is not None:
            fields["error"] = error
        if slug is not None:
            fields["slug"] = slug
        if chunks is not None:
            fields["chunks"] = chunks
        if embedded is not None:
            fields["embedded"] = 1 if embedded else 0
        if visual_count is not None:
            fields["visual_count"] = visual_count
        if visual_embedded is not None:
            fields["visual_embedded"] = 1 if visual_embedded else 0
        if ocr_status is not None:
            fields["ocr_status"] = ocr_status
        if geometry_status is not None:
            fields["geometry_status"] = geometry_status
        if validation_status is not None:
            fields["validation_status"] = validation_status
        if status == "completed":
            fields["completed_at"] = _now()
        if bump_attempts:
            fields["attempts"] = None  # handled in SQL
        sets = ", ".join(f"{c} = ?" for c in fields if fields[c] is not None)
        vals = [fields[c] for c in fields if fields[c] is not None]
        if bump_attempts:
            sets += ", attempts = attempts + 1"
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE corpus_ingestion_registry SET {sets} WHERE sha256 = ?",
                vals + [sha])
        sb = dict(fields)
        sb.pop("updated_at", None)
        sb.pop("attempts", None)
        for bool_col in ("embedded", "visual_embedded"):
            if bool_col in sb:
                sb[bool_col] = bool(sb[bool_col])
        self._mirror(sha, **sb)

    def fail(self, sha: str, filename: str, error: str):
        if self.get(sha) is None:
            self.upsert(sha, filename)
        self.set_status(sha, "failed", error=error[:4000], bump_attempts=True)

    def reset_failed(self, sha: str):
        self.set_status(sha, "discovered", error=None)

    def all_failed(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM corpus_ingestion_registry WHERE status = 'failed'"
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) n FROM corpus_ingestion_registry GROUP BY status"
            ).fetchall()
        return {r["status"]: r["n"] for r in rows}

    def close(self):
        self._conn.close()
