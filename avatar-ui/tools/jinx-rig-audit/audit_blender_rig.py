#!/usr/bin/env python3
"""Headless audit of XP_Jinx_Rig.blend (Step 1 of the rig reconstruction plan).

Usage (pick one, on the machine that has the .blend file):

  # A) Blender binary (recommended, Ubuntu 24.04: `sudo apt install blender`)
  #    Run from the repo root (paths below), or from the folder holding the
  #    .blend+UI files use --python ../jinx-rig-audit/audit_blender_rig.py
  cp XP_Jinx_Rig.blend XP_Jinx_Rig_COPY.blend      # never work on the original
  blender --background /path/to/XP_Jinx_Rig_COPY.blend \
      --python avatar-ui/tools/jinx-rig-audit/audit_blender_rig.py -- \
      --out audit-report.json --ui-script /path/to/XP_Jinx_rig_ui_blender_4.0x.py

  # B) pip bpy wheel in a venv (python 3.11 for bpy 4.1, 3.12 for bpy >= 4.2)
  pip install bpy
  python audit_blender_rig.py XP_Jinx_Rig_COPY.blend --out audit-report.json \
      --ui-script XP_Jinx_rig_ui_blender_4.0x.py

The script NEVER saves the .blend. It reports: Blender/file versions, bone
collections, bones + constraints (FK/IK, pole targets, broken targets),
custom-property switches, drivers (incl. broken ones), facial bones,
shape keys checked against ARKit-canonical and viseme name sets, mesh
triangle counts, materials/shader nodes (glTF compatibility), modifiers,
actions/NLA, hair curves and physics — plus cross-checks of bone/collection
names referenced by the Rigify UI script against what actually exists.

Robustness contract: the audit must ALWAYS write its JSON. Every section
and every item is guarded; failures are recorded under "section_errors" /
per-item "error" fields instead of aborting the run. (Lesson from the
2026-12-30 runs: PoseBone has no `use_limit_rotation` in Blender 4.0.2,
which used to crash the audit before any output was written. Any property
that may not exist on a given Blender/constraint type is now read via
getattr/safe() and reported as null, never assumed.)
"""
from __future__ import annotations

import argparse
import json
import re
import struct  # noqa: F401  (kept for header helpers / future use)
import sys
import traceback
from pathlib import Path

ARKIT_CANONICAL = [
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "chinRaiserB", "chinRaiserT",
    "dimpleLeft", "dimpleRight", "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight",
    "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight",
    "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft", "eyeWideRight",
    "jawForward", "jawLeft", "jawOpen", "jawRight",
    "lipCornerPullerLeft", "lipCornerPullerRight", "lipStretcherLeft", "lipStretcherRight",
    "mouthClose", "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight",
    "mouthFunnel", "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthPressLeft", "mouthPressRight", "mouthPucker", "mouthRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
]
VISEME_TOKENS = {
    "oculus": ["sil", "pp", "ff", "th", "dd", "kk", "ch", "ss", "nn", "rr", "aa", "ih", "oh", "ou"],
    "preston_blair": ["mbp", "fv", "lth", "dental", "shch", "wq", "aoche"],
}
FACE_TOKENS = ["jaw", "lip", "mouth", "cheek", "brow", "eyelid", "lid", "eye", "tongue",
               "chin", "forehead", "nose", "ear", "smile", "frown", "blink", "sneer"]

_MISSING = object()


def blend_header(path: Path) -> dict:
    """Pure-python .blend header parse: magic + version digits (no bpy needed)."""
    try:
        with path.open("rb") as fh:
            head = fh.read(16)
    except OSError as exc:
        return {"readable": False, "error": str(exc)}
    if len(head) < 12 or not head.startswith(b"BLENDER"):
        return {"readable": False, "error": "not a .blend file (missing BLENDER magic)"}
    ver = head[9:12].decode("ascii", "replace")
    return {
        "readable": True,
        "pointer_size": 8 if head[7:8] == b"-" else 4,
        "endian": "little" if head[8:9] == b"v" else "big",
        "blend_version": f"{ver[0]}.{ver[1]}.{ver[2]}" if ver.isdigit() else ver,
        "file_size_bytes": path.stat().st_size,
    }


