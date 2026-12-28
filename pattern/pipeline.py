"""Run one spec end to end and write the artifact set.

Deliberately file-based: a job directory is the only contract between the drafting
engine and anything downstream (a web UI, a cutting bureau, a future 3D stage).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import exporters
from .blocks import Draft
from .blocks import draft as draft_blocks
from .measure import Body
from .measure import body as load_body
from .qa import QAReport, run_qa, summary_line
from .spec import GarmentSpec


@dataclass
class JobResult:
    out_dir: Path
    draft: Draft
    report: QAReport
    files: dict[str, str]
    summary: str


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


def run(spec: GarmentSpec, out_dir: Path | str, avatar: Body | None = None, pdf: bool = True) -> JobResult:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    body = avatar or load_body(spec.avatar)

    draft = draft_blocks(spec, body)
    report = run_qa(draft)

    files: dict[str, str] = {}
    (out / "spec.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")
    files["spec"] = str(out / "spec.json")

    files["svg"] = str(exporters.write_svg(draft, out / "panels_raw.svg"))
    files["png"] = str(exporters.write_png(draft, out / "preview.png"))
    files["dxf"] = str(exporters.write_dxf(draft, out / "pattern_aama.dxf"))
    if pdf:
        files["pdf"] = str(exporters.write_pdf(draft, out / "pattern_1to1.pdf"))

    chart = exporters.measurements(draft, report)
    (out / "measurements_chart.json").write_text(json.dumps(chart, indent=2), encoding="utf-8")
    files["chart_json"] = str(out / "measurements_chart.json")
    files["chart_csv"] = str(exporters.write_chart_csv(chart, out / "measurements_chart.csv"))

    (out / "qa_report.json").write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    files["qa"] = str(out / "qa_report.json")

    (out / "stitch_pairs.json").write_text(
        json.dumps({"job": spec.id, "pairs": stitch_pairs(draft, report)}, indent=2), encoding="utf-8"
    )
    files["pairs"] = str(out / "stitch_pairs.json")

    return JobResult(out_dir=out, draft=draft, report=report, files=files, summary=summary_line(report))


__all__ = ["run", "JobResult", "stitch_pairs"]
