"""One command that answers "will this box actually run the model?".

    python -m app.cli check          # probe; exit 0 only if the real engine is usable
    python -m app.cli check --json   # the same, machine readable

Deployment debugging lives here rather than in the UI: when a GPU box still
reports the mock engine, this prints exactly which of the four checks failed —
checkout, entry scripts, weights, and torch inside the *model* interpreter.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .engines import EngineError, build
from .settings import BACKEND_ROOT, REPO_ROOT, settings


def _probe() -> dict[str, object]:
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
    real_ready, real_reason = engine.ready()
    forced_mock = settings.engine.lower() == "mock"
    return {
        "engine": engine.name,
        "real": engine.name == "swifttailor",
        "real_ready": bool(real_ready and engine.name == "swifttailor"),
        "reason": note if engine.name != "swifttailor" else real_reason,
        "root": str(settings.swifttailor_root),
        "root_exists": Path(settings.swifttailor_root).exists(),
        "interpreter": getattr(engine, "interpreter_label", lambda: "")() or None,
        "garmentcode": getattr(engine, "probe_details", {}).get("garmentcode")
        if engine.name == "swifttailor" else None,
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
    ready = bool(state["real_ready"])
    lines = [
        "fitme studio · engine check",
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
    elif state["garmentcode"] == "missing":
        root = Path(str(state["root"])) / "GarmentCode"
        lines += [
            "",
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
    else:
        lines += [
            "",
            "To put the real engine behind the studio:",
            "  1. git clone https://github.com/Qualcomm-AI-research/garment-gen",
            "  2. follow its INSTALL.md (conda env swifttailor, torch 2.6+cu124, GarmentCode)",
            "  3. bash scripts/download_weights.sh          # ~8.6 GB, release v1.0.0",
            "  4. export SWIFTTAILOR_ROOT=/abs/path/garment-gen",
            "     export SWIFTTAILOR_ENV=swifttailor        # or SWIFTTAILOR_PYTHON=<conda>/bin/python",
            "     unset FITME_ENGINE                        # auto picks the real engine when ready",
            "  5. python -m app.cli check && make run",
            "",
            "docs/GPU-DEPLOY.md walks through it, including WSL2.",
        ]
    return lines


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "check"
    if command not in ("check", "probe"):
        print("usage: python -m app.cli check [--json]", file=sys.stderr)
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
