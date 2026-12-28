"""The run: five agents, one blackboard, one verdict.

    intake  →  pattern  →  sewer  →  critic  →  publish

Each stage owns its own retries and refuses to hand on a result it cannot
vouch for, so the failure modes that matter (a spec with dangling stitches, a
collapsed mesh, a blank render) are caught by the agent that caused them, not by
the user looking at a broken sheet. The pipeline itself is deliberately dumb: it
threads the artifacts through and closes the report.
"""

from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Any, Callable

from .. import diagnostics, garments, version
from ..engines.base import Engine, EngineError
from ..schemas import Capabilities, JobReport, JobRequest
from .base import AgentFailed
from .critic import CriticAgent
from .intake import IntakeAgent
from .pattern import PatternAgent
from .publisher import PublisherAgent
from .sewer import SewerAgent

OUTPUTS = [
    "sewing pattern (specification JSON)",
    "pattern sheet (SVG, seam allowance, grainline, notches)",
    "garment mesh (OBJ + GLB)",
    "geometry image in UV space (PNG)",
    "turntable renders (SVG, 12 views)",
    "measurement + QA report (run log, TXT)",
    "downloadable bundle (ZIP)",
]
STAGES = ["intake", "pattern", "sewer", "critic", "publish"]


class Pipeline:
    def __init__(self, *, engine: Engine, settings: Any,
                 on_update: Callable[[JobReport], None] | None = None):
        self.engine = engine
        self.settings = settings
        self.on_update = on_update

    def capabilities(self) -> Capabilities:
        ready, reason = self.engine.ready()
        python = ""
        device = self.settings.device
        if getattr(self.engine, "interpreter", None):
            python = self.engine.interpreter_label()          # type: ignore[attr-defined]
            device = self.engine.device_in_use()              # type: ignore[attr-defined]
        return Capabilities(
            engine=self.engine.name, engine_ready=ready, engine_reason=reason,
            swifttailor_root=str(self.settings.swifttailor_root), python=python,
            device=device, precision=self.settings.precision,
            max_panels=self.settings.max_panels,
            frames=self.settings.turntable_frames,
            outputs=OUTPUTS, stages=STAGES, commit=str(version.COMMIT),
            garments=garments.info(),
        )

    # ------------------------------------------------------------------
    def run(self, report: JobReport) -> JobReport:
        started = time.time()
        report.status = "running"
        self._push(report)
        job_dir = Path(self.settings.job_dir(report.id))
        work = job_dir / "work"
        work.mkdir(parents=True, exist_ok=True)
        max_panels = report.request.max_panels or self.settings.max_panels
        max_panels = max(1, min(int(max_panels), self.settings.max_panels))

        brief = spec = pattern_metrics = mesh_metrics = None
        try:
            brief = IntakeAgent(report, self._push).run(
                max_panels=max_panels,
                allow_unsupported=self.settings.try_unsupported,
            )
            report.debug["max_panels"] = max_panels

            spec, pattern_metrics, _ = PatternAgent(
                report, self._push, engine=self.engine,
                out_dir=work / "pattern", retries=self.settings.pattern_retries,
            ).run()

            mesh, mesh_metrics = SewerAgent(
                report, self._push, engine=self.engine,
                spec_path=work / "pattern" / "pattern.json",
                out_dir=work / "sewer", retries=self.settings.sewer_retries,
            ).run()

            # the sewer names its mesh after the sample, so take the path it
            # actually wrote rather than assuming one
            mesh_path = Path(mesh_metrics.get("obj") or (work / "sewer" / "garment.obj"))
            gim = Path(work / "sewer" / "garment.gim.png")
            renders = CriticAgent(report, self._push,
                                  frames=self.settings.turntable_frames).run(
                spec=spec, spec_path=work / "pattern" / "pattern.json", mesh=mesh,
                pattern_metrics=pattern_metrics, mesh_metrics=mesh_metrics,
                render_dir=work / "render", gim_path=gim if gim.exists() else None,
            )

            PublisherAgent(report, self._push).run(
                job_dir=job_dir, brief=brief.model_dump(),
                renders=renders, mesh_path=mesh_path,
                spec_path=work / "pattern" / "pattern.json",
                gim_path=gim if gim.exists() else None,
                mesh_metrics=mesh_metrics,
                verdict=report.verdict or "review", score=report.score or 0.0,
                engine=self.engine, settings=self.settings,
            )
            report.status = "done"
        except (AgentFailed, EngineError) as exc:
            report.status = "failed"
            report.error = str(exc)
            report.add("critic", "fail", f"run stopped · {exc}")
        except Exception as exc:                                   # pragma: no cover
            report.status = "failed"
            report.error = f"{exc.__class__.__name__}: {exc}"
            report.add("critic", "fail", f"unexpected error · {report.error}")
            report.notes.append(traceback.format_exc(limit=3))

        report.finished = round(time.time(), 3)
        report.seconds = round(report.finished - started, 2)
        if report.status != "done":
            # the publisher never ran, so the evidence is gathered here: the
            # spec that was refused, the stage output, and the commands
            report.debug = diagnostics.build(
                report=report, engine=self.engine, settings=self.settings,
                spec=spec or report.spec, pattern_metrics=pattern_metrics,
                mesh_metrics=mesh_metrics,
                problems=(report.debug.get("pattern") or {}).get("problems"),
                notes=report.notes,
            )
            self._explain_failure(report, work)
        self._push(report)
        return report

    def _explain_failure(self, report: JobReport, work: Path) -> None:
        """A failed run still ships its evidence: the spec it was refused for,
        the stage logs, and the diagnostics that name the interpreter."""
        job_dir = Path(self.settings.job_dir(report.id))
        evidence = [
            (work / "pattern" / "pattern.json", "pattern.json", "doc",
             "the specification PatternMaker produced"),
            (work / "pattern" / "pattern_specification.json", "pattern_specification.json",
             "doc", "the model's own specification file"),
            (job_dir / "stage1.log", "stage1.log", "doc", "stage 1 output"),
            (job_dir / "stage2.log", "stage2.log", "doc", "stage 2 output"),
        ]
        for src, name, kind, label in evidence:
            diagnostics.attach_file(report, src, job_dir, name=name, kind=kind, label=label)
        diagnostics.attach(report, diagnostics.write(job_dir, report.debug, report))

    # ------------------------------------------------------------------
    def _push(self, report: JobReport) -> None:
        if self.on_update:
            self.on_update(report.model_copy(deep=True))
