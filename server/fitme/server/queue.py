"""The FIFO job queue: one job at a time, through the worker, with the receipts in the DB.

NFR-01 allows a single active GPU job — one runner thread pulls the oldest QUEUED job,
marks it RUNNING, hands it to the worker and records the outcome. Nothing else ever runs
while it is busy, which is the whole gate.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from fitme.agent.slots import TEMPLATE_SLOT, lease_service
from fitme.server import EXIT_STATUS
from fitme.server.db import Database
from fitme.server.storage import DataRoot

SERVER = Path(__file__).resolve().parent.parent.parent
LIMIT = 3600  # the worker enforces its own limits; this is the outer fence


_PROCS: dict[str, list] = {}          # job_id -> live worker processes (for cancel)
_LOCK = threading.Lock()


def kill_worker(job_id: str) -> int:
    """Stop the worker process a cancelled job is running. Returns how many were told."""
    with _LOCK:
        procs = list(_PROCS.get(job_id, []))
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    return len(procs)


def run_worker(payload: dict, folder: Path) -> tuple[int, str]:
    """The default runner: write the job down and run the worker on it. Artifacts always
    land in the job's own folder, whatever the payload asked for."""
    payload = json.loads(json.dumps(payload))
    payload.setdefault("outputs_and_telemetry", {})["folder"] = str(folder)
    job_file = folder / "job.json"
    job_file.write_text(json.dumps(payload, indent=2))
    env = os.environ | {"OMP_NUM_THREADS": str(min(16, os.cpu_count() or 2)),
                        "OPENBLAS_NUM_THREADS": str(min(16, os.cpu_count() or 2)),
                        "PYTHONPATH": os.pathsep.join(
                            [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
    job_id = (payload.get("identifiers") or {}).get("job_id")
    try:
        proc = subprocess.Popen([sys.executable, "-m", "fitme.worker", str(job_file)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env)
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"
    if job_id:
        with _LOCK:
            _PROCS.setdefault(job_id, []).append(proc)
    try:
        out, err = proc.communicate(timeout=LIMIT)
        from .diagnostics import capture
        capture(folder, 'worker_diagnostics.log', out, err)
        return proc.returncode, (err or out or "")[-1500:]
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        return 1, f"the job took longer than {LIMIT} seconds"
    finally:
        if job_id:
            with _LOCK:
                try:
                    _PROCS.get(job_id, []).remove(proc)
                except ValueError:
                    pass


class JobQueue:
    """Owns the runner thread. `runner(payload, folder)` returns (exit_code, error) — tests
    pass a fake; production passes `run_worker`."""

    def __init__(self, db: Database, root: DataRoot, runner=run_worker, poll: float = 0.2):
        self.db = db
        self.root = root
        self.runner = runner
        self.poll = poll
        self._stop = threading.Event()
        self._executing = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def submit(self, job_id: str, template: str, payload: dict, *,
               avatar_id: str | None = None, outfit_id: str | None = None) -> dict:
        folder = self.root.job(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        row = self.db.submit_job(job_id, template, payload, str(folder), avatar_id, outfit_id)
        self._wake.set()
        return row

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)

    def kill(self, job_id: str) -> int:
        """Cancel path: stop this job's worker process if it is running one."""
        return kill_worker(job_id)

    def drain(self, timeout: float = 30.0) -> None:
        """Wait until nothing is queued or running — for scripts and tests."""
        end = time.time() + timeout
        while time.time() < end:
            if self.db.active_jobs() == 0:
                return
            time.sleep(0.1)
        raise TimeoutError("the queue did not drain in time")

    def _run(self) -> None:
        while not self._stop.is_set():
            job = self.db.next_queued()
            if job is None:
                self._wake.wait(self.poll)
                self._wake.clear()
                continue
            self._executing.set()
            try:
                self._execute(job)
            finally:
                self._executing.clear()

    def _execute(self, job: dict) -> None:
        job_id = job["job_id"]
        self.db.mark_running(job_id)
        folder = Path(job["folder"])
        try:
            # one GPU stage at a time, LLM unloaded first — the same gate the agent holds
            with lease_service().hold(TEMPLATE_SLOT.get(job["template"], 0)):
                code, error = self.runner(json.loads(job["payload"]), folder)
        except Exception as e:  # a broken runner must not kill the queue
            code, error = 1, f"{type(e).__name__}: {e}"
        self.db.mark_done(job_id, code, error)
        self._collect(job_id, folder)

    def _collect(self, job_id: str, folder: Path) -> None:
        """File whatever the worker wrote into the database as well as the folder."""
        telemetry = folder / "telemetry.json"
        if telemetry.exists():
            try:
                self.db.add_telemetry(job_id, json.loads(telemetry.read_text()))
            except Exception:
                pass
        fit = folder / "fit_reconciliation_report.json"
        if fit.exists():
            try:
                report = json.loads(fit.read_text())
                self.db.add_fit_report(job_id, report.get("avatar_id"), report.get("outfit"),
                                       report.get("mode"), report)
            except Exception:
                pass
        try:
            self._register_avatar(job_id, folder)
        except Exception:
            pass  # registration is bookkeeping; it must never fail the queue

    def _register_avatar(self, job_id: str, folder: Path) -> None:
        """Phase 5: a finished person-built avatar job becomes a real avatar row.

        The artifacts are copied into the canonical avatar home
        (`<root>/avatars/<avatar_id>` — the same layout the synchronous builder
        writes) and the row points there, never at the build's job folder:
        job-folder paths leaking into later fits is what produced the missing
        `<root>/jobs/avatar-<job>/body.npz` failures (2026-12-31). The job
        folder keeps its own copies for the job-artifact views. Measurements
        merge the typed Person values with the measured file, exactly as the
        sync API does.
        """
        job = self.db.job(job_id)
        if not job or job["status"] not in ("DONE", "NEEDS_REVIEW"):
            return
        payload = json.loads(job["payload"])
        geo = payload.get("geometry_inputs") or {}
        person_data = geo.get("person")
        if not person_data:
            return
        avatar_id = job["avatar_id"] or (payload.get("identifiers") or {}).get("avatar_id")
        measurements_path = folder / "measurements.json"
        if not avatar_id or self.db.avatar(avatar_id) or not measurements_path.is_file():
            return
        from fitme.avatar import Person

        person = Person(**person_data)
        measurements = dict(person.typed())
        measurements.update(json.loads(measurements_path.read_text(encoding="utf-8")))
        dest = self.root.avatar(avatar_id)
        dest.mkdir(parents=True, exist_ok=True)
        for name in ("body.npz", "avatar.glb", "measurements.json",
                     "colour.png", "surface.png", "appearance.json"):
            source = folder / name
            if source.is_file() and not (dest / name).is_file():
                shutil.copyfile(source, dest / name)
        if not (dest / "body.npz").is_file():
            return  # never register a hollow avatar (avatar_job fails loudly upstream)
        self.db.add_avatar(avatar_id, None, person.sex, person.age, person.height,
                           measurements, str(dest))
