#!/usr/bin/env python3
"""Validate an exported GLB against the AvatarRig.ts contract (pure python).

Reads the GLB JSON chunk (no Blender, no third-party deps) and reports:
file size, generator, extensions, mesh/primitive/triangle counts, material
and embedded-image counts, skin joint counts + names, morph target names per
mesh (from extras.targetNames, as written by Blender's exporter), and a
pass/fail check of the canonical bones/morphs AvatarRig.ts requires
(`face` mesh morphs; braid chains discovered by name).

Usage:
  python3 validate_glb.py jinx-xp-full.glb [--json-out validation.json]

Exit code: 0 = contract satisfied, 1 = contract violations listed, 2 = unreadable.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

# Mirror of avatar-ui/src/render/AvatarRig.ts (keep in sync).
REQUIRED_BONES = ["root", "pelvis", "spine", "chest", "neck", "head",
                  "upperarm_R", "upperarm_L", "forearm_R", "forearm_L", "wrist_R", "wrist_L",
                  "thigh_R", "thigh_L", "shin_R", "shin_L", "ankle_R", "ankle_L",
                  "eye_R", "eye_L", "braid_R_01", "braid_L_01"]
REQUIRED_MORPHS = ["jawOpen", "eyeBlinkL", "eyeBlinkR", "mouthSmileL",
                   "mouthFunnel", "mouthPucker", "mouthRollLower", "browInnerUp"]


def read_glb(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a GLB (bad magic)")
    _magic, _version, _length = struct.unpack_from("<III", data, 0)
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A:  # 'JSON'
        raise ValueError("first chunk is not JSON")
    return json.loads(data[20:20 + chunk_len].decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("glb")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    path = Path(args.glb)
    try:
        gltf = read_glb(path)
    except Exception as exc:
        print(f"[validate] ERROR cannot read {path}: {exc!r}")
        return 2

    report: dict = {"file": str(path), "size_bytes": path.stat().st_size,
                    "generator": (gltf.get("asset") or {}).get("generator"),
                    "extensions_used": gltf.get("extensionsUsed") or []}
    accessors = gltf.get("accessors") or []
    meshes_info = []
    total_tris = 0
    for mesh in gltf.get("meshes") or []:
        prims = mesh.get("primitives") or []
        morph_names = ((mesh.get("extras") or {}).get("targetNames")) or []
        counts = []
        for prim in prims:
            idx = prim.get("indices")
            if idx is not None:
                counts.append((accessors[idx].get("count", 0)) // 3)
            else:
                pos = (prim.get("attributes") or {}).get("POSITION")
                counts.append((accessors[pos].get("count", 0)) // 3 if pos is not None else 0)
        total_tris += sum(counts)
        meshes_info.append({
            "name": mesh.get("name"),
            "primitives": len(prims),
            "triangles": sum(counts),
            "morph_targets": morph_names,
            "morph_target_count_by_primitive": [len(p.get("targets") or []) for p in prims],
        })
    report["meshes"] = meshes_info
    report["total_triangles"] = total_tris
    report["material_count"] = len(gltf.get("materials") or [])
    report["image_count"] = len(gltf.get("images") or [])
    report["draco"] = any("draco" in (e or "").lower() for e in report["extensions_used"])

    node_names = [n.get("name") for n in (gltf.get("nodes") or []) if n.get("name")]
    joint_names: list[str] = []
    for skin in gltf.get("skins") or []:
        for j in skin.get("joints") or []:
            name = (gltf.get("nodes") or [])[j].get("name")
            if name:
                joint_names.append(name)
    report["joint_count"] = len(joint_names)
    report["joint_names_sample"] = joint_names[:20]
    from collections import Counter
    report["braid_bones"] = sorted(n for n in set(joint_names) if n.startswith("braid_"))

    missing_bones = [b for b in REQUIRED_BONES if b not in joint_names]
    # 'face' may be identified by glTF mesh name (meshes[].name — what three.js
    # names primitive children from) or by node name (Blender object name).
    # jinx-full.glb has both == 'face'; accept either, but report which matched.
    face_node = next((n for n in (gltf.get("nodes") or [])
                      if n.get("name") == "face" and n.get("mesh") is not None), None)
    face = (next((m for m in meshes_info if m["name"] == "face"), None)
            or (meshes_info[face_node["mesh"]] if face_node is not None
                and face_node["mesh"] < len(meshes_info) else None))
    face_morphs = face["morph_targets"] if face else []
    missing_morphs = [m for m in REQUIRED_MORPHS if m not in face_morphs]
    report["face_mesh_present"] = face is not None
    report["face_mesh_name"] = face["name"] if face else None
    report["face_node_present"] = face_node is not None
    report["missing_required_bones"] = missing_bones
    report["missing_required_morphs_on_face"] = missing_morphs
    report["contract_ok"] = not missing_bones and face is not None and not missing_morphs

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n")

    print(f"[validate] {path.name}: {report['size_bytes']/1e6:.2f} MB | tris={total_tris} "
          f"| meshes={len(meshes_info)} | joints={report['joint_count']} "
          f"| materials={report['material_count']} | images={report['image_count']} "
          f"| draco={report['draco']}")
    for m in meshes_info:
        print(f"[validate]   mesh {m['name']}: tris={m['triangles']} prims={m['primitives']} "
              f"morphs={len(m['morph_targets'])} {m['morph_targets'][:6]}")
    print(f"[validate]   braid bones: {report['braid_bones']}")
    print(f"[validate]   face mesh present: {report['face_mesh_present']} "
          f"(mesh name={report['face_mesh_name']!r}, node named 'face': {report['face_node_present']})")
    if missing_bones:
        print(f"[validate]   MISSING BONES: {missing_bones}")
    if missing_morphs:
        print(f"[validate]   MISSING MORPHS on 'face': {missing_morphs}")
    print(f"[validate]   CONTRACT: {'OK' if report['contract_ok'] else 'NOT SATISFIED (see above)'}")
    return 0 if report["contract_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
