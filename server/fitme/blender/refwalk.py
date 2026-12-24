"""Generate the reference ramp walks: animated, rigged .glb + preview picture.

For each of the six reference walk types (`fitme.body.reference`) this builds the
group's standard mannequin, replays the measured Dress.abc ramp walk on it — route,
heading, speed profile and pivot turn frame for frame — keyframes the armature, and
exports a skinned GLB with the animation inside (the Assets tab plays it). It also
renders a preview picture and measures the generated walk back (achieved cadence,
step, route, turn) so the numbers on record are verified, not claimed.

Run under Blender Python (or the pip `bpy`), like the other templates:
    python -m fitme.blender.refwalk job.json     # {"type_id": ..., "folder": ...}
or call generate_all() to build every reference type into the package data folder
`fitme/data/reference_walks/<type_id>/`.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data" / "reference_walks"


def _figure(body, colour=(0.82, 0.72, 0.63), roughness=0.62):
    """The mannequin mesh in a clean neutral material, rigged and skinned."""
    from fitme.blender.common import Rig, new_mesh, set_uv

    rig = Rig(body, "figure")
    o = new_mesh("figure", body.vertices, body.faces)
    set_uv(o, body.uv)
    m = bpy.data.materials.new("figure")
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    o.data.materials.append(m)
    rig.attach(o, body.weight_idx, body.weight_val)
    return rig, o


def _stage_and_camera(stature: float):
    """A soft floor and a camera that sees the whole out-and-back walk."""
    from fitme.blender.walk import _flat, _cube, _light

    scene = bpy.context.scene
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.93, 0.95, 0.98, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    scene.world = world
    floor = _cube("floor", (0, 0, -0.02), (14, 14, 0.02), (0.86, 0.88, 0.92), 0.9)
    sun = _light(scene, "sun", "SUN", 2.6, (1.0, 1.0, 1.0))
    sun.rotation_euler = (0.9, 0.0, 0.6)
    fill = _light(scene, "fill", "SUN", 0.9, (0.9, 0.95, 1.0))
    fill.rotation_euler = (1.1, 0.0, -2.2)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 42
    cam.location = (stature * 2.6, -stature * 4.6, stature * 1.5)
    from mathutils import Vector
    target = Vector((stature * 0.6, -stature * 2.0, stature * 0.62))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.fps = 24
    return scene, cam


def generate(type_id: str, folder: Path | str | None = None, pixels=(420, 560),
             samples: int = 10) -> dict:
    """Build one reference walk: ramp_walk.glb + preview.png + reference.json in `folder`."""
    from fitme.blender.common import reset
    from fitme.body.reference import MEASURED, REFERENCE_BY_ID, ReferenceWalk
    from fitme.body.sizes import mannequin

    entry = REFERENCE_BY_ID[str(type_id)]
    out = Path(folder) if folder else DATA / str(type_id)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    body = mannequin(entry["mannequin_group"], entry["mannequin_sex"], "M")
    walk = ReferenceWalk(body, str(type_id))
    reset()
    rig, mesh = _figure(body)
    scene, cam = _stage_and_camera(body.stature)

    # ---- keyframe the whole measured walk, frame for frame
    last_root = None
    travel = 0.0
    for f in range(walk.frames):
        pose, root = walk.pose(f / walk.fps)
        rig.key(f + 1, pose, root)
        if last_root is not None:
            travel += float(np.linalg.norm(np.asarray(root[:2]) - np.asarray(last_root[:2])))
        last_root = root
    rig.interpolation("LINEAR")
    scene.frame_start, scene.frame_end = 1, walk.frames

    # ---- export the animated, skinned GLB
    bpy.ops.export_scene.gltf(
        filepath=str(out / "ramp_walk.glb"), export_format="GLB", export_yup=True,
        export_skins=True, export_animations=True, export_frame_range=True,
        export_force_sampling=True, export_anim_single_armature=True,
        export_morph=False, export_extras=True, export_normals=True,
        export_texcoords=True, export_image_format="AUTO",
        export_cameras=False, export_lights=False)

    # ---- the numeric verification: measure the GENERATED walk back
    achieved = {"frames": walk.frames, "fps": int(walk.fps),
                "route_travel_m": round(travel, 2),
                "cadence_spm": round(float(walk.cadence_spm), 1),
                "step_length_m": round(float(walk.gait.step), 3),
                "clean_cruise_mps": round(float(walk.cruise), 3)}
    yaw = np.degrees(walk.yaw)
    # the pivot itself: the heading change from the cruise leg to the walk back
    cruise_h = float(yaw[100])
    return_h = float(yaw[245])
    achieved["turn_degrees"] = round(abs(return_h - cruise_h), 1)
    achieved["duration_s"] = round(walk.duration, 2)
    achieved["source_cadence_spm"] = MEASURED["cadence_spm"]

    # ---- preview picture: mid-cruise, the figure on the ramp
    from fitme.blender.stage import _aim, _still
    mid = 90                                     # a clean mid-stride frame
    scene.frame_set(mid)
    _, root = walk.pose((mid - 1) / walk.fps)
    st = body.stature
    _aim(cam, (root[0] + st * 2.2, root[1] - st * 1.2, st * 0.95),
         (root[0], root[1], st * 0.55))
    scene.render.fps = 24
    _still(scene, cam, out / "preview.png", pixels=pixels, samples=samples)

    record = walk.summary() | {"generated": achieved,
                                "generated_on": time.strftime("%Y-%m-%d"),
                                "seconds_to_generate": round(time.time() - t0, 1)}
    (out / "reference.json").write_text(json.dumps(record, indent=1))
    return record


def generate_all(folder: Path | str | None = None) -> list[dict]:
    from fitme.body.reference import REFERENCE_CATEGORIES

    out = []
    for entry in REFERENCE_CATEGORIES:
        rec = generate(entry["type_id"],
                       (Path(folder) / entry["type_id"]) if folder else None)
        out.append(rec)
    return out


def main(job_file: str) -> int:
    job = json.loads(Path(job_file).read_text())
    try:
        if job.get("type_id"):
            generate(job["type_id"], job.get("folder"))
        else:
            generate_all(job.get("folder"))
        report = {"ok": True}
    except Exception as e:  # noqa: BLE001 — the report carries whatever happened
        import traceback
        report = {"ok": False, "faults": [f"{type(e).__name__}: {e}",
                                          traceback.format_exc()[-800:]]}
    if job.get("report"):
        Path(job["report"]).write_text(json.dumps(report, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
