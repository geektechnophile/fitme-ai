"""Phase 6: catalog/jobs database split with legacy migration, jobs-only runner."""

import sqlite3

from fitme.server.db import JOBS_SCHEMA, Database


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_fresh_database_splits_catalog_and_jobs(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        catalog = _tables(db.conn)
        jobs = _tables(db.jobs_conn)
        assert {"avatars", "outfits", "users", "meta", "fit_reports"} <= catalog
        assert not ({"jobs", "job_events", "telemetry"} & catalog)
        assert {"jobs", "job_events", "telemetry"} <= jobs
        assert (tmp_path / "jobs.db").is_file()

        row = db.submit_job("j1", "studio_render", {"x": 1}, str(tmp_path / "jobs" / "j1"))
        assert row["status"] == "QUEUED"
        assert db.job("j1")["template"] == "studio_render"
        assert db.count_jobs("QUEUED") == 1 and db.active_jobs() == 1
        db.mark_done("j1", 0)
        assert db.count_jobs("DONE") == 1 and db.active_jobs() == 0
        assert [e["status"] for e in db.events("j1")] == ["QUEUED", "DONE"]

        db.add_avatar("a1", None, "female", 25, 162, {"chest": 88}, str(tmp_path / "av"))
        assert db.avatar("a1")["measurements"] == '{"chest": 88}'
        db.delete_avatar("a1")
        assert db.avatar("a1") is None
    finally:
        db.close()


def test_legacy_single_file_database_is_migrated(tmp_path):
    path = tmp_path / "app.db"
    legacy = sqlite3.connect(str(path))
    legacy.executescript(JOBS_SCHEMA)
    legacy.execute("INSERT INTO jobs (job_id, template, status, payload, folder, created_at) "
                   "VALUES ('old-1', 'outfit_fit', 'DONE', '{}', 'jobs/old-1', 1.0)")
    legacy.execute("INSERT INTO job_events (job_id, status, detail, at) "
                   "VALUES ('old-1', 'QUEUED', '', 1.0)")
    legacy.execute("INSERT INTO job_events (job_id, status, detail, at) "
                   "VALUES ('old-1', 'DONE', '', 2.0)")
    legacy.execute("INSERT INTO telemetry (job_id, report, created_at) VALUES ('old-1', '{}', 2.0)")
    legacy.commit()
    legacy.close()

    db = Database(path)
    try:
        assert db.job("old-1")["status"] == "DONE"
        assert [e["status"] for e in db.events("old-1")] == ["QUEUED", "DONE"]
        assert db.jobs_conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 1
        assert "jobs" not in _tables(db.conn)  # legacy tables dropped after the move
    finally:
        db.close()

    reopened = Database(path)  # migration is one-shot; reopening is a no-op
    try:
        assert reopened.job("old-1") is not None
    finally:
        reopened.close()


def test_jobs_only_runner_starts_and_stops_the_queue(tmp_path, monkeypatch):
    import fitme.server.__main__ as srv

    started, stopped = [], []

    class FakeQueue:
        def __init__(self, db, root):
            self.db, self.root = db, root

        def start(self):
            started.append(True)

        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(srv, "JobQueue", FakeQueue)
    db = Database(tmp_path / "app.db")
    try:
        from fitme.server.storage import DataRoot

        assert srv.run_jobs_only(db, DataRoot(tmp_path / "data"), wait_seconds=0.05) == 0
    finally:
        db.close()
    assert started and stopped
