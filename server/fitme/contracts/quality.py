"""Quality & Telemetry Contract (integration layer).

Every stage attempt — graph or legacy — emits one QualityRecord beside its
attempt record: *quality* checks (QC outcome, stage completion, fault
freedom, evidence presence) and *quantity/throughput* measures (peak VRAM
from the slot lease, wall-clock seconds, retry count, render profile).
The record feeds three consumers:

- episodic memory (metrics carry peak/wall/profile, so future planner hints
  see what parameterisations actually cost),
- profile downshifting: when peak VRAM approaches the usable budget the
  next repair is capped to the preview profile (`samples` downshift within
  the existing clamp allowlist),
- the job folder (`quality.jsonl`, one line per attempt) for inspection.

Schema version is pinned (`schema_version "1.0"`) like the event envelope.
This module is pure computation — no I/O, no GPU probes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fitme.agent.slots import usable_budget_mb

QUALITY_SCHEMA_VERSION = "1.0"
PREVIEW_SAMPLES_CAP = 8


@dataclass
class QualityRecord:
    stage: str
    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    faults: list[str] = field(default_factory=list)
    peak_vram_mb: float | None = None
    wall_s: float | None = None
    retries: int = 0
    profile: str = "final"  # "final" | "preview" (downshifted for the 8 GB card)
    run_id: str | None = None  # graph run / job id the attempt belongs to
    schema_version: str = QUALITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "stage": self.stage,
            "passed": bool(self.passed),
            "checks": dict(self.checks),
            "faults": list(self.faults),
            "peak_vram_mb": self.peak_vram_mb,
            "wall_s": self.wall_s,
            "duration_ms": (int(round(self.wall_s * 1000))
                            if self.wall_s is not None else None),
            "retries": int(self.retries),
            "profile": self.profile,
        }


def suggest_profile(peak_vram_mb: float | None, budget_mb: float | None = None) -> str:
    """Downshift to the preview profile when a stage nearly filled the card.

    At/above 90% of the usable budget (default 7400 MB) the next attempt
    renders cheaper instead of risking an OOM mid-stage.
    """
    if not peak_vram_mb:
        return "final"
    budget = float(budget_mb) if budget_mb else usable_budget_mb()
    return "preview" if float(peak_vram_mb) >= 0.9 * budget else "final"


def downshift_fix(fix: dict, peak_vram_mb: float | None,
                  budget_mb: float | None = None) -> dict:
    """Cap a repair fix to preview cost when the last attempt nearly OOMed.

    Only keys the clamp allowlist already permits are touched (`samples`);
    unknown keys pass through untouched for the stage's own apply().
    """
    out = dict(fix or {})
    if suggest_profile(peak_vram_mb, budget_mb) == "preview" and "samples" in out:
        try:
            out["samples"] = min(int(out["samples"]), PREVIEW_SAMPLES_CAP)
        except (TypeError, ValueError):
            out["samples"] = PREVIEW_SAMPLES_CAP
    return out


def build_quality(stage: str, *, verdict: dict | None, outcome: str | None,
                  faults: list[str] | None = None, peak_vram_mb: float | None = None,
                  wall_s: float | None = None, retries: int = 0,
                  has_evidence: bool = True, run_id: str | None = None) -> QualityRecord:
    """Assemble the per-attempt quality record from verdict + lease peaks."""
    verdict = verdict or {}
    faults = list(faults or verdict.get("faults") or [])
    checks = {
        "qc_passed": bool(verdict.get("passed")),
        "stage_completed": outcome not in (None, "broke"),
        "fault_free": not faults,
        "evidence_present": bool(has_evidence),
    }
    return QualityRecord(
        stage=str(stage),
        passed=bool(checks["qc_passed"]),
        checks=checks,
        faults=faults,
        peak_vram_mb=float(peak_vram_mb) if peak_vram_mb is not None else None,
        wall_s=float(wall_s) if wall_s is not None else None,
        retries=int(retries),
        profile=suggest_profile(peak_vram_mb),
        run_id=str(run_id) if run_id else None,
    )
