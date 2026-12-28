"""Stage 4/5 entry point, executed *inside* Blender.

    blender --background --python pipeline/blender/blender_pipeline.py -- \
        --workspace workspace/<job> --stage avatar|motion|sim|render|flats|all

Every sub-stage is also importable on its own, and the ``validate`` stage runs
without Blender at all (pure artifact-contract checking), which is what CI and
the orchestrator's dry runs use::

    python -m pipeline.blender.blender_pipeline --workspace workspace/<job> --stage validate

Artifacts written by this file:

=========================== ============================== ==================
stage                       artifact                       environment
=========================== ============================== ==================
avatar                      ``avatar.blend``               blender
motion                      ``walk_motion.bvh``            blender
sim                         ``garment_animated.glb``       blender
render                      ``renders/*.png``, ``tension_map.png``, ``walk.mp4``
flats                       ``flats.svg``                  blender
=========================== ============================== ==================
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow `--stage validate` to run under plain CPython (no bpy in the process).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pipeline.blender.common import Report, job_path, load_json, require_artifacts  # noqa: E402

STAGES = ("validate", "avatar", "motion", "sim", "render", "flats", "all")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    workspace = Path(args.workspace)
    if not workspace.is_dir():
        print(f"blender_pipeline: no such workspace: {workspace}", file=sys.stderr)
        return 2

    stages = list(STAGES[1:-1]) if args.stage == "all" else [args.stage]
    exit_code = 0
    for stage in stages:
        report = Report(stage=stage)
        print(f"[blender:{stage}]")
        try:
            _run_stage(stage, workspace, report, args)
        except Exception as exc:  # noqa: BLE001 - report, write the log, fail loudly
            report.warn(f"stage failed: {exc}")
            report.write(workspace)
            print(f"[blender:{stage}] FAILED: {exc}", file=sys.stderr)
            exit_code = 1
            break
        finally:
            if stage != "validate":
                report.write(workspace)
    return exit_code


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="blender_pipeline",
        description="Stage 4/5 inside Blender: avatar, motion, cloth sim, render, flats",
    )
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--stage", default="all", choices=STAGES)
    parser.add_argument("--sew-mode", default="auto", choices=["auto", "springs", "weld"])
    parser.add_argument("--samples", type=int, default=512, help="Cycles samples for stills")
    parser.add_argument("--device", default="GPU", choices=["GPU", "CPU"])
    parser.add_argument("--resolution-pct", type=int, default=60, help="video render resolution %")
    parser.add_argument("--fps", type=int, default=24)
    # Blender passes its own argv after `--`; use_unknown protects against extras.
    args, _unknown = parser.parse_known_args(argv)
    return args


def _run_stage(stage: str, workspace: Path, report: Report, args) -> None:
    spec = _spec(workspace)

    if stage == "validate":
        _validate(workspace, report)
        return

    from pipeline.blender import avatar, cloth, flats, motion, render, stitch_gn

    if stage == "avatar":
        require_artifacts(workspace, ("spec",), "avatar")
        avatar.build_avatar(spec, workspace, report)
        return

    if stage == "motion":
        require_artifacts(workspace, ("avatar",), "motion")
        motion.build_walk_motion(spec, workspace, report)
        return

    if stage == "sim":
        require_artifacts(workspace, ("avatar", "walk_motion", "garment_mesh", "fabric"), "sim")
        cloth.assemble_garment(workspace, spec, report, sew_mode=args.sew_mode)
        stitch_gn.add_stitch_geometry(workspace, report)
        cloth.bake_simulation(workspace, report)
        cloth.export_glb(workspace, report)
        return

    if stage == "render":
        require_artifacts(workspace, ("garment_glb",), "render")
        render.render_stills(workspace, report, samples=args.samples, device=args.device)
        render.render_tension_map(workspace, report)
        render.render_walk_video(workspace, report, fps=args.fps, resolution_pct=args.resolution_pct)
        return

    if stage == "flats":
        require_artifacts(workspace, ("spec", "garment_mesh"), "flats")
        flats.render_flats(workspace, spec, report)
        return

    raise ValueError(f"unknown stage {stage!r}")


def _spec(workspace: Path) -> dict:
    path = job_path(workspace, "spec")
    if not path.is_file():
        raise FileNotFoundError(f"missing spec.json in {workspace}")
    return load_json(path)


def _validate(workspace: Path, report: Report) -> None:
    """Artifact-contract check that needs neither Blender nor a model."""
    from pipeline.workspace import STAGE_IO, STAGES

    print(f"workspace: {workspace}")
    ok = True
    for stage in STAGES:
        if stage in {"avatar", "motion", "sim", "render", "flats"}:
            produced = [name for name in STAGE_IO[stage]["produces"] if job_path(workspace, name).exists()]
            status = ", ".join(produced) if produced else "(not run)"
            print(f"  {stage:8s} {status}")
    if job_path(workspace, "spec").is_file():
        spec = _spec(workspace)
        print(f"  spec     {spec['category']} size {spec['size']} {spec['material_type']}")
    else:
        ok = False
        report.warn("spec.json missing: nothing downstream can run")
    if job_path(workspace, "garment_mesh").is_file():
        mesh = load_json(job_path(workspace, "garment_mesh"))
        print(f"  mesh     {len(mesh['panels'])} panels, {len(mesh['sews'])} seams")
        if not mesh["sews"]:
            ok = False
            report.warn("garment_mesh.json has no seams: the cloth will not close")
    else:
        report.warn("sim/garment_mesh.json missing: run the cad stage first")
    try:
        import bpy  # noqa: F401

        print(f"  blender  available ({bpy.app.version_string})")
    except ImportError:
        print("  blender  not available in this interpreter (fine for --stage validate)")
    if not ok:
        raise RuntimeError("workspace does not satisfy the Blender stage contract")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
