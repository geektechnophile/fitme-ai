"""Sewer agent — drives GarmentSewer (stage 2) and checks the mesh is wearable.

Stage 2 predicts a geometry image, remeshes it and stitches the panels into a
surface. What can go wrong is physical: a collapsed body, a garment 4 cm tall, a
mesh with holes in the seam lines. Those are cheap to detect and worth an
automatic rerun, so the agent measures the result before it accepts it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..engines.base import EngineConfigError, EngineError
from ..render import mesh as meshmod
from .base import Agent, AgentFailed


class SewerAgent(Agent):
    stage = "sewer"
    label = "garmentsewer"

    def __init__(self, *args: Any, engine: Any, spec_path: Path, out_dir: Path,
                 retries: int = 1, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.engine = engine
        self.spec_path = Path(spec_path)
        self.out_dir = Path(out_dir)
        self.retries = max(0, retries)

    def _record(self, attempt: int, source: Any) -> None:
        command = getattr(source, "command", None)
        if not command:
            command = {"stage": "sewer", "note": f"attempt {attempt} · no command recorded"}
        self.report.debug.setdefault("commands", []).append(
            {"attempt": attempt, "agent": "sewer", **command})

    def run(self) -> tuple[meshmod.Mesh, dict[str, Any]]:
        brief = self.report.brief
        expected = float(brief.measurements.get("torso", 60.0)) if brief else 60.0
        hint = ""
        last_problem = "unknown"

        for attempt in range(1, self.retries + 2):
            self.start("sewing the panels" if attempt == 1
                       else f"sewing again · attempt {attempt}/{self.retries + 1}",
                       attempt=attempt)
            try:
                result = self.engine.sewer(spec_path=self.spec_path,
                                           out_dir=self.out_dir, hint=hint)
            except EngineConfigError as exc:
                self._record(attempt, exc)
                self.fail(f"stage 2 failed · {exc}", attempt=attempt)
                raise AgentFailed(f"GarmentSewer could not run · {exc}") from exc
            except EngineError as exc:
                last_problem = str(exc)
                self._record(attempt, exc)
                self.fail(f"stage 2 failed · {last_problem}", attempt=attempt)
                hint = last_problem
                continue

            self._record(attempt, result)
            try:
                mesh = meshmod.load_obj(result.path)
            except (ValueError, OSError) as exc:
                last_problem = f"unreadable mesh · {exc}"
                self.retry(last_problem, attempt=attempt)
                hint = last_problem
                continue

            stats = meshmod.mesh_metrics(mesh)
            problems: list[str] = []
            if stats["triangles"] < 50:
                problems.append(f"only {stats['triangles']} triangles")
            if stats["height_cm"] < 15:
                problems.append(f"garment is {stats['height_cm']:.0f} cm tall — collapsed")
            if stats["height_cm"] > expected * 3.5:
                problems.append(f"garment is {stats['height_cm']:.0f} cm tall — "
                                f"far over the {expected:.0f} cm body")
            if stats["boundary_edges"] > stats["triangles"] * 0.9:
                problems.append(f"{stats['boundary_edges']} boundary edges — panels did not sew")

            metrics = {**stats, "gim": result.metrics.get("gim"),
                       "source": result.metrics.get("source")}
            if problems:
                last_problem = "; ".join(problems)
                self.retry(f"mesh rejected · {last_problem}", attempt=attempt, **metrics)
                hint = last_problem
                continue

            self.ok(f"{stats['triangles']} triangles · {stats['height_cm']:.0f} cm tall · "
                    f"{'closed' if stats['closed'] else 'open shell'}",
                    attempt=attempt, **metrics)
            self.report.logs.append(f"--- stage 2 · garmentsewer ({attempt} attempt"
                                    f"{'s' if attempt > 1 else ''}) ---\n{result.log.strip()}\n")
            return mesh, {**metrics, "attempts": attempt,
                          "seconds": round(result.seconds, 1),
                          "obj": str(result.path)}

        raise AgentFailed(f"GarmentSewer could not sew a usable mesh · {last_problem}")
