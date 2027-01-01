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
    agent_id: str | None = None  # scoped identity that ran the stage (Gate 2)
    cost: dict[str, Any] | None = None  # {"seconds":…, "peak_vram_mb":…} spend proxy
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
            "agent_id": self.agent_id,
            "cost": dict(self.cost) if self.cost else None,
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
                  has_evidence: bool = True, run_id: str | None = None,
                  agent_id: str | None = None,
                  cost: dict[str, Any] | None = None) -> QualityRecord:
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
        agent_id=str(agent_id) if agent_id else None,
        cost=dict(cost) if cost else {
            "seconds": round(float(wall_s), 3) if wall_s is not None else None,
            "peak_vram_mb": (float(peak_vram_mb)
                             if peak_vram_mb is not None else None)},
    )


def summarize_quality(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Continuous-monitoring aggregates over quality records (Pillar 4).

    Pure function over `to_dict()` records (quality.jsonl lines or
    checkpoint attempt records): task accuracy proxy (pass rate), tool
    failure rate, refusal/escalation rate (failed after exhausting
    repairs — retries >= 2 and not passed), latency (mean/p50
    duration), and cost per completed task (mean wall seconds on
    passed attempts). Drift = pass-rate delta between the first and
    second halves of the window.
    """
    recs = [r for r in (records or []) if isinstance(r, dict)]
    n = len(recs)
    if not n:
        return {"tasks": 0, "passed": 0, "pass_rate": 0.0, "tool_failure_rate": 0.0,
                "refusal_rate": 0.0, "avg_duration_ms": 0.0, "p50_duration_ms": 0.0,
                "cost_per_task_s": 0.0, "mean_peak_vram_mb": None,
                "drift_pass_rate_delta": 0.0}

    def _dur(r: dict) -> float | None:
        if r.get("duration_ms") is not None:
            return float(r["duration_ms"])
        if r.get("wall_s") is not None:
            return float(r["wall_s"]) * 1000.0
        cost = r.get("cost") or {}
        if isinstance(cost, dict) and cost.get("seconds") is not None:
            return float(cost["seconds"]) * 1000.0
        return None

    passed = sum(1 for r in recs if r.get("passed"))
    durations = sorted(d for d in (_dur(r) for r in recs) if d is not None)
    peaks = [float(r["peak_vram_mb"]) for r in recs if r.get("peak_vram_mb")]
    passed_secs = [d / 1000.0 for d in (_dur(r) for r in recs if r.get("passed"))
                   if d is not None]
    refusals = sum(1 for r in recs
                   if not r.get("passed") and int(r.get("retries") or 0) >= 2)
    half = n // 2
    drift = 0.0
    if half:
        first = sum(1 for r in recs[:half] if r.get("passed")) / half
        second = sum(1 for r in recs[half:] if r.get("passed")) / (n - half)
        drift = round(second - first, 4)
    return {
        "tasks": n,
        "passed": passed,
        "pass_rate": round(passed / n, 4),
        "tool_failure_rate": round(1.0 - passed / n, 4),
        "refusal_rate": round(refusals / n, 4),
        "avg_duration_ms": round(sum(durations) / len(durations), 3) if durations else 0.0,
        "p50_duration_ms": round(durations[len(durations) // 2], 3) if durations else 0.0,
        "cost_per_task_s": (round(sum(passed_secs) / len(passed_secs), 3)
                            if passed_secs else 0.0),
        "mean_peak_vram_mb": round(sum(peaks) / len(peaks), 1) if peaks else None,
        "drift_pass_rate_delta": drift,
    }
