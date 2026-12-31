"""The metadata databases: catalog in app.db, jobs in jobs.db (Phase 6 split).

Ownership: the catalog connection (`conn`) owns meta/users/avatars/outfits/
fit_reports; the jobs connection (`jobs_conn`) owns jobs/job_events/telemetry.
They are separate files so the jobs runner can own the jobs database while the
API owns the catalog — the first physical seam of the split. A legacy single
app.db (all tables in one file) is migrated on open: rows are copied across
and the old tables dropped. SQLite WAL on a shared volume is single-host
only; multi-host deployments need a server database (documented, not faked).
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from fitme.server import APP_SCHEMA, EXIT_STATUS, TERMINAL

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY, display_name TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS avatars (
    avatar_id TEXT PRIMARY KEY, user_id TEXT, sex TEXT NOT NULL, age REAL NOT NULL,
    height REAL NOT NULL, measurements TEXT NOT NULL, folder TEXT NOT NULL,
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outfits (
    outfit_id TEXT PRIMARY KEY, name TEXT NOT NULL, variant TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL, sex TEXT NOT NULL, age_group TEXT NOT NULL,
    min_age INTEGER NOT NULL, max_age INTEGER NOT NULL, simulation_wave INTEGER NOT NULL,
    default_fabric TEXT NOT NULL, view_coverage TEXT NOT NULL DEFAULT 'front_only',
    built INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'pending',
    faults TEXT NOT NULL DEFAULT '[]', folder TEXT, thumbnail TEXT, preview TEXT,
    pattern TEXT, spec TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS fit_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, avatar_id TEXT, outfit_id TEXT,
    mode TEXT, report TEXT NOT NULL, created_at REAL NOT NULL);
"""

JOBS_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY, template TEXT NOT NULL, status TEXT NOT NULL,
    payload TEXT NOT NULL, folder TEXT NOT NULL, avatar_id TEXT, outfit_id TEXT,
    created_at REAL NOT NULL, started_at REAL, finished_at REAL, exit_code INTEGER,
    error TEXT);
CREATE TABLE IF NOT EXISTS job_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '', at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, report TEXT NOT NULL,
    created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs (status, created_at);
