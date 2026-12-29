"""The three components, run in order, with a file contract between each pair.

    stage 1  selector   brief/photo  -> spec.json        (pattern.selector)
    stage 2  drafter    spec+body    -> panels.json      (pattern.drafter)
                                     -> stitch_pairs.json
                                     -> qa_report.json
    stage 3  cad        panels.json  -> panels_raw.svg   (pattern.cad)
                                     -> preview.png, pattern_aama.dxf,
                                        pattern_1to1.pdf, measurements_chart.*,
                                        cut_report.json
    manifest.json records the stages, their durations and their artifacts.

Any stage can be run alone (``fitme select``, ``fitme drafter``, ``fitme cad``), which
is the point of the split: the model can be swapped without touching geometry, the
geometry can be re-run without a model, and the CAD files can be re-exported from a
job directory that was drafted last week.

Deliberately file-based: a job directory is the only contract between the stages and
anything downstream. Every stage records itself in an ``OpLog`` so the UI can show a
real timeline instead of a fake progress bar.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import cad
from .cad.checks import write_cut_report
from .contracts import PanelsArtifact, SpecArtifact
from .contracts.spec import GarmentSpec
from .drafter import blocks as drafter
from .drafter.blocks import Draft
from .drafter.contracts_io import read_panels, stitch_pairs_payload, write_panels
from .drafter.measure import Body
from .drafter.measure import body as load_body
from .drafter.qa import QAReport, run_qa, summary_line
from .ops import OpLog
from .selector import extract_spec, get_backend

STAGES = {
    "selector": "1 · selector — brief/photo -> spec.json (Qwen2.5-VL or the offline parser)",
    "drafter": "2 · drafter — spec + body -> matched panels + stitch_pairs.json",
    "cad": "3 · cad — allowances, notches, grainlines -> DXF / PDF / SVG",
}


@dataclass
class StageReport:
    key: str
    name: str
    duration_ms: float
    artifacts: list[str] = field(default_factory=list)
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "duration_ms": round(self.duration_ms, 2),
            "artifacts": self.artifacts,
            "detail": self.detail,
        }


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
    stages: list[StageReport] = field(default_factory=list)

    @property
    def cut_checks(self) -> list:
        return cad.verify_draft(self.draft)


def new_job_id(spec_id: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{spec_id}-{uuid.uuid4().hex[:6]}"


def _fingerprint(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:  # pragma: no cover - file vanished
        return ""


# --------------------------------------------------------------------------- #
# stage 1 · selector
# --------------------------------------------------------------------------- #


def select(
    brief: str,
    out_dir: Path | str,
    *,
    image_b64: str | None = None,
    avatar: str | None = None,
    spec_id: str | None = None,
    backend=None,  # noqa: ANN001 - pattern.selector.Backend
    ops: OpLog | None = None,
) -> tuple[GarmentSpec, dict]:
    """Brief (and optional photo) -> ``spec.json`` + ``spec.provenance.json``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ops = ops if ops is not None else OpLog()
    with ops.step("select spec", stage="selector") as op:
        result = extract_spec(brief, image_b64=image_b64, avatar=avatar, spec_id=spec_id, backend=backend)
        op.detail = f"{result.source} · {result.model} · {result.attempts} attempt(s)"
        payload = result.as_dict()
    with ops.step("write spec.json", stage="selector") as op:
        (out / "spec.json").write_text(result.spec.model_dump_json(indent=2), encoding="utf-8")
        artifact = SpecArtifact(
            spec=result.spec.model_dump(),
            source=payload["source"],
            backend=payload["backend"],
            model=payload["model"],
            attempts=payload["attempts"],
            repaired=payload["repaired"],
            latency_ms=payload["latency_ms"],
            notes=payload["notes"],
            errors=payload["errors"],
            warnings=result.spec.compatibility_warnings(),
        )
        (out / "spec.provenance.json").write_text(json.dumps(artifact.to_json(), indent=2), encoding="utf-8")
        op.detail = f"{result.spec.id} · {result.spec.name}"
    return result.spec, payload


