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

from .. import garments
from ..engines.base import EngineConfigError, EngineError
from ..schemas import Brief
from .base import Agent, AgentFailed


def _points(verts: list[Any]) -> list[tuple[float, float]]:
    """2D points from whatever the spec holds: 3D vertices, strings, gaps."""
    out: list[tuple[float, float]] = []
    for v in verts if isinstance(verts, list) else []:
        if isinstance(v, list) and len(v) >= 2:
            try:
                out.append((float(v[0]), float(v[1])))
            except (TypeError, ValueError):
                continue
    return out


def _area(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for i, (x, y) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        total += x * y2 - x2 * y
    return abs(total) / 2


def _endpoints(edge: Any) -> tuple[int, int] | None:
    """Read an edge's endpoints in any shape we have seen.

    GarmentCode stores them flat — `[3, 4]` — with the last edge closing the loop
    as `[n, 0]`. The mock engine originally modelled them as pairs of indexed
    points, `[[3, 3], [4, 4]]`, so both are accepted; anything else is a problem
    for the agent to report, never an exception.
    """
    if not isinstance(edge, dict):
        return None
    ends = edge.get("endpoints")
    if not isinstance(ends, list) or len(ends) != 2:
        return None
    if all(isinstance(x, int) and not isinstance(x, bool) for x in ends):
        return ends[0], ends[1]
    if all(isinstance(x, list) and x and isinstance(x[0], int) for x in ends):
        return ends[0][0], ends[1][0]
    return None


def inspect(spec: dict[str, Any], *, max_panels: int,
            garment: str | None = None) -> tuple[list[str], dict[str, Any]]:
    """Return (problems, metrics) for a pattern spec. Empty problems = usable.

    The rules mirror what GarmentCode will accept when it reloads the file:
    every panel is a closed loop of edges (`[0,1], [1,2], … [n,0]`), every endpoint
    indexes a real vertex, stitches point at real panels *and* real edge indices.
    A spec that breaks them fails in stage 2 with a far less readable error, so
    the agent catches it here and can retry with the reason as a hint.
    """
    problems: list[str] = []
    pattern = spec.get("pattern") if isinstance(spec, dict) else None
    pattern = pattern if isinstance(pattern, dict) else {}
    panels = pattern.get("panels") or {}
    stitches = pattern.get("stitches") or []

    if not isinstance(panels, dict) or not panels:
        return ["no panels in the spec"], {"panels": 0}
    over_ceiling = len(panels) > max_panels
    if over_ceiling:
        # the model reads this as a hint, so it talks about panels; the env var
        # that can move the ceiling is advice for the human, and goes to a note
        problems.append(f"{len(panels)} panels is past the {max_panels}-panel ceiling")

    total_area = 0.0
    total_vertices = 0
    degenerate: list[str] = []
    unclosed: list[str] = []
    broken: list[str] = []

    for name, panel in panels.items():
        if not isinstance(panel, dict):
            broken.append(f"{name} (not an object)")
            continue
        verts = panel.get("vertices")
        edges = panel.get("edges")
        if not isinstance(verts, list) or len(verts) < 3:
            degenerate.append(str(name))
            continue
        if not isinstance(edges, list):
            broken.append(f"{name} (edges is {type(edges).__name__})")
            continue
        if not edges:
            broken.append(f"{name} (no edges)")
            continue

        total_vertices += len(verts)
        total_area += _area(_points(verts))

        ends = [_endpoints(edge) for edge in edges]
        unusable = sum(1 for pair in ends if pair is None)
        out_of_range = sum(
            1 for pair in ends if pair and any(not (0 <= i < len(verts)) for i in pair)
        )
        if unusable:
            problems.append(f"panel {name!r} has {unusable} edges without usable endpoints")
            continue
        if out_of_range:
            problems.append(f"panel {name!r} has {out_of_range} edges with out-of-range endpoints")
            continue
        # a panel is a single loop: edge k starts at vertex k, the last one returns to 0
        if [pair[0] for pair in ends] != list(range(len(ends))) or ends[-1][1] != 0:
            unclosed.append(str(name))

    if degenerate:
        problems.append(f"panels with fewer than 3 vertices: {', '.join(sorted(degenerate))}")
    if broken:
        problems.append(f"panels without a usable edge list: {', '.join(sorted(broken))}")
    if unclosed:
        problems.append(f"edge loops are not closed on: {', '.join(sorted(unclosed))}")

    panel_edge_counts = {
        str(name): len(panel["edges"]) if isinstance(panel.get("edges"), list) else 0
        for name, panel in panels.items() if isinstance(panel, dict)
    }
    orphan = []
    dangling = []
    for pair in stitches if isinstance(stitches, list) else []:
        if not isinstance(pair, list) or len(pair) != 2:
            orphan.append(pair)
            continue
        for side in pair:
            if not isinstance(side, dict) or str(side.get("panel")) not in panels:
                orphan.append(pair)
                break
            edge_index = side.get("edge")
            if isinstance(edge_index, int) and edge_index >= panel_edge_counts.get(
                    str(side.get("panel")), 0):
                dangling.append(pair)
                break
    if orphan:
        problems.append(f"{len(orphan)} stitches reference panels that do not exist")
    if dangling:
        problems.append(f"{len(dangling)} stitches reference edge indices a panel does not have")

    # a g-string is legitimately small; this floor only catches garbage, the critic
    # is what comments on whether the size suits the garment
    if total_area < 40:
        problems.append(f"pattern area {total_area:.0f} cm² is too small to be a garment")

    # The class the model predicted is a fact about the draft, and it can
    # contradict the request outright: a nursing bra came back as skirt_front and
    # skirt_back, which passed every structural rule above.
    panel_spans = garments.spans(spec)
    families = sorted({family for name in panel_spans if (family := garments.family_of(name))})
    wrong_garment = garments.mismatch(garment, panel_spans) if garment else None
    if garment:
        problems.extend(garments.audit(garment, panel_spans))

    metrics = {
        "panels": len(panels),
        "over_ceiling": over_ceiling,
        "stitches": len(stitches) if isinstance(stitches, list) else 0,
        "vertices": total_vertices,
        "area_cm2": round(total_area, 1),
        "families": families,
        "family_mismatch": bool(wrong_garment),
        "largest_panel_cm": round(max((max(w, h) for w, h in panel_spans.values()),
                                      default=0.0), 1),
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

    def _record(self, attempt: int, source: Any) -> None:
        """Keep the invocation: argv, cwd, exit code, and the tail of its output."""
        command = getattr(source, "command", None)
        if not isinstance(command, dict):        # exceptions carry `.args`, not a command
            command = None
        if not command:
            command = {"stage": "pattern", "note": f"attempt {attempt} · no command recorded"}
        entry = {"attempt": attempt, "agent": "pattern", **command}
        self.report.debug.setdefault("commands", []).append(entry)

    def run(self) -> tuple[dict[str, Any], dict[str, Any], str]:
        brief: Brief = self.report.brief
        max_panels = brief.max_panels
        hint = ""
        last_problem = "unknown"
        last_metrics: dict[str, Any] = {}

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
                self._record(attempt, exc)
                self.fail(f"stage 1 failed · {exc}", attempt=attempt)
                raise AgentFailed(f"PatternMaker could not run · {exc}") from exc
            except EngineError as exc:
                last_problem = str(exc)
                self._record(attempt, exc)
                self.fail(f"stage 1 failed · {last_problem}", attempt=attempt)
                hint = last_problem
                continue

            self._record(attempt, result)
            problems, metrics = inspect(result.spec, max_panels=max_panels,
                                        garment=brief.garment)
            last_metrics = metrics
            if metrics.get("over_ceiling"):
                self.note(f"{metrics['panels']} panels is over the {max_panels}-panel ceiling "
                          f"— raise FITME_MAX_PANELS to allow drafts this large")
            spec_path = Path(result.path)
            if problems:
                last_problem = "; ".join(problems)
                self.retry(f"rejected the draft · {last_problem}",
                           attempt=attempt, **metrics)
                hint = last_problem
                # A wrong garment is the model's class prediction, not a shape
                # it can be argued out of: one hint, then stop. Three 56-second
                # redrafts of the same skirt is not a retry policy.
                if metrics.get("family_mismatch") and attempt >= 2:
                    break
                continue

            self.report.debug["pattern"] = {
                "attempts": attempt, "problems": problems[:8], "metrics": metrics,
                "budget": max_panels, "hint": hint or "",
            }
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

        # the refusal is a result too: the diagnostics should carry what the last
        # draft looked like and why it was turned down
        self.report.debug["pattern"] = {
            "attempts": attempt, "problems": [last_problem], "metrics": last_metrics,
            "budget": max_panels, "hint": hint or "", "result": "refused",
        }
        raise AgentFailed(f"PatternMaker could not produce a usable spec · {last_problem}")
