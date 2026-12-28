"""Stage 2: ``spec.json`` -> ``panels_raw.svg`` + ``stitch_pairs.json``.

Routing (fixed by the LLD):

=============== ========================================= ====================
input           primary                                    fallback here
=============== ========================================= ====================
text / sketch   Design2GarmentCode + GarmentCode           procedural block
photo           Sewformer                                  procedural block
3D scan         NeuralTailor                               procedural block
variation       GarmentDiffusion / SewingLDM               procedural block
=============== ========================================= ====================

The ML backends are *adapters*: they run as an external command in their own
environment (see ``config/envs.toml``) and must write the two contract files.
They are never imported. If a backend is not configured, or produces geometry
that fails the contract, this stage falls back to the procedural generator and
records exactly what happened in ``qa/panels_report.json``.

Output is outline-only and **not factory-ready**: no seam allowance, no notches,
no grainline. That is Stage 3's job, and Stage 3 is where the QA gate lives.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pipeline.cad import blocks
from pipeline.cad.svg import Pattern, SvgError
from pipeline.envs import load_config
from pipeline.schema import GarmentSpec, StitchGraph, StitchPair
from pipeline.workspace import Workspace

ROUTING: dict[str, tuple[str, str]] = {
    "text": ("garmentcode", "procedural"),
    "sketch": ("garmentcode", "procedural"),
    "photo": ("sewformer", "procedural"),
    "scan": ("neuraltailor", "procedural"),
}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    ws = Workspace(Path(args.workspace))
    try:
        run(ws, args)
    except (FileNotFoundError, RuntimeError, ValueError, SvgError) as exc:
        print(f"stage2: {exc}", file=sys.stderr)
        return 2
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.stage2_panels",
        description="Stage 2: spec.json -> panels_raw.svg + stitch_pairs.json",
    )
    parser.add_argument("--workspace", required=True)
    parser.add_argument(
        "--backend",
        default="auto",
        choices=["auto", "procedural", "garmentcode", "sewformer", "neuraltailor"],
    )
    parser.add_argument("--mode", default="text", choices=["text", "sketch", "photo", "scan"])
    parser.add_argument("--config", default="config/envs.toml")
    parser.add_argument("--no-fallback", action="store_true", help="fail instead of falling back")
    parser.add_argument("--json", action="store_true")
    return parser


def run(ws: Workspace, args: argparse.Namespace) -> dict:
    ws.require("spec", stage="panels")
    spec = GarmentSpec.from_json(ws.path("spec"))

    primary, fallback = ROUTING.get(args.mode, ROUTING["text"])
    requested = primary if args.backend == "auto" else args.backend
    warnings: list[str] = []
    backend_used = requested
    seams: list[dict] = []

    if requested != "procedural":
        try:
            seams = _run_adapter(ws, spec, requested, args.config)
        except _AdapterUnavailable as exc:
            if args.no_fallback:
                raise RuntimeError(f"{requested} unavailable and --no-fallback set: {exc}") from exc
            warnings.append(f"{requested} unavailable ({exc}); using the {fallback} backend")
            backend_used = fallback
        except _AdapterRejected as exc:
            if args.no_fallback:
                raise RuntimeError(f"{requested} output rejected and --no-fallback set: {exc}") from exc
            warnings.append(f"{requested} output rejected ({exc}); using the {fallback} backend")
            backend_used = fallback

    if backend_used == "procedural":
        block, block_seams = blocks.build_block(spec)
        block.write_svg(ws.path("panels_svg"))
        pairs = [
            StitchPair(
                edge_a=seam.edge_a,
                edge_b=seam.edge_b,
                stitch=spec.stitch_type,
                flip=False,
                ease_mm=round(seam.ease_mm, 3),
            )
            for seam in block_seams
        ]
        graph = StitchGraph(pairs=pairs, notes=f"procedural block, {len(pairs)} seams")
        graph.to_json(ws.path("stitch_pairs"))
        seams = [
            {
                "edge_a": seam.edge_a,
                "edge_b": seam.edge_b,
                "ease_mm": round(seam.ease_mm, 2),
                "note": seam.note,
            }
            for seam in block_seams
        ]
        warnings.extend(block.notes)
        family = block.meta.get("family")

    # ---- validate the contract files, whoever wrote them ----------------
    parsed = Pattern.load(ws.path("panels_svg"))
    graph = StitchGraph.from_json(ws.path("stitch_pairs"))
    known = {f"{pid}:{eid}" for pid, panel in parsed.panels.items() for eid in panel.edge_ids()}
    missing = sorted(graph.edges() - known)
    if missing:
        raise SvgError(f"stitch_pairs.json references edges missing from panels_raw.svg: {missing}")
    open_panels = [pid for pid, panel in parsed.panels.items() if not panel.closed]
    if open_panels:
        raise SvgError(f"panels are not closed outlines: {open_panels}")
    if not graph.pairs:
        raise SvgError("stitch_pairs.json contains no seams")

    warnings.extend(parsed.warnings)
    for warning in warnings:
        ws.warn(f"panels: {warning}")

    report = {
        "backend_requested": requested,
        "backend_used": backend_used,
        "mode": args.mode,
        "family": family,
        "contract": {
            "panels_raw_svg": str(ws.rel("panels_svg")),
            "stitch_pairs_json": str(ws.rel("stitch_pairs")),
            "units": "cm",
            "scale": "1:1",
        },
        "panels": {
            pid: {
                "edges": [
                    {"id": edge.edge_id, "name": _edge_name(parsed, pid, edge.edge_id)}
                    for edge in panel.edges
                ],
                "cut_count": panel.cut_count,
                "closed": panel.closed,
                "area_cm2": round(panel.area_cm2(), 2),
            }
            for pid, panel in parsed.panels.items()
        },
        "seams": seams or [
            {
                "edge_a": pair.edge_a,
                "edge_b": pair.edge_b,
                "ease_mm": pair.ease_mm,
                "note": "adapter",
            }
            for pair in graph.pairs
        ],
        "unpaired_edges": sorted(known - graph.edges()),
        "factory_ready": False,
        "factory_ready_reason": (
            "outlines only: seam allowance, notches and grainlines are Stage 3 output"
        ),
        "warnings": warnings,
    }
    _write_json(ws.path("panels_report"), report)
    print(
        f"stage2: {backend_used} -> {len(parsed.panels)} panels, "
        f"{len(graph.pairs)} seams, {len(known)} edges"
    )
    for warning in warnings:
        print(f"  warn: {warning}")
    if args.json:
        print(json.dumps(report, indent=2))
    return report


def _edge_name(pattern: Pattern, panel_id: str, edge_id: str) -> str:
    return f"{panel_id}:{edge_id}"


# ---------------------------------------------------------------------------
# ML backend adapters (subprocess only -- never imported)
# ---------------------------------------------------------------------------
class _AdapterUnavailable(RuntimeError):
    pass


class _AdapterRejected(RuntimeError):
    pass


def _run_adapter(
    ws: Workspace, spec: GarmentSpec, backend: str, config_path: str
) -> list[dict]:
    """Run an external model, then promote its two files into the job."""
    try:
        config = load_config(config_path)
    except FileNotFoundError as exc:
        raise _AdapterUnavailable(str(exc)) from exc

    command = config.backend_command(backend)
    if not command:
        raise _AdapterUnavailable(
            f"no command configured for '{backend}' (set [backends.{backend}].command "
            f"in {config_path})"
        )
    if shutil.which(command[0]) is None:
        raise _AdapterUnavailable(f"executable {command[0]!r} is not on PATH")

    with tempfile.TemporaryDirectory(prefix=f"fitme-{backend}-") as tmp:
        out_dir = Path(tmp)
        argv = [*command, "--spec", str(ws.path("spec")), "--out", str(out_dir)]
        completed = subprocess.run(argv, capture_output=True, text=True)
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout).strip()[:400]
            raise _AdapterUnavailable(f"{backend} exited {completed.returncode}: {detail}")

        svg = out_dir / "panels_raw.svg"
        stitches = out_dir / "stitch_pairs.json"
        if not svg.is_file() or not stitches.is_file():
            raise _AdapterRejected(
                f"{backend} must write panels_raw.svg and stitch_pairs.json into --out"
            )
        try:
            parsed = Pattern.load(svg)
            graph = StitchGraph.from_json(stitches)
        except (SvgError, ValueError) as exc:
            raise _AdapterRejected(f"{backend} output failed to parse: {exc}") from exc

        known = {f"{pid}:{eid}" for pid, panel in parsed.panels.items() for eid in panel.edge_ids()}
        missing = sorted(graph.edges() - known)
        if missing:
            raise _AdapterRejected(f"{backend} references unknown edges: {missing[:5]}")
        open_panels = [pid for pid, panel in parsed.panels.items() if not panel.closed]
        if open_panels:
            raise _AdapterRejected(f"{backend} produced open outlines: {open_panels}")

        shutil.copy2(svg, ws.path("panels_svg"))
        shutil.copy2(stitches, ws.path("stitch_pairs"))

    return [
        {
            "edge_a": pair.edge_a,
            "edge_b": pair.edge_b,
            "ease_mm": pair.ease_mm,
            "note": f"{backend} adapter",
        }
        for pair in graph.pairs
    ]


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
