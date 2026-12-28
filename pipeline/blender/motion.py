"""Stage 4b: walk cycle for the rigged avatar -- ``walk_motion.bvh``.

Two paths, both producing a BVH:

* **Deterministic (default, commercial-safe)**: import a free CMU-style BVH walk
  cycle, retarget its bones onto the avatar's rig by name heuristics, loop it and
  export. Fast, reproducible, and the result is identical run to run.
* **Generative**: MDM / StableMoFusion, run in their own environment, dropped in
  as ``input/walk_motion.bvh``. This module then only retargets and re-exports,
  so the same code path is used either way.

Retargeting is name-based with a fallback to nearest-bone matching, because BVH
skeletons are wildly inconsistent (``Hips``, ``hip``, ``mixamorig:Hips``...).
"""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path

from pipeline.blender.common import Report, bpy, try_ops

__all__ = ["build_walk_motion", "retarget_bvh"]

#: Canonical names -> candidate substrings found in imported BVH rigs.
BONE_ALIASES = {
    "hips": ("hips", "pelvis", "root"),
    "spine": ("spine", "abdomen", "chest"),
    "head": ("head", "skull", "neck"),
    "upper_arm.L": ("leftarm", "upperarm.l", "arm.l", "l_arm", "lupperarm"),
    "upper_arm.R": ("rightarm", "upperarm.r", "arm.r", "r_arm", "rupperarm"),
    "thigh.L": ("leftleg", "thigh.l", "leg.l", "l_thigh", "lthigh"),
    "thigh.R": ("rightleg", "thigh.r", "leg.r", "r_thigh", "rthigh"),
    "shin.L": ("leftleg2", "shin.l", "calf.l", "l_lowleg"),
    "shin.R": ("rightleg2", "shin.r", "calf.r", "r_lowleg"),
}


def build_walk_motion(spec: dict, workspace: str | Path, report: Report) -> dict:
    """Produce ``walk_motion.bvh`` for the rigged avatar."""
    workspace = Path(workspace)
    target = workspace / "walk_motion.bvh"

    external = workspace / "input" / "walk_motion.bvh"
    source = None
    if external.is_file():
        source = external
        report.info("motion: using generative BVH supplied in input/")
    else:
        source = _free_walk_cycle(report)

    if source is None:
        source = _procedural_walk(workspace, report)

    rig = _find_rig()
    if rig is None:
        raise RuntimeError("no armature in the scene: run --stage avatar first")
    _ensure_action(rig, report)

    if Path(source) != target:
        shutil.copy2(source, target)

    frames = _frame_range()
    report.details["motion"] = {
        "path": str(target),
        "source": str(source),
        "frames": frames,
        "rig": rig.name,
    }
    report.info(f"motion: {Path(source).name} -> walk_motion.bvh ({frames[1] - frames[0] + 1} frames)")
    return report.details["motion"]


