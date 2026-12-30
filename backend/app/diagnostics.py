"""The run's own police report.

Every time a real run fails, the useful question is the same: what was executed,
in which interpreter, on which device, against which checkout, and what did the
model actually produce before it was refused. All of that is knowable at failure
time, and none of it is guessable afterwards from a UI message.

So it is collected here into one dict, rendered as text, and written next to the
job: `run.log` (the human story), `debug.txt` (the same, plus commands and
tails) and `debug.json` (the machine copy). The console's *copy log* button
hands back exactly this, which is what makes a screenshot-free bug report
possible.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .schemas import Artifact, JobReport

MAX_PANEL_ROWS = 40


def environment(engine: Any, settings: Any) -> dict[str, Any]:
    # prefer what the engine will actually use: the settings are what was asked
    # for, the engine is what happens (a passed-in root, a resolved device)
    root = getattr(engine, "root", None) or settings.swifttailor_root
    device = settings.device
    resolver = getattr(engine, "device_in_use", None)
    if callable(resolver):
        try:
            device = resolver()
        except Exception:                                          # pragma: no cover
            pass
    info: dict[str, Any] = {
        "studio_python": sys.version.split()[0],
        "platform": platform.platform(),
        "engine": getattr(engine, "name", "unknown"),
        "root": str(root),
        "device": device,
        "precision": getattr(engine, "precision", None) or settings.precision,
        "max_panels": settings.max_panels,
        "stage_timeout": settings.stage_timeout,
        "var_dir": str(settings.var_dir),
    }
    label = getattr(engine, "interpreter_label", None)
    if callable(label):
        info["interpreter"] = label()
    probe = getattr(engine, "probe_details", None)
    if probe:
        info["probe"] = dict(probe)
    blocker = getattr(engine, "blocker", None)
    if blocker:
        info["blocker"] = blocker
    gc_root = getattr(engine, "gc_root", "")
    if gc_root:
        info["garmentcode_root"] = gc_root
    return info


def spec_summary(spec: dict[str, Any] | None) -> dict[str, Any]:
    """Panel by panel, because "12 panels, over budget" is not actionable."""
    pattern = ((spec or {}).get("pattern") or {}) if isinstance(spec, dict) else {}
    panels = pattern.get("panels") or {}
    detail = []
    for name, panel in list(panels.items())[:MAX_PANEL_ROWS]:
        if not isinstance(panel, dict):
            detail.append({"panel": str(name), "shape": type(panel).__name__})
            continue
        verts, edges = panel.get("vertices"), panel.get("edges")
        detail.append({
            "panel": str(name),
            "label": panel.get("label", ""),
            "vertices": len(verts) if isinstance(verts, list) else f"<{type(verts).__name__}>",
            "edges": len(edges) if isinstance(edges, list) else f"<{type(edges).__name__}>",
        })
    return {
        "panels": len(panels),
        "stitches": len(pattern.get("stitches") or []),
        "properties": (spec or {}).get("properties") or {},
        "detail": detail,
    }


def build(*, report: JobReport, engine: Any, settings: Any,
          spec: dict[str, Any] | None = None,
          pattern_metrics: dict[str, Any] | None = None,
          mesh_metrics: dict[str, Any] | None = None,
          problems: list[str] | None = None,
          notes: list[str] | None = None) -> dict[str, Any]:
    debug: dict[str, Any] = dict(report.debug or {})
    debug["job"] = {
        "id": report.id,
        "status": report.status,
        "engine": report.engine,
        "request": report.request.model_dump(),
        "verdict": report.verdict,
        "score": report.score,
        "error": report.error,
        "seconds": report.seconds,
        "cache_hit": report.cache_hit,
        "created": datetime.fromtimestamp(report.created, timezone.utc)
        .strftime("%Y-%m-%d %H:%M:%SZ"),
    }
    debug["environment"] = environment(engine, settings)
    if report.brief:
        debug["brief"] = report.brief.model_dump()
    debug["stages"] = [
        {"stage": e.stage, "status": e.status, "message": e.message, "metrics": e.metrics}
        for e in report.stages
    ]
    if spec:
        debug["spec"] = spec_summary(spec)
    if pattern_metrics:
        debug["pattern_metrics"] = pattern_metrics
    if mesh_metrics:
        debug["mesh_metrics"] = mesh_metrics
    if problems:
        debug["problems"] = list(problems)
    if notes:
        debug["notes"] = list(notes)
    debug["artifacts"] = [a.name for a in report.artifacts]
    return debug


def _wrapped(label: str, value: Any, indent: str = "  ") -> list[str]:
    if value in (None, "", {}, []):
        return []
    return [f"{label} {value}"]


def render(debug: dict[str, Any], report: JobReport,
           logs: list[str] | None = None, *, include_logs: bool = True) -> str:
    """Text a person (or an issue tracker) can read top to bottom."""
    job = debug.get("job", {})
    env = debug.get("environment", {})
    lines = [
        "",
        "=" * 78,
        "DIAGNOSTICS · fitme studio",
        "=" * 78,
        f"job        {job.get('id', report.id)} · {job.get('status', report.status)}"
        f" · {job.get('seconds') if job.get('seconds') is not None else report.seconds} s"
        f"{' · cached' if job.get('cache_hit') else ''}",
    ]
    if job.get("error"):
        lines += ["error      " + str(job["error"])[:4000]]
    lines += [
        f"engine     {env.get('engine')} · device {env.get('device')}"
        f" · precision {env.get('precision')} · panels ceiling {env.get('max_panels')}",
        f"checkout   {env.get('root')}",
        f"python     {env.get('interpreter') or '(not configured)'}",
        f"studio     python {env.get('studio_python')} on {env.get('platform')}",
    ]
    probe = env.get("probe") or {}
    if probe:
        lines.append("probe      " + " · ".join(f"{k}={v}" for k, v in probe.items()))
    if env.get("blocker"):
        lines.append(f"blocker    {env['blocker']}")
    if env.get("garmentcode_root"):
        lines.append(f"gc-root    {env['garmentcode_root']}")

    brief = debug.get("brief") or {}
    if brief:
        lines += [
            "",
            "request",
            f"  garment  {brief.get('garment')} · {brief.get('audience')} · "
            f"size {brief.get('size')} · {brief.get('category')}",
            f"  fabric   {brief.get('fabric')} · {brief.get('colourway') or 'natural'}",
            f"  prompt   {brief.get('prompt')}",
        ]

    commands = debug.get("commands") or []
    if commands:
        lines += ["", "commands"]
        for entry in commands:
            argv = entry.get("argv") or []
            bits = [f"  {entry.get('agent', '?')} · attempt {entry.get('attempt', '?')}"]
            if entry.get("exit") is not None:
                bits.append(f"exit {entry['exit']}")
            if entry.get("seconds") is not None:
                bits.append(f"{entry['seconds']} s")
            if entry.get("note"):
                bits.append(str(entry["note"]))
            lines.append(" · ".join(bits))
            if entry.get("cwd"):
                lines.append("    cwd      " + str(entry["cwd"]))
            if entry.get("pythonpath"):
                lines.append("    PYTHONPATH " + str(entry["pythonpath"]))
            if argv:
                lines.append("    $ " + " ".join(str(a) for a in argv))
            for key in ("stdout_tail", "stderr_tail"):
                tail = entry.get(key)
                if tail:
                    lines.append(f"    {key}:")
                    lines += ["      " + row for row in str(tail).splitlines()[-25:]]
            spec = entry.get("spec")
            if spec:
                lines.append(f"    spec     {spec.get('panels')} panels · "
                             f"{spec.get('stitches')} stitches")
                for row in spec.get("detail", [])[:MAX_PANEL_ROWS]:
                    lines.append("      " + json.dumps(row))

    spec = debug.get("spec") or {}
    if spec:
        lines += ["", f"specification · {spec.get('panels')} panels"
                      f" · {spec.get('stitches')} stitches"]
        props = spec.get("properties") or {}
        if props:
            lines.append("  properties " + json.dumps(props))
        for row in spec.get("detail", [])[:MAX_PANEL_ROWS]:
            lines.append("  " + json.dumps(row))
    for key in ("pattern_metrics", "mesh_metrics"):
        value = debug.get(key)
        if value:
            lines.append(f"{key:<18} " + json.dumps(value))
    if debug.get("problems"):
        lines += ["", "problems the agents reported"]
        lines += [f"  - {p}" for p in debug["problems"]]
    if debug.get("notes"):
        lines += ["", "notes"]
        lines += [f"  - {n}" for n in debug["notes"]]

    lines += ["", "stage events"]
    for event in report.stages:
        lines.append(f"  [{event.stage}:{event.status}] {event.message}")
    if include_logs and (logs or report.logs):
        lines += ["", "stage output"]
        lines += [entry.rstrip() for entry in (logs or report.logs)]
    if debug.get("artifacts"):
        lines += ["", "artifacts  " + ", ".join(debug["artifacts"])]
    return "\n".join(lines).rstrip() + "\n"


def write(job_dir: Path, debug: dict[str, Any], report: JobReport) -> dict[str, Path]:
    """run.log / debug.txt / debug.json next to the job, all self-contained.

    On a successful run the publisher has already written its own `run.log`; the
    diagnostics are appended to it (minus the stage output, which is already
    there) so one file answers every question. On a failed run there is no
    publisher, so this writes the whole thing.
    """
    job_dir = Path(job_dir)
    job_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "run.log": job_dir / "run.log",
        "debug.txt": job_dir / "debug.txt",
        "debug.json": job_dir / "debug.json",
    }
    paths["debug.txt"].write_text(render(debug, report))
    paths["debug.json"].write_text(json.dumps(debug, indent=1, default=str))
    if paths["run.log"].exists():
        with paths["run.log"].open("a") as handle:
            handle.write(render(debug, report, include_logs=False))
    else:
        paths["run.log"].write_text(render(debug, report))
    return paths


def attach(report: JobReport, paths: dict[str, Path]) -> list[Artifact]:
    """Make the diagnostics downloadable through /files/ without the publisher."""
    artifacts_dir = Path(paths["debug.txt"]).parent / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    labels = {"run.log": "run log", "debug.txt": "diagnostics (text)",
              "debug.json": "diagnostics (json)"}
    made: list[Artifact] = []
    for name, src in paths.items():
        target = artifacts_dir / name
        if src.resolve() != target.resolve():
            target.write_bytes(Path(src).read_bytes())
        made.append(Artifact(name=name, kind="doc", bytes=target.stat().st_size,
                             url=f"/api/jobs/{report.id}/files/{name}",
                             label=labels.get(name, name)))
    existing = {a.name for a in report.artifacts}
    report.artifacts = report.artifacts + [a for a in made if a.name not in existing]
    return made


def attach_file(report: JobReport, src: Path, job_dir: Path, *, name: str,
                kind: str, label: str) -> Artifact | None:
    """Publish one file from a failed run (its spec, its stage log)."""
    src = Path(src)
    if not src.exists():
        return None
    artifacts_dir = Path(job_dir) / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    target = artifacts_dir / name
    if src.resolve() != target.resolve():
        target.write_bytes(src.read_bytes())
    artifact = Artifact(name=name, kind=kind, bytes=target.stat().st_size,
                        url=f"/api/jobs/{report.id}/files/{name}", label=label)
    if name not in {a.name for a in report.artifacts}:
        report.artifacts = report.artifacts + [artifact]
    return artifact