# --------------------------------------------------------------------------- #
# stage 2 · drafter
# --------------------------------------------------------------------------- #


def draft_stage(
    spec: GarmentSpec,
    out_dir: Path | str,
    *,
    avatar: Body | None = None,
    ops: OpLog | None = None,
    write_spec: bool = False,
    provenance: dict | None = None,
) -> tuple[Draft, QAReport]:
    """``spec.json`` + body -> ``panels.json``, ``stitch_pairs.json``, ``qa_report.json``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ops = ops if ops is not None else OpLog()

    with ops.step("validate spec", stage="selector") as op:
        body = avatar or load_body(spec.avatar)
        op.detail = f"{spec.id} {spec.name} | {body.label} | ease {spec.ease_cm:.1f} cm"

    if write_spec:  # the 1 -> 2 boundary, recorded where it happens
        with ops.step("write spec.json", stage="selector") as op:
            (out / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
            if provenance:
                (out / "spec.provenance.json").write_text(
                    json.dumps(SpecArtifact(spec=spec.model_dump(), **provenance).to_json(), indent=2),
                    encoding="utf-8",
                )
            op.detail = "selector fields + design block"

    with ops.step("draft blocks", stage="drafter") as op:
        draft = drafter.draft(spec, body)
        op.detail = (
            f"{len(draft.panels)} panels, "
            f"{len(draft.pairs)} seam pairs, "
            f"{sum(len(p.edges) for p in draft.panels)} edges"
        )

    with ops.step("seam + shape QA", stage="drafter") as op:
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

    with ops.step("write panels.json", stage="drafter") as op:
        paths = write_panels(draft, out)
        op.detail = f"{len(draft.panels)} net panels, {len(draft.pairs)} seam contracts"

    with ops.step("write QA report", stage="drafter") as op:
        (out / "qa_report.json").write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        op.detail = f"{len(report.seams)} seams, {len(report.panels)} panels"
    del paths
    return draft, report


# --------------------------------------------------------------------------- #
# stage 3 · cad
# --------------------------------------------------------------------------- #


def cad_stage(
    draft: Draft,
    out_dir: Path | str,
    *,
    report: QAReport | None = None,
    pdf: bool = True,
    ops: OpLog | None = None,
) -> dict[str, str]:
    """Net panels -> cut panels -> SVG, PNG, AAMA DXF, 1:1 PDF, chart, cut report."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ops = ops if ops is not None else OpLog()
    files: dict[str, str] = {}

    with ops.step("apply allowances + markings", stage="cad") as op:
        checks = cad.verify_draft(draft)
        notches = sum(len(p.notch_specs) for p in draft.panels)
        widths = [p.sa_of(t) for p in draft.panels for t in set(p.tags)] or [0.0]
        op.detail = (
            f"{len(draft.panels)} cut pieces, {notches} notches, "
            f"allowance {min(widths):.0f}-{max(widths):.0f} mm"
        )
        if any(c.verdict == "FAIL" for c in checks):
            op.status = "ERROR"
            op.level = "ERROR"

    with ops.step("export SVG", stage="cad") as op:
        files["svg"] = str(cad.write_svg(draft, out / "panels_raw.svg"))
        op.detail = f"{(out / 'panels_raw.svg').stat().st_size // 1024} KB"

    with ops.step("export PNG preview", stage="cad") as op:
        files["png"] = str(cad.write_png(draft, out / "preview.png"))
        op.detail = "raster of the sheet"

    with ops.step("export AAMA DXF", stage="cad") as op:
        files["dxf"] = str(cad.write_dxf(draft, out / "pattern_aama.dxf"))
        op.detail = f"R12, {len(draft.panels)} blocks, mm"

    if pdf:
        with ops.step("export 1:1 PDF", stage="cad") as op:
            files["pdf"] = str(cad.write_pdf(draft, out / "pattern_1to1.pdf"))
            place = cad.layout(draft)
            op.detail = f"{len(cad.tiles(place.width, place.height))} A4 tiles plus calibration square"

    with ops.step("measurement chart", stage="cad") as op:
        chart = cad.measurements(draft, report)
        (out / "measurements_chart.json").write_text(json.dumps(chart, indent=2), encoding="utf-8")
        files["chart_json"] = str(out / "measurements_chart.json")
        files["chart_csv"] = str(cad.write_chart_csv(chart, out / "measurements_chart.csv"))
        op.detail = f"{len(chart['panels'])} panels measured"

    with ops.step("write cut report", stage="cad") as op:
        files["cut"] = str(write_cut_report(draft, out / "cut_report.json"))
        bad = [c.panel for c in checks if c.verdict == "FAIL"]
        op.detail = "all cut shapes valid" if not bad else f"failed: {', '.join(bad)}"
        if bad:
            op.status = "ERROR"
            op.level = "ERROR"

    return files


