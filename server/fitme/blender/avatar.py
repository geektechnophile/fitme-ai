"""Template `avatar_build`: writes the rigged avatar as .glb, then measures the file it wrote.

Run as `python -m fitme.blender.avatar job.json`, in its own process so that all memory is handed
back when it ends. The check reads the finished file from disk and slices it with bmesh. It shares
no code with the tape measurements in `fitme.body.measure`, so the two confirm each other.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import bmesh
import numpy as np
from mathutils.geometry import convex_hull_2d

from fitme.blender import TEMPLATE_VERSION
from fitme.blender.common import Rig, load_image, new_mesh, reset, set_uv
from fitme.body.model import Body


def material(colour: str, surface: str) -> bpy.types.Material:
    m = bpy.data.materials.new("avatar")
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes["Principled BSDF"]
    base = nodes.new("ShaderNodeTexImage")
    base.image = load_image(colour)
    links.new(base.outputs["Color"], shader.inputs["Base Color"])
    rough = nodes.new("ShaderNodeTexImage")
    rough.image = load_image(surface, data=True)
    split = nodes.new("ShaderNodeSeparateColor")
    links.new(rough.outputs["Color"], split.inputs["Color"])
    links.new(split.outputs["Green"], shader.inputs["Roughness"])
    links.new(split.outputs["Blue"], shader.inputs["Metallic"])
    return m


def write(job: dict) -> None:
    body = Body.load(job["body"])
    reset()
    rig = Rig(body)
    o = new_mesh("avatar", body.vertices, body.faces)
    set_uv(o, body.uv)
    o.data.materials.append(material(job["colour"], job["surface"]))
    rig.attach(o, body.weight_idx, body.weight_val)
    rig.obj["avatar_id"] = job["avatar_id"]
    rig.obj["template"] = f"avatar_build {TEMPLATE_VERSION}"
    bpy.ops.export_scene.gltf(
        filepath=job["output"], export_format="GLB", export_yup=True, export_skins=True,
        export_animations=False, export_morph=False, export_extras=True, export_normals=True,
        export_texcoords=True, export_image_format="AUTO", export_cameras=False, export_lights=False)


# ---------------------------------------------------------------- reading the file back


def rings(bm: bmesh.types.BMesh, z: float) -> list[np.ndarray]:
    """Closed outlines where a horizontal plane cuts the mesh, as 2D points."""
    cut = bm.copy()
    geom = cut.verts[:] + cut.edges[:] + cut.faces[:]
    found = bmesh.ops.bisect_plane(cut, geom=geom, plane_co=(0, 0, z), plane_no=(0, 0, 1))["geom_cut"]
    edges = [e for e in found if isinstance(e, bmesh.types.BMEdge)]
    todo, out = set(edges), []
    near: dict = {}
    for e in edges:
        for p in e.verts:
            near.setdefault(p, []).append(e)
    while todo:
        stack, points = [todo.pop()], []
        while stack:
            e = stack.pop()
            for p in e.verts:
                points.append(p.co.xy[:])
                for other in near[p]:
                    if other in todo:
                        todo.remove(other)
                        stack.append(other)
        out.append(np.array(points))
    cut.free()
    return out


def tape(points: np.ndarray) -> float:
    """Length of a tape pulled round the points."""
    hull = points[convex_hull_2d([tuple(p) for p in points])]
    return float(np.linalg.norm(np.roll(hull, -1, 0) - hull, axis=1).sum())


def trunk_ring(bm, z: float) -> np.ndarray | None:
    """The outline that crosses the middle of the body, not an arm or a single leg."""
    middle = [r for r in rings(bm, z) if r[:, 0].min() < 0 < r[:, 0].max()]
    return max(middle, key=tape) if middle else None


def read_back(path: str, levels: dict[str, float]) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    skins = [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == rig]
    if len(skins) != 1:
        raise RuntimeError(f"expected one skinned mesh in the file, found {len(skins)}")
    o = skins[0]
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.transform(o.matrix_world)
    triangles = len(bm.faces)
    # the file splits vertices along texture seams; weld them to get the closed surface back
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    v = np.array([p.co[:] for p in bm.verts])
    out = {"height": float(np.ptp(v[:, 2]))}
    for name in ("chest", "underbust", "waist", "hip"):
        out[name] = tape(trunk_ring(bm, levels[name]))
    out["thigh"] = max(tape(r) for r in rings(bm, levels["thigh"]) if r[:, 0].min() > -0.002)
    # inside leg: the lowest level at which the two legs have become one outline
    lo, hi = levels["knee"], levels["hip"]
    for _ in range(14):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if trunk_ring(bm, mid) is not None else (mid, hi)
    out["inseam"] = hi - float(v[:, 2].min())
    joints = {b.name: list(rig.matrix_world @ b.head_local) for b in rig.data.bones}
    totals = np.array([sum(g.weight for g in p.groups) for p in o.data.vertices])
    result = {
        "measured_cm": {k: round(x * 100, 2) for k, x in out.items()},
        "joints": joints,
        "parents": {b.name: b.parent.name if b.parent else None for b in rig.data.bones},
        "triangles": triangles,
        "closed_surface": all(e.is_manifold for e in bm.edges),
        "every_vertex_follows_a_bone": bool(np.abs(totals - 1).max() < 0.002),
        "feet_on_floor": abs(float(v[:, 2].min())) < 5e-4,
        "faces_viewer": joints["toe2-1.L"][1] < joints["foot.L"][1],
        "avatar_id": rig.get("avatar_id"),
    }
    bm.free()
    return result


def main(job_file: str) -> None:
    job = json.loads(Path(job_file).read_text())
    write(job)
    check = read_back(job["output"], job["levels"])
    check["blender"] = bpy.app.version_string
    check["template"] = TEMPLATE_VERSION
    Path(job["report"]).write_text(json.dumps(check))


if __name__ == "__main__":
    main(sys.argv[1])
