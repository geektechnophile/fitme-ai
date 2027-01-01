"""Typed tool contracts for the agent graph (unified orchestration Phase 3).

Every pipeline capability the orchestrator may drive is exposed as a
`ToolSpec`: a name, a runner returning the machine's report dict, a
deterministic validator (the existing per-stage QC returning
`{passed, repairable, faults, repair}`), an optional repair hook
(`(context, verdict) -> context` — the existing `apply_sim` /
`apply_render_repair` shapes), and whether a human must approve before the
tool starts (expensive renders — the HITL gate).

`ToolRegistry.execute` never raises: handler exceptions become an ERROR
`ToolResult` with a machine-readable diagnostic, so the graph's
validator/self-repair/escalate logic sees one uniform shape. Default
handlers bind lazily to `fitme.agent.machine` stage runners (which in turn
run heavy work in subprocesses via `_child` — VRAM returns to the pool per
stage; the control plane itself stays light).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class ToolStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"    # ran, deterministic validation did not pass
    ERROR = "error"      # could not run at all (exception / no handler bound)


@dataclass
class ToolResult:
    status: ToolStatus
    output: dict[str, Any] = field(default_factory=dict)      # raw stage report
    diagnostics: list[str] = field(default_factory=list)      # machine-readable faults
    metrics: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    verdict: dict[str, Any] | None = None                     # QC verdict, when bound

    @property
    def passed(self) -> bool:
        return self.status is ToolStatus.PASSED

    @property
    def repairable(self) -> bool:
        """A bounded self-repair may be attempted: the validator said the
        failure is repairable, or no validator is bound and the tool simply
        failed (never for ERROR — infra failures are not blindly retried)."""
        if self.verdict is not None:
            return bool(self.verdict.get("repairable"))
        return self.status is ToolStatus.FAILED


@dataclass(frozen=True)
class ToolSpec:
    name: str                                   # namespaced, e.g. "garment.fit"
    description: str
    run: Callable[[dict], dict] | None = None
    validate: Callable[[dict], dict] | None = None
    repair: Callable[[dict, dict], dict] | None = None
    requires_approval: bool = False             # HITL gate before first attempt
    cost_class: str = "gpu"                     # cpu | gpu | external
    access: str = "write"                       # read | write | destructive (least-privilege tier)
    slots: tuple[int, ...] = ()                 # GPU lease slots (machine stage parity)


class ToolRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> ToolSpec:
        if spec.name in self._specs:
            raise ValueError(f"tool {spec.name!r} already registered")
        self._specs[spec.name] = spec
        return spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._specs[name]
        except KeyError:
            raise KeyError(f"unknown tool {name!r}; registered: {sorted(self._specs)}") from None

    def names(self) -> list[str]:
        return sorted(self._specs)

    def specs(self) -> list[ToolSpec]:
        return [self._specs[n] for n in self.names()]

    def execute(self, spec: ToolSpec, context: dict) -> ToolResult:
        """Run one tool attempt; convert every outcome to a ToolResult."""
        if spec.run is None:
            return ToolResult(ToolStatus.ERROR,
                              diagnostics=[f"tool {spec.name} has no handler bound"])
        try:
            report = spec.run(dict(context))
        except Exception as e:  # a tool must never crash the graph
            return ToolResult(ToolStatus.ERROR,
                              diagnostics=[f"{type(e).__name__}: {e}"])
        if not isinstance(report, dict):
            report = {"outcome": "done", "value": report}
        verdict: dict[str, Any] | None = None
        if spec.validate is not None:
            try:
                verdict = spec.validate(report)
            except Exception as e:
                return ToolResult(ToolStatus.ERROR, output=report,
                                  diagnostics=[f"validator failed: {type(e).__name__}: {e}"])
            passed = bool((verdict or {}).get("passed"))
        else:
            passed = bool(report.get("passed",
                                     report.get("outcome") in ("fitted", "drafted", "done")))
        diagnostics = list((verdict or {}).get("faults") or report.get("faults") or [])
        if not passed and not diagnostics:
            diagnostics = [f"{spec.name} did not pass validation"]
        return ToolResult(
            ToolStatus.PASSED if passed else ToolStatus.FAILED,
            output=report, verdict=verdict, diagnostics=diagnostics,
            metrics=dict(report.get("metrics") or {}),
            artifacts=list(report.get("artifacts") or []))


def _pattern_draft(context: dict) -> dict:
    """pattern.draft: resolve a registered pattern-first block and build its
    document. Fail-closed like the registry itself: an unimplemented block is
    an honest ERROR result, never an inferred pattern."""
    from fitme.pattern_first.registry import get as get_block

    block = get_block(str(context.get("block") or ""))
    document = block.build(context.get("measurements") or {},
                           context.get("design") or {})
    return {"outcome": "drafted", "document": document}


def _validate_pattern(report: dict) -> dict:
    document = report.get("document")
    if document:
        return {"passed": True, "repairable": False, "faults": []}
    return {"passed": False, "repairable": False,
            "faults": ["pattern document is empty"], "repair": {}}


def default_registry() -> ToolRegistry:
    """The six pipeline capabilities, bound to the existing machine stages.

    Imports are local on purpose: building the registry must stay cheap and
    must not drag the agent machine (or anything heavy) into light images
    that only construct contracts.
    """
    from fitme.agent import machine

    registry = ToolRegistry()
    registry.register(ToolSpec(
        "body.capture", "360° video in → avatar body out (workflow A stages)",
        run=machine.run_video, validate=machine.qc_video, slots=(1, 2, 3)))
    registry.register(ToolSpec(
        "photo.ingest", "Outfit photo in → gallery asset (workflow B)",
        run=machine.run_photo, validate=machine.qc_photo, repair=machine.apply_sim,
        slots=(4,)))
    registry.register(ToolSpec(
        "pattern.draft", "Draft a pattern document from a registered block",
        run=_pattern_draft, validate=_validate_pattern, cost_class="cpu"))
    registry.register(ToolSpec(
        "garment.fit", "Fit an outfit on an avatar (workflow C stage 1)",
        run=machine.run_fit, validate=machine.qc_fit, repair=machine.apply_sim,
        slots=(3,)))
    registry.register(ToolSpec(
        "video.bake", "Walk cloth bake (expensive simulation)",
        run=machine.run_walk_bake_guarded, validate=machine.qc_walk_bake,
        repair=machine.apply_sim, requires_approval=True, slots=(5,)))
    registry.register(ToolSpec(
        "video.render", "Ramp-walk video render (Blender, expensive)",
        run=machine.run_walk_render_guarded, validate=machine.qc_walk_render,
        repair=machine.apply_render_repair, requires_approval=True, slots=(6, 7)))
    registry.register(ToolSpec(
        "blender.render", "Direct Blender walk render without fit/bake guards",
        run=lambda ctx: machine.run_walk(ctx, "walk_render"),
        validate=machine.qc_walk_render, repair=machine.apply_render_repair,
        requires_approval=True, slots=(6, 7)))
    return registry
