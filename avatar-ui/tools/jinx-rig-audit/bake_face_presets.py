#!/usr/bin/env python3
"""Bake XP facial-bone poses to shape keys (the face is bone-driven: the audit
found a full Rigify facial bone rig but ZERO ARKit/viseme shape keys).

Usage (Blender binary mode, on a COPY of the blend — the source is never saved):
  blender --background XP_Jinx_Rig_COPY.blend \
      --python avatar-ui/tools/jinx-rig-audit/bake_face_presets.py -- \
      --render-dir face-renders

What it does:
  1. For every preset (required runtime morphs, emotion presets, Oculus-style
     visemes): poses the facial CONTROL bones with small world-space offsets
     (character axes are derived from the DEF-foot->DEF-toe direction, so the
     preset table is written as forward/up/side metres, side+ = character left),
     evaluates the depsgraph, and captures the deformed vertices of every
     character mesh as a new shape key.
  2. Saves a NEW file `<source>_BAKED.blend` next to the input (asserted to
     differ from the input path — the input blend is never overwritten).
  3. Optionally renders one PNG per preset (--render-dir) so the blind-authored
     offsets can be visually calibrated. FIRST PASS: expect to iterate —
     check the contact renders, adjust the PRESETS table, re-run.

Then export the baked copy (Head object -> `face`, bones renamed via
bone-mapping.json) with export_jinx_glb.py.

Preset offsets are translations of control bones only (Rigify face controls
are FK locators; DEF bones copy ORG transforms which copy the controls).
World->bone-local conversion uses each bone's rest matrix rotation.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path

# --------------------------------------------------------------------------
# Preset table. Each move: (control_bone, (forward, up, side)) in metres,
# character space: forward = facing (toe direction), up = +Z, side+ = LEFT.
# `pair()` mirrors L/R; `fan()` applies one delta to a bone series.
# --------------------------------------------------------------------------

def pair(left: str, right: str, f=0.0, u=0.0, s=0.0):
    return [(left, (f, u, s)), (right, (f, u, -s))]


def fan(bones, f=0.0, u=0.0, s=0.0):
    return [(b, (f, u, s)) for b in bones]


LIP_T_L, LIP_T_R = ["lip.T.L.001", "lip.T.L.001"], ["lip.T.R.001", "lip.T.R.001"]
LIP_B_L, LIP_B_R = ["lip.B.L.001", "lip.B.L.001"], ["lip.B.R.001", "lip.B.R.001"]
BROW_B_L = [f"brow.B.L.{i:03d}" if i else "brow.B.L" for i in range(5)]
BROW_B_R = [f"brow.B.R.{i:03d}" if i else "brow.B.R" for i in range(5)]
BROW_T_L = [f"brow.T.L.{i:03d}" if i else "brow.T.L" for i in range(4)]
BROW_T_R = [f"brow.T.R.{i:03d}" if i else "brow.T.R" for i in range(4)]
LID_T_L = [f"lid.T.L.{i:03d}" if i else "lid.T.L" for i in range(4)]
LID_T_R = [f"lid.T.R.{i:03d}" if i else "lid.T.R" for i in range(4)]
LID_B_L = [f"lid.B.L.{i:03d}" if i else "lid.B.L" for i in range(4)]
LID_B_R = [f"lid.B.R.{i:03d}" if i else "lid.B.R" for i in range(4)]

jaw_open = [
    ("jaw_master", (-0.004, -0.020, 0.0)), ("jaw", (0.0, -0.010, 0.0)),
    ("chin", (-0.002, -0.014, 0.0)), ("chin.001", (0.0, -0.010, 0.0)),
] + pair("chin.L", "chin.R", u=-0.008) + fan(LIP_B_L + LIP_B_R, u=-0.011) \
    + [("lip.B", (0.0, -0.012, 0.0)), ("tongue", (0.0, -0.004, 0.0))]

PRESETS: dict[str, list] = {
    # --- morphs AvatarRig.ts requires -----------------------------------
    "jawOpen": jaw_open,
    "eyeBlinkL": fan(LID_T_L, f=0.001, u=-0.007) + fan(LID_B_L, u=0.0025),
    "eyeBlinkR": fan(LID_T_R, f=0.001, u=-0.007) + fan(LID_B_R, u=0.0025),
    "eyeBlink": fan(LID_T_L + LID_T_R, f=0.001, u=-0.007) + fan(LID_B_L + LID_B_R, u=0.0025),
    "browInnerUp": (
        [("brow.B.L.001", (0, 0.006, 0)), ("brow.B.L.002", (0, 0.009, 0)),
         ("brow.B.L.003", (0, 0.007, 0)), ("brow.B.L.004", (0, 0.004, 0)),
         ("brow.T.L.001", (0, 0.005, 0)), ("brow.T.L.002", (0, 0.005, 0))]
        + [("brow.B.R.001", (0, 0.006, 0)), ("brow.B.R.002", (0, 0.009, 0)),
           ("brow.B.R.003", (0, 0.007, 0)), ("brow.B.R.004", (0, 0.004, 0)),
           ("brow.T.R.001", (0, 0.005, 0)), ("brow.T.R.002", (0, 0.005, 0))]
    ),
    "mouthSmileL": [
        ("lip.B.L.001", (0.001, 0.005, 0.005)), ("lip.B.L.001", (0.0, 0.003, 0.003)),
        ("lip.T.L.001", (0.0, 0.003, 0.004)), ("lip.T.L.001", (0.0, 0.002, 0.002)),
        ("cheek.B.L.001", (0.0, 0.003, 0.002)),
    ],
    "mouthFunnel": [
        ("lip.T", (0.008, -0.002, 0.0)), ("lip.B", (0.008, 0.003, 0.0)),
    ] + pair("lip.T.L.001", "lip.T.R.001", f=0.006) + pair("lip.B.L.001", "lip.B.R.001", f=0.006, u=0.002)
      + pair("lip.T.L.001", "lip.T.R.001", f=0.005, s=-0.002)
      + pair("lip.B.L.001", "lip.B.R.001", f=0.005, s=-0.002),
    "mouthPucker": [
        ("lip.T", (0.005, -0.001, 0.0)), ("lip.B", (0.005, 0.002, 0.0)),
    ] + pair("lip.T.L.001", "lip.T.R.001", f=0.003, s=-0.004)
      + pair("lip.B.L.001", "lip.B.R.001", f=0.003, s=-0.004)
      + pair("lip.T.L.001", "lip.T.R.001", f=0.002) + pair("lip.B.L.001", "lip.B.R.001", f=0.002),
    "mouthRollLower": [
        ("lip.B", (-0.004, -0.004, 0.0)),
    ] + pair("lip.B.L.001", "lip.B.R.001", f=-0.003, u=-0.003)
      + pair("lip.B.L.001", "lip.B.R.001", f=-0.002, u=-0.002),
    # --- emotion presets ---------------------------------------------------
    "emo_happy": [
        ("lip.B.L.001", (0.001, 0.005, 0.005)), ("lip.B.R.001", (0.001, 0.005, -0.005)),
        ("lip.B.L.001", (0.0, 0.003, 0.003)), ("lip.B.R.001", (0.0, 0.003, -0.003)),
        ("lip.T.L.001", (0.0, 0.003, 0.004)), ("lip.T.R.001", (0.0, 0.003, -0.004)),
        ("cheek.B.L.001", (0.0, 0.003, 0.002)), ("cheek.B.R.001", (0.0, 0.003, -0.002)),
        ("cheek.T.L.001", (0.0, 0.003, 0.0)), ("cheek.T.R.001", (0.0, 0.003, 0.0)),
        ("brow.B.L.002", (0.0, 0.003, 0.0)), ("brow.B.R.002", (0.0, 0.003, 0.0)),
        ("jaw", (0.0, -0.004, 0.0)),
    ] + fan(LID_B_L + LID_B_R, u=0.002),
    "emo_smirk": [
        ("lip.B.R.001", (0.001, 0.006, -0.005)), ("lip.B.R.001", (0.0, 0.004, -0.003)),
        ("lip.T.R.001", (0.0, 0.002, -0.003)), ("brow.B.R.002", (0.0, -0.002, 0.0)),
    ],
    "emo_curious": [
        ("brow.B.L.002", (0.0, 0.006, 0.0)), ("brow.B.R.002", (0.0, 0.006, 0.0)),
        ("brow.B.L.001", (0.0, 0.004, 0.0)), ("brow.B.R.001", (0.0, 0.004, 0.0)),
        ("brow.B.L.003", (0.0, 0.004, 0.0)), ("brow.B.R.003", (0.0, 0.004, 0.0)),
    ] + fan(LID_T_L + LID_T_R, u=0.002),
    "emo_surprised": (
        fan(BROW_B_L + BROW_B_R, u=0.009) + fan(BROW_T_L + BROW_T_R, u=0.006)
        + [("jaw_master", (-0.003, -0.016, 0.0)), ("chin", (0.0, -0.012, 0.0)),
           ("lip.B", (0.0, -0.008, 0.0)), ("lip.T", (0.003, 0.002, 0.0))]
        + fan(LID_T_L + LID_T_R, u=0.003)
    ),
    "emo_serious": [
        ("brow.B.L.002", (0.0, -0.005, 0.0)), ("brow.B.R.002", (0.0, -0.005, 0.0)),
        ("brow.B.L.003", (0.0, -0.004, 0.0)), ("brow.B.R.003", (0.0, -0.004, 0.0)),
        ("lip.T", (0.0, -0.002, 0.0)), ("lip.B", (0.0, 0.002, 0.0)),
    ] + pair("lip.T.L.001", "lip.T.R.001", s=-0.002) + pair("lip.B.L.001", "lip.B.R.001", s=-0.002),
    "emo_angry": (
        fan(BROW_B_L + BROW_B_R, u=-0.007) + fan(BROW_T_L + BROW_T_R, u=-0.004)
        + [("brow.B.L.002", (0.0, -0.002, 0.0)), ("brow.B.R.002", (0.0, -0.002, 0.0)),
           ("lip.T", (0.0, -0.002, 0.0)), ("lip.B", (0.0, 0.002, 0.0)),
           ("nose.L.001", (0.0, 0.002, -0.0015)), ("nose.R.001", (0.0, 0.002, 0.0015)),
           ("jaw_master", (0.0, -0.002, 0.0))]
        + fan(LID_T_L + LID_T_R, u=-0.003)
        + pair("lip.B.L.001", "lip.B.R.001", u=-0.003)
    ),
    "emo_sad": [
        ("brow.B.L.002", (0.0, 0.007, 0.0)), ("brow.B.R.002", (0.0, 0.007, 0.0)),
        ("brow.B.L.003", (0.0, 0.005, 0.0)), ("brow.B.R.003", (0.0, 0.005, 0.0)),
        ("brow.B.L.004", (0.0, -0.003, 0.0)), ("brow.B.R.004", (0.0, -0.003, 0.0)),
        ("lip.B", (0.0, -0.002, 0.0)),
    ] + pair("lip.B.L.001", "lip.B.R.001", u=-0.004) + fan(LID_B_L + LID_B_R, u=-0.002),
    # --- Oculus-style visemes (runtime lipsync maps phonemes onto these) ----
    "visPP": [("lip.T", (0.0, -0.0035, 0.0)), ("lip.B", (0.0, 0.0035, 0.0))]
             + pair("lip.T.L.001", "lip.T.R.001", u=-0.003) + pair("lip.B.L.001", "lip.B.R.001", u=0.003),
    "visFF": [("lip.B", (0.001, 0.004, 0.0))] + pair("lip.B.L.001", "lip.B.R.001", u=0.003),
    "visTH": [("tweak_tongue.002", (0.009, 0.005, 0.0)), ("tweak_tongue.001", (0.004, 0.003, 0.0)),
              ("jaw", (0.0, -0.006, 0.0))],
    "visDD": [("jaw", (0.0, -0.007, 0.0)), ("tweak_tongue.002", (0.002, 0.004, 0.0)),
              ("tweak_tongue.001", (0.0, 0.002, 0.0))],
    "visKK": [("jaw", (0.0, -0.009, 0.0)), ("tweak_tongue.002", (-0.005, -0.002, 0.0)),
              ("tongue", (-0.003, -0.001, 0.0))],
    "visCH": [("jaw", (0.0, -0.010, 0.0)), ("tweak_tongue.001", (0.0, 0.002, 0.0)),
              ("lip.T", (0.003, -0.001, 0.0)), ("lip.B", (0.003, 0.001, 0.0))],
    "visSS": [("jaw", (0.0, -0.004, 0.0)), ("lip.B", (0.0, 0.002, 0.0))]
             + pair("lip.B.L.001", "lip.B.R.001", s=0.003)
             + pair("lip.T.L.001", "lip.T.R.001", s=0.003),
    "visNN": [("tweak_tongue.002", (0.0, 0.006, 0.0)), ("tweak_tongue.001", (0.0, 0.004, 0.0)),
              ("jaw", (0.0, -0.005, 0.0))],
    "visRR": [("tweak_tongue.002", (-0.004, 0.005, 0.0)), ("tweak_tongue.001", (-0.002, 0.003, 0.0)),
              ("jaw", (0.0, -0.007, 0.0)), ("lip.B", (0.002, 0.0, 0.0))],
    "visAA": [("jaw_master", (0.0, -0.018, 0.0)), ("jaw", (0.0, -0.010, 0.0)),
              ("chin", (0.0, -0.013, 0.0)), ("lip.B", (0.0, -0.010, 0.0)),
              ("lip.T", (0.0, 0.002, 0.0)), ("tongue", (0.0, -0.003, 0.0))],
    "visIH": [("jaw", (0.0, -0.007, 0.0)), ("lip.B", (0.0, -0.004, 0.0)),
              ("lip.T", (0.0, 0.002, 0.0))]
             + pair("lip.B.L.001", "lip.B.R.001", s=0.005)
             + pair("lip.T.L.001", "lip.T.R.001", s=0.004),
    "visOH": [("jaw", (0.0, -0.010, 0.0)), ("lip.T", (0.007, -0.002, 0.0)),
              ("lip.B", (0.007, 0.002, 0.0))]
             + pair("lip.T.L.001", "lip.T.R.001", s=-0.003)
             + pair("lip.B.L.001", "lip.B.R.001", s=-0.003),
    "visOU": [("jaw", (0.0, -0.008, 0.0)), ("lip.T", (0.008, 0.0, 0.0)),
              ("lip.B", (0.008, 0.0, 0.0))]
             + pair("lip.T.L.001", "lip.T.R.001", f=0.004, s=-0.005)
             + pair("lip.B.L.001", "lip.B.R.001", f=0.004, s=-0.005),
    "visE": [("jaw", (0.0, -0.006, 0.0)), ("lip.B", (0.0, -0.003, 0.0))]
            + pair("lip.B.L.001", "lip.B.R.001", s=0.003),
}


# --------------------------------------------------------------------------
def reset_pose(arm) -> None:
    for pb in arm.pose.bones:
        try:
            pb.location = (0.0, 0.0, 0.0)
        except Exception:
            pass
        try:
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        except Exception:
            pass
        try:
            pb.rotation_euler = (0.0, 0.0, 0.0)
        except Exception:
            pass
        try:
            pb.scale = (1.0, 1.0, 1.0)
        except Exception:
            pass


def character_axes(bpy, arm):
    from mathutils import Vector
    foot = arm.data.bones["DEF-foot.L"].head_local.copy()
    toe = arm.data.bones["DEF-toe.L"].head_local.copy()
    fwd = toe - foot
    fwd.z = 0.0
    if fwd.length < 1e-6:
        fwd = Vector((0.0, 1.0, 0.0))
    fwd.normalize()
    up = Vector((0.0, 0.0, 1.0))
    side = up.cross(fwd)  # character's left (verified: facing +Y -> left is -X)
    side.normalize()
    return fwd, up, side


def target_meshes(bpy, arm):
    out = []
    for obj in bpy.data.objects:
        if obj.type != "MESH" or obj.name.startswith(("WGT-", "Circle", "Cube")):
            continue
        skinned = any(md.type == "ARMATURE" and getattr(md, "object", None) == arm
                      for md in obj.modifiers)
        if obj.parent != arm and not skinned:
            continue
        try:
            obj.data.calc_loop_triangles()
            if not obj.data.loop_triangles:
                continue
        except Exception:
            continue
        out.append(obj)
    return out


def capture(bpy, targets):
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for obj in targets:
        eo = obj.evaluated_get(dg)
        em = eo.to_mesh()
        try:
            if len(em.vertices) != len(obj.data.vertices):
                print(f"[bake] WARNING {obj.name}: evaluated verts {len(em.vertices)} "
                      f"!= mesh verts {len(obj.data.vertices)} (topology-changing modifier?) — skipped")
                continue
            out[obj.name] = [v.co.copy() for v in em.vertices]
        finally:
            eo.to_mesh_clear()
    return out


def write_keys(bpy, targets_by_name, captured, rest, preset_name):
    stats = {}
    for name, coords in captured.items():
        obj = targets_by_name[name]
        mesh = obj.data
        ref = rest.get(name)
        if ref is None or len(ref) != len(coords):
            continue
        max_mm = max((c - r).length for c, r in zip(coords, ref)) * 1000.0
        if max_mm < 0.01:  # <0.01 mm: pose does not move this mesh — no key wasted
            continue
        if not mesh.shape_keys:
            obj.shape_key_add(name="Basis", from_mix=False)
        existing = mesh.shape_keys.key_blocks.get(preset_name)
        if existing is not None:
            mesh.shape_keys.key_blocks.remove(existing)
        kb = obj.shape_key_add(name=preset_name, from_mix=False)
        kb.slider_min, kb.slider_max, kb.value = 0.0, 1.0, 0.0
        for i, co in enumerate(coords):
            kb.data[i].co = co
        stats[name] = round(max_mm, 2)
    return stats


def apply_preset(bpy, arm, moves, axes, missing: set):
    from mathutils import Vector
    fwd, up, side = axes
    for bone_name, (f, u, s) in moves:
        pb = arm.pose.bones.get(bone_name)
        if pb is None:
            missing.add(bone_name)
            continue
        world = fwd * f + up * u + side * s
        if world.length == 0:
            continue
        try:
            local = pb.bone.matrix_local.to_3x3().inverted() @ world
            pb.location = Vector(pb.location) + local
        except Exception as exc:
            print(f"[bake] WARNING could not move {bone_name}: {exc!r}")
    bpy.context.view_layer.update()


def render_presets(bpy, arm, targets, axes, render_dir: Path, preset_names, rest_head_center):
    """Best-effort EEVEE contact renders. Any failure aborts renders only —
    the baked keys are already saved by the caller before this runs."""
    from mathutils import Vector
    scene = bpy.context.scene
    render_dir.mkdir(parents=True, exist_ok=True)
    saved = {"engine": scene.render.engine, "camera": scene.camera,
             "filepath": scene.render.filepath,
             "res": (scene.render.resolution_x, scene.render.resolution_y)}
    hidden = []
    cam = scene.camera
    created_cam = None
    try:
        for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            try:
                scene.render.engine = engine
                break
            except Exception:
                continue
        scene.render.resolution_x = scene.render.resolution_y = 512
        scene.render.resolution_percentage = 100
        fwd, up, side = axes
        # Always use a throwaway camera so a scene camera (if any) is untouched.
        cam_data = bpy.data.cameras.new("bake_cam")
        cam_data.lens = 55
        cam_data.clip_end = 10.0
        created_cam = bpy.data.objects.new("bake_cam", cam_data)
        scene.collection.objects.link(created_cam)
        scene.camera = created_cam
        cam = created_cam
        center = rest_head_center
        cam.location = center + fwd * 0.55 + up * 0.03
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        sun_data = bpy.data.lights.new("bake_sun", type="SUN")
        sun_data.energy = 3.0
        sun = bpy.data.objects.new("bake_sun", sun_data)
        scene.collection.objects.link(sun)
        sun.location = center + fwd * 1.5 + up * 1.2 + side * 0.8
        sun.rotation_euler = (center - sun.location).to_track_quat("-Z", "Y").to_euler()
        keep = {o.name for o in targets} | {arm.name}
        for obj in bpy.data.objects:
            if obj.name not in keep and not obj.hide_render:
                obj.hide_render = True
                hidden.append(obj)
        for name in preset_names:
            moves = PRESETS.get(name)
            if moves is None:
                continue
            reset_pose(arm)
            apply_preset(bpy, arm, moves, axes, set())
            scene.render.filepath = str(render_dir / f"{name}.png")
            bpy.ops.render.render(write_still=True)
            print(f"[bake] rendered {name}.png")
        reset_pose(arm)
        bpy.context.view_layer.update()
    except Exception as exc:
        print(f"[bake] WARNING contact renders aborted ({exc!r}) — keys are unaffected. "
              "Render manually in the GUI if needed.")
    finally:
        for obj in hidden:
            obj.hide_render = False
        for junk in (created_cam,):
            if junk is not None:
                bpy.data.objects.remove(junk, do_unlink=True)
        for obj in list(bpy.data.objects):
            if obj.name.startswith("bake_sun"):
                bpy.data.objects.remove(obj, do_unlink=True)
        scene.render.engine = saved["engine"]
        scene.camera = saved["camera"]
        scene.render.filepath = saved["filepath"]
        scene.render.resolution_x, scene.render.resolution_y = saved["res"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("blend", nargs="?", default=None, help="path to a COPY of the .blend (pip-bpy mode)")
    ap.add_argument("--out-baked", default=None, help="output blend path (default: <source>_BAKED.blend)")
    ap.add_argument("--render-dir", default=None, help="folder for per-preset contact PNGs")
    ap.add_argument("--bake-actions", action=argparse.BooleanOptionalAction, default=False,
                    help="also bake xpShape_* actions at their midpoint frame as act_* keys")
    ap.add_argument("--only", default=None, help="comma-separated preset subset")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = ap.parse_args(argv)

    try:
        import bpy  # noqa: PLC0415
    except ImportError:
        print("error: bpy not available. Run inside Blender 4.x on a COPY of the blend.", file=sys.stderr)
        return 2

    if args.blend:
        bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).expanduser().resolve()))

    report: dict = {"presets": {}, "missing_control_bones": [], "notes": []}
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and o.name == "XP_Jinx_Rig"), None)
    if arm is None:
        arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and "DEF-spine" in o.data.bones), None)
    if arm is None:
        print("error: XP_Jinx_Rig armature not found", file=sys.stderr)
        return 1
    print(f"[bake] armature {arm.name} ({len(arm.data.bones)} bones)")

    # Output must never be the input file.
    src_path = Path(bpy.data.filepath).expanduser().resolve()
    out_path = Path(args.out_baked).expanduser().resolve() if args.out_baked else \
        src_path.with_name(src_path.stem + "_BAKED.blend")
    if out_path == src_path:
        print("error: --out-baked resolves to the input blend — refusing to overwrite the source", file=sys.stderr)
        return 1

    axes = character_axes(bpy, arm)
    report["character_forward_axis"] = [round(v, 3) for v in axes[0]]
    print(f"[bake] character forward (armature space): {tuple(round(v,2) for v in axes[0])}")

    targets = target_meshes(bpy, arm)
    by_name = {o.name: o for o in targets}
    print(f"[bake] bake-target meshes ({len(targets)}): {[o.name for o in targets]}")

    # Neutralise pre-existing keys (audit: Head 'Key 1' sits at value 1.0 —
    # unknown delta; baking must start from a known-neutral face). Logged.
    preexisting = []
    for obj in targets:
        sk = obj.data.shape_keys
        if sk:
            for kb in sk.key_blocks[1:]:
                preexisting.append({"mesh": obj.name, "key": kb.name, "value_at_load": kb.value})
                kb.value = 0.0
    report["preexisting_keys_zeroed"] = preexisting
    if preexisting:
        print(f"[bake] zeroed pre-existing keys: {preexisting}")

    if arm.animation_data:
        arm.animation_data.action = None
    reset_pose(arm)
    bpy.context.view_layer.update()
    rest = capture(bpy, targets)
    missing: set = set()

    wanted = [p for p in PRESETS if args.only is None or p in set(args.only.split(","))]
    for name in wanted:
        reset_pose(arm)
        apply_preset(bpy, arm, PRESETS[name], axes, missing)
        captured = capture(bpy, targets)
        stats = write_keys(bpy, by_name, captured, rest, name)
        report["presets"][name] = stats
        print(f"[bake] {name}: " + (", ".join(f"{k} {v}mm" for k, v in stats.items()) or "no mesh moved"))

    report["action_bakes"] = {}
    if args.bake_actions:
        scene = bpy.context.scene
        if not arm.animation_data:
            arm.animation_data_create()
        for act_name in ("xpShape_lip_up", "xpShape_lip_lower", "xpShape_Punch", "xpShape_Two_Fingers"):
            act = bpy.data.actions.get(act_name)
            if act is None:
                continue
            arm.animation_data.action = act
            mid_key = f"act_{act_name}"
            for frame in (0, 15, 30):
                scene.frame_set(frame)
                bpy.context.view_layer.update()
                captured = capture(bpy, targets)
                if frame == 15:
                    stats = write_keys(bpy, by_name, captured, rest, mid_key)
                    report["action_bakes"][mid_key] = stats
                    print(f"[bake] {mid_key} (frame 15): {stats}")
        arm.animation_data.action = None
        scene.frame_set(1)

    reset_pose(arm)
    if arm.animation_data:
        arm.animation_data.action = None
    bpy.context.view_layer.update()
    report["missing_control_bones"] = sorted(missing)
    if missing:
        print(f"[bake] WARNING control bones not found (preset moves skipped): {sorted(missing)}")

    # Save the baked copy FIRST (renders must never be able to lose the keys).
    bpy.ops.wm.save_as_mainfile(filepath=str(out_path))
    print(f"[bake] saved baked copy -> {out_path} (input blend untouched)")

    if args.render_dir:
        head_center = None
        head_coords = rest.get("Head")
        if head_coords:
            from mathutils import Vector
            head_center = sum(head_coords, Vector((0, 0, 0))) / len(head_coords)
        try:
            render_presets(bpy, arm, targets, axes, Path(args.render_dir), wanted, head_center)
        except Exception:
            print("[bake] WARNING contact renders failed entirely:\n" + traceback.format_exc(limit=3))

    report_path = out_path.with_name(out_path.stem + "-bake-report.json")
    report_path.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"[bake] wrote {report_path}")
    print("[bake] next: blender --background <BAKED>.blend --python "
          "avatar-ui/tools/jinx-rig-audit/export_jinx_glb.py -- "
          "--mapping avatar-ui/tools/jinx-rig-audit/bone-mapping.json --out jinx-xp-full.glb")
    return 0


if __name__ == "__main__":
    sys.exit(main())