def safe(fn, default=_MISSING):
    """Run fn(); on exception return `default` if given, else an error token."""
    try:
        return fn()
    except Exception as exc:  # audit must report, not crash
        return default if default is not _MISSING else f"<error: {exc!r}>"


def audit(bpy, ui_script: Path | None) -> dict:
    report: dict = {"section_errors": []}

    def note(section: str, exc: BaseException) -> None:
        report["section_errors"].append({
            "section": section, "error": repr(exc),
            "traceback_tail": traceback.format_exc(limit=3),
        })

    report["blender_version"] = safe(lambda: bpy.app.version_string, "unknown")
    report["blend_filepath"] = safe(lambda: bpy.data.filepath, None)
    report["rigify_addon_enabled"] = safe(
        lambda: bpy.context.preferences.addons.get("rigify") is not None, None)

    # --- drivers (broken detection) -------------------------------------
    def driver_issues(drivers, owner: str) -> list[dict]:
        # animation_data.drivers holds FCurves; the Driver (variables/type)
        # lives on fcurve.driver. Read variables from there.
        out = []
        for drv in drivers or []:
            try:
                inner = getattr(drv, "driver", drv)
                broken = []
                for var in getattr(inner, "variables", []) or []:
                    for tgt in getattr(var, "targets", []) or []:
                        if getattr(tgt, "id", None) is None:
                            broken.append(getattr(var, "name", "<unnamed>"))
                is_valid = getattr(inner, "is_valid", getattr(drv, "is_valid", True))
                if broken or not is_valid:
                    out.append({"owner": owner,
                                "data_path": getattr(drv, "data_path", None),
                                "array_index": getattr(drv, "array_index", None),
                                "broken_variables": broken,
                                "driver_type": getattr(inner, "type", None)})
            except Exception as exc:  # one bad driver must not kill the audit
                note(f"driver:{owner}", exc)
        return out

    def collect_drivers() -> list[dict]:
        out: list[dict] = []
        for coll_name in ("objects", "armatures", "meshes"):
            for item in safe(lambda c=coll_name: list(getattr(bpy.data, c)), []) or []:
                try:
                    ad = getattr(item, "animation_data", None)
                    if ad:
                        out += driver_issues(list(ad.drivers), getattr(item, "name", "?"))
                except Exception as exc:
                    note(f"drivers:{coll_name}", exc)
        for mesh in safe(lambda: list(bpy.data.meshes), []) or []:
            try:
                sk = getattr(mesh, "shape_keys", None)
                if sk and getattr(sk, "animation_data", None):
                    out += driver_issues(list(sk.animation_data.drivers),
                                         f"{getattr(mesh, 'name', '?')}.shape_keys")
            except Exception as exc:
                note("drivers:shape_keys", exc)
        return out

    try:
        report["broken_drivers"] = collect_drivers()
    except Exception as exc:
        note("drivers", exc)
        report["broken_drivers"] = []

    # --- armatures --------------------------------------------------------
    def collect_armatures() -> list[dict]:
        armatures = []
        for obj in safe(lambda: list(bpy.data.objects), []) or []:
            if getattr(obj, "type", None) != "ARMATURE":
                continue
            try:
                data = obj.data
                collections = []
                for coll in safe(lambda: list(getattr(data, "collections", []) or []), []) or []:
                    try:
                        collections.append({
                            "name": getattr(coll, "name", None),
                            "is_visible": getattr(coll, "is_visible", None),
                            "is_solo": getattr(coll, "is_solo", None),
                            "bones": safe(lambda c=coll: [b.name for b in c.bones], []),
                        })
                    except Exception as exc:
                        note(f"bone_collection:{obj.name}", exc)

                bones = []
                for bone in safe(lambda: list(data.bones), []) or []:
                    bname = getattr(bone, "name", "<unnamed>")
                    try:
                        pose = None
                        try:
                            pose = obj.pose.bones.get(bname)
                        except Exception:
                            pose = None
                        constraints = []
                        if pose:
                            for con in safe(lambda p=pose: list(p.constraints), []) or []:
                                try:
                                    ctype = getattr(con, "type", None)
                                    entry = {
                                        "type": ctype,
                                        "name": getattr(con, "name", None),
                                        "influence": getattr(con, "influence", None),
                                        "mute": getattr(con, "mute", None),
                                        "is_valid": safe(lambda c=con: c.is_valid, None),
                                        # Not every constraint type HAS target/
                                        # subtarget/pole_* attributes — getattr
                                        # (not direct access) is mandatory here.
                                        "target": getattr(
                                            getattr(con, "target", None), "name", None),
                                        "subtarget": getattr(con, "subtarget", None),
                                    }
                                    if ctype == "IK":
                                        entry.update({
                                            "chain_count": getattr(con, "chain_count", None),
                                            "pole_target": getattr(
                                                getattr(con, "pole_target", None), "name", None),
                                            "pole_subtarget": getattr(con, "pole_subtarget", None),
                                            "pole_angle": getattr(con, "pole_angle", None),
                                            "use_tail": getattr(con, "use_tail", None),
                                            "use_location": getattr(con, "use_location", None),
                                        })
                                    constraints.append(entry)
                                except Exception as exc:
                                    note(f"constraint:{bname}", exc)
                                    constraints.append({"error": repr(exc)})
                        # `use_limit_rotation` does NOT exist on PoseBone in
                        # Blender 4.0.2 (this exact access crashed the 2026-12-30
                        # run). Report it honestly as null when absent.
                        ulr = getattr(pose, "use_limit_rotation", None) if pose else None
                        parent = getattr(bone, "parent", None)
                        bones.append({
                            "name": bname,
                            "parent": getattr(parent, "name", None) if parent else None,
                            "use_deform": getattr(bone, "use_deform", None),
                            "use_connect": getattr(bone, "use_connect", None),
                            "length": safe(lambda b=bone: round(float(b.length), 4), None),
                            "collections": [c["name"] for c in collections
                                            if bname in (c.get("bones") or [])],
                            "custom_props": sorted(safe(lambda p=pose: list(p.keys()), []))
                            if pose else [],
                            "constraints": constraints,
                            "is_facial_candidate": any(
                                t in bname.lower() for t in FACE_TOKENS),
                            "use_limit_rotation": (None if ulr is None else bool(ulr)),
                        })
                    except Exception as exc:
                        note(f"bone:{bname}", exc)
                        bones.append({"name": bname, "error": repr(exc),
                                      "parent": None, "use_deform": None,
                                      "use_connect": None, "length": None,
                                      "collections": [], "custom_props": [],
                                      "constraints": [], "is_facial_candidate": False,
                                      "use_limit_rotation": None})
                armatures.append({
                    "object": getattr(obj, "name", None),
                    "bone_count": len(bones), "bones": bones,
                    "collections": collections,
                    "armature_custom_props": sorted(
                        safe(lambda d=data: list(d.keys()), [])),
                    "pose_position": getattr(data, "pose_position", None),
                })
            except Exception as exc:
                note(f"armature:{getattr(obj, 'name', '?')}", exc)
        return armatures

    try:
        armatures = collect_armatures()
    except Exception as exc:
        note("armatures", exc)
        armatures = []
    report["armatures"] = armatures

    # --- meshes / shape keys ----------------------------------------------
    meshes_out = []
    total_tris = 0

    def collect_meshes():
        nonlocal total_tris
        out = []
        for obj in safe(lambda: list(bpy.data.objects), []) or []:
            if getattr(obj, "type", None) != "MESH":
                continue
            oname = getattr(obj, "name", "<unnamed>")
            try:
                m = obj.data
                tris = safe(lambda mm=m: (mm.calc_loop_triangles(),
                                          len(mm.loop_triangles))[1], 0) or 0
                total_tris += tris
                shape_keys = []
                sk = getattr(m, "shape_keys", None)
                if sk:
                    for kb in safe(lambda s=sk: list(s.key_blocks), []) or []:
                        shape_keys.append({
                            "name": getattr(kb, "name", None),
                            "value": safe(lambda k=kb: round(float(k.value), 4), None),
                            "slider_min": safe(lambda k=kb: round(float(k.slider_min), 3), None),
                            "slider_max": safe(lambda k=kb: round(float(k.slider_max), 3), None),
                            "vertex_index_count": safe(lambda k=kb: len(k.data), None),
                        })
                names_lower = [str(s["name"]).lower() for s in shape_keys if s.get("name")]

                def has_token(tok: str) -> bool:
                    return any(tok == n or tok in n for n in names_lower)

                out.append({
                    "object": oname,
                    "mesh": getattr(m, "name", None),
                    "vertices": safe(lambda mm=m: len(mm.vertices), None),
                    "triangles": tris,
                    "vertex_groups": safe(
                        lambda o=obj: [g.name for g in o.vertex_groups], []),
                    "materials": safe(
                        lambda o=obj: [(s.material.name if getattr(s, "material", None)
                                        else None) for s in o.material_slots], []),
                    "modifiers": [{
                        "name": getattr(md, "name", None),
                        "type": getattr(md, "type", None),
                        "levels_render": getattr(md, "levels", None),
                        "ratio": getattr(md, "ratio", None),
                        "object": getattr(getattr(md, "object", None), "name", None),
                    } for md in safe(lambda o=obj: list(o.modifiers), []) or []],
                    "uv_layers": safe(lambda mm=m: [uv.name for uv in mm.uv_layers], []),
                    "shape_keys": shape_keys,
                    "arkit_matches": [a for a in ARKIT_CANONICAL
                                      if a.lower() in names_lower],
                    "viseme_matches": {k: [t for t in toks if has_token(t)]
                                       for k, toks in VISEME_TOKENS.items()},
                    "parent": getattr(getattr(obj, "parent", None), "name", None),
                })
            except Exception as exc:
                note(f"mesh:{oname}", exc)
                out.append({"object": oname, "error": repr(exc), "vertices": None,
                            "triangles": 0, "vertex_groups": [], "materials": [],
                            "modifiers": [], "uv_layers": [], "shape_keys": [],
                            "arkit_matches": [], "viseme_matches": {}, "parent": None})
        return out

    try:
        meshes_out = collect_meshes()
    except Exception as exc:
        note("meshes", exc)
        meshes_out = []
    report["meshes"] = meshes_out
    report["total_triangles_viewport"] = total_tris

    # --- materials / images -----------------------------------------------
    materials = []

    def collect_materials():
        out = []
        for mat in safe(lambda: list(bpy.data.materials), []) or []:
            try:
                nodes = []
                surface_from = None
                if getattr(mat, "use_nodes", False) and getattr(mat, "node_tree", None):
                    nodes = [getattr(n, "type", None) for n in mat.node_tree.nodes]
                    for node in mat.node_tree.nodes:
                        if getattr(node, "type", None) == "OUTPUT_MATERIAL":
                            for inp in getattr(node, "inputs", []) or []:
                                if getattr(inp, "name", None) == "Surface" and getattr(inp, "links", None):
                                    surface_from = getattr(inp.links[0].from_node, "type", None)
                out.append({
                    "name": getattr(mat, "name", None),
                    "use_nodes": bool(getattr(mat, "use_nodes", False)),
                    "has_principled": "BSDF_PRINCIPLED" in nodes,
                    "surface_input_from": surface_from,
                    "gltf_risk": surface_from not in (None, "BSDF_PRINCIPLED"),
                    "node_types": sorted({n for n in nodes if n}),
                })
            except Exception as exc:
                note(f"material:{getattr(mat, 'name', '?')}", exc)
                out.append({"name": getattr(mat, "name", None), "error": repr(exc),
                            "use_nodes": None, "has_principled": False,
                            "surface_input_from": None, "gltf_risk": None,
                            "node_types": []})
        return out

    try:
        materials = collect_materials()
    except Exception as exc:
        note("materials", exc)
        materials = []
    report["materials"] = materials
    report["images"] = [{
        "name": getattr(im, "name", None),
        "size": safe(lambda i=im: list(i.size), None),
        "filepath": getattr(im, "filepath", None),
        "source": getattr(im, "source", None),
    } for im in safe(lambda: list(bpy.data.images), []) or []]

    # --- animation data -----------------------------------------------------
    report["actions"] = []
    for act in safe(lambda: list(bpy.data.actions), []) or []:
        try:
            fr = safe(lambda a=act: [float(a.frame_range[0]), float(a.frame_range[1])], None)
            report["actions"].append({
                "name": getattr(act, "name", None),
                "frame_range": fr,
                # legacy API (<=4.3): fcurves on the action; guarded for 4.4+ layers.
                "fcurves": safe(lambda a=act: len(a.fcurves), None),
            })
        except Exception as exc:
            note("action", exc)

    report["nla"] = []
    for obj in safe(lambda: list(bpy.data.objects), []) or []:
        try:
            ad = getattr(obj, "animation_data", None)
            if ad and getattr(ad, "nla_tracks", None):
                for track in ad.nla_tracks:
                    for strip in getattr(track, "strips", []) or []:
                        report["nla"].append({
                            "object": getattr(obj, "name", None),
                            "track": getattr(track, "name", None),
                            "strip": getattr(strip, "name", None),
                            "action": getattr(getattr(strip, "action", None), "name", None),
                            "frame_start": getattr(strip, "frame_start", None),
                            "frame_end": getattr(strip, "frame_end", None),
                        })
        except Exception as exc:
            note(f"nla:{getattr(obj, 'name', '?')}", exc)

    report["curves_objects"] = [{
        "object": getattr(o, "name", None), "type": getattr(o, "type", None),
    } for o in safe(lambda: list(bpy.data.objects), []) or []
        if getattr(o, "type", None) == "CURVES"]
    report["linked_libraries"] = [
        getattr(lib, "filepath", None)
        for lib in safe(lambda: list(bpy.data.libraries), []) or []]

    # --- UI script cross-check ----------------------------------------------
    if ui_script and safe(lambda: ui_script.exists(), False):
        try:
            text = ui_script.read_text(errors="replace")
            all_bones = {b["name"] for a in armatures for b in a.get("bones", [])
                         if b.get("name")}
            all_colls = {c["name"] for a in armatures for c in a.get("collections", [])
                         if c.get("name")}
            refs_coll = sorted(set(re.findall(r'collection\["([^"]+)"\]', text)))
            refs_bone = sorted(set(re.findall(r'(?:pose\.)?bones\["([^"]+)"\]', text)))
            report["ui_script"] = {
                "path": str(ui_script),
                "collection_refs": refs_coll,
                "collection_refs_missing_in_blend": [c for c in refs_coll if c not in all_colls],
                "bone_refs_count": len(refs_bone),
                "bone_refs_missing_in_blend": [b for b in refs_bone if b not in all_bones][:50],
                "operators_registered": sorted(
                    set(re.findall(r'register_class\((\w+)\)', text))),
                "deprecated_hints": [
                    tok for tok in ("use_insertkey_xyz_to_rgb",
                                    "use_keyframe_insert_needed", "lock_rotations_4d")
                    if tok in text],
            }
        except Exception as exc:
            note("ui_script", exc)
            report["ui_script"] = {"path": str(ui_script), "error": repr(exc)}

    # --- summary flags --------------------------------------------------------
    try:
        switches = sorted({k for a in armatures for b in a.get("bones", [])
                           for k in (b.get("custom_props") or [])
                           if any(t in k.lower() for t in ("ik", "fk", "pole"))})
        viseme_union: dict[str, set] = {}
        for m in meshes_out:
            for k, v in (m.get("viseme_matches") or {}).items():
                viseme_union.setdefault(k, set()).update(v or [])

        def _bone_list(key):
            return [b for a in armatures for b in a.get("bones", [])
                    if not b.get("constraints") or True]

        report["summary"] = {
            "armature_count": len(armatures),
            "total_bones": sum(a.get("bone_count", 0) for a in armatures),
            "ik_fk_switch_props": switches,
            "ik_constraints": sum(
                1 for a in armatures for b in a.get("bones", [])
                for c in (b.get("constraints") or []) if c.get("type") == "IK"),
            "broken_constraints": [
                f"{b.get('name')}:{c.get('name')}"
                for a in armatures for b in a.get("bones", [])
                for c in (b.get("constraints") or []) if c.get("is_valid") is False],
            "facial_bones": [b["name"] for a in armatures for b in a.get("bones", [])
                             if b.get("is_facial_candidate") and b.get("name")],
            "meshes_with_shape_keys": [m["object"] for m in meshes_out
                                       if len(m.get("shape_keys") or []) > 1],
            "any_arkit_matches": sorted({x for m in meshes_out
                                         for x in (m.get("arkit_matches") or [])}),
            "any_viseme_matches": {k: sorted(v) for k, v in viseme_union.items()},
            "gltf_risk_materials": [m["name"] for m in materials if m.get("gltf_risk")],
            "section_error_count": len(report["section_errors"]),
        }
    except Exception as exc:
        note("summary", exc)
        report["summary"] = {"error": repr(exc), "armature_count": len(armatures),
                             "total_bones": 0, "ik_fk_switch_props": [],
                             "ik_constraints": 0, "broken_constraints": [],
                             "facial_bones": [], "meshes_with_shape_keys": [],
                             "any_arkit_matches": [], "any_viseme_matches": {},
                             "gltf_risk_materials": [],
                             "section_error_count": len(report["section_errors"])}
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("blend", nargs="?", default=None,
                    help="path to a COPY of XP_Jinx_Rig.blend (pip-bpy mode)")
    ap.add_argument("--out", default="audit-report.json")
    ap.add_argument("--ui-script", default=None)
    # Blender binary mode: sys.argv contains Blender's own CLI
    # (--background, --python, ...). Only args after `--` belong to us.
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = ap.parse_args(argv)

    out_path = Path(args.out)
    blend_path = Path(args.blend).expanduser() if args.blend else None
    header = blend_header(blend_path) if blend_path else {
        "readable": None,
        "note": "blend already loaded by Blender binary; path from bpy.data.filepath in report"}
    ui_script = Path(args.ui_script).expanduser() if args.ui_script else None

    def write_report(rep: dict) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(rep, indent=2, default=str) + "\n")

    try:
        import bpy  # noqa: PLC0415  (pip wheel or Blender's bundled python)
    except ImportError:
        report = {
            "status": "bpy_not_available",
            "blend_header": header,
            "next_step": "Install Blender 4.x (`sudo apt install blender` on Ubuntu 24.04) and run: "
                         "blender --background <COPY>.blend --python audit_blender_rig.py -- --out audit-report.json "
                         "--ui-script XP_Jinx_rig_ui_blender_4.0x.py  (or pip install bpy in a py3.11/3.12 venv).",
        }
        write_report(report)
        print(f"[audit] bpy not importable — wrote {out_path} with header info + instructions.")
        return 2

    if blend_path:
        bpy.ops.wm.open_mainfile(filepath=str(blend_path.resolve()))
        header = blend_header(blend_path)

    # POSSIBLE POINTS OF FAILURE for an unexpected crash are guarded inside
    # audit(); this outer guard guarantees JSON is written no matter what.
    try:
        report = audit(bpy, ui_script)
    except Exception as exc:  # last-resort guard: still emit a report file
        report = {"status": "audit_crashed", "blend_header": header,
                  "blender_version": safe(lambda: bpy.app.version_string, "unknown"),
                  "blend_filepath": safe(lambda: bpy.data.filepath, None),
                  "error": repr(exc), "traceback": traceback.format_exc(),
                  "broken_drivers": [], "armatures": [], "meshes": [],
                  "materials": [], "summary": {"total_bones": 0, "ik_constraints": 0,
                                                "ik_fk_switch_props": [],
                                                "meshes_with_shape_keys": [],
                                                "any_arkit_matches": [],
                                                "any_viseme_matches": {},
                                                "broken_constraints": [],
                                                "gltf_risk_materials": []}}
        write_report(report)
        print(f"[audit] CRASHED ({exc!r}) — partial report written to {out_path}. "
              "Send that JSON back; do not re-run blindly.")
        return 3

    status = "ok_partial" if report.get("section_errors") else "ok"
    report = {"status": status, "blend_header": header, **report}
    write_report(report)
    s = report.get("summary") or {}
    print(f"[audit] Blender {report.get('blender_version')} | bones={s.get('total_bones')} "
          f"IK={s.get('ik_constraints')} switches={s.get('ik_fk_switch_props')}")
    print(f"[audit] shape-key meshes={s.get('meshes_with_shape_keys')} "
          f"ARKit matches={len(s.get('any_arkit_matches') or [])} "
          f"visemes={s.get('any_viseme_matches')}")
    print(f"[audit] broken drivers={len(report.get('broken_drivers') or [])} "
          f"broken constraints={s.get('broken_constraints')} "
          f"glTF-risk materials={s.get('gltf_risk_materials')}")
    if report.get("section_errors"):
        print(f"[audit] WARNING: {len(report['section_errors'])} section/item errors "
              f"recorded in JSON under section_errors (audit still completed).")
    print(f"[audit] wrote {out_path} (blend file was NOT saved/modified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