def cad_from_panels(panels_path: Path | str, out_dir: Path | str, pdf: bool = True) -> dict[str, str]:
    """Stage 3 alone: re-export a finished job from its ``panels.json``."""
    draft = read_panels(panels_path)
    out = Path(out_dir)
    ops = OpLog()
    with ops.step("read panels.json", stage="cad") as op:
        op.detail = f"{len(draft.panels)} panels, {len(draft.pairs)} seam pairs"
    files = cad_stage(draft, out, report=run_qa(draft), pdf=pdf, ops=ops)
    (out / "ops.cad.json").write_text(json.dumps(ops.as_dict(), indent=2), encoding="utf-8")
    return files


# --------------------------------------------------------------------------- #
# all three
# --------------------------------------------------------------------------- #


def stitch_pairs(draft: Draft, report: QAReport | None = None) -> list[dict]:
    """The seam rows, as ``stitch_pairs.json`` carries them."""
    del report
    return stitch_pairs_payload(draft)["pairs"]


def run(
    spec: GarmentSpec,
    out_dir: Path | str,
    avatar: Body | None = None,
    pdf: bool = True,
    job_id: str | None = None,
    ops: OpLog | None = None,
    *,
    provenance: dict | None = None,
) -> JobResult:
    """Stages 1 (if provenance given) / 2 / 3 on one spec, writing the full artifact set."""
    out = Path(out_dir)
    created = time.time()
    job = job_id or new_job_id(spec.id)
    ops = ops if ops is not None else OpLog(job)
    ops.job_id = job
    out.mkdir(parents=True, exist_ok=True)
    stages: list[StageReport] = []

    # ---- stage 1: the spec is in hand; it still gets its file + provenance ----
    t1 = time.perf_counter()
    files: dict[str, str] = {"spec": str(out / "spec.json")}

    # ---- stage 2: drafter ----
    t0 = time.perf_counter()
    draft, report = draft_stage(spec, out, avatar=avatar, ops=ops, write_spec=True, provenance=provenance)
    stages.insert(
        0,
        StageReport(
            "selector",
            STAGES["selector"],
            (time.perf_counter() - t1) * 1000.0,
            ["spec.json"] + (["spec.provenance.json"] if provenance else []),
            spec.name,
        ),
    )
    stages.append(
        StageReport(
            "drafter",
            STAGES["drafter"],
            (time.perf_counter() - t0) * 1000.0,
            ["panels.json", "stitch_pairs.json", "qa_report.json"],
            summary_line(report),
        )
    )
    files.update({"panels": str(out / "panels.json"), "pairs": str(out / "stitch_pairs.json")})
    files["qa"] = str(out / "qa_report.json")

    # ---- stage 3: cad ----
    t0 = time.perf_counter()
    files.update(cad_stage(draft, out, report=report, pdf=pdf, ops=ops))
    stages.append(
        StageReport(
            "cad",
            STAGES["cad"],
            (time.perf_counter() - t0) * 1000.0,
            [Path(v).name for k, v in files.items() if k in {"svg", "png", "dxf", "pdf", "cut"}],
            "cut report " + ("pass" if report.passed else "see failures"),
        )
    )

    with ops.step("finalise job", stage="job") as op:
        names = sorted(p.name for p in out.iterdir() if p.is_file())
        (out / "manifest.json").write_text(
            json.dumps(
                {
                    "job_id": job,
                    "spec_id": spec.id,
                    "garment": spec.name,
                    "avatar": draft.body.key,
                    "created_at": created,
                    "passed": report.passed,
                    "counts": report.counts(),
                    "total_ms": ops.total_ms,
                    "stages": [s.as_dict() for s in stages],
                    "artifacts": {name: _fingerprint(out / name) for name in names},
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
        stages=stages,
    )


def run_brief(
    brief: str,
    out_dir: Path | str,
    *,
    image_b64: str | None = None,
    avatar: str | None = None,
    pdf: bool = True,
    backend=None,  # noqa: ANN001
) -> JobResult:
    """All three stages, starting from a sentence: the CLI's ``--brief`` path."""
    ops = OpLog()
    t0 = time.perf_counter()
    spec, payload = select(brief, out_dir, image_b64=image_b64, avatar=avatar, backend=backend, ops=ops)
    provenance = {
        "source": payload["source"],
        "backend": payload["backend"],
        "model": payload["model"],
        "attempts": payload["attempts"],
        "repaired": payload["repaired"],
        "latency_ms": payload["latency_ms"],
        "notes": payload["notes"],
        "errors": payload["errors"],
        "warnings": spec.compatibility_warnings(),
    }
    result = run(spec, out_dir, pdf=pdf, ops=ops, provenance=provenance)
    result.stages[0].duration_ms += (time.perf_counter() - t0) * 1000.0
    result.stages[0].detail = f"{payload['source']} · {payload['model']}"
    result.files["provenance"] = str(Path(out_dir) / "spec.provenance.json")
    return result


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
        "stages": manifest.get("stages", []),
        "chart": read("measurements_chart.json"),
        "qa": read("qa_report.json"),
        "pairs": read("stitch_pairs.json"),
        # the geometry itself stays on disk: the UI does not need 200 KB of edges to
        # draw a pattern, and the file is downloadable through /files/<job>/panels.json
        "panels_meta": {
            "panels": len(payload["panels"]),
            "edges": sum(len(p["edges"]) for p in payload["panels"]),
        }
        if (payload := read("panels.json") if (d / "panels.json").exists() else None)
        else None,
        "cut": read("cut_report.json") if (d / "cut_report.json").exists() else None,
        "ops": read("ops.json") if (d / "ops.json").exists() else {"ops": []},
        "files": sorted(p.name for p in d.iterdir() if p.is_file()),
    }
    return data


def describe_stages() -> dict:
    """The component map, for the CLI and the studio."""
    return {
        "stages": [
            {
                "key": "selector",
                "order": 1,
                "module": "pattern.selector",
                "in": "brief text, optional photo",
                "out": "spec.json (+ spec.provenance.json)",
                "skip_cost": "every design parameter has to be typed by hand",
                "model": get_backend().info.backend,
            },
            {
                "key": "drafter",
                "order": 2,
                "module": "pattern.drafter",
                "in": "spec.json + body measurements",
                "out": "panels.json, stitch_pairs.json, qa_report.json",
                "skip_cost": "no panels, and no proof that paired seam lengths match",
            },
            {
                "key": "cad",
                "order": 3,
                "module": "pattern.cad",
                "in": "panels.json",
                "out": "SVG, PNG, AAMA DXF, 1:1 PDF, cut_report.json, measurement chart",
                "skip_cost": "raw outlines: no allowance, no notches, no grainline - cannot be cut",
            },
        ],
        "artifacts": PanelsArtifact(spec={}, avatar="", panels=[], pairs=[]).to_json()["artifact"],
    }


__all__ = [
    "STAGES",
    "JobResult",
    "StageReport",
    "cad_from_panels",
    "cad_stage",
    "describe_stages",
    "draft_stage",
    "load_job",
    "new_job_id",
    "run",
    "run_brief",
    "select",
    "stitch_pairs",
]
