"""Internal episodic memory: writeback store + honest local retrieval (Phase 2).

Every graph run commits one episode per tool outcome — what was attempted,
for which garment/body, whether deterministic validation passed, and the
faults/metrics — so later runs retrieve *what worked and what failed* for
similar inputs instead of starting blind. This is the writeback half of the
closed loop; the planner reads it back as advisory context.

Storage is one SQLite table on the jobs connection (WAL, busy-timeout —
same transactional tier as jobs/checkpoints; no new store to operate).
Retrieval is hybrid and dependency-free by default: token-overlap scoring
(BM25-lite) blended with a dense hashed-feature embedding (word + char
n-gram + numeric-measurement features, 128-dim, cosine) so morphological
variants ("seams tearing" vs "seam tear") and similar measurement vectors
rank together without exact keyword matches. Scores are reported per-signal
(score_token / score_dense / score) — never a silent black box.
`PgVectorEpisodicMemory` implements the same protocol on Postgres+pgvector
when FITME_MEMORY_STORE=pgvector + SUPABASE_DB_URL are set (cosine ranking
in SQL); the Edna corpus RAG remains the separate semantic path.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import threading
import time
from pathlib import Path
from typing import Any, Protocol

EMBED_DIM = 128
EMBED_MODEL = "hash128-v1"
_TOKEN_WEIGHT, _DENSE_WEIGHT = 0.45, 0.55

EPISODES_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, session_id TEXT, stage TEXT, tool TEXT NOT NULL,
    outcome TEXT NOT NULL, garment_type TEXT, body_key TEXT,
    faults TEXT NOT NULL DEFAULT '[]', metrics TEXT NOT NULL DEFAULT '{}',
    context TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL,
    validated INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS episodes_tool ON episodes (tool, created_at);
CREATE INDEX IF NOT EXISTS episodes_garment ON episodes (garment_type, outcome);
"""

_TOKEN = re.compile(r"[a-z0-9]+")


def _tokens(*values: Any) -> list[str]:
    text = " ".join(str(v) for v in values if v is not None)
    return _TOKEN.findall(text.lower())


def _hash64(token: str) -> int:
    return int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "little")


