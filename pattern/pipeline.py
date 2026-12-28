"""Run one spec end to end and write the artifact set.

Deliberately file-based: a job directory is the only contract between the drafting
engine and anything downstream. Every stage records itself in an ``OpLog`` so the UI
can show a real timeline instead of a fake progress bar.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import exporters
from .blocks import Draft
from .blocks import draft as draft_blocks
from .measure import Body
from .measure import body as load_body
from .ops import OpLog
from .qa import QAReport, run_qa, summary_line
from .spec import GarmentSpec


@dataclass
class JobResult:
    out_dir: Path
    job_id: str
    draft: Draft
    report: QAReport
    ops: OpLog
    files: dict[str, str]
    summary: str
    created_at: float


def new_job_id(spec_id: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{spec_id}-{uuid.uuid4().hex[:6]}"


def stitch_pairs(draft: Draft, report: QAReport) -> list[dict]:
    panels = draft.by_name()
    verdicts = {s.label: s for s in report.seams}
    out = []
    for pair in draft.pairs:
        check = verdicts.get(pair.label)
        out.append(
            {
                "label": pair.label,
                "a": [
                    {
                        "panel": r.panel,
                        "tags": r.tags,
                        "count": r.count,
                        "length_mm": round(panels[r.panel].length_of(r.tags), 4),
                    }
                    for r in pair.a
                ],
                "b": [
                    {
                        "panel": r.panel,
                        "tags": r.tags,
                        "count": r.count,
                        "length_mm": round(panels[r.panel].length_of(r.tags), 4),
                    }
                    for r in pair.b
                ],
                "ease_mm": round(pair.ease, 4),
                "net_mm": round(check.net_mm, 6) if check else None,
                "verdict": check.verdict if check else "UNKNOWN",
            }
        )
    return out


def run(
    spec: GarmentSpec,
    out_dir: Path | str,
    avatar: Body | None = None,
    pdf: bool = True,
    job_id: str | None = None,
    ops: OpLog | None = None,
) -> JobResult:
    out = Path(out_dir)
    created = time.time()
    job = job_id or new_job_id(spec.id)
    # an external log lets a caller watch the timeline while the job is still running
    ops = ops if ops is not None else OpLog(job)
    ops.job_id = job
    out.mkdir(parents=True, exist_ok=True)

    with ops.step("validate spec") as op:
        body = avatar or load_body(spec.avatar)
        op.detail = f"{spec.id} {spec.name} | {body.label} | ease {spec.ease_cm:.1f} cm"

    with ops.step("draft blocks") as op:
        draft = draft_blocks(spec, body)
        op.detail = (
            f"{len(draft.panels)} panels, "
            f"{len(draft.pairs)} seam pairs, "
            f"{sum(len(p.edges) for p in draft.panels)} edges"
        )

    with ops.step("seam + shape QA") as op:
        report = run_qa(draft)
        counts = report.counts()
        op.detail = summary_line(report)
        if not report.passed:
            op.status = "ERROR"
            op.level = "ERROR"
        elif counts["seams_warn"]:
            op.status = "WARN"
            op.level = "WARN"
    for warning in report.warnings:
        ops.warn("qa warning", warning)

    files: dict[str, str] = {}

    with ops.step("write spec.json") as op:
        (out / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        files["spec"] = str(out / "spec.json")
        op.detail = "selector fields + design block"

    with ops.step("export SVG") as op:
        files["svg"] = str(exporters.write_svg(draft, out / "panels_raw.svg"))
        op.detail = f"{out.joinpath('panels_raw.svg').stat().st_size // 1024} KB"

    with ops.step("export PNG preview") as op:
        files["png"] = str(exporters.write_png(draft, out / "preview.png"))
        op.detail = "raster of the sheet"

    with ops.step("export AAMA DXF") as op:
        files["dxf"] = str(exporters.write_dxf(draft, out / "pattern_aama.dxf"))
        op.detail = f"R12, {len(draft.panels)} blocks, mm"

    if pdf:
        with ops.step("export 1:1 PDF") as op:
            files["pdf"] = str(exporters.write_pdf(draft, out / "pattern_1to1.pdf"))
            place = exporters.layout(draft)
            from .exporters import tiles

            op.detail = f"{len(tiles(place.width, place.height))} A4 tiles plus calibration square"

    with ops.step("measurement chart") as op:
        chart = exporters.measurements(draft, report)
        (out / "measurements_chart.json").write_text(json.dumps(chart, indent=2), encoding="utf-8")
        files["chart_json"] = str(out / "measurements_chart.json")
        files["chart_csv"] = str(exporters.write_chart_csv(chart, out / "measurements_chart.csv"))
        op.detail = f"{len(chart['panels'])} panels measured"

    with ops.step("write QA + seam contract") as op:
        (out / "qa_report.json").write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        files["qa"] = str(out / "qa_report.json")
        (out / "stitch_pairs.json").write_text(
            json.dumps({"job": job, "spec_id": spec.id, "pairs": stitch_pairs(draft, report)}, indent=2),
            encoding="utf-8",
        )
        files["pairs"] = str(out / "stitch_pairs.json")
        op.detail = f"{len(report.seams)} seams, {len(report.panels)} panels"

    with ops.step("finalise job") as op:
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "job_id": job,
                    "spec_id": spec.id,
                    "garment": spec.name,
                    "avatar": body.key,
                    "created_at": created,
                    "passed": report.passed,
                    "counts": report.counts(),
                    "total_ms": ops.total_ms,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (out / "ops.json").write_text(json.dumps(ops.as_dict(), indent=2), encoding="utf-8")
        files["ops"] = str(out / "ops.json")
        files["manifest"] = str(out / "manifest.json")
        op.detail = ops.summary()

    return JobResult(
        out_dir=out,
        job_id=job,
        draft=draft,
        report=report,
        ops=ops,
        files=files,
        summary=summary_line(report),
        created_at=created,
    )


def load_job(job_dir: Path | str) -> dict:
    """Read a finished job back from disk (the file contract, nothing else)."""
    d = Path(job_dir)
    read = lambda name: json.loads((d / name).read_text(encoding="utf-8"))  # noqa: E731
    manifest = read("manifest.json")
    data = {
        "job_id": manifest["job_id"],
        "spec_id": manifest["spec_id"],
        "garment": manifest["garment"],
        "avatar": manifest["avatar"],
        "created_at": manifest["created_at"],
        "passed": manifest["passed"],
        "counts": manifest["counts"],
        "total_ms": manifest["total_ms"],
        "chart": read("measurements_chart.json"),
        "qa": read("qa_report.json"),
        "pairs": read("stitch_pairs.json"),
        "ops": read("ops.json") if (d / "ops.json").exists() else {"ops": []},
        "files": sorted(p.name for p in d.iterdir() if p.is_file()),
    }
    return data


__all__ = ["run", "load_job", "JobResult", "stitch_pairs", "new_job_id"]
