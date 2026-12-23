"""Render previews of ramp walk assets: an empty stage, or a mannequin mid-walk.

Run under Blender Python (or the pip `bpy`):
`python -m fitme.blender.stage preview_job.json` where the job is
{"kind": "stage"|"walk", "folder": "...", "report": "..."} — the preview lands as
preview.png next to the record it belongs to (fitme.rampwalk owns the records)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import numpy as np  # noqa: F401  (kept available for the scene helpers)


def _aim(cam, location, target) -> None:
    from mathutils import Vector

    cam.location = Vector(location)
    cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def _still(scene, cam, out: Path, pixels=(480, 270), samples: int = 8) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = pixels
    scene.render.image_settings.compression = 0
    scene.render.filepath = str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(write_still=True)


def render_stage_preview(stage: dict, out: Path) -> None:
    """The empty stage, seen from the first camera angle."""
    from fitme.blender.walk import _scene, stage_cuts

    scene, cam = _scene(stage)
    cut = stage_cuts(stage)[0]
    _aim(cam, cut.offset, (0, 0, 1.0))
    _still(scene, cam, out)


def render_walk_preview(type_record: dict, out: Path) -> None:
    """The type's mannequin mid-stride on the default stage."""
    from fitme.body.gait import Gait, Style
    from fitme.body.pose import skin, transforms
    from fitme.body.sizes import mannequin
    from fitme.blender.common import new_mesh
    from fitme.blender.walk import _flat, _scene

    # the eight-category records carry their own mannequin; older records used
    # age_group/sex — both keep working
    group = type_record.get("mannequin_group") or type_record.get("age_group") or "young_adults"
    sex = type_record.get("mannequin_sex") or type_record.get("sex") or "female"
    body = mannequin(group, sex, "M")
    gait = Gait(body, type_record["preset"], 24, style=Style(**type_record["style"]))
    pose, root = gait.pose(0.35 * gait.period)
    q, p = transforms(body, pose, root)
    scene, cam = _scene(None)
    body_o = new_mesh("body", skin(body, q, p), body.faces)
    _flat(body_o, (0.55, 0.42, 0.34), 0.75)
    chest = root + np.array((0, 0, 0.45 * body.stature))
    _aim(cam, root + np.array((3.9, -2.3, 1.55)), chest)
    _still(scene, cam, out)


def main(job_file: str) -> int:
    job = json.loads(Path(job_file).read_text())
    folder = Path(job["folder"])
    t0 = time.time()
    try:
        if job.get("kind") == "stage":
            stage = json.loads((folder / "stage.json").read_text())
            render_stage_preview(stage, folder / "preview.png")
        elif job.get("kind") == "walk":
            record = json.loads((folder / "walk.json").read_text())
            render_walk_preview(record, folder / "preview.png")
        else:
            raise ValueError("kind must be 'stage' or 'walk'")
        report = {"ok": True, "seconds": round(time.time() - t0, 1)}
    except Exception as e:
        report = {"ok": False, "faults": [f"{type(e).__name__}: {e}"],
                  "seconds": round(time.time() - t0, 1)}
    if job.get("report"):
        Path(job["report"]).write_text(json.dumps(report, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