def embed_features(texts: Any, numerics: dict[str, Any] | None = None,
                   dim: int = EMBED_DIM) -> list[float]:
    """Deterministic hashed dense embedding: signed word + char n-gram
    features plus numeric measurement features (key, rounded value, and the
    combined key=value token), L2-normalised. Pure stdlib — identical across
    processes/machines (md5, never the randomised builtin hash)."""
    vec = [0.0] * dim
    flat: list[Any] = []

    def _collect(v: Any) -> None:
        if isinstance(v, (list, tuple)):
            for item in v:
                _collect(item)
        elif v is not None:
            flat.append(v)

    _collect(texts)
    features: list[str] = []
    for token in _tokens(*flat):
        features.append(token)
        if len(token) >= 3:
            for n in (3, 4, 5):
                features += [token[i:i + n] for i in range(len(token) - n + 1)]
    for key, value in (numerics or {}).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        rounded = round(float(value), 1)
        # tokenise the same way a free-text query would arrive, plus the raw
        # and combined forms, so "ease_boost_cm 2.0" matches either side
        features += _tokens(str(key)) + [str(key), str(rounded),
                                         *_tokens(str(rounded)), f"{key}={rounded}"]
    for feat in features:
        h = _hash64(feat)
        vec[h % dim] += 1.0 if (h >> 16) & 1 == 0 else -1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def _pack(vec: list[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack(blob: Any) -> list[float]:
    if not blob:
        return []
    raw = bytes(blob)
    return list(struct.unpack(f"<{len(raw) // 4}f", raw))


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def _numeric_features(*sources: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for src in sources:
        if isinstance(src, dict):
            for k, v in src.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out[str(k)] = v
                elif isinstance(v, dict):
                    out.update(_numeric_features(v))
    return out


class EpisodicMemory(Protocol):
    """The planner's memory surface; stores are interchangeable behind this."""

    def record(self, *, tool: str, outcome: str, run_id: str | None = None,
               session_id: str | None = None, stage: str | None = None,
               garment_type: str | None = None, body_key: str | None = None,
               faults: list[str] | None = None, metrics: dict[str, Any] | None = None,
               context: dict[str, Any] | None = None,
               validated: bool = True) -> int: ...

    def retrieve(self, *, query: str = "", garment_type: str | None = None,
                 body_key: str | None = None, outcome: str | None = None,
                 limit: int = 5, validated_only: bool = False) -> list[dict[str, Any]]: ...

    def count(self) -> int: ...


class SqliteEpisodicMemory:
    """EpisodicMemory on a caller-owned sqlite connection (jobs tier)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row  # caller conn (jobs tier already sets it)
        self._conn = conn
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(EPISODES_SCHEMA)
            self._migrate_embedding_columns()
            self._conn.commit()

    def _migrate_embedding_columns(self) -> None:
        """Add dense-embedding columns to pre-existing episodes tables."""
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(episodes)")}
        if "embedding" not in cols:
            self._conn.execute("ALTER TABLE episodes ADD COLUMN embedding BLOB")
        if "embedding_model" not in cols:
            self._conn.execute("ALTER TABLE episodes ADD COLUMN embedding_model TEXT")
        if "validated" not in cols:
            self._conn.execute(
                "ALTER TABLE episodes ADD COLUMN validated INTEGER NOT NULL DEFAULT 1")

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
               context: dict[str, Any] | None = None,
               validated: bool = True) -> int:
        numerics = _numeric_features(metrics, context)
        embedding = embed_features(
            [tool, stage, outcome, garment_type, body_key, list(faults or [])], numerics)
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO episodes (run_id, session_id, stage, tool, outcome,"
                " garment_type, body_key, faults, metrics, context, created_at,"
                " embedding, embedding_model, validated)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, session_id, stage, tool, outcome, garment_type, body_key,
                 json.dumps([str(f)[:300] for f in (faults or [])]),
                 json.dumps(metrics or {}, default=str), json.dumps(context or {}, default=str),
                 time.time(), _pack(embedding), EMBED_MODEL, 1 if validated else 0))
            self._conn.commit()
            return int(cur.lastrowid)

    def retrieve(self, *, query: str = "", garment_type: str | None = None,
                 body_key: str | None = None, outcome: str | None = None,
                 limit: int = 5, validated_only: bool = False) -> list[dict[str, Any]]:
        clauses, params = [], []
        if validated_only:
            clauses.append("validated = 1")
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
        query_vec = embed_features([query]) if wanted else []
        for row in rows:
            row["faults"] = json.loads(row["faults"] or "[]")
            row["metrics"] = json.loads(row["metrics"] or "{}")
            row["context"] = json.loads(row["context"] or "{}")
            row["validated"] = bool(row.get("validated", 1))
            doc = _tokens(row.get("tool"), row.get("stage"), row.get("outcome"),
                          row.get("garment_type"), row.get("body_key"), *(row["faults"]))
            token_score = (sum(1 for t in wanted if t in doc) / len(wanted)) if wanted else 0.0
            dense_score = _cosine(query_vec, _unpack(row.pop("embedding", None))) if wanted else 0.0
            row.pop("embedding_model", None)
            row["score_token"] = round(token_score, 4)
            row["score_dense"] = round(max(0.0, dense_score), 4)
            row["score"] = round(_TOKEN_WEIGHT * token_score
                                 + _DENSE_WEIGHT * max(0.0, dense_score), 4) if wanted else 0.0
        rows.sort(key=lambda r: (r["score"], r["created_at"], r["id"]), reverse=True)
        return rows[:max(1, limit)]

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0])


class PgVectorEpisodicMemory:
    """EpisodicMemory on Postgres + pgvector (FITME_MEMORY_STORE=pgvector).

    Same protocol and hybrid scoring contract as the SQLite store; dense
    ranking happens in SQL (cosine distance `<=>`), token scoring in Python
    over the fetched rows. Embeddings are the same deterministic hash128
    vectors (a learned embedding model can replace `embed_features` behind
    this class without changing callers). Construction fails loudly with
    guidance when psycopg2/pgvector are unavailable — `episodic_memory_for_env`
    decides the documented fallback.
    """

    def __init__(self, dsn: str | None = None, *, connect=None) -> None:
        if connect is None:
            try:
                import psycopg2
            except ImportError as e:
                raise RuntimeError(
                    "pgvector episodic memory needs psycopg2 (install the `edna` extra)") from e
            connect = psycopg2.connect
        self._conn = connect(dsn) if dsn else connect()
        try:
            with self._conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS episodes_vec ("
                    " id BIGSERIAL PRIMARY KEY, run_id TEXT, session_id TEXT,"
                    " stage TEXT, tool TEXT NOT NULL, outcome TEXT NOT NULL,"
                    " garment_type TEXT, body_key TEXT, faults TEXT NOT NULL DEFAULT '[]',"
                    " metrics TEXT NOT NULL DEFAULT '{}', context TEXT NOT NULL DEFAULT '{}',"
                    f" embedding vector({EMBED_DIM}), embedding_model TEXT,"
                    " validated BOOLEAN NOT NULL DEFAULT TRUE,"
                    " created_at DOUBLE PRECISION NOT NULL)")
                cur.execute("ALTER TABLE episodes_vec ADD COLUMN IF NOT EXISTS "
                            "validated BOOLEAN NOT NULL DEFAULT TRUE")
            self._conn.commit()
        except Exception as e:
            raise RuntimeError(
                f"pgvector unavailable (setup failed: {e}); install the pgvector "
                "extension or use FITME_MEMORY_STORE=sqlite") from e

    @staticmethod
    def _vec_literal(vec: list[float]) -> str:
        return "[" + ",".join(repr(float(x)) for x in vec) + "]"

    def record(self, *, tool: str, outcome: str, run_id: str | None = None,
               session_id: str | None = None, stage: str | None = None,
               garment_type: str | None = None, body_key: str | None = None,
               faults: list[str] | None = None, metrics: dict[str, Any] | None = None,
               context: dict[str, Any] | None = None,
               validated: bool = True) -> int:
        embedding = embed_features(
            [tool, stage, outcome, garment_type, body_key, list(faults or [])],
            _numeric_features(metrics, context))
        with self._conn.cursor() as cur:
            cur.execute(
                "INSERT INTO episodes_vec (run_id, session_id, stage, tool, outcome,"
                " garment_type, body_key, faults, metrics, context, created_at,"
                " embedding, embedding_model, validated) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s)"
                " RETURNING id",
                (run_id, session_id, stage, tool, outcome, garment_type, body_key,
                 json.dumps([str(f)[:300] for f in (faults or [])]),
                 json.dumps(metrics or {}, default=str), json.dumps(context or {}, default=str),
                 time.time(), self._vec_literal(embedding), EMBED_MODEL, bool(validated)))
            row = cur.fetchone()
        self._conn.commit()
        return int(row[0])

    def retrieve(self, *, query: str = "", garment_type: str | None = None,
                 body_key: str | None = None, outcome: str | None = None,
                 limit: int = 5, validated_only: bool = False) -> list[dict[str, Any]]:
        clauses, params = [], []
        if validated_only:
            clauses.append("validated IS TRUE")
        if garment_type is not None:
            clauses.append("garment_type = %s"); params.append(garment_type)
        if body_key is not None:
            clauses.append("body_key = %s"); params.append(body_key)
        if outcome is not None:
            clauses.append("outcome = %s"); params.append(outcome)
        wanted = _tokens(query)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        fetch = max(1, min(200, limit * 20))
        if wanted:
            qvec = self._vec_literal(embed_features([query]))
            sql = ("SELECT id, tool, outcome, garment_type, body_key, faults, metrics,"
                   " context, created_at, validated, embedding <=> %s::vector AS dist FROM episodes_vec"
                   f"{where} ORDER BY dist ASC, created_at DESC LIMIT %s")
            params += [qvec, fetch]
        else:
            sql = ("SELECT id, tool, outcome, garment_type, body_key, faults, metrics,"
                   " context, created_at, validated, NULL AS dist FROM episodes_vec"
                   f"{where} ORDER BY created_at DESC, id DESC LIMIT %s")
            params += [fetch]
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        out = []
        for rid, tool, oc, garment, body, faults, metrics, context, created, validated, dist in rows:
            try:
                faults_list = json.loads(faults or "[]")
            except (ValueError, TypeError):
                faults_list = []
            doc = _tokens(tool, oc, garment, body, *(faults_list if isinstance(faults_list, list) else []))
            token_score = (sum(1 for t in wanted if t in doc) / len(wanted)) if wanted else 0.0
            dense_score = max(0.0, min(1.0, 1.0 - float(dist))) if dist is not None else 0.0
            out.append({
                "id": rid, "tool": tool, "outcome": oc, "garment_type": garment,
                "body_key": body, "faults": faults_list,
                "metrics": json.loads(metrics or "{}") if isinstance(metrics, str) else (metrics or {}),
                "context": json.loads(context or "{}") if isinstance(context, str) else (context or {}),
                "created_at": created, "validated": bool(validated),
                "score_token": round(token_score, 4), "score_dense": round(dense_score, 4),
                "score": round(_TOKEN_WEIGHT * token_score + _DENSE_WEIGHT * dense_score, 4) if wanted else 0.0,
            })
        out.sort(key=lambda r: (r["score"], r["created_at"], r["id"]), reverse=True)
        return out[:max(1, limit)]

    def count(self) -> int:
        with self._conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM episodes_vec")
            return int(cur.fetchone()[0])

    def close(self) -> None:
        self._conn.close()


def make_episodic_memory(*, sqlite_conn: sqlite3.Connection | None = None,
                         postgres_dsn: str | None = None) -> EpisodicMemory:
    if postgres_dsn:
        return PgVectorEpisodicMemory(postgres_dsn)
    if sqlite_conn is None:
        raise ValueError("make_episodic_memory needs sqlite_conn or postgres_dsn")
    return SqliteEpisodicMemory(sqlite_conn)


def episodic_memory_for_env(sqlite_conn: sqlite3.Connection) -> EpisodicMemory | None:
    """Deployment wiring: pgvector when FITME_MEMORY_STORE=pgvector and a
    SUPABASE_DB_URL is configured; loud fallback to the sqlite store else.
    Long-term memory is opt-in (Pillar 1): FITME_MEMORY_ENABLED=0 disables
    both writeback and recall entirely."""
    if str(os.environ.get("FITME_MEMORY_ENABLED", "1")).strip().lower() in ("0", "false", "no", "off"):
        return None
    if os.environ.get("FITME_MEMORY_STORE", "").strip().lower() == "pgvector":
        dsn = os.environ.get("SUPABASE_DB_URL", "").strip()
        if dsn:
            try:
                return PgVectorEpisodicMemory(dsn)
            except RuntimeError as e:
                print(f"fitme: FITME_MEMORY_STORE=pgvector unavailable ({e}); "
                      "falling back to sqlite episodic memory", flush=True)
    return SqliteEpisodicMemory(sqlite_conn)
