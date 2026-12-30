"""The engine contract.

An engine is the *model side* of the studio — SwiftTailor's two stages, or the
deterministic mock that stands in for them. Agents never touch torch or
subprocesses; they call these two methods and get back file paths plus a log.
That is what lets the same pipeline run on a GPU box and on a laptop with no
weights at all.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


class EngineError(RuntimeError):
    """A stage failed in a way the agent should be able to retry or report."""


class EngineConfigError(EngineError):
    """The stage was called wrongly (bad override, missing flag).

    Deterministic: the same argv fails the same way, so retrying it three times
    only triples the noise in the run log.
    """


@dataclass
class StageResult:
    path: Path
    seconds: float
    log: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    # the exact invocation, for the run log: argv, cwd, exit code, PYTHONPATH
    command: dict[str, Any] = field(default_factory=dict)


@dataclass
class PatternOutput(StageResult):
    spec: dict[str, Any] = field(default_factory=dict)


@dataclass
class MeshOutput(StageResult):
    geometry: dict[str, Any] | None = None      # resolution + channel description
    frames: int = 0


class Engine(Protocol):
    name: str

    def ready(self) -> tuple[bool, str]:
        """(usable, reason) — the reason is shown in the UI and the log."""

    def pattern(self, *, prompt: str, negative: str, measurements: dict[str, float],
                max_panels: int, out_dir: Path, hint: str = "",
                garment: str = "", size: str = "M") -> PatternOutput:
        ...

    def sewer(self, *, spec_path: Path, out_dir: Path, hint: str = "") -> MeshOutput:
        ...


class TimedStage:
    """Tiny helper so every engine reports the same shape of timing."""

    def __init__(self) -> None:
        self.started = time.time()

    @property
    def seconds(self) -> float:
        return round(time.time() - self.started, 3)
