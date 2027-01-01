"""Dense hybrid episodic retrieval: hashed embeddings + token scoring.

Proves similarity *beyond exact keywords* (morphological variants rank via
char n-grams with zero token overlap), numeric measurement similarity, the
old-schema migration, and the pgvector adapter's SQL contract via a fake
DB-API connection (no live Postgres in the sandbox).
"""

import math
import sqlite3

import pytest

from fitme.agent.memory import (
    EMBED_DIM, PgVectorEpisodicMemory, SqliteEpisodicMemory, embed_features, make_episodic_memory,
)


@pytest.fixture()
def memory():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    return SqliteEpisodicMemory(conn)


def test_embedding_deterministic_and_normalised():
    a = embed_features(["seam tear hem"])
    b = embed_features(["seam tear hem"])
    assert a == b and len(a) == EMBED_DIM
    assert math.sqrt(sum(x * x for x in a)) == pytest.approx(1.0)
    assert embed_features([]) == [0.0] * EMBED_DIM


def test_morphological_variants_match_without_keywords(memory):
    memory.record(tool="garment.fit", outcome="passed", garment_type="dress",
                  faults=["seam tear at the hem"])
    memory.record(tool="garment.fit", outcome="passed", garment_type="shirt",
                  faults=["button colour mismatch"])
    hits = memory.retrieve(query="seams tearing", limit=2)
    assert hits[0]["garment_type"] == "dress"
    assert hits[0]["score_token"] == 0.0            # no exact token matches…
    assert hits[0]["score_dense"] > 0.2              # …but dense similarity fires
    assert hits[0]["score"] > hits[1]["score"]


def test_numeric_measurement_similarity(memory):
    memory.record(tool="garment.fit", outcome="passed", garment_type="dress",
                  context={"ease_boost_cm": 2.0})
    memory.record(tool="garment.fit", outcome="passed", garment_type="dress",
                  context={"ease_boost_cm": 8.0})
    hits = memory.retrieve(query="ease_boost_cm 2.0 garment fit", limit=2)
    assert hits[0]["context"] == {"ease_boost_cm": 2.0}
    assert hits[0]["score_dense"] > hits[1]["score_dense"]


def test_scores_reported_per_signal(memory):
    memory.record(tool="photo.ingest", outcome="escalated", faults=["blurry photo"])
    hit = memory.retrieve(query="photo blurry", limit=1)[0]
    assert set(hit) >= {"score", "score_token", "score_dense"}
    assert hit["score"] == pytest.approx(
        0.45 * hit["score_token"] + 0.55 * hit["score_dense"], abs=0.01)


def test_old_schema_migrates_embedding_columns(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "old.db"), check_same_thread=False)
    conn.execute(
        "CREATE TABLE episodes (id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT,"
        " session_id TEXT, stage TEXT, tool TEXT NOT NULL, outcome TEXT NOT NULL,"
        " garment_type TEXT, body_key TEXT, faults TEXT NOT NULL DEFAULT '[]',"
        " metrics TEXT NOT NULL DEFAULT '{}', context TEXT NOT NULL DEFAULT '{}',"
        " created_at REAL NOT NULL)")
    conn.execute(
        "INSERT INTO episodes (tool, outcome, garment_type, faults, created_at)"
        " VALUES ('garment.fit', 'passed', 'dress', '[\"seam tear\"]', 1.0)")
    conn.commit()
    memory = SqliteEpisodicMemory(conn)  # must add columns without losing the row
    hits = memory.retrieve(query="seam tear")
    assert hits[0]["garment_type"] == "dress"
    assert hits[0]["score_dense"] == 0.0  # pre-embedding row: honest zero


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.queries.append((sql, params))

    def fetchone(self):
        return self.conn.next_one

    def fetchall(self):
        return self.conn.next_rows


class _FakeConn:
    def __init__(self):
        self.queries = []
        self.next_one = (1,)
        self.next_rows = []

    def cursor(self):
        return _FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_pgvector_adapter_sql_contract():
    fake = _FakeConn()
    store = PgVectorEpisodicMemory(connect=lambda dsn=None: fake)
    setup_sql = " ".join(q for q, _ in fake.queries)
    assert "CREATE EXTENSION IF NOT EXISTS vector" in setup_sql
    assert "episodes_vec" in setup_sql and f"vector({EMBED_DIM})" in setup_sql

    fake.next_one = (7,)
    episode_id = store.record(tool="garment.fit", outcome="passed",
                              garment_type="dress", faults=["seam tear"])
    assert episode_id == 7
    insert_sql, params = fake.queries[-1]
    assert "episodes_vec" in insert_sql and "::vector" in insert_sql
    assert params[-3].startswith("[") and params[-3].endswith("]")  # vector literal
    assert params[-2] == "hash128-v1"
    assert params[-1] is True  # validated tier (passed outcome recorded by default)

    fake.next_rows = [(3, "garment.fit", "passed", "dress", "av-1",
                       '["seam tear"]', "{}", "{}", 100.0, True, 0.25)]
    hits = store.retrieve(query="seams tearing", garment_type="dress")
    select_sql, select_params = fake.queries[-1]
    assert "<=>" in select_sql and "garment_type = %s" in select_sql
    assert hits[0]["score_dense"] == pytest.approx(0.75)
    assert hits[0]["score_token"] == 0.0

    fake.next_one = (42,)
    assert store.count() == 42


def test_make_memory_factory(memory):
    conn = memory.conn
    assert isinstance(make_episodic_memory(sqlite_conn=conn), SqliteEpisodicMemory)
    with pytest.raises(ValueError):
        make_episodic_memory()
