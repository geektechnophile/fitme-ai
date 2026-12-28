"""Master orchestrator: run, resume and audit the pipeline.

    python -m pipeline.orchestrator run --input examples/prompt_shirt.txt --mode text
    python -m pipeline.orchestrator run --job workspace/<id> --steps cad --force
    python -m pipeline.orchestrator status --job workspace/<id>
    python -m pipeline.orchestrator validate --job workspace/<id>

Design rules enforced here:

1. A stage never receives data in memory -- only paths to files in the job dir.
2. A stage never starts unless its declared inputs exist, and never ends unless
   its declared outputs exist.
3. Every stage runs in the environment named in ``config/envs.toml``, launched
   as a subprocess, with its own log under ``logs/``.
4. Anything built on an academic/non-commercial model is recorded as such in
   ``meta/license_audit.json`` and warned about at run time.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from pipeline import __version__
from pipeline.envs import (
    ACADEMIC_LICENSES,
    EnvConfig,
    Runner,
    load_config,
    run_logged,
    which,
)
from pipeline.workspace import (
    STAGE_IO,
    STAGES,
    MissingArtifact,
    StageRecord,
    Workspace,
    elapsed,
)

__all__ = ["main", "run_pipeline", "STAGE_MODULES"]

#: Stage -> (python module, builder for the CLI arguments)
STAGE_MODULES: dict[str, str] = {
    "spec": "pipeline.stage1_spec",
    "panels": "pipeline.stage2_panels",
    "cad": "pipeline.stage3_cad",
    "avatar": "pipeline.blender.blender_pipeline",
    "motion": "pipeline.blender.blender_pipeline",
    "sim": "pipeline.blender.blender_pipeline",
    "render": "pipeline.blender.blender_pipeline",
    "flats": "pipeline.blender.blender_pipeline",
}

BLENDER_STAGES = {"avatar", "motion", "sim", "render", "flats"}


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "validate":
            return _cmd_validate(args)
        if args.command == "stages":
            return _cmd_stages(args)
    except MissingArtifact as exc:
        print(f"orchestrator: {exc}", file=sys.stderr)
        return 3
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"orchestrator: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fitme",
        description="Open-source garment generation pipeline (spec -> panels -> CAD -> 3D)",
    )
    parser.add_argument("--version", action="version", version=f"fitme {__version__}")
    sub = parser.add_subparsers(dest="command")

    run = sub.add_parser("run", help="create a job and execute stages")
    run.add_argument("--input", help="prompt.txt, image, or a directory of inputs")
    run.add_argument("--job", help="existing job directory to resume")
    run.add_argument("--job-id", help="explicit job id (folder name)")
    run.add_argument("--runs-dir", default="workspace", help="where job folders live")
    run.add_argument("--mode", default="text", choices=["text", "sketch", "photo", "scan"])
    run.add_argument(
        "--steps",
        default="spec,panels,cad",
        help=f"comma separated, or 'all' ({','.join(STAGES)}); default spec,panels,cad",
    )
    run.add_argument("--envs", default="config/envs.toml", help="environment config")
    run.add_argument("--local", action="store_true", help="force every stage into the local interpreter")
    run.add_argument("--force", action="store_true", help="re-run stages even if their outputs exist")
    run.add_argument("--dry-run", action="store_true", help="print commands, run nothing")
    run.add_argument("--paper", default="a4", help="paper for the 1:1 PDF")
    run.add_argument("--backend-spec", default=None, help="Stage 1 backend override")
    run.add_argument("--backend-panels", default=None, help="Stage 2 backend override")
    run.add_argument("--tolerance-mm", type=float, default=2.0, help="seam QA tolerance")

    status = sub.add_parser("status", help="show the manifest of a job")
    status.add_argument("--job", required=True)

    validate = sub.add_parser("validate", help="check a job's artifacts against the contract")
    validate.add_argument("--job", required=True)

    sub.add_parser("stages", help="list the stage graph")
    return parser


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
def _cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.envs)
    steps = _resolve_steps(args.steps)

    if args.job:
        ws = Workspace(Path(args.job))
        if not ws.root.is_dir():
            raise FileNotFoundError(f"job directory not found: {ws.root}")
    else:
        if not args.input:
            raise ValueError("--input is required when not resuming with --job")
        ws = Workspace.create(args.runs_dir, job_id=args.job_id, input_path=args.input)
        written = ws.stage_input(args.input, args.mode)
        if not written:
            raise ValueError(f"no usable input found at {args.input}")
        print(f"job: {ws.root}  (staged {', '.join(written)})")

    for warning in config.academic_warnings():
        print(f"  license: {warning}")
    _write_license_audit(ws, config, steps)

    failures = run_pipeline(
        ws,
        config,
        steps,
        mode=args.mode,
        force=args.force,
        dry_run=args.dry_run,
        local=args.local,
        paper=args.paper,
        backend_spec=args.backend_spec,
        backend_panels=args.backend_panels,
        tolerance_mm=args.tolerance_mm,
    )
    if failures:
        print(f"\n{len(failures)} stage(s) failed: {', '.join(failures)}", file=sys.stderr)
        return 1
    if not args.dry_run:
        print(f"\njob complete: {ws.root}")
        print(f"  manifest: {ws.rel('manifest')}")
    return 0


def run_pipeline(
    ws: Workspace,
    config: EnvConfig,
    steps: Sequence[str],
    mode: str = "text",
    force: bool = False,
    dry_run: bool = False,
    local: bool = False,
    paper: str = "a4",
    backend_spec: str | None = None,
    backend_panels: str | None = None,
    tolerance_mm: float = 2.0,
) -> list[str]:
    """Execute stages in dependency order; return the list of failed stage names."""
    failures: list[str] = []
    for stage in _ordered(steps):
        runner = _runner_for(stage, config, local)
        args = _stage_args(stage, ws, runner, mode, paper, backend_spec, backend_panels, tolerance_mm)
        module = STAGE_MODULES[stage]

        if not dry_run and not force and _outputs_present(ws, stage):
            print(f"[{stage}] cached ({', '.join(STAGE_IO[stage]['produces'])})")
            continue

        missing_inputs = [n for n in STAGE_IO[stage]["requires"] if not ws.has(n)]
        if missing_inputs and not dry_run:
            failures.append(stage)
            print(f"[{stage}] {MissingArtifact(missing_inputs, stage=stage)}", file=sys.stderr)
            continue
        if missing_inputs:
            # A dry run is a plan: print the command anyway, note what is missing.
            print(f"[{stage}] (upstream not built yet: {', '.join(missing_inputs)})")

        if stage in BLENDER_STAGES:
            command, binary_missing = _blender_command(runner, args)
            if binary_missing and not dry_run:
                failures.append(stage)
                print(
                    f"[{stage}] blender binary {runner.target or 'blender'!r} is not on PATH; "
                    "install Blender or set target in config/envs.toml",
                    file=sys.stderr,
                )
                break
            if binary_missing:
                print(f"[{stage}] (blender not on PATH; the command below is what would run)")
        else:
            command = runner.command(module, args)
        if dry_run:
            print(f"[{stage}] {' '.join(command)}")
            continue

        print(f"[{stage}] {runner.describe()} -> {module}")
        record = StageRecord(stage=stage, status="running", started_at=_now(), env=runner.describe(), command=command)
        ws.record(record)
        started = time.perf_counter()
        completed = run_logged(command, ws.log_path(stage), cwd=Path.cwd())
        record.duration_s = elapsed(started)
        record.finished_at = _now()

        if completed.returncode != 0:
            record.status = "failed"
            record.error = f"exit {completed.returncode}; see {ws.log_path(stage)}"
            ws.record(record)
            failures.append(stage)
            print(f"[{stage}] FAILED (exit {completed.returncode}); log: {ws.log_path(stage)}", file=sys.stderr)
            break

        missing = [n for n in STAGE_IO[stage]["produces"] if not ws.has(n)]
        if missing:
            record.status = "failed"
            record.error = f"stage exited 0 but did not produce: {', '.join(missing)}"
            ws.record(record)
            failures.append(stage)
            print(f"[{stage}] FAILED: missing outputs {missing}", file=sys.stderr)
            break

        record.status = "ok"
        record.artifacts = [str(ws.rel(n)) for n in STAGE_IO[stage]["produces"]]
        if stage == "spec":
            _verify_spec(ws)
        ws.record(record)
    return failures


def _stage_args(
    stage: str,
    ws: Workspace,
    runner: Runner,
    mode: str,
    paper: str,
    backend_spec: str | None,
    backend_panels: str | None,
    tolerance_mm: float,
) -> list[str]:
    common = ["--workspace", str(ws.root)]
    if stage == "spec":
        args = [*common, "--mode", mode]
        backend = backend_spec or runner.backend
        if backend:
            args += ["--backend", backend]
        if runner.model:
            args += ["--model", runner.model]
        return args
    if stage == "panels":
        args = [*common, "--mode", mode]
        backend = backend_panels or runner.backend
        if backend:
            args += ["--backend", backend]
        return args
    if stage == "cad":
        return [*common, "--paper", paper, "--tolerance-mm", str(tolerance_mm)]
    # Blender stages get an explicit stage selector.
    return [*common, "--stage", stage]


def _blender_command(runner: Runner, args: Sequence[str]) -> tuple[list[str], bool]:
    """Return the headless Blender command and whether the binary is missing."""
    binary = runner.target or "blender"
    missing = which(binary) is None
    command = [
        binary,
        "--background",
        "--python",
        "pipeline/blender/blender_pipeline.py",
        "--",
        *args,
    ]
    return command, missing


def _runner_for(stage: str, config: EnvConfig, local: bool) -> Runner:
    runner = config.runner(stage)
    if local:
        return Runner(stage=stage, kind="local", backend=runner.backend, model=runner.model, license=runner.license)
    return runner


def _resolve_steps(raw: str) -> list[str]:
    if raw.strip().lower() == "all":
        return list(STAGES)
    steps: list[str] = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if token not in STAGE_IO:
            raise ValueError(f"unknown stage {token!r}; choose from {', '.join(STAGES)}")
        steps.append(token)
    return steps


def _ordered(steps: Iterable[str]) -> list[str]:
    wanted = set(steps)
    # A stage implies its dependencies, so `--steps cad` alone still works.
    def expand(stage: str, seen: set[str]) -> None:
        if stage in seen:
            return
        for dep in _dependencies(stage):
            expand(dep, seen)
        seen.add(stage)

    seen: set[str] = set()
    for stage in STAGES:
        if stage in wanted:
            expand(stage, seen)
    return [stage for stage in STAGES if stage in seen]


def _dependencies(stage: str) -> list[str]:
    requires = set(STAGE_IO[stage]["requires"])
    deps: list[str] = []
    for other in STAGES:
        if other == stage:
            continue
        produced = set(STAGE_IO[other]["produces"])
        if produced & requires:
            deps.append(other)
    return deps


def _outputs_present(ws: Workspace, stage: str) -> bool:
    return all(ws.has(name) for name in STAGE_IO[stage]["produces"])


def _verify_spec(ws: Workspace) -> None:
    from pipeline.schema import GarmentSpec

    GarmentSpec.from_json(ws.path("spec"))


def _write_license_audit(ws: Workspace, config: EnvConfig, steps: Sequence[str]) -> None:
    path = ws.root / "meta" / "license_audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for stage in steps:
        runner = config.runner(stage)
        academic = runner.license.strip().lower() in ACADEMIC_LICENSES
        entries.append(
            {
                "stage": stage,
                "kind": runner.kind,
                "backend": runner.backend,
                "license": runner.license,
                "academic": academic,
            }
        )
    path.write_text(
        json.dumps(
            {
                "generated_at": _now(),
                "policy": "academic/non-commercial models are never required; the default path is 100% commercial-safe",
                "stages": entries,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# status / validate / stages
# ---------------------------------------------------------------------------
def _cmd_status(args: argparse.Namespace) -> int:
    ws = Workspace(Path(args.job))
    if not ws.root.is_dir():
        raise FileNotFoundError(f"job directory not found: {ws.root}")
    manifest = ws.manifest()
    print(f"job {manifest.get('job_id')}  ({ws.root})")
    print(f"created {manifest.get('created_at')}  updated {manifest.get('updated_at', '-')}")
    stages = manifest.get("stages", {})
    if not stages:
        print("  (no stages recorded)")
    for stage in STAGES:
        record = stages.get(stage)
        if not record:
            continue
        duration = record.get("duration_s")
        suffix = f" {duration:0.1f}s" if isinstance(duration, (int, float)) else ""
        print(f"  {stage:8s} {record['status']:8s} {record.get('env', '-'):18s}{suffix}")
        if record.get("error"):
            print(f"           error: {record['error']}")
    warnings = manifest.get("warnings", [])
    if warnings:
        print(f"  warnings ({len(warnings)}):")
        for warning in warnings[:20]:
            print(f"    - {warning}")
    print("  artifacts:")
    for name, rel in sorted(_artifact_names().items()):
        mark = "yes" if ws.has(name) else " - "
        print(f"    [{mark}] {rel}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    ws = Workspace(Path(args.job))
    if not ws.root.is_dir():
        raise FileNotFoundError(f"job directory not found: {ws.root}")
    problems: list[str] = []
    try:
        from pipeline.schema import GarmentSpec, StitchGraph

        if ws.has("spec"):
            GarmentSpec.from_json(ws.path("spec"))
            print("spec.json          valid")
        else:
            problems.append("spec.json missing")
        if ws.has("stitch_pairs"):
            graph = StitchGraph.from_json(ws.path("stitch_pairs"))
            print(f"stitch_pairs.json  valid ({len(graph.pairs)} seams)")
        if ws.has("panels_svg"):
            from pipeline.cad.svg import Pattern

            pattern = Pattern.load(ws.path("panels_svg"))
            print(f"panels_raw.svg     valid ({len(pattern.panels)} panels)")
        for name in ("pattern_dxf", "pattern_1to1" if False else "pattern_pdf", "garment_mesh", "fabric"):
            if ws.has(name):
                print(f"{ws.rel(name):18s} present ({ws.path(name).stat().st_size} bytes)")
    except Exception as exc:
        problems.append(str(exc))
    for problem in problems:
        print(f"INVALID: {problem}", file=sys.stderr)
    return 1 if problems else 0


def _cmd_stages(args: argparse.Namespace) -> int:
    for stage in STAGES:
        requires = ", ".join(STAGE_IO[stage]["requires"]) or "-"
        produces = ", ".join(STAGE_IO[stage]["produces"])
        print(f"{stage:8s} requires[{requires}] -> produces[{produces}]")
    return 0


def _artifact_names() -> dict[str, str]:
    from pipeline.workspace import ARTIFACTS

    return ARTIFACTS


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
