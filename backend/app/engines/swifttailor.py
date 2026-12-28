"""The real engine: Qualcomm's SwiftTailor (`garment-gen`).

This module is an *adapter*, deliberately thin. It shells out to the upstream
scripts exactly as the paper's README documents them, in the upstream checkout,
with `PYTHONPATH=<root>/src`:

    scripts/run_patternmaker_generate.py input_text="a long sleeve jacket"
    scripts/run_garmentsewer.py --spec <id>_specification.json --output-dir <dir>

Nothing here imports torch. The upstream environment (CUDA, Warp,
GarmentCode/PyGarment, 2B VLM + DPT weights) is checked, not vendored: if it is
missing, `ready()` says so in plain words and the studio falls back to the mock
engine instead of pretending to have run a model.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .base import EngineError, MeshOutput, PatternOutput, TimedStage

REQUIRED_PATHS = ("src/swifttailor", "scripts/run_patternmaker_generate.py",
                  "scripts/run_garmentsewer.py")
WEIGHT_HINTS = ("weights", "patternmaker", "garmentsewer", "dpt_v16")


class SwiftTailorEngine:
    name = "swifttailor"

    def __init__(self, root: Path, *, device: str = "auto", precision: str = "bf16",
                 timeout: int = 1800):
        self.root = Path(root)
        self.device = device
        self.precision = precision
        self.timeout = timeout

    # ---------------------------------------------------------------- checks
    def _weights_present(self) -> bool:
        weights = self.root / "weights"
        if not weights.exists():
            return False
        return any(any(hint in str(p).lower() for hint in WEIGHT_HINTS)
                   for p in weights.rglob("*") if p.is_file())

    def _torch(self) -> tuple[bool, str]:
        try:
            import torch  # noqa: PLC0415 — optional dependency, probed on demand
        except Exception as exc:                              # noqa: BLE001
            return False, f"torch is not importable here ({exc.__class__.__name__})"
        if self.device == "auto":
            return True, ("cuda" if torch.cuda.is_available() else "cpu")
        return True, self.device

    def ready(self) -> tuple[bool, str]:
        if not self.root.exists():
            return False, f"SwiftTailor checkout not found at {self.root}"
        missing = [p for p in REQUIRED_PATHS if not (self.root / p).exists()]
        if missing:
            return False, f"checkout is incomplete: missing {', '.join(missing)}"
        if not self._weights_present():
            return False, ("model weights are not downloaded — run "
                           "`bash scripts/download_weights.sh` inside the checkout")
        ok, why = self._torch()
        if not ok:
            return False, why
        return True, f"ready on {why} · precision {self.precision}"

    # ----------------------------------------------------------------- utils
    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        paths = [str(self.root / "src")]
        if (self.root / "GarmentCode").exists():
            paths.append(str(self.root / "GarmentCode"))
        env["PYTHONPATH"] = os.pathsep.join(paths + [env.get("PYTHONPATH", "")]).strip(os.pathsep)
        env.setdefault("PYTHONUNBUFFERED", "1")
        env.setdefault("HYDRA_FULL_ERROR", "1")
        return env

    def _run(self, args: list[str], *, log_name: str, job_dir: Path) -> Path:
        job_dir.mkdir(parents=True, exist_ok=True)
        log_path = job_dir / log_name
        started = time.time()
        try:
            proc = subprocess.run(args, cwd=str(self.root), env=self._env(),
                                  capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired as exc:
            log_path.write_text(f"$ {' '.join(args)}\n\ntimeout after {self.timeout}s\n"
                                f"{(exc.stdout or '')[-4000:]}\n")
            raise EngineError(f"stage ran past the {self.timeout}s budget") from exc
        log_path.write_text(f"$ {' '.join(args)}\n\n{proc.stdout[-20000:]}\n"
                            f"--- stderr ---\n{proc.stderr[-8000:]}\n")
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
            raise EngineError(" ".join(tail)[:500] or f"exit {proc.returncode}")
        if time.time() - started > self.timeout * 0.95:
            raise EngineError("stage finished suspiciously close to the timeout")
        return log_path

    def _newest(self, pattern: str, since: float) -> Path | None:
        found = [p for p in self.root.glob(pattern) if p.is_file() and p.stat().st_mtime >= since]
        return max(found, key=lambda p: p.stat().st_mtime) if found else None

    # --------------------------------------------------------------- stages
    def pattern(self, *, prompt: str, negative: str, measurements: dict[str, float],
                max_panels: int, out_dir: Path, hint: str = "",
                garment: str = "", size: str = "M") -> PatternOutput:
        stage = TimedStage()
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()

        text = prompt if not hint else f"{prompt} (previous attempt rejected: {hint})"
        args = [sys.executable, "scripts/run_patternmaker_generate.py",
                f"input_text={text}", f"precision={self.precision}"]
        extra = os.environ.get("SWIFTTAILOR_EXTRA_ARGS", "").strip()
        if extra:
            args += extra.split()
        log_path = self._run(args, log_name="stage1.log", job_dir=out_dir.parent)

        spec_path = self._newest("output/patternmaker_generate/*/*_specification.json", started)
        if spec_path is None:
            raise EngineError("PatternMaker produced no specification.json — see stage1.log")
        spec = json.loads(spec_path.read_text())
        panels = spec.get("pattern", {}).get("panels", {})
        if not panels:
            raise EngineError("PatternMaker returned a pattern with no panels")
        if len(panels) > max_panels:
            raise EngineError(f"pattern has {len(panels)} panels, over the {max_panels} budget")

        copy = out_dir / "pattern_specification.json"
        copy.write_text(json.dumps(spec, indent=1))
        log = log_path.read_text()
        metrics = {
            "panels": len(panels),
            "stitches": len(spec.get("pattern", {}).get("stitches", []) or []),
            "source": str(spec_path.relative_to(self.root)),
        }
        return PatternOutput(path=copy, seconds=stage.seconds, log=log, metrics=metrics, spec=spec)

    def sewer(self, *, spec_path: Path, out_dir: Path, hint: str = "") -> MeshOutput:
        stage = TimedStage()
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()

        args = [sys.executable, "scripts/run_garmentsewer.py",
                "--spec", str(spec_path), "--output-dir", str(out_dir)]
        log_path = self._run(args, log_name="stage2.log", job_dir=out_dir)

        obj = self._newest(f"{out_dir}/*.obj", started) or self._newest("output/**/*.obj", started)
        if obj is None:
            raise EngineError("GarmentSewer produced no .obj — see stage2.log")
        if obj.parent != out_dir:
            shutil.copy2(obj, out_dir / obj.name)
            obj = out_dir / obj.name

        metrics: dict[str, Any] = {"source": obj.name}
        vertices = faces = 0
        for line in obj.read_text(errors="ignore").splitlines():
            if line.startswith("v "):
                vertices += 1
            elif line.startswith("f "):
                faces += 1
        metrics.update({"vertices": vertices, "faces": faces})
        return MeshOutput(path=obj, seconds=stage.seconds, log=log_path.read_text(),
                          metrics=metrics, geometry=metrics)
