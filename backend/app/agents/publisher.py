"""Publisher agent — the manifest, the bundle, and the copyable log.

Everything a run produced lives in one job directory, addressed by URL. This
agent is the only place that decides what a run *delivers*: the pattern sheet,
the spec JSON it came from, the mesh in OBJ and GLB, the geometry image, the
turntable, the brief, and one text log that reproduces the whole run. Nothing is
kept after the fact — the bundle is the user's to download, and the directory is
the cache's business.
"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .. import diagnostics
from ..schemas import Artifact
from .base import Agent

KIND_BY_SUFFIX = {
    ".svg": "pattern", ".json": "doc", ".obj": "mesh", ".glb": "mesh",
    ".png": "geometry", ".txt": "doc", ".zip": "bundle",
}


class PublisherAgent(Agent):
    stage = "publish"
    label = "publisher"

    def run(self, *, job_dir: Path, brief: dict[str, Any], renders: dict[str, Any],
            mesh_path: Path, spec_path: Path, gim_path: Path | None,
            mesh_metrics: dict[str, Any], verdict: str, score: float,
            engine: Any = None, settings: Any = None) -> list[Artifact]:
        self.start("packing the deliverables")
        job_dir = Path(job_dir)
        artifacts_dir = job_dir / "artifacts"
        artifacts_dir.mkdir(parents=True, exist_ok=True)

        # (source, kind, label, published name). Names are normalised because
        # the model names its mesh after the sample (`rand_0001234.obj`); the
        # viewer asks for a stable set of files whatever the engine produced.
        deliverable: list[tuple[Path, str, str, str | None]] = []
        pattern_svg = Path(renders["pattern_svg"])
        deliverable.append((pattern_svg, "pattern", "pattern sheet", None))
        dxf_path = Path(pattern_svg).with_suffix(".dxf")
        try:
            from ..render import dxf as dxfmod

            dxf_path.write_text(dxfmod.dxf(self.report.spec or {},
                                           title=brief.get("garment", "pattern")))
            deliverable.append((dxf_path, "pattern", "cut file (DXF)", None))
        except (ValueError, KeyError) as exc:                      # pragma: no cover
            self.note(f"skipped DXF export · {exc}")
        deliverable.append((Path(spec_path), "doc", "specification", None))
        deliverable.append((Path(mesh_path), "mesh",
                            f"garment mesh · {Path(mesh_path).name}", "garment.obj"))
        frames = [Path(frame) for frame in renders.get("frames", [])]
        for index, frame in enumerate(frames):
            degrees = round(360 * index / max(1, len(frames)))
            deliverable.append((frame, "render",
                                f"view {index + 1}/{len(frames)} · {degrees}°", None))
        if gim_path and Path(gim_path).exists():
            deliverable.append((Path(gim_path), "geometry", "geometry image (UV)", None))

        # GLB next to the OBJ, so a 3D viewer has something to open
        glb = Path(mesh_path).with_suffix(".glb")
        try:
            from ..render import mesh as meshmod

            meshmod.write_glb(meshmod.load_obj(Path(mesh_path)), glb)
            deliverable.append((glb, "mesh", "mesh (glb)", "garment.glb"))
        except (ValueError, OSError) as exc:                       # pragma: no cover
            self.note(f"skipped GLB export · {exc}")

        brief_path = job_dir / "brief.json"
        brief_path.write_text(json.dumps(brief, indent=1))
        deliverable.append((brief_path, "doc", "brief", None))

        log_text = self._log_text(verdict=verdict, score=score,
                                  mesh_metrics=mesh_metrics, renders=renders)
        log_path = job_dir / "run.log"
        log_path.write_text(log_text)
        deliverable.append((log_path, "doc", "run log", None))

        # the diagnostics go with every successful run too: when a result looks
        # wrong later, the argv and the spec summary are already in the bundle
        debug = diagnostics.build(
            report=self.report, engine=engine, settings=settings,
            spec=self.report.spec, mesh_metrics=mesh_metrics,
            problems=(self.report.debug.get("pattern") or {}).get("problems"),
            notes=self.report.notes,
        )
        self.report.debug = debug
        paths = diagnostics.write(job_dir, debug, self.report)   # appends to run.log
        deliverable.append((paths["debug.txt"], "doc", "diagnostics (text)", None))
        deliverable.append((paths["debug.json"], "doc", "diagnostics (json)", None))

        copied: list[Artifact] = []
        for src, kind, label, published in deliverable:
            if not Path(src).exists():
                continue
            target = artifacts_dir / (published or Path(src).name)
            if Path(src).resolve() != target.resolve():
                target.write_bytes(Path(src).read_bytes())
            copied.append(Artifact(name=target.name, kind=kind,  # type: ignore[arg-type]
                                   bytes=target.stat().st_size,
                                   url=f"/api/jobs/{self.report.id}/files/{target.name}",
                                   label=label))

        bundle = artifacts_dir / "garment-studio.zip"
        self._bundle(artifacts_dir, bundle)
        copied.append(Artifact(name=bundle.name, kind="bundle", bytes=bundle.stat().st_size,
                               url=f"/api/jobs/{self.report.id}/files/{bundle.name}",
                               label="everything (.zip)"))

        self.report.artifacts = copied
        self.ok(f"{len(copied)} files · {sum(a.bytes for a in copied) / 1024:.0f} kB",
                files=len(copied))
        return copied

    # ------------------------------------------------------------------
    def _bundle(self, artifacts_dir: Path, bundle: Path) -> None:
        with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(artifacts_dir.iterdir()):
                if path.is_file() and path != bundle:
                    zf.write(path, arcname=path.name)

    def _log_text(self, *, verdict: str, score: float, mesh_metrics: dict[str, Any],
                  renders: dict[str, Any]) -> str:
        report = self.report
        brief = report.brief
        lines = [
            "FITME STUDIO · garment run",
            f"job      {report.id}",
            f"engine   {report.engine}",
            f"created  {datetime.fromtimestamp(report.created, timezone.utc):%Y-%m-%d %H:%M:%SZ}",
            "",
        ]
        if brief:
            lines += [
                f"garment  {brief.garment} · {brief.audience} · size {brief.size}",
                f"fabric   {brief.fabric} · {brief.colourway or 'natural'}",
                f"body     chest {brief.measurements.get('chest', 0):.0f} · "
                f"waist {brief.measurements.get('waist', 0):.0f} · "
                f"hip {brief.measurements.get('hip', 0):.0f} cm",
                f"prompt   {brief.prompt}",
                "",
            ]
        for event in report.stages:
            stamp = f"[{event.stage}:{event.status}]"
            lines.append(f"{stamp:<18} {event.message}")
        lines += ["", f"verdict  {verdict.upper()} · {score:.0f}/100",
                  f"mesh     {mesh_metrics.get('triangles', 0)} triangles · "
                  f"{mesh_metrics.get('height_cm', 0):.0f} cm tall · "
                  f"{'closed' if mesh_metrics.get('closed') else 'open shell'}",
                  f"frames   {len(renders.get('frames', []))} turntable views"]
        if report.notes:
            lines += ["", "notes"]
            lines += [f"  - {note}" for note in report.notes]
        lines += ["", "stages"]
        for entry in report.logs:
            lines.append(entry.rstrip())
        return "\n".join(lines) + "\n"


def iter_artifacts(paths: Iterable[Path]) -> list[str]:
    return [p.name for p in paths]
