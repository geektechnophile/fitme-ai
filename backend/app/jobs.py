"""Job store: one worker, a bounded cache, no filing cabinet.

SwiftTailor wants the GPU to itself, so runs are serialised through a single
worker thread. Finished runs stay in a bounded in-memory cache keyed by the
request itself — asking for the same garment twice returns the finished job
(`cache_hit`) instead of re-sewing it. When the cache is over budget the oldest
entry and its directory go, which is why the studio keeps nothing between runs
beyond what the user downloaded.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .agents.pipeline import Pipeline
from .schemas import JobReport, JobRequest


def request_key(request: JobRequest) -> str:
    payload = json.dumps(request.model_dump(exclude_none=True), sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()[:16]


class JobStore:
    def __init__(self, *, settings: Any, pipeline: Pipeline):
        self.settings = settings
        self.pipeline = pipeline
        self._jobs: "OrderedDict[str, JobReport]" = OrderedDict()
        self._by_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="garment")

    # ------------------------------------------------------------------
    def submit(self, request: JobRequest) -> tuple[JobReport, bool]:
        key = request_key(request)
        cached = self._cache_lookup(key)
        if cached is not None:
            return cached, True

        job_id = uuid.uuid4().hex[:12]
        report = JobReport(id=job_id, request=request,
                           engine=self.pipeline.engine.name)
        with self._lock:
            self._jobs[job_id] = report
        self.settings.job_dir(job_id).mkdir(parents=True, exist_ok=True)
        self._pool.submit(self._work, key, report)
        return report, False

    def _work(self, key: str, report: JobReport) -> None:
        def sink(updated: JobReport) -> None:
            self._remember(updated)

        self.pipeline.on_update = sink
        self.pipeline.run(report)
        if report.status == "done":
            with self._lock:
                self._by_key[key] = report.id
        self._remember(report)

    # ------------------------------------------------------------------
    def get(self, job_id: str) -> JobReport | None:
        with self._lock:
            return self._jobs.get(job_id)

    def recent(self, limit: int = 12) -> list[JobReport]:
        with self._lock:
            return list(self._jobs.values())[-limit:]

    def _remember(self, report: JobReport) -> None:
        with self._lock:
            self._jobs[report.id] = report
            self._jobs.move_to_end(report.id)
            self._trim()

    def _cache_lookup(self, key: str) -> JobReport | None:
        with self._lock:
            job_id = self._by_key.get(key)
            report = self._jobs.get(job_id) if job_id else None
        if report and report.status == "done" and self._artifacts_exist(report):
            hit = report.model_copy(deep=True)
            hit.cache_hit = True
            return hit
        return None

    def _artifacts_exist(self, report: JobReport) -> bool:
        directory = self.settings.job_dir(report.id) / "artifacts"
        return bool(report.artifacts) and directory.exists()

    def _trim(self) -> None:
        limit = max(4, int(self.settings.cache_jobs))
        while len(self._jobs) > limit:
            old_id, old = self._jobs.popitem(last=False)
            if old.status == "done":
                self._by_key = {k: v for k, v in self._by_key.items() if v != old_id}
                shutil.rmtree(self.settings.job_dir(old_id), ignore_errors=True)

    def artifact_path(self, job_id: str, name: str) -> Path | None:
        directory = Path(self.settings.job_dir(job_id)) / "artifacts"
        candidate = (directory / name).resolve()
        if not str(candidate).startswith(str(directory.resolve())):
            return None
        return candidate if candidate.is_file() else None
