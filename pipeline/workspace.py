"""The project workspace: one deterministic folder per job, file-driven.

Nothing is passed between stages in memory. Every stage reads and writes named
files in ``workspace/<job_id>/`` so that any stage can be re-run in isolation,
diffed, or inspected by hand. This module owns the names of those files.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import sys
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

__all__ = [
    "ARTIFACTS",
    "DIRECTORIES",
    "STAGES",
    "STAGE_IO",
    "MissingArtifact",
    "Workspace",
    "slugify",
]


class MissingArtifact(RuntimeError):
    """Raised when a stage is started without its declared inputs present."""

    def __init__(self, names: Iterable[str], stage: str | None = None):
        self.names = list(names)
        self.stage = stage
        where = f"stage {stage!r}" if stage else "pipeline"
        super().__init__(
            f"{where} requires missing artifact(s): {', '.join(self.names)} "
            f"(run the producing stage first)"
        )


#: Logical artifact name -> path relative to the job root. This is the contract.
ARTIFACTS: dict[str, str] = {
    # Stage 0/1: raw input and the structured spec
    "prompt": "input/prompt.txt",
    "sketch": "input/sketch.png",
    "photo": "input/photo.png",
    "spec": "spec.json",
    # Stage 2: raw vector panels + sewing graph
    "panels_svg": "panels_raw.svg",
    "stitch_pairs": "stitch_pairs.json",
    # Stage 3: CLO-standard CAD deliverables
    "pattern_dxf": "pattern_aama.dxf",
    "pattern_pdf": "pattern_1to1.pdf",
    # Stage 4: avatar + motion + cloth
    "avatar": "avatar.blend",
    "walk_motion": "walk_motion.bvh",
    "garment_glb": "garment_animated.glb",
    # Bridge artifacts written by Stage 3 for the Blender env (typed files only)
    "garment_mesh": "sim/garment_mesh.json",
    "fabric": "sim/fabric.json",
    # Stage 5: flats, tension, renders, video
    "flats": "flats.svg",
    "tension_map": "tension_map.png",
    "walk_video": "walk.mp4",
    # QA / bookkeeping
    "seam_qa": "qa/seam_qa.json",
    "cad_report": "qa/cad_report.json",
    "panels_report": "qa/panels_report.json",
    "manifest": "meta/run.json",
}

DIRECTORIES: tuple[str, ...] = ("input", "renders", "qa", "meta", "sim", "logs")

#: Ordered stage graph. Dependencies are declared, not inferred.
STAGES: tuple[str, ...] = ("spec", "panels", "cad", "avatar", "motion", "sim", "render", "flats")

STAGE_IO: dict[str, dict[str, tuple[str, ...]]] = {
    "spec": {"requires": (), "produces": ("spec",)},
    "panels": {"requires": ("spec",), "produces": ("panels_svg", "stitch_pairs")},
    "cad": {
        "requires": ("spec", "panels_svg", "stitch_pairs"),
        "produces": ("pattern_dxf", "pattern_pdf", "garment_mesh", "fabric"),
    },
    "avatar": {"requires": ("spec",), "produces": ("avatar",)},
    "motion": {"requires": ("avatar",), "produces": ("walk_motion",)},
    "sim": {
        "requires": ("avatar", "walk_motion", "garment_mesh", "fabric"),
        "produces": ("garment_glb",),
    },
    "render": {"requires": ("garment_glb",), "produces": ("tension_map", "walk_video")},
    "flats": {"requires": ("garment_mesh", "spec"), "produces": ("flats",)},
}

_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def slugify(text: str, limit: int = 40) -> str:
    slug = _SLUG_RE.sub("-", text.strip()).strip("-.")
    return (slug[:limit] or "job").lower()


@dataclass
class StageRecord:
    stage: str
    status: str  # "running" | "ok" | "failed" | "skipped"
    started_at: str | None = None
    finished_at: str | None = None
    duration_s: float | None = None
    env: str | None = None
    command: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def as_dict(self) -> dict:
        return {
            "stage": self.stage,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_s": self.duration_s,
            "env": self.env,
            "command": self.command,
            "artifacts": self.artifacts,
            "warnings": self.warnings,
            "error": self.error,
        }


class Workspace:
    """A single job directory. All paths are resolved beneath ``root``."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    # ---- construction --------------------------------------------------
    @classmethod
    def create(
        cls,
        runs_dir: str | Path = "workspace",
        job_id: str | None = None,
        input_path: str | Path | None = None,
    ) -> Workspace:
        if job_id is None:
            job_id = cls.default_job_id(input_path)
        ws = cls(Path(runs_dir) / slugify(job_id, limit=80))
        ws.root.mkdir(parents=True, exist_ok=True)
        for name in DIRECTORIES:
            (ws.root / name).mkdir(exist_ok=True)
        return ws

    @staticmethod
    def default_job_id(input_path: str | Path | None = None) -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        digest = "00000000"
        if input_path is not None:
            path = Path(input_path)
            try:
                if path.is_file():
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
                elif path.is_dir():
                    h = hashlib.sha256()
                    for child in sorted(p for p in path.rglob("*") if p.is_file()):
                        h.update(child.name.encode())
                        h.update(child.read_bytes())
                    digest = h.hexdigest()[:8]
            except OSError:
                pass
        return f"{stamp}-{digest}"

    @property
    def job_id(self) -> str:
        return self.root.name

    # ---- artifact access -----------------------------------------------
    def path(self, name: str) -> Path:
        try:
            rel = ARTIFACTS[name]
        except KeyError as exc:  # pragma: no cover - programming error
            raise KeyError(f"unknown artifact {name!r}") from exc
        return self.root / rel

    def rel(self, name: str) -> str:
        return ARTIFACTS[name]

    def has(self, name: str) -> bool:
        path = self.path(name)
        if name in {"renders"}:  # directory artifact
            return path.is_dir() and any(path.iterdir())
        return path.is_file() and path.stat().st_size > 0

    def require(self, *names: str, stage: str | None = None) -> None:
        missing = [n for n in names if not self.has(n)]
        if missing:
            raise MissingArtifact(missing, stage)

    def produced(self, stage: str) -> list[str]:
        return [n for n in STAGE_IO[stage]["produces"] if self.has(n)]

    # ---- manifest ------------------------------------------------------
    def manifest(self) -> dict:
        path = self.path("manifest")
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        return {
            "job_id": self.job_id,
            "pipeline_version": _version(),
            "created_at": _now(),
            "host": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
            },
            "stages": {},
            "warnings": [],
        }

    def write_manifest(self, manifest: Mapping) -> Path:
        path = self.path("manifest")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return path

    def record(self, record: StageRecord) -> None:
        manifest = self.manifest()
        manifest.setdefault("stages", {})[record.stage] = record.as_dict()
        manifest["updated_at"] = _now()
        self.write_manifest(manifest)

    def warn(self, message: str) -> None:
        manifest = self.manifest()
        warnings = manifest.setdefault("warnings", [])
        if message not in warnings:
            warnings.append(message)
        manifest["updated_at"] = _now()
        self.write_manifest(manifest)

    def stage_record(self, stage: str) -> dict | None:
        return self.manifest().get("stages", {}).get(stage)

    def log_path(self, stage: str) -> Path:
        path = self.root / "logs" / f"{stage}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    # ---- input staging -------------------------------------------------
    def stage_input(self, input_path: str | Path, mode: str) -> list[str]:
        """Copy raw input into ``input/`` and return the artifact names written."""
        source = Path(input_path)
        written: list[str] = []
        if source.is_dir():
            text_files = sorted(p for p in source.glob("*.txt"))
            images = sorted(
                p for p in source.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            )
            if text_files:
                (self.root / ARTIFACTS["prompt"]).write_text(
                    "\n\n".join(p.read_text(encoding="utf-8") for p in text_files),
                    encoding="utf-8",
                )
                written.append("prompt")
            for image in images:
                name = "sketch" if mode == "sketch" else "photo"
                target = self.path(name)
                if not target.exists():
                    target.write_bytes(image.read_bytes())
                    written.append(name)
                    break
        elif source.is_file():
            suffix = source.suffix.lower()
            if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
                name = "sketch" if mode == "sketch" else "photo"
                self.path(name).write_bytes(source.read_bytes())
                written.append(name)
                sidecar = source.with_suffix(".txt")
                if sidecar.is_file():
                    self.path("prompt").write_text(sidecar.read_text(encoding="utf-8"), encoding="utf-8")
                    written.append("prompt")
            else:
                self.path("prompt").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
                written.append("prompt")
        return written

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"Workspace({str(self.root)!r}, job_id={self.job_id!r})"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _version() -> str:
    from pipeline import __version__

    return __version__


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def elapsed(started: float) -> float:
    return round(time.perf_counter() - started, 3)


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}
