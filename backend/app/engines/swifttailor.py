"""The real engine: Qualcomm's SwiftTailor (`garment-gen`).

This module is an *adapter*, deliberately thin. It shells out to the upstream
scripts exactly as the paper's README documents them, in the upstream checkout,
with `PYTHONPATH=<root>/src`:

    python scripts/run_patternmaker_generate.py input_text="a long sleeve jacket" \
        precision=bf16 output_dir=<job>/patternmaker hydra.run.dir=<job>/patternmaker

    python scripts/run_garmentsewer.py --spec <id>_specification.json \
        --output-dir <job>/sewer

Nothing here imports torch. Two consequences shape the code:

* **Which python?** The studio runs in its own venv (fastapi, numpy, pillow) and
  must never need torch. The upstream scripts must never run without it. So the
  interpreter is a separate decision — `SWIFTTAILOR_PYTHON` (a path or a whole
  command such as `conda run -n swifttailor --no-capture-output python`), or
  `SWIFTTAILOR_ENV=<conda env name>`. It defaults to this process's interpreter,
  which is the right answer when the studio itself was installed into the conda
  env.
* **The probe asks that interpreter, not this one.** `ready()` runs a three-line
  torch snippet in the model environment, so "engine ready on cuda:0" means the
  env that will actually run the model, not the one serving HTTP.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .base import (EngineConfigError, EngineError, MeshOutput, PatternOutput,
                   TimedStage)

REQUIRED_PATHS = ("src/swifttailor", "scripts/run_patternmaker_generate.py",
                  "scripts/run_garmentsewer.py")
WEIGHT_HINTS = ("patternmaker", "garmentsewer", "dpt")
# Hydra parses `key=value` itself: a value containing ": " or brackets is read as
# a nested structure and the override is rejected. Prompts are prose, so the text
# is flattened before it goes on the command line.
SAFE_TEXT = re.compile(r"[^A-Za-z0-9 .,_'%/+-]")   # `_` survives: env var names travel in hints
# Punctuation is replaced, not deleted: a hint read "the draft is a skirt
# skirt_back, skirt_front , not a Padded Bra draft the Padded Bra itself" once
# the dashes and brackets had been turned into spaces. A comma keeps the sentence
# parseable for the model, which is the only reader of a hint.
SAFE_MAP = str.maketrans({"\u2014": ",", "\u2013": ",", ";": ",", ":": ",",
                          "(": ",", ")": ",", "\u00b2": "2", "\u00b3": "3",
                          "\u00b7": ",", "\u00d7": "x"})

# hydra's grammar, not the shell's: an unquoted comma turns `input_text=a, b` into
# a sweep of two values, which fails as "Ambiguous value for argument". Single
# quoting makes the value one string; a literal quote inside it is escaped.
HYDRA_ESCAPE = str.maketrans({"'": r"\'"})

PROBE = ("import torch;"
         "print('torch', torch.__version__);"
         "print('cuda', torch.cuda.is_available());"
         "print('device', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu');"
         # find_spec, not import: locating GarmentCode must not drag numpy into
         # a probe that is meant to be instant
         "import importlib.util as u;"
         "print('pygarment', 'ok' if u.find_spec('pygarment') else 'missing')")


class SwiftTailorEngine:
    name = "swifttailor"

    def __init__(self, root: Path, *, device: str = "auto", precision: str = "bf16",
                 timeout: int = 1800, python: str = "", env_name: str = "",
                 gc_root: str = "", resolution: str = "", gs_checkpoint: str = ""):
        self.root = Path(root)
        self.device = device
        self.precision = precision
        self.timeout = timeout
        self.python = python.strip()
        self.env_name = env_name.strip()
        self.gc_root = gc_root.strip()
        self.resolution = resolution.strip()
        self.gs_checkpoint = gs_checkpoint.strip()
        self._probe_cache: tuple[bool, str] | None = None
        self.blocker: str | None = None
        self.probe_details: dict[str, str] = {}

    # ------------------------------------------------------------ interpreter
    def interpreter(self) -> list[str]:
        """The command prefix that runs python in the model environment."""
        if self.python:
            return shlex.split(self.python)
        if self.env_name:
            # conda run needs --no-capture-output or it swallows the stream
            return ["conda", "run", "--no-capture-output", "-n", self.env_name, "python"]
        return [sys.executable]

    def interpreter_label(self) -> str:
        return " ".join(self.interpreter())

    # ---------------------------------------------------------------- checks
    def _weights_present(self) -> bool:
        weights = self.root / "weights"
        return weights.exists() and any(
            any(hint in str(p).lower() for hint in WEIGHT_HINTS)
            for p in weights.rglob("*") if p.is_file())

    def probe(self) -> tuple[bool, str]:
        """Ask the model environment what it has. Cached: it costs a few seconds."""
        if self._probe_cache is not None:
            return self._probe_cache
        command = self.interpreter()
        exe = command[0]
        if os.sep in exe or exe.endswith(".exe"):
            if not Path(exe).exists():
                self._probe_cache = (False, f"interpreter not found: {exe}")
                return self._probe_cache
        elif shutil.which(exe) is None:
            self._probe_cache = (False, f"interpreter not on PATH: {exe}")
            return self._probe_cache
        try:
            proc = subprocess.run(command + ["-c", PROBE], cwd=str(self.root),
                                  env=self._env(), capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._probe_cache = (False, f"could not run {self.interpreter_label()} ({exc})")
            return self._probe_cache
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            self._probe_cache = (False, f"{self.interpreter_label()} has no torch · "
                                        f"{' '.join(tail)[:300]}")
            return self._probe_cache
        version = ""
        cuda = False
        name = "cpu"
        garmentcode = "missing"
        for line in proc.stdout.splitlines():
            if line.startswith("torch "):
                version = line.split(" ", 1)[1].strip()
            elif line.startswith("cuda "):
                cuda = line.split(" ", 1)[1].strip().lower() == "true"
            elif line.startswith("device "):
                name = line.split(" ", 1)[1].strip()
            elif line.startswith("pygarment "):
                garmentcode = line.split(" ", 1)[1].strip()
        self.probe_details = {"torch": version, "cuda": str(cuda).lower(),
                              "device": name, "garmentcode": garmentcode}
        want = self.device.lower()
        if want not in ("", "auto") and want.startswith("cuda") and not cuda:
            self._probe_cache = (False, f"torch {version} has no CUDA, but "
                                        f"SWIFTTAILOR_DEVICE={self.device}")
        elif want in ("cpu",) and cuda:
            self._probe_cache = (True, f"torch {version} on CPU (device forced), "
                                       f"{name} idle")
        else:
            self._probe_cache = (True, f"torch {version} · {name} · "
                                       f"{'cuda' if cuda else 'cpu'} · {self.precision}")
        return self._probe_cache

    def garmentcode_root(self) -> Path:
        return Path(self.gc_root) if self.gc_root else self.root / "GarmentCode"

    def garmentcode_hint(self) -> str:
        """What to do when `pygarment` cannot be imported.

        GarmentCode's setup.cfg puts the package root *inside* `pygarment/`
        (`package_dir = =pygarment`, `packages = find:`), so `pip install -e`
        installs `garmentcode`, `meshgen`, `pattern` … and never a package called
        `pygarment`. SwiftTailor imports `pygarment.*`, which only resolves when
        the directory *containing* `pygarment/` is on PYTHONPATH.
        """
        root = self.garmentcode_root()
        if not (root / "pygarment").exists():
            return (f"GarmentCode not found at {root} — clone it beside the checkout "
                    f"(git clone https://github.com/maria-korosteleva/GarmentCode.git) "
                    f"or point SWIFTTAILOR_GC_ROOT at it · stage 2 needs pygarment.*")
        return (f"GarmentCode at {root} is not importable — `pip install -e` gives you "
                f"garmentcode/meshgen, not pygarment; SwiftTailor needs "
                f"PYTHONPATH to contain {root} (the studio sets this itself, "
                f"manual runs do not)")

    def device_in_use(self) -> str:
        want = self.device.lower()
        if want and want != "auto":
            return want
        ready, reason = self.probe()
        return "cuda:0" if ready and "cuda" in reason else "cpu"

    def ready(self) -> tuple[bool, str]:
        """Ready means the *next* stage would not fail on a missing piece.

        `blocker` names the first thing standing in the way ("checkout", "files",
        "weights", "garmentcode", "torch"), so the CLI can print the one remedy
        that matters instead of a generic checklist.
        """
        if self._probe_cache is not None:
            return self._probe_cache
        if not self.root.exists():
            self.blocker = "checkout"
            self._probe_cache = (False, f"SwiftTailor checkout not found at {self.root}")
            return self._probe_cache
        missing = [p for p in REQUIRED_PATHS if not (self.root / p).exists()]
        if missing:
            self.blocker = "files"
            self._probe_cache = (False, f"checkout is incomplete: missing {', '.join(missing)}")
            return self._probe_cache
        if not self._weights_present():
            self.blocker = "weights"
            self._probe_cache = (False, "model weights are not downloaded — run "
                                        "`bash scripts/download_weights.sh` in the checkout")
            return self._probe_cache

        ready, reason = self.probe()
        if ready and self.probe_details.get("garmentcode") == "missing":
            self.blocker = "garmentcode"
            self._probe_cache = (False, self.garmentcode_hint())
            return self._probe_cache
        if not ready:
            self.blocker = "torch"
        return self.probe()

    # ----------------------------------------------------------------- utils
    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        paths = [str(self.root / "src")]
        garmentcode = Path(self.gc_root) if self.gc_root else self.root / "GarmentCode"
        if garmentcode.exists():
            paths.append(str(garmentcode))
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(paths + ([existing] if existing else []))
        env.setdefault("PYTHONUNBUFFERED", "1")
        env.setdefault("HYDRA_FULL_ERROR", "1")
        env.setdefault("TOKENIZERS_PARALLELISM", "false")
        return env

    @staticmethod
    def safe_text(text: str) -> str:
        # a stripped character leaves a space behind: "180 g/m²" became
        # "180 g/m  fabric" in every log line that quoted the prompt
        text = str(text).translate(SAFE_MAP)
        text = re.sub(r"\s+", " ", SAFE_TEXT.sub(" ", text))
        text = re.sub(r"\s*,\s*", ", ", text)
        text = re.sub(r"(?:,\s+){2,}", ", ", text)      # ")), " left ", , ,"
        return text.strip(" ,")

    @staticmethod
    def hydra_value(value: str) -> str:
        """Quote a hydra override value, so commas stay text and not a sweep."""
        return "'" + str(value).translate(HYDRA_ESCAPE) + "'"

    def stage1_command(self, *, text: str, out_dir: Path) -> list[str]:
        out_dir = Path(out_dir)
        command = self.interpreter() + [
            "scripts/run_patternmaker_generate.py",
            f"input_text={self.hydra_value(self.safe_text(text))}",
            f"precision={self.precision}",
            f"output_dir={self.hydra_value(out_dir)}",
            f"hydra.run.dir={self.hydra_value(out_dir)}",
            "hydra.job.chdir=False",
        ]
        # hydra overrides, e.g. data_wrapper.dataset.max_num_patches=8 on a
        # small card — the knob that decides whether stage 1 fits in VRAM
        extra = os.environ.get("SWIFTTAILOR_EXTRA_ARGS", "").strip()
        if extra:
            command += shlex.split(extra)
        return command

    def stage2_command(self, *, spec_path: Path, out_dir: Path) -> list[str]:
        out_dir = Path(out_dir)
        command = self.interpreter() + [
            "scripts/run_garmentsewer.py",
            "--spec", str(spec_path),
            "--output-dir", str(out_dir),
        ]
        if self.gc_root:
            command += ["--gc-root", self.gc_root]
        if self.gs_checkpoint:
            command += ["--gs-checkpoint", self.gs_checkpoint]
        if self.resolution:
            command += ["--resolution", self.resolution]
        extra = os.environ.get("SWIFTTAILOR_SEWER_ARGS", "").strip()
        if extra:
            command += shlex.split(extra)
        return command

    def _command_meta(self, args: list[str], env: dict[str, str], log_path: Path,
                      *, exit_code: int | None = None, seconds: float | None = None,
                      stdout: str = "", stderr: str = "") -> dict[str, Any]:
        """What a support ticket needs: the exact argv, where it ran, what it said."""
        return {
            "stage": log_path.stem,
            "argv": list(args),
            "cwd": str(self.root),
            "pythonpath": env.get("PYTHONPATH", ""),
            "exit": exit_code,
            "seconds": seconds,
            "log": str(log_path),
            "stdout_tail": "\n".join((stdout or "").strip().splitlines()[-40:]),
            "stderr_tail": "\n".join((stderr or "").strip().splitlines()[-40:]),
        }

    def _run(self, args: list[str], *, log_name: str, job_dir: Path) -> tuple[Path, dict[str, Any]]:
        job_dir.mkdir(parents=True, exist_ok=True)
        log_path = job_dir / log_name
        started = time.time()
        env = self._env()
        try:
            proc = subprocess.run(args, cwd=str(self.root), env=env,
                                  capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired as exc:
            log_path.write_text(f"$ {' '.join(args)}\n\ntimeout after {self.timeout}s\n"
                                f"{(exc.stdout or '')[-4000:]}\n")
            error = EngineError(f"stage ran past the {self.timeout}s budget")
            error.command = self._command_meta(  # type: ignore[attr-defined]
                args, env, log_path, exit_code=None,
                seconds=round(time.time() - started, 2),
                stdout=str(exc.stdout or ""), stderr=str(exc.stderr or ""))
            raise error from exc
        log_path.write_text(f"$ {' '.join(args)}\n\n{proc.stdout[-20000:]}\n"
                            f"--- stderr ---\n{proc.stderr[-8000:]}\n")
        meta = self._command_meta(args, env, log_path, exit_code=proc.returncode,
                                  seconds=round(time.time() - started, 2),
                                  stdout=proc.stdout, stderr=proc.stderr)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-8:]
            hint = ""
            joined = " ".join(tail)
            if "Ambiguous value for argument" in joined or "OverrideParseException" in joined:
                error = EngineConfigError(
                    (joined[:400] or f"exit {proc.returncode}")
                    + " — hydra read a comma in the override as a sweep; the adapter "
                      "quotes its values, so this means SWIFTTAILOR_EXTRA_ARGS has an "
                      "unquoted comma")
                error.command = meta  # type: ignore[attr-defined]
                raise error
            if "ConfigCompositionException" in joined:
                error = EngineConfigError((joined[:400] or f"exit {proc.returncode}")
                                          + " — the override does not match this checkout's config")
                error.command = meta  # type: ignore[attr-defined]
                raise error
            if "CUDA out of memory" in joined:
                hint = " — lower the input resolution or close other GPU work"
            elif "No module named 'pygarment'" in joined:
                hint = f" — {self.garmentcode_hint()}"
            elif "No module named" in joined:
                hint = f" — {self.interpreter_label()} is missing a dependency"
            error = EngineError((joined[:500] or f"exit {proc.returncode}") + hint)
            error.command = meta  # type: ignore[attr-defined]
            raise error
        if time.time() - started > self.timeout * 0.95:
            error = EngineError("stage finished suspiciously close to the timeout")
            error.command = meta  # type: ignore[attr-defined]
            raise error
        return log_path, meta

    @staticmethod
    def _spec_summary(spec: dict[str, Any], spec_path: Path) -> dict[str, Any]:
        """Panel-by-panel shape of what the model wrote — the part a log must show."""
        pattern = spec.get("pattern") or {}
        panels = pattern.get("panels") or {}
        detail = []
        for name, panel in list(panels.items())[:40]:
            if not isinstance(panel, dict):
                detail.append({"panel": str(name), "shape": type(panel).__name__})
                continue
            verts = panel.get("vertices") or []
            edges = panel.get("edges") or []
            detail.append({
                "panel": str(name),
                "vertices": len(verts) if isinstance(verts, list) else str(type(verts).__name__),
                "edges": len(edges) if isinstance(edges, list) else str(type(edges).__name__),
                "label": panel.get("label", ""),
            })
        return {
            "file": str(spec_path),
            "panels": len(panels),
            "stitches": len(pattern.get("stitches") or []),
            "properties": spec.get("properties") or {},
            "detail": detail,
        }

    def _specs_under(self, directory: Path, since: float) -> list[Path]:
        if not directory.exists():
            return []
        return sorted(
            (p for p in directory.rglob("*_specification.json")
             if p.stat().st_mtime >= since and "gt_specification" not in p.name),
            key=lambda p: p.stat().st_mtime, reverse=True,
        )

    # --------------------------------------------------------------- stages
    def pattern(self, *, prompt: str, negative: str, measurements: dict[str, float],
                max_panels: int, out_dir: Path, hint: str = "",
                garment: str = "", size: str = "M") -> PatternOutput:
        stage = TimedStage()
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()

        # a retry carries the rejection, but as prose: hydra parses the value
        text = prompt if not hint else f"{prompt} Rejected before, {hint}"
        log_path, meta = self._run(self.stage1_command(text=text, out_dir=out_dir),
                                   log_name="stage1.log", job_dir=out_dir.parent)

        specs = self._specs_under(out_dir, started)
        if not specs:
            error = EngineError("PatternMaker produced no specification.json — see stage1.log")
            error.command = meta  # type: ignore[attr-defined]
            raise error
        spec_path = specs[0]
        spec = json.loads(spec_path.read_text())
        panels = spec.get("pattern", {}).get("panels", {})
        if not panels:
            error = EngineError("PatternMaker returned a pattern with no panels")
            error.command = meta  # type: ignore[attr-defined]
            raise error
        # the model's panel count is *reported*, not adjudicated here: the agent
        # decides what is usable (a real jeans draft has twelve panels; a hard
        # budget in the adapter refused perfectly good drafts)

        copy = out_dir / "pattern_specification.json"
        copy.write_text(json.dumps(spec, indent=1))
        meta["spec"] = self._spec_summary(spec, spec_path)
        return PatternOutput(
            path=copy, seconds=stage.seconds, log=log_path.read_text(),
            metrics={"panels": len(panels),
                     "stitches": len(spec.get("pattern", {}).get("stitches", []) or []),
                     "budget": max_panels,
                     "source": str(spec_path.relative_to(self.root))
                     if spec_path.is_relative_to(self.root) else str(spec_path)},
            spec=spec,
            command=meta,
        )

    def sewer(self, *, spec_path: Path, out_dir: Path, hint: str = "") -> MeshOutput:
        stage = TimedStage()
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()

        log_path, meta = self._run(self.stage2_command(spec_path=spec_path, out_dir=out_dir),
                                   log_name="stage2.log", job_dir=out_dir)

        objs = [p for p in out_dir.rglob("*.obj") if p.stat().st_mtime >= started]
        if not objs:
            error = EngineError("GarmentSewer produced no .obj — see stage2.log")
            error.command = meta  # type: ignore[attr-defined]
            raise error
        obj = max(objs, key=lambda p: p.stat().st_mtime)
        if obj.parent != out_dir:
            shutil.copy2(obj, out_dir / obj.name)
            obj = out_dir / obj.name

        vertices = faces = 0
        for line in obj.read_text(errors="ignore").splitlines():
            if line.startswith("v "):
                vertices += 1
            elif line.startswith("f "):
                faces += 1
        metrics: dict[str, Any] = {"source": obj.name, "vertices": vertices, "faces": faces}
        meta["mesh"] = {"obj": str(obj), "vertices": vertices, "faces": faces}
        return MeshOutput(path=obj, seconds=stage.seconds, log=log_path.read_text(),
                          metrics=metrics, geometry=metrics, command=meta)


def looks_like_swifttailor(path: Path) -> bool:
    return (Path(path) / "src" / "swifttailor").exists() and re.search(
        r"garment", str(path), re.IGNORECASE) is not None
