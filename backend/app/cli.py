"""One command that answers "will this box actually run the model?".

    python -m app.cli init           # write backend/.env from what is on this box
    python -m app.cli check          # probe; exit 0 only if the real engine is usable
    python -m app.cli check --json   # the same, machine readable

Deployment debugging lives here rather than in the UI: when a GPU box still
reports the mock engine, this prints exactly which of the four checks failed —
checkout, entry scripts, weights, and torch inside the *model* interpreter.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .engines import EngineError, build
from . import settings as settings_module
from . import version
from .settings import BACKEND_ROOT, REPO_ROOT, load_env_file


def _probe() -> dict[str, object]:
    settings = settings_module.reload()
    try:
        engine, note = build(settings)
    except EngineError as exc:
        # FITME_ENGINE=swifttailor and it cannot run: the message *is* the answer
        reason = str(exc)
        return {
            "engine": "swifttailor", "real": False, "real_ready": False,
            "reason": reason, "root": str(settings.swifttailor_root),
            "root_exists": Path(settings.swifttailor_root).exists(),
            "interpreter": None,
            "garmentcode": "missing" if "GarmentCode" in reason else None,
            "device": settings.device, "precision": settings.precision,
            "forced_mock": False, "forced_real": True,
        }
    attempt = engine if engine.name == "swifttailor" else getattr(engine, "fallback_from", None)
    real_ready, real_reason = engine.ready()
    forced_mock = settings.engine.lower() == "mock"
    return {
        "engine": engine.name,
        "real": engine.name == "swifttailor",
        "real_ready": bool(real_ready and engine.name == "swifttailor"),
        "reason": note if engine.name != "swifttailor" else real_reason,
        "root": str(settings.swifttailor_root),
        "root_exists": Path(settings.swifttailor_root).exists(),
        "interpreter": getattr(attempt, "interpreter_label", lambda: "")() or None,
        "garmentcode": getattr(attempt, "probe_details", {}).get("garmentcode"),
        "blocker": getattr(attempt, "blocker", None),
        "device": getattr(engine, "device_in_use", lambda: settings.device)(),
        "precision": settings.precision,
        "forced_mock": forced_mock,
        "forced_real": settings.engine.lower() == "swifttailor",
    }


def _engine_note(state: dict[str, object]) -> str:
    if state["real"]:
        return ""
    if state.get("forced_real"):
        return "   (requested, but it cannot run here)"
    return "   (fallback — the real model is not usable here)"


def _lines(state: dict[str, object]) -> list[str]:
    settings = settings_module.settings
    ready = bool(state["real_ready"])
    lines = [
        "fitme studio · engine check",
        f"build           {version.COMMIT}",
        "",
        f"engine          {state['engine']}{_engine_note(state)}",
        f"real engine     {'ready' if ready else 'NOT ready'}",
        f"reason          {state['reason']}",
        "",
        f"checkout        {state['root']}"
        f"{'' if state['root_exists'] else '   (missing)'}",
        f"interpreter     {state['interpreter'] or '(not configured)'}",
        f"garmentcode     {state['garmentcode'] or 'not probed'}"
        f"{'' if state['garmentcode'] in (None, 'ok') else '   (stage 2 needs pygarment.*)'}",
        f"device          {state['device']}",
        f"precision       {state['precision']}",
        f"stage timeout   {settings.stage_timeout}s",
        "",
        f"studio          {BACKEND_ROOT}",
        f"repo            {REPO_ROOT}",
        f"ui              {settings.ui_dir}{'' if settings.ui_dir.exists() else '   (missing)'}",
        f"catalog         {settings.catalog_path}"
        f"{'' if settings.catalog_path.exists() else '   (missing)'}",
        f"var             {settings.var_dir}",
    ]
    if settings.env_keys:
        lines.append(f"env file        {settings.env_file}   "
                     f"({len(settings.env_keys)} keys: {', '.join(settings.env_keys)})")
    elif settings.env_file.exists():
        lines.append(f"env file        {settings.env_file}   (no usable keys)")
    if ready:
        lines += ["", "Run it:  make run    (or uvicorn app.main:app --host 0.0.0.0 --port 8000)"]
        return lines
    lines += ["", *_remedy(state)]
    return lines


def _remedy(state: dict[str, object]) -> list[str]:
    """One blocker, one fix — the checklist grows arms only when it has to."""
    root = str(state["root"])
    blocker = state.get("blocker")
    if blocker == "checkout":
        return [
            "No checkout. Clone garment-gen, then follow its INSTALL.md:",
            "  git clone https://github.com/Qualcomm-AI-research/garment-gen.git "
            f"{root}",
            "  cd " + root + " && bash scripts/download_weights.sh",
            "",
            "Then:  python -m app.cli init && make check",
        ]
    if blocker == "files":
        return [
            f"{root} does not look like a complete checkout — {state['reason']}.",
            "A fresh clone fixes it; do not mix scripts/ from one version with src/ from another.",
        ]
    if blocker == "weights":
        return [
            "Everything is installed; the model files are not there yet (~8.6 GB).",
            "Run this in the checkout, with the conda env active:",
            "",
            f"  cd {root}",
            "  conda activate swifttailor",
            "  bash scripts/download_weights.sh",
            "",
            "It pulls release v1.0.0 in five curl-resumable parts into weights/, plus the",
            "InternVL3-2B tokenizer into cache/InternVL3-2B-Instruct via huggingface_hub.",
            "Needs curl, tar and huggingface_hub in that env; peak disk ~17 GB (the parts",
            "are still there while the tar is extracted, then deleted) — check df -h ~.",
            "Re-running is safe: it skips whatever is already complete.",
            "",
            "Then:  make check",
        ]
    if state["garmentcode"] == "missing":
        root = Path(str(state["root"])) / "GarmentCode"
        return [
            "GarmentCode is the missing piece — stage 2 imports `pygarment.*`, and",
            "`pip install -e GarmentCode` alone does not provide that name: its",
            "setup.cfg puts the package root inside pygarment/, so the install gives",
            "you garmentcode/meshgen/pattern instead.",
            "",
            f"  clone it:  git clone https://github.com/maria-korosteleva/GarmentCode.git {root}",
            f"  or set:    export SWIFTTAILOR_GC_ROOT=/abs/path/GarmentCode",
            "",
            "The studio puts that directory on PYTHONPATH for the model stages;",
            "manual upstream runs need it too:",
            f"  export PYTHONPATH=$PWD/src:{root}",
        ]
    if blocker == "torch":
        return [
            f"The interpreter is there but torch does not answer: {state['reason']}",
            "Fix it in the model env (not the studio venv):",
            "  /abs/path/to/envs/swifttailor/bin/pip install torch==2.6.0 --index-url "
            "https://download.pytorch.org/whl/cu124",
        ]
    return [
        "Checks: python -m app.cli check --json   ·   docs/GPU-DEPLOY.md",
    ]


CHECKOUT_MARKER = Path("scripts") / "run_patternmaker_generate.py"


def _checkout_candidates() -> list[Path]:
    """Places people actually clone garment-gen to, best guess first."""
    seen: list[Path] = []
    if os.environ.get("SWIFTTAILOR_ROOT"):
        seen.append(Path(os.environ["SWIFTTAILOR_ROOT"]).expanduser())
    home = Path.home()
    seen += [
        REPO_ROOT.parent / "garment-gen",          # sibling of this repo
        home / "ai-space" / "garment-gen",         # the layout in the docs
        home / "garment-gen",
        home / "src" / "garment-gen",
    ]
    return seen


def find_checkout() -> Path | None:
    for candidate in _checkout_candidates():
        if (candidate / CHECKOUT_MARKER).is_file():
            return candidate.resolve()
    return None


def find_conda_python(env_name: str = "swifttailor") -> str | None:
    """The interpreter of a conda env by name — the thing PATH forgets at runtime."""
    for frontend in ("conda", "mamba", "micromamba"):
        if shutil.which(frontend) is None:
            continue
        try:
            result = subprocess.run(
                [frontend, "env", "list", "--json"],
                capture_output=True, text=True, timeout=30,
            )
            envs = json.loads(result.stdout or "{}").get("envs", [])
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
        for env_path in envs:
            if Path(env_path).name == env_name:
                python = Path(env_path) / "bin" / "python"
                if python.is_file():
                    return str(python)
    return None


def find_interpreter() -> tuple[str | None, str]:
    """Best interpreter for the model, plus where the guess came from."""
    if os.environ.get("SWIFTTAILOR_PYTHON"):
        return os.environ["SWIFTTAILOR_PYTHON"], "from SWIFTTAILOR_PYTHON"
    env_name = os.environ.get("SWIFTTAILOR_ENV", "swifttailor")
    if os.environ.get("CONDA_PREFIX") and Path(os.environ["CONDA_PREFIX"]).name == env_name:
        python = Path(os.environ["CONDA_PREFIX"]) / "bin" / "python"
        if python.is_file():
            return str(python), f"CONDA_PREFIX (env {env_name} is active here)"
    python = find_conda_python(env_name)
    if python:
        return python, f"conda env list → {env_name}"
    return None, "not found"


def detect_device(python: str | None) -> tuple[str, str]:
    """cuda:0 only if that interpreter can actually see a GPU.

    `init` writing a device the box does not have would be a self-inflicted
    `no CUDA` failure one line later.
    """
    if not python:
        return "cuda:0", "unverified — no interpreter yet"
    try:
        result = subprocess.run(
            [python, "-c",
             "import torch; print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu')"],
            capture_output=True, text=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return "cuda:0", "unverified — interpreter did not answer"
    name = (result.stdout or "").strip().splitlines()[-1:] or [""]
    found = name[0].strip()
    if result.returncode == 0 and found and found != "cpu":
        return "cuda:0", found
    return "cpu", "no CUDA in that interpreter"


def _write_env(path: Path) -> None:
    root, root_from = None, ""
    root = find_checkout()
    if root is not None:
        root_from = "detected"
    elif os.environ.get("SWIFTTAILOR_ROOT"):
        root, root_from = Path(os.environ["SWIFTTAILOR_ROOT"]).expanduser(), "from the environment"
    python, python_from = find_interpreter()
    device, device_note = detect_device(python)

    lines = [
        "# Written by `python -m app.cli init`. Read at import; exports win over this file.",
        "#",
        f"# checkout: {root_from or 'NOT FOUND — fix the path below'}",
        f"# interpreter: {python_from}",
        f"# device: {device_note}",
        "",
        f"SWIFTTAILOR_ROOT={root or '<path to garment-gen>/'}",
    ]
    if python:
        lines.append(f"SWIFTTAILOR_PYTHON={python}")
    else:
        lines += [
            "# no swifttailor conda env found — uncomment and fill in the real path:",
            "# SWIFTTAILOR_PYTHON=/home/you/miniconda3/envs/swifttailor/bin/python",
        ]
    lines += [
        "",
        f"SWIFTTAILOR_DEVICE={device}",
        "SWIFTTAILOR_PRECISION=bf16",
        "FITME_STAGE_TIMEOUT=1800",
        "",
        "# 8 GB card and stage 1 runs out of memory? cut the vision tiles (default 12):",
        "# SWIFTTAILOR_EXTRA_ARGS=data_wrapper.dataset.max_num_patches=8",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def _init(argv: list[str]) -> int:
    path = Path(os.environ.get("FITME_ENV_FILE") or settings_module.settings.env_file)
    if path.exists() and "--force" not in argv:
        print(f"{path} exists — left alone. (--force rewrites it)")
    else:
        _write_env(path)
        print(f"wrote {path}")
        load_env_file(path)          # register what we just wrote, then re-read settings
        settings_module.reload()
        if find_checkout() is None:
            print("  ! garment-gen was not found in the usual places — edit SWIFTTAILOR_ROOT")
        if find_interpreter()[0] is None:
            print("  ! no swifttailor interpreter found — edit SWIFTTAILOR_PYTHON")
    print()
    return None  # fall through to the probe, so init answers "did that work?"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("init", "configure"):
        argv = argv[1:]
        code = _init(argv)
        if code is not None:
            return code
        argv = ["check"] + argv
    argv = list(argv)
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "check"
    if command not in ("check", "probe"):
        print("usage: python -m app.cli init|check [--json] [--force]", file=sys.stderr)
        return 2

    state = _probe()
    if "--json" in argv:
        print(json.dumps(state, indent=1))
    else:
        print("\n".join(_lines(state)))

    if state["real_ready"] or state["forced_mock"]:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
