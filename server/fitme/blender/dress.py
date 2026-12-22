"""Finished garments as Blender objects, with the materials every template and export shares."""

from __future__ import annotations

from pathlib import Path

import bpy
import numpy as np

from fitme.blender.common import load_image, new_mesh, set_uv
from fitme.garment.fabrics import PRESETS
from fitme.garment.finish import PRINTED, Finished, surface_kind
from fitme.garment.paint import rgb

SHINE = {"button": (0.35, 0.0), "dark": (0.9, 0.0), "metal": (0.32, 1.0), "tape": (0.7, 0.0), "cord": (0.9, 0.0)}


def linear(colour: str) -> tuple[float, float, float, float]:
    """Blender wants light, not the screen values people write colours in."""
    c = rgb(colour).astype(float)
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return (*c.tolist(), 1.0)


def printed(name: str, one: Finished, kind: str, folder: Path) -> tuple[bpy.types.Material, float]:
    """Cloth with its picture and weave. Also returns how many metres one weave repeat covers."""
    f = PRESETS[one.spec.fabric]
    m = bpy.data.materials.new(f"{name} {kind}")
    m.use_nodes = True
    m.use_backface_culling = False
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = f.roughness
    shader.inputs["Sheen Weight"].default_value = f.sheen
    shader.inputs["Sheen Roughness"].default_value = 0.4
    base = nodes.new("ShaderNodeTexImage")
    base.image = load_image(str(folder / f"{name}.png"))
    links.new(base.outputs["Color"], shader.inputs["Base Color"])
    picture, metres = surface_kind(kind, one.spec)
    file = folder / f"weave_{kind if kind != 'fabric' else f.weave}_{one.spec.fabric.value}.png"
    if not file.exists():
        picture.save(file)
    where = nodes.new("ShaderNodeUVMap")
    where.uv_map = "weave"
    fine = nodes.new("ShaderNodeTexImage")
    fine.image = load_image(str(file), data=True)
    links.new(where.outputs["UV"], fine.inputs["Vector"])
    bump = nodes.new("ShaderNodeNormalMap")
    bump.uv_map = "weave"
    links.new(fine.outputs["Color"], bump.inputs["Color"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return m, metres


def plain(name: str, kind: str, colour: str) -> bpy.types.Material:
    m = bpy.data.materials.new(f"{name} {kind}")
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = linear(colour)
    shader.inputs["Roughness"].default_value, shader.inputs["Metallic"].default_value = SHINE[kind]
    return m


def garment(name: str, one: Finished, points: list[np.ndarray], folder: Path,
            hide: bool = True) -> bpy.types.Object:
    """One object for a finished piece. `hide` leaves out what other layers cover completely."""
    folder.mkdir(parents=True, exist_ok=True)
    one.picture.save(folder / f"{name}.png")
    start = np.cumsum([0] + [len(p) for p in points])
    shown = [~h if hide and one.hidden else np.ones(len(p.faces), bool)
             for h, p in zip(one.hidden or [None] * len(one.parts), one.parts, strict=True)]
    faces = np.concatenate([p.faces[s] + a for p, s, a in zip(one.parts, shown, start[:-1], strict=True)])
    kind = np.concatenate([p.kind[s] for p, s in zip(one.parts, shown, strict=True)])
    panel = np.concatenate([p.panel[s] for p, s in zip(one.parts, shown, strict=True)])
    flat = np.concatenate([p.flat[s] for p, s in zip(one.parts, shown, strict=True)])
    v = np.concatenate(points)

    uv = np.zeros_like(flat)
    for x in np.unique(panel):
        if x != "plain":
            uv[panel == x] = one.layout.uv(str(x), flat[panel == x])
    weave = np.zeros_like(flat)
    kinds = [str(x) for x in np.unique(kind)]
    materials = []
    for k in kinds:
        if k in PRINTED:
            m, metres = printed(name, one, k, folder)
            weave[kind == k] = flat[kind == k] / metres
        else:
            m = plain(name, k, one.colours[k])
        materials.append(m)

    # triangles are stored as quads with one point repeated, which Blender does not accept
    double = faces == np.roll(faces, -1, 1)
    tri = double.any(1)
    drop = np.argmax(double[tri], 1)
    keep = np.arange(4)[None] != drop[:, None]
    o = mesh(name, v, faces[~tri], faces[tri][keep].reshape(-1, 3))
    order = np.concatenate([np.flatnonzero(~tri), np.flatnonzero(tri)])
    for layer, x in (("UVMap", uv), ("weave", weave)):
        set_uv(o, np.concatenate([x[~tri].reshape(-1, 2), x[tri][keep].reshape(-1, 2)]), layer)
    for m in materials:
        o.data.materials.append(m)
    slot = np.searchsorted(np.array(kinds), kind[order]).astype(np.int32)
    o.data.polygons.foreach_set("material_index", slot)
    o.data.update()
    return o


def mesh(name: str, v: np.ndarray, quads: np.ndarray, triangles: np.ndarray) -> bpy.types.Object:
    if not len(triangles):
        return new_mesh(name, v, quads)
    me = bpy.data.meshes.new(name)
    corners = np.concatenate([quads.ravel(), triangles.ravel()]).astype(np.int32)
    size = np.concatenate([np.full(len(quads), 4), np.full(len(triangles), 3)])
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", np.asarray(v, np.float32).ravel())
    me.loops.add(len(corners))
    me.loops.foreach_set("vertex_index", corners)
    me.polygons.add(len(size))
    me.polygons.foreach_set("loop_start", np.concatenate([[0], np.cumsum(size)[:-1]]).astype(np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(len(size), bool))
    me.update(calc_edges=True)
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o
