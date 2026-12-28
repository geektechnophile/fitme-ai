"""Per-stage execution environments.

Architectural law: ``1 model = 1 task``. Every AI model lives in its own conda
env or Docker image, and stages talk to each other *only* through files. This
module is the only place that knows how to launch a stage, so swapping a
``local`` runner for ``conda`` or ``docker`` is a config edit, not a code edit.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - 3.10 fallback
    tomllib = None  # type: ignore[assignment]

__all__ = ["EnvConfig", "Runner", "load_config", "DEFAULT_CONFIG_TOML"]

DEFAULT_CONFIG_TOML = """\
# Stage -> execution environment. 1 model = 1 task.
#
# kind = "local"  run in the current interpreter (development default)
# kind = "conda"  run inside a named conda env: conda run -n <target> python -m ...
# kind = "docker" run inside an image, mounting the repo at /work
#
# Nothing here downloads or installs anything; it only decides *where* a stage
# runs. Model backends are selected separately (see stage1_spec / stage2_panels).
[stages.spec]
kind = "local"
backend = "offline"        # offline | ollama | openai | transformers
model = "qwen2.5-vl:7b"
license = "commercial-safe"

[stages.panels]
kind = "local"
backend = "procedural"     # procedural | garmentcode | sewformer | neuraltailor
license = "commercial-safe"
# When a licensed/NC model is selected, Stage 2 must be launched from its own env:
# kind = "conda"
# target = "env_pygarment"
# then flip the license flag so the orchestrator warns and records it:
# backend = "garmentcode"
# license = "academic-nc"

[stages.cad]
kind = "local"             # svgpathtools + shapely + ezdxf + reportlab
license = "commercial-safe"

[stages.avatar]
kind = "blender"
target = "blender"         # resolved on PATH, or an absolute path
license = "commercial-safe"  # MPFB2 / MakeHuman mesh, no SMPL

[stages.motion]
kind = "local"             # CMU mocap retarget happens inside Blender
license = "commercial-safe"  # flip to academic-nc if MDM is enabled

[stages.sim]
kind = "blender"
target = "blender"
license = "commercial-safe"

[stages.render]
kind = "blender"
target = "blender"
license = "commercial-safe"

[stages.flats]
kind = "blender"
target = "blender"
license = "commercial-safe"

[backends.garmentcode]
# command = ["conda", "run", "-n", "env_pygarment", "python", "-m", "design2garmentcode.cli"]
command = []
license = "academic-nc"

[backends.sewformer]
command = []
license = "academic-nc"

[backends.neuraltailor]
command = []
license = "academic-nc"

