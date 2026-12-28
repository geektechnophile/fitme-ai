"""Stage 3: ``panels_raw.svg`` + ``stitch_pairs.json`` -> CLO-standard CAD output.

Inputs (must exist):  spec.json, panels_raw.svg, stitch_pairs.json
Outputs:              pattern_aama.dxf, pattern_1to1.pdf, sim/garment_mesh.json,
                      sim/fabric.json, qa/seam_qa.json, qa/cad_report.json

Run standalone or via the orchestrator::

    python -m pipeline.stage3_cad --workspace workspace/<job_id>
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from pipeline.cad.dxf import DxfExportError, export_dxf, read_back_summary
from pipeline.cad.layout import shelf_pack
from pipeline.cad.mesh import build_garment_mesh, write_garment_mesh
from pipeline.cad.panels import build_panel_geometry
from pipeline.cad.pdf import export_pdf
from pipeline.cad.qa import check_pattern
from pipeline.cad.svg import Pattern, SvgError
from pipeline.physics import write_fabric
from pipeline.schema import GarmentSpec, StitchGraph
from pipeline.workspace import Workspace


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    ws = Workspace(Path(args.workspace))
    try:
        run(ws, args)
    except (FileNotFoundError, SvgError, DxfExportError, ValueError) as exc:
        print(f"stage3: {exc}", file=sys.stderr)
        return 2
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.stage3_cad",
        description="Stage 3: panels_raw.svg -> AAMA DXF + 1:1 PDF + sim mesh",
    )
    parser.add_argument("--workspace", required=True, help="job directory, e.g. workspace/<job_id>")
    parser.add_argument("--tolerance-mm", type=float, default=2.0, help="seam-length tolerance (default 2.0)")
    parser.add_argument("--seam-allowance-cm", type=float, default=None, help="override spec seam allowance")
    parser.add_argument("--paper", default="a4", help="a4 | a3 | letter | tabloid")
    parser.add_argument("--sheet-width-cm", type=float, default=120.0, help="DXF layout sheet width")
    parser.add_argument("--panel-gap-cm", type=float, default=4.0, help="gap between panels in the DXF layout")
    parser.add_argument("--overlap-cm", type=float, default=1.0, help="PDF tile overlap")
    parser.add_argument("--no-pdf", action="store_true", help="skip the 1:1 PDF (fast iteration)")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    return parser


def run(ws: Workspace, args: argparse.Namespace) -> dict:
    ws.require("spec", "panels_svg", "stitch_pairs", stage="cad")
    spec = GarmentSpec.from_json(ws.path("spec"))
    graph = StitchGraph.from_json(ws.path("stitch_pairs"))
    pattern = Pattern.load(ws.path("panels_svg"))

    # ---- QA gate -------------------------------------------------------
    report = check_pattern(pattern, graph, spec, tolerance_mm=args.tolerance_mm)
    report.to_json(ws.path("seam_qa"))

    # ---- plottable geometry -------------------------------------------
    sew_edges = graph.edges()
    geometries = build_panel_geometry(
        pattern,
        spec,
        seam_allowance_cm=args.seam_allowance_cm,
        sew_edges=sew_edges,
    )

    # ---- packed sheet layout for the DXF ------------------------------
    placement = shelf_pack(
        {pid: geo.bbox for pid, geo in geometries.items()},
        gap_cm=args.panel_gap_cm,
        sheet_width_cm=args.sheet_width_cm,
    )
    sheet_wh = placement["__sheet__"]
    laid_out = [
        geometries[pid].translated(*placement[pid]) for pid in geometries
    ]

    title = {
        "title": "FITME PATTERN",
        "job_id": ws.job_id,
        "spec_hash": spec.spec_hash(),
        "size": spec.size,
        "category": spec.category,
        "seam_allowance_cm": geometries[next(iter(geometries))].seam_allowance_cm
        if geometries
        else spec.seam_allowance_cm,
        "stitch_type": spec.stitch_type.value,
        "material_type": spec.material_type.value,
        "fabric_gsm": spec.fabric_gsm,
        "paper": args.paper,
        "overlap_cm": args.overlap_cm,
        "notes": "; ".join(
            [f"{len(pattern.panels)} panels", f"qa {'PASS' if report.passed else 'FAIL'}"]
        ),
    }

    dxf_summary = export_dxf(ws.path("pattern_dxf"), laid_out, title, sheet_cm=sheet_wh)

    pdf_summary = None
    if not args.no_pdf:
        pdf_summary = export_pdf(
            ws.path("pattern_pdf"),
            laid_out,
            title,
            paper=args.paper,
            overlap_cm=args.overlap_cm,
            seam_report=report.as_dict(),
            notes=list(pattern.warnings) + list(spec.warnings()),
        )

    # ---- sim bridge ----------------------------------------------------
    mesh_payload = build_garment_mesh(pattern, graph, spec)
    write_garment_mesh(mesh_payload, ws.path("garment_mesh"))
    write_fabric(spec, ws.path("fabric"))

    # ---- report --------------------------------------------------------
    cad_report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spec_hash": spec.spec_hash(),
        "seam_qa": {
            "passed": report.passed,
            "counts": report.counts,
            "headline": report.headline(),
        },
        "panels": {pid: geo.summary() for pid, geo in geometries.items()},
        "layout": {
            "sheet_cm": [round(sheet_wh[0], 2), round(sheet_wh[1], 2)],
            "placement": {pid: [round(v, 3) for v in placement[pid]] for pid in geometries},
            "panel_gap_cm": args.panel_gap_cm,
        },
        "dxf": {
            **dxf_summary.as_dict(),
            "read_back": _safe_read_back(ws.path("pattern_dxf")),
        },
        "pdf": pdf_summary.as_dict() if pdf_summary else None,
        "mesh": {
            "path": str(ws.path("garment_mesh")),
            "panels": len(mesh_payload["panels"]),
            "sews": len(mesh_payload["sews"]),
            "triangles": sum(len(p["faces"]) for p in mesh_payload["panels"]),
        },
        "warnings": sorted(
            {
                *report.warnings,
                *[w for geo in geometries.values() for w in geo.warnings],
                *pattern.warnings,
            }
        ),
        "fatal": report.failures,
    }
    _write_json(ws.path("cad_report"), cad_report)

    for warning in cad_report["warnings"]:
        ws.warn(f"cad: {warning}")
    for failure in report.failures:
        ws.warn(f"cad: seam check failed: {failure}")

    print(report.headline())
    print(
        f"stage3: {len(geometries)} panels -> {ws.path('pattern_dxf').name} "
        f"({dxf_summary.entities}), "
        f"{'pdf skipped' if pdf_summary is None else f'{pdf_summary.pages} PDF pages'}, "
        f"{cad_report['mesh']['triangles']} sim triangles"
    )
    if report.failures:
        print("stage3: seam failures (pattern still exported):", file=sys.stderr)
        for failure in report.failures:
            print(f"  - {failure}", file=sys.stderr)
    if args.json:
        print(json.dumps(cad_report, indent=2))
    return cad_report


def _safe_read_back(path: Path) -> dict:
    try:
        return read_back_summary(path)
    except Exception as exc:  # pragma: no cover - defensive
        return {"error": str(exc)}


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
