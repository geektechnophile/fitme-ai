"""Internal episodic memory: writeback store + honest local retrieval (Phase 2).

Every graph run commits one episode per tool outcome — what was attempted,
for which garment/body, whether deterministic validation passed, and the
faults/metrics — so later runs retrieve *what worked and what failed* for
similar inputs instead of starting blind. This is the writeback half of the
closed loop; the planner reads it back as advisory context.

Storage is one SQLite table on the jobs connection (WAL, busy-timeout —
same transactional tier as jobs/checkpoints; no new store to operate).
Retrieval is deliberately dependency-free: token-overlap scoring (BM25-lite)
plus exact metadata filters (garment type, body key, outcome). It reports
scores honestly and degrades to recency order — the dense-vector/pgvector
adapter can slot behind `EpisodicMemory.retrieve` later without changing
callers (the Edna corpus RAG remains the separate semantic path).
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Protocol

EPISODES_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, session_id TEXT, stage TEXT, tool TEXT NOT NULL,
    outcome TEXT NOT NULL, garment_type TEXT, body_key TEXT,
    faults TEXT NOT NULL DEFAULT '[]', metrics TEXT NOT NULL DEFAULT '{}',
    context TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS episodes_tool ON episodes (tool, created_at);
CREATE INDEX IF NOT EXISTS episodes_garment ON episodes (garment_type, outcome);
"""

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(*values: Any) -> list[str]:
    text = " ".join(str(v) for v in values if v is not None)
    return _TOKEN.findall(text.lower())


class EpisodicMemory(Protocol):
    """The planner's memory surface; stores are interchangeable behind this."""

    def record(self, *, tool: str, outcome: str, run_id: str | None = None,
               session_id: str | None = None, stage: str | None = None,
               garment_type: str | None = None, body_key: str | None = None,
               faults: list[str] | None = None, metrics: dict[str, Any] | None = None,
               context: dict[str, Any] | None = None) -> int: ...

    def retrieve(self, *, query: str = "", garment_type: str | None = None,
                 body_key: str | None = None, outcome: str | None = None,
                 limit: int = 5) -> list[dict[str, Any]]: ...

    def count(self) -> int: ...


class SqliteEpisodicMemory:
    """EpisodicMemory on a caller-owned sqlite connection (jobs tier)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row  # caller conn (jobs tier already sets it)
        self._conn = conn
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(EPISODES_SCHEMA)
            self._conn.commit()

    @classmethod
    def from_path(cls, path: Path | str) -> "SqliteEpisodicMemory":
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return cls(conn)

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def record(self, *, tool: str, outcome: str, run_id: str | None = None,
               session_id: str | None = None, stage: str | None = None,
               garment_type: str | None = None, body_key: str | None = None,
               faults: list[str] | None = None, metrics: dict[str, Any] | None = None,
               context: dict[str, Any] | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO episodes (run_id, session_id, stage, tool, outcome,"
                " garment_type, body_key, faults, metrics, context, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, session_id, stage, tool, outcome, garment_type, body_key,
                 json.dumps([str(f)[:300] for f in (faults or [])]),
                 json.dumps(metrics or {}, default=str), json.dumps(context or {}, default=str),
                 time.time()))
            self._conn.commit()
            return int(cur.lastrowid)

    def retrieve(self, *, query: str = "", garment_type: str | None = None,
                 body_key: str | None = None, outcome: str | None = None,
                 limit: int = 5) -> list[dict[str, Any]]:
        clauses, params = [], []
        if garment_type is not None:
            clauses.append("garment_type = ?"); params.append(garment_type)
        if body_key is not None:
            clauses.append("body_key = ?"); params.append(body_key)
        if outcome is not None:
            clauses.append("outcome = ?"); params.append(outcome)
        sql = "SELECT * FROM episodes"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(max(1, min(200, limit * 20)))  # score a superset, then trim
        with self._lock:
            rows = [dict(r) for r in self._conn.execute(sql, params).fetchall()]
        wanted = _tokens(query)
        for row in rows:
            row["faults"] = json.loads(row["faults"] or "[]")
            row["metrics"] = json.loads(row["metrics"] or "{}")
            row["context"] = json.loads(row["context"] or "{}")
            doc = _tokens(row.get("tool"), row.get("stage"), row.get("outcome"),
                          row.get("garment_type"), row.get("body_key"), *(row["faults"]))
            if wanted:
                overlap = sum(1 for t in wanted if t in doc)
                row["score"] = round(overlap / len(wanted), 4) if wanted else 0.0
            else:
                row["score"] = 0.0
        rows.sort(key=lambda r: (r["score"], r["created_at"], r["id"]), reverse=True)
        return rows[:max(1, limit)]

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0])
