"""Operation timeline.

Every stage of a job records itself here - name, status, duration, and a short
detail string - so the UI can show what actually happened rather than a fake
progress bar. The log is written next to the artifacts as ``ops.json`` and also
served over the API.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field


@dataclass
class Op:
    name: str
    status: str = "OK"
    duration_ms: float = 0.0
    detail: str = ""
    level: str = "INFO"
    stage: str = ""  # selector | drafter | cad | job
    started_at: float = field(default_factory=time.time)

    def as_dict(self) -> dict:
        data = asdict(self)
        data["duration_ms"] = round(self.duration_ms, 2)
        data["started_at"] = round(self.started_at, 3)
        return data


class OpLog:
    """Collects operations for one job, in order."""

    def __init__(self, job_id: str = "") -> None:
        self.job_id = job_id
        self.ops: list[Op] = []

    # ------------------------------------------------------------------ #
    @contextmanager
    def step(self, name: str, detail: str = "", stage: str = "") -> Iterator[Op]:
        op = Op(name=name, detail=detail, stage=stage)
        started = time.perf_counter()
        try:
            yield op
        except Exception as exc:
            op.status = "ERROR"
            op.level = "ERROR"
            op.detail = (
                f"{type(exc).__name__}: {exc}"
                if not op.detail
                else (f"{op.detail} | {type(exc).__name__}: {exc}")
            )
            raise
        finally:
            op.duration_ms = (time.perf_counter() - started) * 1000.0
            self.ops.append(op)

    # ------------------------------------------------------------------ #
    def add(
        self,
        name: str,
        detail: str = "",
        status: str = "OK",
        duration_ms: float = 0.0,
        level: str = "INFO",
        stage: str = "",
    ) -> Op:
        op = Op(name=name, status=status, detail=detail, duration_ms=duration_ms, level=level, stage=stage)
        self.ops.append(op)
        return op

    def warn(self, name: str, detail: str, stage: str = "") -> Op:
        return self.add(name, detail=detail, status="WARN", level="WARN", stage=stage)

    # ------------------------------------------------------------------ #
    @property
    def total_ms(self) -> float:
        return round(sum(o.duration_ms for o in self.ops), 2)

    @property
    def errors(self) -> list[Op]:
        return [o for o in self.ops if o.status == "ERROR"]

    def as_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "total_ms": self.total_ms,
            "count": len(self.ops),
            "errors": len(self.errors),
            "ops": [o.as_dict() for o in self.ops],
        }

    def summary(self) -> str:
        bad = len(self.errors)
        return f"{len(self.ops)} operations in {self.total_ms:.0f} ms" + (f", {bad} failed" if bad else "")
