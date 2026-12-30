"""Scene building blocks shared by the templates."""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from fitme.body.model import Body


def reset(fps: int = 24) -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.fps = fps
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 1.0  # one unit is one metre, always
    # Blender's cloth solver applies gravity per frame, not per second (measured: 5.7 m/s2 at 24 fps
    # with the usual -9.81). This scales it so cloth falls at 9.81 m/s2 at any frame rate.
    s.gravity = (0, 0, -9810.0 / fps**2)
    return s


def new_mesh(name: str, v: np.ndarray, faces: np.ndarray, smooth: bool = True) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    faces = np.asarray(faces)
    n, k = faces.shape
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", np.asarray(v, np.float32).ravel())
    me.loops.add(n * k)
    me.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, n * k, k, dtype=np.int32))
    if smooth:
        me.polygons.foreach_set("use_smooth", np.ones(n, bool))
    me.update(calc_edges=True)
    me.validate()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def set_uv(o: bpy.types.Object, uv: np.ndarray, name: str = "UVMap") -> None:
    layer = o.data.uv_layers.get(name) or o.data.uv_layers.new(name=name)
    layer.data.foreach_set("uv", np.asarray(uv, np.float32).reshape(-1))


def positions(o: bpy.types.Object) -> np.ndarray:
    """Vertex positions after all modifiers."""
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    e.to_mesh_clear()
    return v.reshape(-1, 3).astype(np.float64)


def add_weights(o: bpy.types.Object, bones: list[str], idx: np.ndarray, val: np.ndarray) -> None:
    groups = [o.vertex_groups.new(name=b) for b in bones]
    for b in np.unique(idx[val > 1e-4]):
        rows, cols = np.nonzero((idx == b) & (val > 1e-4))
        w = val[rows, cols]
        # equal weights are added together, which is far quicker than one call per vertex
        q = np.round(w, 3)
        for x in np.unique(q):
            groups[b].add(rows[q == x].tolist(), float(x), "ADD")


class Rig:
    """Blender armature that reproduces the numpy skeleton exactly."""

    def __init__(self, body: Body, name: str = "rig"):
        self.body = body
        arm = bpy.data.armatures.new(name)
        self.obj = bpy.data.objects.new(name, arm)
        bpy.context.scene.collection.objects.link(self.obj)
        bpy.context.view_layer.objects.active = self.obj
        bpy.ops.object.mode_set(mode="EDIT")
        kids: dict[int, list[int]] = {}
        for i, p in enumerate(body.parents):
            if p >= 0 and p != i:
                kids.setdefault(p, []).append(i)
        for i, b in enumerate(body.bones):
            e = arm.edit_bones.new(b)
            head = Vector(body.heads[i])
            child = [c for c in kids.get(i, []) if np.linalg.norm(body.heads[c] - body.heads[i]) > 0.004]
            if len(child) == 1:
                tail = Vector(body.heads[child[0]])
            else:
                d = body.heads[i] - body.heads[max(body.parents[i], 0)]
                d = d / max(np.linalg.norm(d), 1e-6) if np.linalg.norm(d) > 1e-5 else np.array([0, 0, 1])
                tail = head + Vector(d * 0.02 * body.stature / 1.7)
            e.head, e.tail = head, tail
            p = body.parents[i]
            if p >= 0 and p != i:
                e.parent = arm.edit_bones[body.bones[p]]
        bpy.ops.object.mode_set(mode="OBJECT")
        self.rest = {b.name: np.array(b.matrix_local.to_3x3()) for b in arm.bones}
        for pb in self.obj.pose.bones:
            pb.rotation_mode = "QUATERNION"
        self._last: dict[str, Quaternion] = {}

    def key(self, frame: float, pose: dict[str, np.ndarray], root=(0, 0, 0)) -> None:
        """Insert a keyframe from world-axis rotations, see fitme.body.pose."""
        for name, d in pose.items():
            r = self.rest[name]
            q = Matrix((r.T @ d @ r).tolist()).to_quaternion()
            if name in self._last and self._last[name].dot(q) < 0:
                q.negate()
            self._last[name] = q
            pb = self.obj.pose.bones[name]
            pb.rotation_quaternion = q
            pb.keyframe_insert("rotation_quaternion", frame=frame, group=name)
        rb = self.obj.pose.bones["root"]
        rb.location = Vector(self.rest["root"].T @ np.asarray(root, float))
        rb.keyframe_insert("location", frame=frame, group="root")

    def interpolation(self, mode: str = "LINEAR") -> None:
        act = self.obj.animation_data.action
        for c in fcurves(act):
            for k in c.keyframe_points:
                k.interpolation = mode

    def attach(self, o: bpy.types.Object, idx: np.ndarray, val: np.ndarray) -> None:
        add_weights(o, self.body.bones, idx, val)
        m = o.modifiers.new("Armature", "ARMATURE")
        m.object = self.obj
        m.use_deform_preserve_volume = False


def fcurves(action):
    if hasattr(action, "fcurves"):
        return action.fcurves
    return [c for layer in action.layers for strip in layer.strips for bag in strip.channelbags
            for c in bag.fcurves]


def nearest_weights(body: Body, points: np.ndarray, k: int = 6) -> tuple[np.ndarray, np.ndarray]:
    """Skin weights for cloth vertices, blended from the nearest skin."""
    from scipy.spatial import cKDTree

    dist, near = cKDTree(body.vertices).query(points, k=k)
    w = 1 / np.maximum(dist, 1e-4) ** 2
    w /= w.sum(1, keepdims=True)
    dense = np.zeros((len(points), len(body.bones)), np.float32)
    rows = np.arange(len(points))
    for a in range(k):
        for b in range(body.weight_idx.shape[1]):
            np.add.at(dense, (rows, body.weight_idx[near[:, a], b]),
                      w[:, a] * body.weight_val[near[:, a], b])
    top = np.argsort(-dense, axis=1)[:, :6]
    val = np.take_along_axis(dense, top, 1)
    return top, val / val.sum(1, keepdims=True)


def load_image(path: str, data: bool = False) -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = "Non-Color" if data else "sRGB"
    return img
