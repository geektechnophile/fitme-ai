"""Serialisable artifacts: what actually crosses a component boundary.

These are plain data, on purpose. A stage writes one of them to disk and the next
stage reads it back, so:

* component 1 can be re-run against 500 briefs without touching the drafter;
* component 2 can be re-run without a model, and its output can be inspected;
* component 3 can be re-run on yesterday's ``panels.json`` — no drafting, just CAD.

Geometry is stored **analytically** (each edge as a line or a cubic with its control
points), not as sampled polylines, so a round trip through JSON cannot cost accuracy:
the arcs are the same arcs, length for length.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ARTIFACT_VERSION = 1


# --------------------------------------------------------------------------- #
# 1 -> 2   spec.json
# --------------------------------------------------------------------------- #


@dataclass
class SpecArtifact:
    """``spec.json`` plus the provenance of the model (or parser) that wrote it."""

    spec: dict[str, Any]
    source: Literal["vlm", "fallback", "heuristic", "catalog"] = "heuristic"
    backend: str = ""
    model: str = ""
    attempts: int = 1
    repaired: bool = False
    latency_ms: float = 0.0
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "artifact": "spec",
            "version": ARTIFACT_VERSION,
            "spec": self.spec,
            "provenance": {
                "source": self.source,
                "backend": self.backend,
                "model": self.model,
                "attempts": self.attempts,
                "repaired": self.repaired,
                "latency_ms": round(self.latency_ms, 1),
                "notes": self.notes,
                "errors": self.errors,
                "warnings": self.warnings,
            },
        }


# --------------------------------------------------------------------------- #
# 2 -> 3   panels.json + stitch_pairs.json
# --------------------------------------------------------------------------- #


@dataclass
class PanelsArtifact:
    """Everything the CAD stage needs, and nothing it can re-derive wrongly.

    ``panels`` holds the **net** (stitch-line) geometry: the drafter's job. Seam
    allowances, notches, grainlines and cut lines are *not* here — they are the CAD
    stage's job, computed from these tags, these allowances and these notch specs.
    """

    spec: dict[str, Any]
    avatar: str
    panels: list[dict[str, Any]]
    pairs: list[dict[str, Any]]
    measures: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "artifact": "panels",
            "version": ARTIFACT_VERSION,
            "spec": self.spec,
            "avatar": self.avatar,
            "panels": self.panels,
            "pairs": self.pairs,
            "measures": self.measures,
            "notes": self.notes,
        }

    @property
    def names(self) -> list[str]:
        return [p["name"] for p in self.panels]


@dataclass
class StitchPairsArtifact:
    """The seam contract: which tagged edge sews to which, with measured lengths.

    This file is the answer to "do the paired seam lengths match?" — it is written by
    the drafter and consumed by anyone who wants to cut the panels and sew them.
    """

    spec_id: str
    pairs: list[dict[str, Any]]
    worst_mm: float = 0.0
    passed: bool = True

    def to_json(self) -> dict[str, Any]:
        return {
            "artifact": "stitch_pairs",
            "version": ARTIFACT_VERSION,
            "spec_id": self.spec_id,
            "worst_mm": round(self.worst_mm, 6),
            "passed": self.passed,
            "pairs": self.pairs,
        }


# --------------------------------------------------------------------------- #
# 3      cut checks
# --------------------------------------------------------------------------- #


@dataclass
class CutCheck:
    """What the CAD stage verifies after it has added allowances and markings."""

    panel: str
    cut_valid: bool
    holes: int
    contains_stitch: bool
    sa_min: float
    sa_max: float
    sa_error_max: float
    notches: int
    grainline: bool
    verdict: str = "pass"

    def to_json(self) -> dict[str, Any]:
        return {
            "panel": self.panel,
            "cut_valid": self.cut_valid,
            "holes": self.holes,
            "contains_stitch": self.contains_stitch,
            "sa_min": round(self.sa_min, 3),
            "sa_max": round(self.sa_max, 3),
            "sa_error_max": round(self.sa_error_max, 4),
            "notches": self.notches,
            "grainline": self.grainline,
            "verdict": self.verdict,
        }


# --------------------------------------------------------------------------- #
# io
# --------------------------------------------------------------------------- #


def write_json(path, payload: dict[str, Any]):  # noqa: ANN001, ANN201 - Path-like
    import json
    from pathlib import Path

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def read_json(path):  # noqa: ANN001, ANN201 - Path-like
    import json
    from pathlib import Path

    return json.loads(Path(path).read_text(encoding="utf-8"))


__all__ = [
    "ARTIFACT_VERSION",
    "CutCheck",
    "PanelsArtifact",
    "SpecArtifact",
    "StitchPairsArtifact",
    "read_json",
    "write_json",
]
