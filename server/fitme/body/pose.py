"""Posing by linear blend skinning.

A pose maps bone names to rotation matrices in world axes, applied in the parent's posed frame.
Blender's armature uses the same maths, so what is checked here is what Blender renders.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from fitme.body.model import Body

X, Y, Z = np.eye(3)


def rot(axis, degrees: float) -> np.ndarray:
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    t = np.radians(degrees)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * (k @ k)


def transforms(body: Body, pose: dict[str, np.ndarray], root=(0, 0, 0)):
    """World rotation (relative to rest) and position of every bone."""
    n = len(body.bones)
    q = np.empty((n, 3, 3))
    p = np.empty((n, 3))
    eye = np.eye(3)
    for i, name in enumerate(body.bones):
        d = pose.get(name, eye)
        j = body.parents[i]
        if j < 0 or j == i:
            q[i], p[i] = d, body.heads[i] + root
        else:
            q[i] = q[j] @ d
            p[i] = p[j] + q[j] @ (body.heads[i] - body.heads[j])
    return q, p


def skin(body: Body, q: np.ndarray, p: np.ndarray, vertices: np.ndarray | None = None) -> np.ndarray:
    v = body.vertices if vertices is None else vertices
    t = p - np.einsum("bij,bj->bi", q, body.heads)
    w, idx = body.weight_val, body.weight_idx
    out = np.zeros_like(v)
    for k in range(idx.shape[1]):
        b = idx[:, k]
        out += w[:, k, None] * (np.einsum("vij,vj->vi", q[b], v) + t[b])
    return out / w.sum(1, keepdims=True)


def posed(body: Body, pose: dict[str, np.ndarray], ground: bool = True) -> Body:
    """The body in a new pose, returned as a body whose rest pose is that pose."""
    q, p = transforms(body, pose)
    v = skin(body, q, p)
    poses = body.poses.copy()
    poses[:, :3, :3] = q @ body.poses[:, :3, :3]
    if ground:
        floor = v[:, 2].min()
        v[:, 2] -= floor
        p = p - [0, 0, floor]
    poses[:, :3, 3] = p
    return replace(body, vertices=v, heads=p, poses=poses)


def thigh_gap(body: Body, m) -> float:
    """Smallest distance between the legs below the crotch seam."""
    v = body.vertices
    crotch, knee = m.crotch_z(v), body.bone("lowerleg01.L")[2]
    band = m.is_leg[".L"] & (v[:, 2] < crotch - 0.035 * body.stature) & (v[:, 2] > knee)
    return float(2 * v[band, 0].min())


def fitting_pose(body: Body, gap: float = 0.026) -> dict[str, np.ndarray]:
    """Legs as close together as they go while leaving room for cloth between the thighs."""
    from fitme.body.measure import Measurer

    m = Measurer.of(body)
    hip, ankle = body.bone("upperleg01.L"), body.bone("foot.L")
    leg = ankle - hip
    now = np.degrees(np.arctan2(leg[0], -leg[2]))
    want = np.degrees(np.arcsin(np.clip((0.048 * body.stature - hip[0]) / np.hypot(leg[0], leg[2]),
                                        -0.5, 0.5)))

    def turned(turn: float) -> dict[str, np.ndarray]:
        pose = {}
        for side, s in ((".L", 1), (".R", -1)):
            pose["upperleg01" + side] = rot(Y, s * turn)
            pose["foot" + side] = rot(Y, -s * turn)
        return pose

    need = gap * body.stature / 1.7
    lo, hi = -6.0, float(np.clip(now - want, 0, 25))
    if thigh_gap(posed(body, turned(hi)), m) < need:
        for _ in range(8):
            mid = (lo + hi) / 2
            if thigh_gap(posed(body, turned(mid)), m) < need:
                hi = mid
            else:
                lo = mid
        return turned(lo)
    return turned(hi)


def merge(*poses: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Combine poses; later ones are applied on top of earlier ones."""
    out: dict[str, np.ndarray] = {}
    for p in poses:
        for k, r in p.items():
            out[k] = r @ out[k] if k in out else r
    return out