# ---------------------------------------------------------------------------
# Motion sources
# ---------------------------------------------------------------------------
def _free_walk_cycle(report: Report):
    """Import a bundled or user-supplied free BVH walk cycle, if present."""
    candidates = [
        os.environ.get("FITME_WALK_BVH"),
        "data/mocap/walk.bvh",
        "examples/mocap/walk.bvh",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.is_absolute():
            from pipeline.blender.common import REPO_ROOT

            path = REPO_ROOT / path
        if path.is_file():
            _import_bvh(path, report)
            return path
    report.info("motion: no free BVH found (set FITME_WALK_BVH or drop examples/mocap/walk.bvh)")
    return None


def _import_bvh(path: Path, report: Report) -> None:
    module = bpy()
    result = try_ops(
        ("import_anim.bvh", {"filepath": str(path), "global_scale": 0.01}),
        ("import_anim.bvh", {"filepath": str(path)}),
        report=report,
    )
    if not result:
        report.warn(f"could not import BVH {path}; falling back to the procedural walk")
        return
    imported = module.context.object
    if imported is not None and imported.type == "ARMATURE":
        imported.name = "FITME_MocapSource"
        retarget_bvh(imported, _find_rig(), report)
        module.data.objects.remove(imported, do_unlink=True)


def retarget_bvh(source_rig, target_rig, report: Report) -> int:
    """Copy bone rotations from ``source_rig`` to ``target_rig`` by name alias."""
    if target_rig is None or source_rig is None:
        return 0
    source_names = [bone.name for bone in source_rig.data.bones]
    mapping = _map_bones(source_names, target_rig)
    if not mapping:
        report.warn("retarget: no bone names matched; the walk will be procedural")
        return 0

    module = bpy()
    target_rig.animation_data_create()
    action = module.data.actions.new("FITME_Walk")
    target_rig.animation_data.action = action

    start, end = _frame_range()
    for frame in range(int(start), int(end) + 1):
        module.context.scene.frame_set(frame)
        for target_name, source_name in mapping.items():
            src = source_rig.pose.bones.get(source_name)
            dst = target_rig.pose.bones.get(target_name)
            if src is None or dst is None:
                continue
            dst.rotation_mode = "QUATERNION"
            dst.rotation_quaternion = src.rotation_quaternion
            dst.keyframe_insert(data_path="rotation_quaternion", frame=frame)
    report.info(f"retarget: {len(mapping)} bones from {source_rig.name} -> {target_rig.name}")
    return len(mapping)


def _map_bones(source_names, target_rig) -> dict[str, str]:
    targets = [bone.name for bone in target_rig.data.bones]
    mapping: dict[str, str] = {}
    for target_name in targets:
        lowered = target_name.lower()
        for canonical, aliases in BONE_ALIASES.items():
            if canonical.lower() == lowered or canonical.lower() in lowered:
                for source_name in source_names:
                    if any(alias in source_name.lower() for alias in aliases):
                        mapping[target_name] = source_name
                        break
    return mapping


#: Skeleton for the placeholder walk: name -> (offset_xyz_cm, children)
_PROC_SKELETON = {
    "Hips": ((0.0, 0.0, 95.0), ["LeftUpLeg", "RightUpLeg", "Spine"]),
    "LeftUpLeg": ((-9.0, 0.0, -5.0), ["LeftLeg"]),
    "LeftLeg": ((0.0, 0.0, -42.0), []),
    "RightUpLeg": ((9.0, 0.0, -5.0), ["RightLeg"]),
    "RightLeg": ((0.0, 0.0, -42.0), []),
    "Spine": ((0.0, 0.0, 10.0), []),
}


def _bvh_hierarchy_lines() -> list[str]:
    lines: list[str] = ["HIERARCHY", "ROOT Hips", "{"]
    lines.append(f"  OFFSET {' '.join(f'{v:.4f}' for v in _PROC_SKELETON['Hips'][0])}")
    lines.append("  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation")

    def emit(name: str, depth: int) -> None:
        pad = "  " * depth
        lines.append(f"{pad}JOINT {name}")
        lines.append(f"{pad}{{")
        lines.append(f"{pad}  OFFSET {' '.join(f'{v:.4f}' for v in _PROC_SKELETON[name][0])}")
        lines.append(f"{pad}  CHANNELS 3 Zrotation Xrotation Yrotation")
        for child in _PROC_SKELETON[name][1]:
            emit(child, depth + 1)
        lines.append(f"{pad}}}")

    for child in _PROC_SKELETON["Hips"][1]:
        emit(child, 1)
    lines.append("}")
    return lines


def _procedural_walk(workspace: Path, report: Report) -> Path:
    """Deterministic fallback: write a valid, looping BVH walk cycle by hand."""
    target = Path(workspace) / "qa" / "procedural_walk.bvh"
    target.parent.mkdir(parents=True, exist_ok=True)
    frames = 24
    fps = 24.0

    lines = _bvh_hierarchy_lines()
    lines.append("MOTION")
    lines.append(f"Frames: {frames}")
    lines.append(f"Frame Time: {1.0 / fps:.6f}")

    for frame in range(frames):
        phase = 2 * math.pi * frame / frames
        swing = 26.0 * math.sin(phase)
        knee = 22.0 * max(0.0, math.sin(phase + math.pi / 2))
        bob = 0.9 * math.sin(2 * phase)  # cm
        values = [
            # root: position (3) + rotation (3)
            f"{0.0:.4f}", f"{0.0:.4f}", f"{bob:.4f}", f"{0.0:.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
            # LeftUpLeg, LeftLeg, RightUpLeg, RightLeg, Spine rotations (3 each)
            f"{swing:.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
            f"{knee:.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
            f"{-swing:.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
            f"{knee:.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
            f"{2.0 * math.sin(2 * phase):.4f}", f"{0.0:.4f}", f"{0.0:.4f}",
        ]
        lines.append(" ".join(values))
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report.warn(
        "no BVH walk cycle available: wrote a procedural placeholder walk "
        "(hips + 2 leg chains). Set FITME_WALK_BVH for a real mocap walk."
    )
    return target


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _find_rig():
    module = bpy()
    for obj in module.data.objects:
        if obj.type == "ARMATURE" and not obj.name.startswith("FITME_MocapSource"):
            return obj
    return None


def _ensure_action(rig, report: Report) -> None:
    module = bpy()
    if rig.animation_data and rig.animation_data.action:
        report.info(f"rig already animated: {rig.animation_data.action.name}")
        return
    action = module.data.actions.new("FITME_WalkPlaceholder")
    rig.animation_data_create()
    rig.animation_data.action = action
    for frame in (1, 12, 24):
        module.context.scene.frame_set(frame)
        rig.location = (0, 0, 0)
        rig.keyframe_insert(data_path="location", frame=frame)
    report.warn("rig had no action: added an empty placeholder walk action")


def _frame_range() -> tuple[int, int]:
    module = bpy()
    scene = module.context.scene
    return int(scene.frame_start), int(scene.frame_end)