CREATE INDEX IF NOT EXISTS events_job ON job_events (job_id, seq);
"""


def now() -> float:
    return time.time()


class Database:
    def __init__(self, path: Path | str, jobs_path: Path | str | None = None):
        self.path = Path(path)
        if str(path) == ":memory:":
            self.jobs_path = Path(":memory:")
        else:
            self.jobs_path = Path(jobs_path) if jobs_path is not None else self.path.with_name("jobs.db")
        self.conn = self._connect(self.path)
        self.conn.executescript(SCHEMA)
        if self.conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone() is None:
            self.conn.execute("INSERT INTO meta (key, value) VALUES ('schema', ?)", (APP_SCHEMA,))
        self.conn.commit()
        self.jobs_conn = self._connect(self.jobs_path)
        self.jobs_conn.executescript(JOBS_SCHEMA)
        self.jobs_conn.commit()
        self._migrate_legacy_jobs_tables()

    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _migrate_legacy_jobs_tables(self) -> None:
        """One-shot move of jobs tables out of a legacy single-file app.db."""
        tables = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        names = ("jobs", "job_events", "telemetry")
        if not set(names) <= tables:
            return

        def count(conn, table):
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

        fresh = not any(count(self.jobs_conn, t) for t in names)
        self.conn.execute("ATTACH DATABASE ? AS auxjobs", (str(self.jobs_path),))
        try:
            c = self.conn
            if fresh:
                c.execute("INSERT INTO auxjobs.jobs SELECT * FROM jobs")
                c.execute("INSERT INTO auxjobs.job_events SELECT * FROM job_events")
                c.execute("INSERT INTO auxjobs.telemetry SELECT * FROM telemetry")
            else:
                # Both files have history (e.g. ran split, reverted, upgraded
                # again): union by primary key, events appended in seq order.
                c.execute("INSERT OR IGNORE INTO auxjobs.jobs SELECT * FROM jobs")
                c.execute("INSERT OR IGNORE INTO auxjobs.telemetry SELECT * FROM telemetry")
                c.execute("INSERT INTO auxjobs.job_events (job_id, status, detail, at) "
                          "SELECT job_id, status, detail, at FROM job_events ORDER BY seq")
            for name in ("job_events", "telemetry", "jobs"):
                c.execute(f"DROP TABLE IF EXISTS {name}")
            c.commit()
        finally:
            try:
                self.conn.execute("DETACH DATABASE auxjobs")
            except sqlite3.Error:
                pass

    def close(self) -> None:
        self.conn.close()
        self.jobs_conn.close()

    # ---- jobs

    def submit_job(self, job_id: str, template: str, payload: dict, folder: str,
                   avatar_id: str | None = None, outfit_id: str | None = None) -> dict:
        t = now()
        self.jobs_conn.execute(
            "INSERT INTO jobs (job_id, template, status, payload, folder, avatar_id, outfit_id,"
            " created_at) VALUES (?, ?, 'QUEUED', ?, ?, ?, ?, ?)",
            (job_id, template, json.dumps(payload), folder, avatar_id, outfit_id, t))
        self.jobs_conn.execute(
            "INSERT INTO job_events (job_id, status, detail, at) VALUES (?, 'QUEUED', '', ?)",
            (job_id, t))
        self.jobs_conn.commit()
        return self.job(job_id)

    def job(self, job_id: str) -> dict | None:
        row = self.jobs_conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def jobs(self, status: str | None = None, limit: int | None = 100) -> list[dict]:
        """Newest first. `limit=None` means every job ever run — the outputs history
        must never silently drop the older ones (owner, 24 Dec)."""
        sql = "SELECT * FROM jobs"
        args: list = []
        if status:
            sql += " WHERE status=?"
            args.append(status)
        sql += " ORDER BY created_at DESC"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(int(limit))
        return [dict(r) for r in self.jobs_conn.execute(sql, args).fetchall()]

    def count_jobs(self, status: str) -> int:
        return self.jobs_conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status=?", (status,)).fetchone()[0]

    def active_jobs(self) -> int:
        return self.jobs_conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('QUEUED', 'RUNNING')").fetchone()[0]

    def next_queued(self) -> dict | None:
        """The oldest job still waiting — the queue is first in, first out.

        Agent runs (template `agent_*`) are excluded: they borrow the jobs table for
        progress tracking but manage their own lifecycle — the FIFO queue runs worker
        jobs only.
        """
        row = self.jobs_conn.execute(
            "SELECT * FROM jobs WHERE status='QUEUED' AND template NOT LIKE 'agent_%'"
            " ORDER BY created_at, rowid LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def mark_running(self, job_id: str) -> None:
        t = now()
        self.jobs_conn.execute("UPDATE jobs SET status='RUNNING', started_at=? WHERE job_id=?", (t, job_id))
        self.jobs_conn.execute("INSERT INTO job_events (job_id, status, at) VALUES (?, 'RUNNING', ?)",
                          (job_id, t))
        self.jobs_conn.commit()

    def mark_done(self, job_id: str, exit_code: int, error: str = "") -> str:
        """The worker's exit code becomes the job's final status — a cancelled job stays
        cancelled whatever the runner reports when it finally stops."""
        row = self.jobs_conn.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is not None and row["status"] == "CANCELLED":
            return "CANCELLED"
        status = EXIT_STATUS.get(exit_code, "BROKE")
        t = now()
        self.jobs_conn.execute(
            "UPDATE jobs SET status=?, finished_at=?, exit_code=?, error=? WHERE job_id=?",
            (status, t, exit_code, error, job_id))
        self.jobs_conn.execute("INSERT INTO job_events (job_id, status, detail, at) VALUES (?, ?, ?, ?)",
                          (job_id, status, error, t))
        self.jobs_conn.commit()
        return status

    def mark_cancelled(self, job_id: str, note: str = "") -> str:
        """The user stopped this job: it ends here. Only live jobs can be cancelled."""
        row = self.jobs_conn.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            return "MISSING"
        if row["status"] in ("QUEUED", "RUNNING"):
            t = now()
            self.jobs_conn.execute(
                "UPDATE jobs SET status='CANCELLED', finished_at=?, error=? WHERE job_id=?",
                (t, note, job_id))
            self.jobs_conn.execute(
                "INSERT INTO job_events (job_id, status, detail, at) VALUES (?, 'CANCELLED', ?, ?)",
                (job_id, note, t))
            self.jobs_conn.commit()
        return "CANCELLED"

    def delete_job(self, job_id: str) -> dict:
        """Remove a job and its events; the caller removes the folder. Refused while live."""
        row = self.job(job_id)
        if row is None:
            raise KeyError(f"no job {job_id}")
        if row["status"] in ("QUEUED", "RUNNING"):
            raise ValueError(f"{job_id} is still {row['status'].lower()} — cancel it first")
        self.jobs_conn.execute("DELETE FROM job_events WHERE job_id=?", (job_id,))
        self.jobs_conn.execute("DELETE FROM jobs WHERE job_id=?", (job_id,))
        self.jobs_conn.commit()
        return row

    def delete_avatar(self, avatar_id: str) -> dict:
        """Remove an avatar record; the caller removes the folder."""
        row = self.avatar(avatar_id)
        if row is None:
            raise KeyError(f"no avatar {avatar_id}")
        self.conn.execute("DELETE FROM avatars WHERE avatar_id=?", (avatar_id,))
        self.conn.commit()
        return row

    def delete_gallery(self, outfit_id: str) -> dict:
        """Remove a gallery outfit record; the caller removes the folder."""
        row = self.outfit(outfit_id)
        if row is None:
            raise KeyError(f"no gallery outfit {outfit_id}")
        self.conn.execute("DELETE FROM outfits WHERE outfit_id=?", (outfit_id,))
        self.conn.commit()
        return row

    def events(self, job_id: str) -> list[dict]:
        rows = self.jobs_conn.execute(
            "SELECT status, detail, at FROM job_events WHERE job_id=? ORDER BY seq", (job_id,))
        return [dict(r) for r in rows]

    def add_event(self, job_id: str, status: str, detail: str = "") -> None:
        """One more line in a job's story (the agent's stage updates)."""
        self.jobs_conn.execute(
            "INSERT INTO job_events (job_id, status, detail, at) VALUES (?, ?, ?, ?)",
            (job_id, status, detail[:500], now()))
        self.jobs_conn.commit()

    # ---- gallery

    def upsert_outfit(self, row: dict) -> None:
        keys = ("outfit_id", "name", "variant", "category", "sex", "age_group", "min_age",
                "max_age", "simulation_wave", "default_fabric", "view_coverage", "built",
                "status", "faults", "folder", "thumbnail", "preview", "pattern", "spec")
        row = {k: row.get(k) for k in keys}
        row["faults"] = json.dumps(row["faults"] or [])
        row["spec"] = json.dumps(row["spec"]) if row["spec"] is not None else None
        row["built"] = 1 if row["built"] else 0
        row["created_at"] = now()
        names = ", ".join(k for k in row)
        marks = ", ".join("?" for _ in row)
        updates = ", ".join(f"{k}=excluded.{k}" for k in row if k != "outfit_id")
        self.conn.execute(
            f"INSERT INTO outfits ({names}) VALUES ({marks}) "
            f"ON CONFLICT(outfit_id) DO UPDATE SET {updates}", tuple(row.values()))
        self.conn.commit()

    def gallery(self, category: str | None = None, gender: str | None = None,
                age_group: str | None = None, wave: int | None = None,
                built: bool | None = None, q: str | None = None) -> list[dict]:
        where, args = [], []
        for column, value in (("category", category), ("sex", gender), ("age_group", age_group)):
            if value:
                where.append(f"{column}=?")
                args.append(value)
        if wave is not None:
            where.append("simulation_wave=?")
            args.append(wave)
        if built is not None:
            where.append("built=?")
            args.append(1 if built else 0)
        if q:
            where.append("(name LIKE ? OR outfit_id LIKE ?)")
            args += [f"%{q}%"] * 2
        sql = "SELECT * FROM outfits"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY simulation_wave, outfit_id"
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def outfit(self, outfit_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM outfits WHERE outfit_id=?", (outfit_id,)).fetchone()
        return dict(row) if row else None

    # ---- people and reports

    def add_user(self, user_id: str, display_name: str) -> None:
        self.conn.execute("INSERT OR IGNORE INTO users (user_id, display_name, created_at)"
                          " VALUES (?, ?, ?)", (user_id, display_name, now()))
        self.conn.commit()

    def add_avatar(self, avatar_id: str, user_id: str | None, sex: str, age: float,
                   height: float, measurements: dict, folder: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO avatars"
            " (avatar_id, user_id, sex, age, height, measurements, folder, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (avatar_id, user_id, sex, age, height, json.dumps(measurements), folder, now()))
        self.conn.commit()

    def avatar(self, avatar_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM avatars WHERE avatar_id=?", (avatar_id,)).fetchone()
        return dict(row) if row else None

    def avatar_by_folder(self, folder: str) -> dict | None:
        """The avatar row registered to this exact folder (legacy async rows
        pointed at their build's job folder)."""
        row = self.conn.execute(
            "SELECT * FROM avatars WHERE folder=?", (folder,)).fetchone()
        return dict(row) if row else None

    def set_avatar_folder(self, avatar_id: str, folder: str) -> None:
        """Repoint an avatar row at the folder that holds its artifacts
        (the storage.heal/resolve repair path)."""
        self.conn.execute(
            "UPDATE avatars SET folder=? WHERE avatar_id=?", (folder, avatar_id))
        self.conn.commit()

    def add_fit_report(self, job_id: str | None, avatar_id: str | None, outfit_id: str | None,
                       mode: str | None, report: dict) -> None:
        self.conn.execute(
            "INSERT INTO fit_reports (job_id, avatar_id, outfit_id, mode, report, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, avatar_id, outfit_id, mode, json.dumps(report), now()))
        self.conn.commit()

    def add_telemetry(self, job_id: str | None, report: dict) -> None:
        self.jobs_conn.execute("INSERT INTO telemetry (job_id, report, created_at) VALUES (?, ?, ?)",
                               (job_id, json.dumps(report), now()))
        self.jobs_conn.commit()
