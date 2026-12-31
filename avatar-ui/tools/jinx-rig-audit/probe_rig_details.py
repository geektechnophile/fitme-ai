#!/usr/bin/env python3
"""Follow-up probe for the XP Jinx rig (companion to audit_blender_rig.py).

Answers the questions the audit JSON alone cannot:
  * armature-space positions of the DEF-spine chain (confirm neck/head mapping)
    and foot/toe positions (character facing + ground level),
  * whether the 30 texture images are PACKED in the blend (glTF export on a
    machine without the author's original source folder depends on this),
  * which bones/properties the xpShape_* actions actually animate,
  * the constraint chain for curated face bones (control -> ORG -> DEF),
  * how many DEF bones lack a DEF ancestor (scope of the exporter's flatten),
  * the Head mesh 'Key 1' shape-key displacement magnitude (currently at 1.0),
  * cameras/lights/render engine present in the scene.

Never saves anything. Writes probe-report.json (path via --out).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

CURATED = [
    # face controls / ORG intermediates (one side + masters)
    "lip.T.L.001", "ORG-lip.T.L", "DEF-lip.T.L",
    "lip.B", "lip.T", "jaw", "ORG-jaw", "DEF-jaw", "jaw_master", "ORG-jaw_master",
    "chin", "tongue", "tweak_tongue.002",
    "brow.B.L", "ORG-brow.B.L", "DEF-brow.B.L",
    "lid.T.L", "ORG-lid.T.L", "eye_master.L", "MCH-eye.L", "ORG-eye.L",
    "DEF-eye.L", "DEF-eye_iris.L", "nose_master", "cheek.B.L.001",
    "ORG-face", "ORG-spine.004", "ORG-spine.005", "ORG-spine.006", "spine_fk.003",
]


def safe(fn, default=None):
    try:
        return fn()
    except Exception as exc:
        return default if default is not None else f"<error {exc!r}>"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="probe-report.json")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = ap.parse_args(argv)

    try:
        import bpy  # noqa: PLC0415
    except ImportError:
        print("error: bpy not available — run inside Blender 4.x", file=sys.stderr)
        return 2

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and o.name == "XP_Jinx_Rig"), None)
    if arm is None:
        print("error: XP_Jinx_Rig armature not found", file=sys.stderr)
        return 1
    data = arm.data
    report: dict = {"armature": arm.name}

    # --- DEF spine chain + feet positions (armature space, metres, Z-up) ---
    def bone_pos(name):
        b = data.bones.get(name)
        if b is None:
            return None
        return {"head_local": [round(v, 4) for v in b.head_local],
                "tail_local": [round(v, 4) for v in b.tail_local],
                "length": round(float(b.length), 4),
                "parent": b.parent.name if b.parent else None}

    report["def_spine_chain"] = {
        n: bone_pos(n) for n in ["DEF-spine"] + [f"DEF-spine.{i:03d}" for i in range(1, 7)]
    }
    report["feet"] = {n: bone_pos(n) for n in
                      ["DEF-foot.L", "DEF-toe.L", "DEF-foot.R", "DEF-toe.R", "DEF-heel.02.L"]}
    report["head_segment"] = bone_pos("DEF-spine.006")
    report["hair_chains"] = {
        n: bone_pos(n) for n in ["Hair_DFM.L", "Hair_DFM.L.008", "Hair_DFM.R", "Hair_DFM.R.008",
                                 "Hair_M", "DEF-eye.L", "DEF-eye.R", "DEF-head"]
    }

    # --- DEF bones without a DEF ancestor (flatten scope) -------------------
    deform = {b.name for b in data.bones if b.use_deform}
    orphans = []
    for b in data.bones:
        if b.name not in deform:
            continue
        anc, seen, has = b.parent, set(), False
        while anc and anc.name not in seen:
            seen.add(anc.name)
            if anc.name in deform:
                has = True
                break
            anc = anc.parent
        if not has:
            orphans.append(b.name)
    report["def_bones_without_def_ancestor"] = {"count": len(orphans), "examples": orphans[:40]}

    # --- curated face bones: parent + constraints ----------------------------
    curated = {}
    for name in CURATED:
        pb = arm.pose.bones.get(name)
        b = data.bones.get(name)
        if pb is None and b is None:
            curated[name] = {"present": False}
            continue
        cons = []
        if pb:
            for c in pb.constraints:
                cons.append({
                    "type": c.type, "name": c.name,
                    "target": getattr(getattr(c, "target", None), "name", None),
                    "subtarget": getattr(c, "subtarget", None),
                    "influence": getattr(c, "influence", None),
                    "mute": getattr(c, "mute", None),
                })
        curated[name] = {
            "present": True,
            "parent": b.parent.name if b and b.parent else None,
            "use_deform": b.use_deform if b else None,
            "constraints": cons,
        }
    report["curated_face_bones"] = curated

    # --- images: packed? ------------------------------------------------------
    report["images"] = []
    for im in bpy.data.images:
        packed = getattr(im, "packed_file", None)
        report["images"].append({
            "name": im.name, "source": getattr(im, "source", None),
            "packed": packed is not None,
            "packed_size_bytes": getattr(packed, "size", None) if packed else None,
            "filepath": im.filepath,
        })
    report["images_packed_count"] = sum(1 for i in report["images"] if i["packed"])

    # --- actions: which bones/properties do they animate? ---------------------
    report["actions"] = {}
    for act in bpy.data.actions:
        bones_hit = Counter()
        props = Counter()
        for fc in safe(lambda a=act: list(a.fcurves), []) or []:
            dp = getattr(fc, "data_path", "")
            m = re.search(r'pose\.bones\["([^"]+)"\]', dp)
            if m:
                bones_hit[m.group(1)] += 1
                props[dp.split("].")[-1]] += 1
            else:
                props[dp] += 1
        report["actions"][act.name] = {
            "fcurves": safe(lambda a=act: len(a.fcurves), None),
            "frame_range": safe(lambda a=act: [float(a.frame_range[0]), float(a.frame_range[1])], None),
            "bones_animated": dict(bones_hit.most_common(40)),
            "bone_count": len(bones_hit),
            "property_kinds": dict(props.most_common(10)),
        }

    # --- Head mesh 'Key 1' displacement ---------------------------------------
    head = bpy.data.objects.get("Head")
    if head is not None and head.data.shape_keys:
        kbs = head.data.shape_keys.key_blocks
        if len(kbs) > 1:
            basis, key1 = kbs[0], kbs[1]
            max_d = 0.0
            for a, b in zip(basis.data, key1.data):
                max_d = max(max_d, (b.co - a.co).length)
            report["head_key1"] = {"name": key1.name, "value": key1.value,
                                   "max_displacement_m": round(max_d, 5),
                                   "mean_displacement_m": round(
                                       sum((b.co - a.co).length
                                           for a, b in zip(basis.data, key1.data)) / len(basis.data), 5)}

    # --- collections / view-layer visibility (export debugging) -------------
    def coll_states(lc, depth=0):
        out = [{"name": lc.collection.name, "exclude": bool(lc.exclude),
                "hide_viewport": bool(lc.collection.hide_viewport), "depth": depth}]
        for ch in lc.children:
            out += coll_states(ch, depth + 1)
        return out

    try:
        report["layer_collections"] = coll_states(bpy.context.view_layer.layer_collection)
    except Exception as exc:
        report["layer_collections_error"] = repr(exc)
    mesh_vis = {}
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.parent == arm:
            mesh_vis[obj.name] = {
                "collections": [c.name for c in obj.users_collection],
                "hide_viewport": bool(obj.hide_viewport),
                "hide_get_viewlayer": safe(lambda o=obj: bool(o.hide_get()), None),
                "selected": safe(lambda o=obj: bool(o.select_get()), None),
            }
    report["mesh_visibility"] = mesh_vis

    # --- scene ---------------------------------------------------------------
    scene = bpy.context.scene
    report["scene"] = {
        "render_engine": scene.render.engine,
        "camera": scene.camera.name if scene.camera else None,
        "cameras": [o.name for o in bpy.data.objects if o.type == "CAMERA"],
        "lights": [o.name for o in bpy.data.objects if o.type == "LIGHT"],
        "frame_current": scene.frame_current,
        "objects_total": len(bpy.data.objects),
    }

    out = Path(args.out)
    out.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"[probe] DEF orphans={report['def_bones_without_def_ancestor']['count']} "
          f"packed_images={report['images_packed_count']}/{len(report['images'])}")
    print(f"[probe] DEF-spine.006 head={report['head_segment']}")
    print(f"[probe] actions={ {k: v['bone_count'] for k, v in report['actions'].items()} }")
    print(f"[probe] wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
