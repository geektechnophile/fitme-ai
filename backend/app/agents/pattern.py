"""Pattern agent — drives PatternMaker (stage 1) and gates its output.

Autonomy lives here. The model is a 2B VLM that emits a pattern spec; prompts
alone do not guarantee a sane spec, so every result is checked against the same
rules the upstream `Pattern` class enforces (closed edges, indexed endpoints,
stitches that point at real panels, panel budget) before it is allowed down the
pipe. A rejection is fed back as a hint and the agent tries again — that loop,
not a single call, is the point of the agent layer.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from ..engines.base import EngineConfigError, EngineError
from ..schemas import Brief
from .base import Agent, AgentFailed


def _area(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for i, (x, y) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        total += x * y2 - x2 * y
    return abs(total) / 2


def inspect(spec: dict[str, Any], *, max_panels: int) -> tuple[list[str], dict[str, Any]]:
    """Return (problems, metrics) for a pattern spec. Empty problems = usable."""
    problems: list[str] = []
    pattern = spec.get("pattern") or {}
    panels = pattern.get("panels") or {}
    stitches = pattern.get("stitches") or []

    if not panels:
        return ["no panels in the spec"], {"panels": 0}
    if len(panels) > max_panels:
        problems.append(f"{len(panels)} panels exceeds the {max_panels} panel budget")

    total_area = 0.0
    degenerate = []
    open_loops = []
    for name, panel in panels.items():
        verts = panel.get("vertices") or []
        edges = panel.get("edges") or []
        if len(verts) < 3:
            degenerate.append(name)
            continue
        total_area += _area([tuple(v) for v in verts])
        if len(edges) != len(verts):
            open_loops.append(name)
        bad = [e for e in edges
               if not isinstance(e.get("endpoints"), list) or len(e["endpoints"]) != 2
               or any(not (0 <= int(i) < len(verts)) for pair in e["endpoints"] for i in pair)]
        if bad:
            problems.append(f"panel {name!r} has {len(bad)} edges with out-of-range endpoints")

    if degenerate:
        problems.append(f"panels with fewer than 3 vertices: {', '.join(sorted(degenerate))}")
    if open_loops:
        problems.append(f"edge loops are not closed on: {', '.join(sorted(open_loops))}")

    orphan = [pair for pair in stitches
              if any(str(side.get("panel")) not in panels for side in pair)]
    if orphan:
        problems.append(f"{len(orphan)} stitches reference panels that do not exist")

    if (sum(len(p.get('vertices') or []) for p in panels.values()) < 12) or total_area < 400:
        problems.append(f"pattern area {total_area:.0f} cm² is too small for a real garment")

    metrics = {
        "panels": len(panels),
        "stitches": len(stitches),
        "vertices": sum(len(p.get("vertices") or []) for p in panels.values()),
        "area_cm2": round(total_area, 1),
    }
    return problems, metrics


class PatternAgent(Agent):
    stage = "pattern"
    label = "patternmaker"

    def __init__(self, *args: Any, engine: Any, out_dir: Path, retries: int = 2, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.engine = engine
        self.out_dir = Path(out_dir)
        self.retries = max(0, retries)

    def run(self) -> tuple[dict[str, Any], dict[str, Any], str]:
        brief: Brief = self.report.brief
        max_panels = brief.max_panels
        hint = ""
        last_problem = "unknown"

        for attempt in range(1, self.retries + 2):
            where = f"attempt {attempt}/{self.retries + 1}"
            self.start(f"drafting the pattern · {where}" if attempt > 1
                       else "drafting the pattern", attempt=attempt)
            try:
                result = self.engine.pattern(
                    prompt=brief.prompt, negative=brief.negative,
                    measurements=brief.measurements, max_panels=max_panels,
                    out_dir=self.out_dir, hint=hint,
                    garment=brief.garment, size=brief.size,
                )
            except EngineConfigError as exc:
                # same argv, same failure: retrying only triples the log
                self.fail(f"stage 1 failed · {exc}", attempt=attempt)
                raise AgentFailed(f"PatternMaker could not run · {exc}") from exc
            except EngineError as exc:
                last_problem = str(exc)
                self.fail(f"stage 1 failed · {last_problem}", attempt=attempt)
                hint = last_problem
                continue

            problems, metrics = inspect(result.spec, max_panels=max_panels)
            spec_path = Path(result.path)
            if problems:
                last_problem = "; ".join(problems)
                self.retry(f"rejected the draft · {last_problem}",
                           attempt=attempt, **metrics)
                hint = last_problem
                continue

            final = self.out_dir / "pattern.json"
            final.write_text(json.dumps(result.spec, indent=1))
            self.report.spec = result.spec
            self.ok(f"{metrics['panels']} panels · {metrics['stitches']} seams · "
                    f"{metrics['area_cm2']:.0f} cm²", **metrics)
            log = (f"--- stage 1 · patternmaker ({attempt} attempt"
                   f"{'s' if attempt > 1 else ''}) ---\n{result.log.strip()}\n")
            if hint:
                self.note(f"pattern recovered after {attempt} attempts ({hint})")
            metrics.update({"attempts": attempt, "seconds": round(result.seconds, 1)})
            self.report.logs.append(log)
            return result.spec, metrics, hint

        raise AgentFailed(f"PatternMaker could not produce a usable spec · {last_problem}")
