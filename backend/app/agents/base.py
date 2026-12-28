"""Agent scaffolding.

Five agents run in sequence. Each one is a small, testable class with the same
shape: it takes the job report, does one job, records what happened, and either
passes control on or raises `AgentFailed`. The report is the shared blackboard —
every event lands in it, which is why the viewer can watch a run stage by stage
and why the log can be copied whole at the end.
"""

from __future__ import annotations

from typing import Any, Callable

from ..schemas import JobReport

Sink = Callable[[JobReport], None]


class AgentFailed(RuntimeError):
    """Raised when an agent has exhausted its retries."""


class Agent:
    stage = "intake"
    label = "agent"

    def __init__(self, report: JobReport, sink: Sink | None = None):
        self.report = report
        self._sink = sink

    # -- event helpers ----------------------------------------------------
    def _emit(self, status: str, message: str, **metrics: Any) -> None:
        event = self.report.add(self.stage, status, message, **metrics)
        if self._sink:
            self._sink(self.report)
        _ = event

    def start(self, message: str, **metrics: Any) -> None:
        self._emit("start", message, **metrics)

    def ok(self, message: str, **metrics: Any) -> None:
        self._emit("ok", message, **metrics)

    def retry(self, message: str, **metrics: Any) -> None:
        self._emit("retry", message, **metrics)

    def info(self, message: str, **metrics: Any) -> None:
        self._emit("info", message, **metrics)

    def fail(self, message: str, **metrics: Any) -> None:
        self._emit("fail", message, **metrics)

    def note(self, message: str) -> None:
        self.report.notes.append(message)

    def run(self) -> None:                       # pragma: no cover - contract
        raise NotImplementedError
