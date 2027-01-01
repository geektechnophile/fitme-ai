"""Split-topology bus bridge: tail jobs.db job_events onto the event bus.

In the merged topology the agent machine already publishes canonical
pipeline events in-process. In the split topology (light API container +
separate jobs/GPU runner sharing the data volume), the API process never
sees those publishes — so this bridge polls the jobs tier's append-only
`job_events` table (WAL, shared volume) and re-publishes every new row as
a canonical pipeline event. Polling is deliberate: jobs.db is SQLite on a
shared volume where LISTEN/NOTIFY does not exist; the seq cursor makes it
idempotent and restart-safe (a restarted bridge starts at the current max
seq — history remains available via the per-job SSE + jobs API, the bus is
the live tail). Enable with FITME_EVENT_BRIDGE=1, or automatically when the
API runs --no-queue (split) — see fitme.server.__main__.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from fitme.contracts.events import pipeline_job_event
from fitme.server.eventbus import EventBus


def _stage_from_detail(detail: str) -> str | None:
    """The machine sink prefixes stage lines with "stage <name> ..."."""
    parts = str(detail or "").split(" ", 2)
    if len(parts) >= 2 and parts[0] == "stage":
        return parts[1] or None
    return None


class JobsDbBridge:
    def __init__(self, db_path: Path | str, bus: EventBus, *,
                 poll_interval: float = 0.5, batch: int = 500) -> None:
        self._path = str(db_path)
        self._bus = bus
        self._poll = max(0.05, float(poll_interval))
        self._batch = max(1, int(batch))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn = sqlite3.connect(f"file:{self._path}?mode=ro", uri=True,
                                     check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._cursor = int(self._conn.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM job_events").fetchone()[0])
        self.last_error: str | None = None

    @property
    def cursor(self) -> int:
        return self._cursor

    def tick(self) -> int:
        """Publish all job_events after the cursor. Returns rows bridged."""
        try:
            rows = self._conn.execute(
                "SELECT seq, job_id, status, detail FROM job_events"
                " WHERE seq > ? ORDER BY seq LIMIT ?",
                (self._cursor, self._batch)).fetchall()
        except sqlite3.Error as e:  # table not created yet (fresh volume): retry next tick
            self.last_error = f"{type(e).__name__}: {e}"
            return 0
        for row in rows:
            self._bus.publish(pipeline_job_event(
                str(row["job_id"]), str(row["status"]), str(row["detail"] or ""),
                stage=_stage_from_detail(str(row["detail"] or ""))))
            self._cursor = int(row["seq"])
        return len(rows)

    def _loop(self) -> None:
        while not self._stop.wait(self._poll):
            self.tick()

    def start(self) -> "JobsDbBridge":
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True,
                                            name="jobs-db-bridge")
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        self._conn.close()