[backends.mdm]
command = []
license = "academic-nc"
"""

ACADEMIC_LICENSES = {"academic-nc", "research-only", "non-commercial"}


@dataclass
class Runner:
    """How to launch one stage."""

    stage: str
    kind: str = "local"
    target: str | None = None
    backend: str | None = None
    model: str | None = None
    license: str = "commercial-safe"
    extra: dict = field(default_factory=dict)

    @property
    def is_academic(self) -> bool:
        return self.license.strip().lower() in ACADEMIC_LICENSES

    def describe(self) -> str:
        if self.kind == "local":
            return "local interpreter"
        return f"{self.kind}:{self.target}"

    def command(self, module: str, args: Sequence[str] = ()) -> list[str]:
        tail = [*args]
        if self.kind == "local":
            return [sys.executable, "-m", module, *tail]
        if self.kind == "conda":
            if not self.target:
                raise ValueError(f"stage {self.stage!r}: conda runner needs a target env")
            return ["conda", "run", "--no-capture-output", "-n", self.target, "python", "-m", module, *tail]
        if self.kind == "docker":
            if not self.target:
                raise ValueError(f"stage {self.stage!r}: docker runner needs an image")
            root = Path.cwd().resolve()
            return [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{root}:/work",
                "-w",
                "/work",
                "-u",
                f"{_uid()}",
                self.target,
                "python",
                "-m",
                module,
                *tail,
            ]
        if self.kind == "blender":
            binary = self.target or "blender"
            script = "pipeline/blender/blender_pipeline.py"
            return [binary, "--background", "--python", script, "--", *tail]
        raise ValueError(f"unknown runner kind {self.kind!r} for stage {self.stage!r}")

    def shell(self, module: str, args: Sequence[str] = ()) -> str:
        return " ".join(shlex.quote(part) for part in self.command(module, args))


def _uid() -> str:
    try:
        import os

        return f"{os.getuid()}:{os.getgid()}"
    except AttributeError:  # pragma: no cover - Windows
        return "1000:1000"


@dataclass
class EnvConfig:
    stages: dict[str, Runner]
    backends: dict[str, dict] = field(default_factory=dict)
    source: Path | None = None

    def runner(self, stage: str) -> Runner:
        if stage in self.stages:
            return self.stages[stage]
        return Runner(stage=stage)

    def backend_command(self, name: str) -> list[str]:
        entry = self.backends.get(name, {})
        return list(entry.get("command") or [])

    def academic_warnings(self) -> list[str]:
        out: list[str] = []
        for stage, runner in sorted(self.stages.items()):
            if runner.is_academic:
                out.append(
                    f"stage '{stage}' uses '{runner.backend}' ({runner.license}): "
                    "not usable for commercial work"
                )
        for name, entry in sorted(self.backends.items()):
            if str(entry.get("license", "")).lower() in ACADEMIC_LICENSES:
                out.append(f"backend '{name}' is {entry['license']}")
        return out

    def to_json(self) -> dict:
        return {
            "source": str(self.source) if self.source else None,
            "stages": {
                stage: {
                    "kind": runner.kind,
                    "target": runner.target,
                    "backend": runner.backend,
                    "model": runner.model,
                    "license": runner.license,
                }
                for stage, runner in self.stages.items()
            },
        }


def load_config(path: str | Path | None = None) -> EnvConfig:
    """Load ``config/envs.toml``; fall back to built-in defaults."""
    candidate = Path(path) if path else Path("config/envs.toml")
    if not candidate.is_file():
        if path:  # explicit path that does not exist is a user error
            raise FileNotFoundError(f"env config not found: {candidate}")
        return _parse(DEFAULT_CONFIG_TOML, None)
    return _parse(candidate.read_text(encoding="utf-8"), candidate)


def _parse(text: str, source: Path | None) -> EnvConfig:
    if tomllib is None:  # pragma: no cover
        raise RuntimeError("tomllib unavailable; Python >= 3.11 is required for env config")
    data = tomllib.loads(text)
    stages: dict[str, Runner] = {}
    for stage, entry in (data.get("stages") or {}).items():
        extra = {k: v for k, v in entry.items() if k not in {"kind", "target", "backend", "model", "license"}}
        stages[stage] = Runner(
            stage=stage,
            kind=str(entry.get("kind", "local")),
            target=entry.get("target"),
            backend=entry.get("backend"),
            model=entry.get("model"),
            license=str(entry.get("license", "commercial-safe")),
            extra=extra,
        )
    backends = dict(data.get("backends") or {})
    return EnvConfig(stages=stages, backends=backends, source=source)


def run_logged(
    command: Sequence[str],
    log_path: Path,
    cwd: str | Path | None = None,
    env: dict | None = None,
    stream: bool = True,
) -> subprocess.CompletedProcess:
    """Run a subprocess, teeing stdout/stderr into a per-stage log file."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    header = f"$ {' '.join(shlex.quote(c) for c in command)}\n"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(header)
        handle.flush()
        process = subprocess.run(
            list(command),
            cwd=str(cwd) if cwd else None,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        handle.write(process.stdout or "")
        handle.flush()
    if stream and process.stdout:
        print(process.stdout, end="" if process.stdout.endswith("\n") else "\n")
    return process


def which(binary: str) -> str | None:
    from shutil import which as _which

    return _which(binary)


def summarize_command(command: Iterable[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def dump_json(path: str | Path, payload: dict) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target
