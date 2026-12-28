"""Blender-facing helpers shared by the Stage 4/5 modules.

Everything here assumes it is running inside Blender's Python
(``blender --background --python pipeline/blender/blender_pipeline.py``), except
:func:`load_json` / path helpers, which are also used by the no-Blender
``validate`` stage so the contract can be checked anywhere.

Scene scale: pattern data is centimetres, Blender works in metres. ``cm()`` is
the only conversion point, so a 1.74 m body is 174 cm of spec and cloth
thickness stays physically meaningful for the solver.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.workspace import ARTIFACTS  # noqa: E402  (after sys.path fix)

__all__ = [
    "ARTIFACTS",
    "REPO_ROOT",
    "Report",
    "bpy",
    "clear_scene",
    "cm",
    "ensure_dir",
    "job_path",
    "link_object",
    "load_json",
    "set_input",
    "try_ops",
]

UNIT = 0.01  # centimetres -> metres


def cm(value: float) -> float:
    """Centimetres (pattern space) to metres (Blender scene space)."""
    return float(value) * UNIT


def m_to_cm(value: float) -> float:
    return float(value) / UNIT


def job_path(workspace: str | Path, name: str) -> Path:
    return Path(workspace) / ARTIFACTS[name]


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def ensure_dir(path: str | Path) -> Path:
    target = Path(path)
    target.mkdir(parents=True, exist_ok=True)
    return target


@dataclass
class Report:
    """Per-stage report; written next to the artifacts so a run is auditable."""

    stage: str
    warnings: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
        print(f"  warn: {message}")

    def info(self, message: str) -> None:
        print(f"  {message}")

    def as_dict(self) -> dict:
        return {"stage": self.stage, "warnings": self.warnings, **self.details}

    def write(self, workspace: str | Path) -> Path:
        target = Path(workspace) / "qa" / f"blender_{self.stage}.json"
        ensure_dir(target.parent)
        target.write_text(json.dumps(self.as_dict(), indent=2) + "\n", encoding="utf-8")
        return target


def bpy():  # noqa: D401 - thin accessor
    """Import ``bpy`` lazily so this module stays importable outside Blender."""
    import bpy as _bpy  # type: ignore

    return _bpy


def clear_scene() -> None:
    module = bpy()
    module.ops.object.select_all(action="SELECT")
    module.ops.object.delete(use_global=False)
    for block in (module.meshes, module.materials, module.armatures, module.actions):
        for item in list(block):
            if item.users == 0:
                block.remove(item)


def link_object(obj) -> None:
    bpy().context.collection.objects.link(obj)


def set_input(node, name: str, value: Any, report: Report | None = None) -> bool:
    """Set a shader/node input if this Blender version has that socket name."""
    socket = node.inputs.get(name)
    if socket is None:
        if report:
            report.warn(f"node {node.name!r} has no input {name!r} in this Blender version")
        return False
    try:
        socket.default_value = value
        return True
    except (TypeError, ValueError) as exc:  # pragma: no cover - version drift
        if report:
            report.warn(f"could not set {node.name}.{name}: {exc}")
        return False


def try_ops(*candidates: tuple[str, dict], report: Report | None = None):
    """Call the first operator that exists; return its result or ``None``.

    Blender's operator surface moves between versions (MPFB2 vs MakeHuman vs
    Rigify, sewing springs vs welded seams), so every risky call goes through
    here and a missing operator produces a warning instead of a crash.
    """
    module = bpy()
    for name, kwargs in candidates:
        parts = name.split(".")
        target: Any = module.ops
        try:
            for part in parts:
                target = getattr(target, part)
        except AttributeError:
            continue
        try:
            return target(**kwargs)
        except (RuntimeError, TypeError) as exc:
            if report:
                report.warn(f"operator {name} failed: {exc}")
            continue
    if report:
        report.warn(f"none of these operators are available: {[c[0] for c in candidates]}")
    return None


def enable_addon(candidates: Iterable[str], report: Report | None = None) -> str | None:
    module = bpy()
    for name in candidates:
        try:
            module.ops.preferences.addon_enable(module=name)
            return name
        except Exception:  # noqa: BLE001 - addon_enable raises RuntimeError usually
            continue
    if report:
        report.warn(f"addon(s) not found: {list(candidates)}")
    return None


def require_artifacts(workspace: str | Path, names: Sequence[str], stage: str) -> None:
    from pipeline.workspace import MissingArtifact

    missing = [name for name in names if not job_path(workspace, name).exists()]
    if missing:
        raise MissingArtifact(missing, stage=stage)


def scene_units(scale_length: float = 1.0) -> None:
    module = bpy()
    scene = module.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = scale_length
    scene.unit_settings.length_unit = "CENTIMETERS"
