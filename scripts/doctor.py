#!/usr/bin/env python3
"""Environment doctor: what can this machine actually run?

    python scripts/doctor.py            # human summary
    python scripts/doctor.py --json     # machine readable

Reports each pipeline stage as ``ready`` / ``degraded`` / ``missing`` with the
exact reason, so a failed run can be diagnosed before it happens rather than
half way through a 40-minute cloth bake.
"""

from __future__ import annotations

import argparse
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

PYTHON_DEPS = {
    "spec": ["pydantic"],
    "panels": ["pydantic"],
    "cad": ["pydantic", "shapely", "ezdxf", "reportlab"],
}

BINARIES = {
    "blender": ["avatar", "motion", "sim", "render", "flats"],
    "ffmpeg": ["render"],
    "inkscape": ["flats"],
    "conda": ["conda envs"],
}


def check_python(deps: list[str]) -> tuple[str, list[str]]:
    missing = []
    for name in deps:
        try:
            importlib.import_module(name)
        except ModuleNotFoundError:
            missing.append(name)
    return ("ready" if not missing else "missing"), missing


def check_binary(name: str) -> tuple[str, str | None]:
    path = shutil.which(name)
    if path is None:
        return "missing", None
    version = None
    try:
        completed = subprocess.run([name, "--version"], capture_output=True, text=True, timeout=10)
        version = (completed.stdout or completed.stderr).strip().splitlines()[0][:60]
    except (subprocess.SubprocessError, IndexError, OSError):
        pass
    return "ready", version


def env_inventory() -> list[dict]:
    """envs/*.yml: which stage each env serves, its licence, whether it exists."""
    rows: list[dict] = []
    env_dir = REPO_ROOT / "envs"
    if not env_dir.is_dir():
        return rows

    tool = next((name for name in ("conda", "mamba", "micromamba") if shutil.which(name)), None)
    existing: set[str] = set()
    if tool:
        try:
            completed = subprocess.run(
                [tool, "env", "list"], capture_output=True, text=True, timeout=20
            )
            for line in completed.stdout.splitlines():
                parts = line.split()
                if parts and not parts[0].startswith("#"):
                    existing.add(parts[0])
        except (subprocess.SubprocessError, OSError):
            pass

    for path in sorted(env_dir.glob("*.yml")):
        meta: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# fitme:"):
                key, _, value = line[len("# fitme:"):].partition("=")
                meta[key.strip()] = value.strip().split()[0] if value.strip() else ""
        rows.append(
            {
                "name": path.stem,
                "stage": meta.get("stage", "-"),
                "license": meta.get("license", "-"),
                "exists": path.stem in existing,
                "manager": tool,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the pipeline's runtime environment")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    report: dict[str, dict] = {"python": sys.version.split()[0], "stages": {}, "binaries": {}}

    for stage, deps in PYTHON_DEPS.items():
        status, missing = check_python(deps)
        report["stages"][stage] = {
            "status": status,
            "missing": missing,
            "hint": "pip install -e '.[cad]'" if missing else "",
        }

    for name in BINARIES:
        status, version = check_binary(name)
        report["binaries"][name] = {"status": status, "version": version, "stages": BINARIES[name]}

    blender_stages = ["avatar", "motion", "sim", "render", "flats"]
    blender_ok = report["binaries"]["blender"]["status"] == "ready"
    for stage in blender_stages:
        report["stages"][stage] = {
            "status": "ready" if blender_ok else "missing",
            "missing": [] if blender_ok else ["blender"],
            "hint": "" if blender_ok else "install Blender 4.x and put it on PATH (or set target in config/envs.toml)",
        }

    report["env_files"] = env_inventory()

    config_path = REPO_ROOT / "config" / "envs.toml"
    try:
        from pipeline.envs import load_config

        config = load_config(config_path)
        report["stages"]["cad"]["env"] = config.runner("cad").kind
        report["licenses"] = config.academic_warnings()
    except Exception as exc:  # noqa: BLE001
        report["config_error"] = str(exc)

    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print(f"python {report['python']}")
    print("\nstages:")
    for stage, entry in report["stages"].items():
        marker = {"ready": "OK  ", "degraded": "WARN", "missing": "MISS"}[entry["status"]]
        detail = ", ".join(entry.get("missing", [])) or "all dependencies present"
        print(f"  [{marker}] {stage:8s} {detail}")
        if entry.get("hint") and entry["status"] != "ready":
            print(f"           {entry['hint']}")
    print("\nbinaries:")
    for name, entry in report["binaries"].items():
        print(f"  [{ 'OK  ' if entry['status'] == 'ready' else 'MISS'}] {name:9s} {entry.get('version') or ''}")
    if report.get("env_files"):
        print("\nenv files (envs/):")
        for entry in report["env_files"]:
            if entry["manager"] is None:
                state = "not checked (no conda)"
            else:
                state = "exists" if entry["exists"] else "missing"
            licence = "" if entry["license"] == "commercial-safe" else f"  [{entry['license']}]"
            print(f"  {entry['name']:16s} stage={entry['stage']:8s} {state}{licence}")
        if any(not entry["exists"] for entry in report["env_files"]):
            print("  -> build them with: bash scripts/create_envs.sh    (or --list first)")
    if report.get("licenses"):
        print("\nlicense notes:")
        for note in report["licenses"]:
            print(f"  - {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
