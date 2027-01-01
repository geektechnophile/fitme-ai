"""Registry retire: the corpus registry lives on the unified catalog DB.

Covers injected-connection CRUD (incl. close() not closing the caller's
connection), the process default connection used by argument-less
`Registry()` (the EdnaService path), one-time legacy-file migration, and
the service-level ingestion_status reading from the unified store.
"""

import sqlite3

import pytest

import fitme.edna.registry as registry_mod
from fitme.edna.registry import Registry, migrate_legacy_file, set_default_connection


@pytest.fixture()
def unified_conn():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    yield conn
    set_default_connection(None)
    conn.close()


def test_registry_on_injected_connection(unified_conn):
    reg = Registry(conn=unified_conn)
    row = reg.upsert("a" * 64, "dress.pdf", mime_type="application/pdf")
    assert row["status"] == "discovered"
    reg.set_status("a" * 64, "completed", chunks=3)
    assert reg.is_done("a" * 64)
    reg.fail("b" * 64, "broken.jpg", "extract exploded")
    assert [r["sha256"] for r in reg.all_failed()] == ["b" * 64]
    assert reg.stats() == {"completed": 1, "failed": 1}
    reg.close()  # must NOT close the caller's connection
    assert unified_conn.execute("SELECT COUNT(*) FROM corpus_ingestion_registry").fetchone()[0] == 2


def test_registry_default_connection(unified_conn):
    set_default_connection(unified_conn, label="app.db")
    reg = Registry()  # the EdnaService.ingestion_status path
    assert str(reg.db_path) == "app.db"
    reg.upsert("c" * 64, "notes.md")
    assert Registry().get("c" * 64)["filename"] == "notes.md"
    reg.close()


def test_migrate_legacy_file_once(tmp_path, unified_conn):
    legacy = tmp_path / "registry.sqlite3"
    old = Registry(db_path=legacy)
    old.upsert("d" * 64, "look.png")
    old.set_status("d" * 64, "indexed")
    old.fail("e" * 64, "bad.gif", "nope")
    old.close()

    copied = migrate_legacy_file(legacy, unified_conn)
    assert copied == 2
    reg = Registry(conn=unified_conn)
    assert reg.is_done("d" * 64)
    assert [r["filename"] for r in reg.all_failed()] == ["bad.gif"]
    assert migrate_legacy_file(legacy, unified_conn) == 0  # idempotent


def test_service_ingestion_status_reads_unified(unified_conn, monkeypatch):
    monkeypatch.delenv("EDNA_MCP_STUB", raising=False)
    set_default_connection(unified_conn, label="app.db")
    reg = Registry()
    reg.upsert("f" * 64, "seam.jpg")
    reg.fail("f" * 64, "seam.jpg", "torn stitch")
    reg.close()

    from fitme.edna.service import EdnaService

    status = EdnaService().ingestion_status()
    assert status["counts"] == {"failed": 1}
    assert status["failed"][0]["filename"] == "seam.jpg"
    assert status["db"] == "app.db"
    assert "error" not in status


def test_explicit_db_path_still_legacy_file(tmp_path, unified_conn):
    """Host ingestion tooling semantics preserved: explicit path = file mode."""
    set_default_connection(unified_conn)
    path = tmp_path / "legacy.sqlite3"
    reg = Registry(db_path=path)
    reg.upsert("1" * 64, "x.pdf")
    reg.close()
    assert path.is_file()
    assert Registry(db_path=path).get("1" * 64)["filename"] == "x.pdf"
    assert registry_mod.DEFAULT_DB is not None
