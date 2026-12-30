"""Configuration for the garment studio.

Everything is environment-driven so the same image runs on a laptop with no
GPU (mock engine), on a workstation with the SwiftTailor weights, or behind a
job runner. Nothing here imports torch — the model side is loaded lazily by
`engines.swifttailor` only when it is actually selected.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
ENV_FILE = Path(os.environ.get("FITME_ENV_FILE", str(BACKEND_ROOT / ".env")))


LOADED_ENV_KEYS: list[str] = []


def load_env_file(path: Path) -> list[str]:
    """Read `KEY=value` lines into the environment without overriding it.

    A deployment is six environment variables; asking someone to `source` them
    again in every new shell (and to remember to) is how a GPU box ends up
    silently serving the mock. So `backend/.env` is read at import, `export` is
    tolerated, quotes are stripped, and anything already set wins — a real
    environment variable always beats a file.
    """
    if not path.is_file():
        return []
    loaded: list[str] = []
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if not key or key in os.environ:
            continue
        os.environ[key] = value
        loaded.append(key)
        if key not in LOADED_ENV_KEYS:
            LOADED_ENV_KEYS.append(key)
    return loaded


load_env_file(ENV_FILE)


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    # -- storage ----------------------------------------------------------
    var_dir: Path = field(default_factory=lambda: Path(_env("FITME_VAR", str(BACKEND_ROOT / "var"))))
    catalog_path: Path = field(default_factory=lambda: Path(_env("FITME_CATALOG", str(BACKEND_ROOT / "data" / "catalog.json"))))
    ui_dir: Path = field(default_factory=lambda: Path(_env("FITME_UI", str(REPO_ROOT / "patterns"))))

    # -- engine selection --------------------------------------------------
    # auto  : SwiftTailor when the checkout + weights + torch are all present
    # swifttailor / mock : force one
    engine: str = field(default_factory=lambda: _env("FITME_ENGINE", "auto"))
    swifttailor_root: Path = field(default_factory=lambda: Path(_env("SWIFTTAILOR_ROOT", str(REPO_ROOT.parent / "garment-gen"))))
    device: str = field(default_factory=lambda: _env("SWIFTTAILOR_DEVICE", "auto"))
    precision: str = field(default_factory=lambda: _env("SWIFTTAILOR_PRECISION", "bf16"))
    stage_timeout: int = field(default_factory=lambda: _env_int("FITME_STAGE_TIMEOUT", 1800))

    # -- which python runs the model ---------------------------------------
    # The studio itself never imports torch, so the upstream scripts have to be
    # launched with an interpreter that can: the conda env's python, not the
    # studio's venv. Either a path or a command line.
    swifttailor_python: str = field(default_factory=lambda: _env("SWIFTTAILOR_PYTHON", ""))
    swifttailor_env: str = field(default_factory=lambda: _env("SWIFTTAILOR_ENV", ""))
    gc_root: str = field(default_factory=lambda: _env("SWIFTTAILOR_GC_ROOT", ""))
    resolution: str = field(default_factory=lambda: _env("SWIFTTAILOR_RESOLUTION", ""))
    gs_checkpoint: str = field(default_factory=lambda: _env("SWIFTTAILOR_GS_CHECKPOINT", ""))

    # -- pipeline ----------------------------------------------------------
    # a *ceiling* on absurd drafts, not a target: upstream's own patterns run from
    # 6 (dress) to 12 panels (jeans), and the model sometimes splits a garment into
    # more pieces than a human would. Below this the run continues and the critic
    # comments; above it the spec is refused as noise.
    max_panels: int = field(default_factory=lambda: _env_int("FITME_MAX_PANELS", 24))
    # a bra has no class in the model's vocabulary, so the studio refuses it before
    # spending a minute of GPU. Set this to try the model anyway.
    try_unsupported: bool = field(default_factory=lambda:
                                  _env("FITME_TRY_UNSUPPORTED", "").lower()
                                  not in ("", "0", "false", "no"))
    pattern_retries: int = field(default_factory=lambda: _env_int("FITME_PATTERN_RETRIES", 2))
    sewer_retries: int = field(default_factory=lambda: _env_int("FITME_SEWER_RETRIES", 1))
    turntable_frames: int = field(default_factory=lambda: _env_int("FITME_FRAMES", 12))
    gim_size: int = field(default_factory=lambda: _env_int("FITME_GIM", 256))

    # -- server ------------------------------------------------------------
    host: str = field(default_factory=lambda: _env("FITME_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _env_int("FITME_PORT", 8000))
    cache_jobs: int = field(default_factory=lambda: _env_int("FITME_CACHE_JOBS", 256))

    env_file: Path = field(default_factory=lambda: ENV_FILE)
    env_keys: tuple[str, ...] = field(default_factory=lambda: tuple(LOADED_ENV_KEYS))

    def job_dir(self, job_id: str) -> Path:
        return self.var_dir / "jobs" / job_id

    def ensure_dirs(self) -> None:
        (self.var_dir / "jobs").mkdir(parents=True, exist_ok=True)


settings = Settings()


def reload() -> Settings:
    """Rebuild from the environment.

    `init` writes .env into a process that has already imported the old values,
    so the check that follows it has to look again.
    """
    global settings
    settings = Settings()
    return settings
