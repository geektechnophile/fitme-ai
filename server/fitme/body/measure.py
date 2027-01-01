"""Tape measurements taken on the 3D body.

A tape bridges hollows, so every girth is the perimeter of the convex hull of a slice. Landmark
heights follow skin landmarks: nipple (chest), narrow of the back (waist), fullest seat (hip).
`docs/guides/measurements.md` describes every measurement in words.
"""

from __future__ import annotations

import numpy as np
from scipy.spatial import ConvexHull, QhullError

from fitme.body.model import ARM, FOOT, HEAD, Body

DENSITY = 1000.0  # kg/m3, average for a clothed-lung human body

# Vertices of the body topology that mark the measuring levels.
NIPPLE = 8455
SEAT = 10822
SHOULDER_TIPS = [[8220, 8260], [1558, 1604]]  # left and right: the bony tip lies between each pair
CROTCH = [4354, 4356, 4358, 6415, 4360, 4251]  # front to back; the lowest one depends on build
WAIST_RING = [
    4092, 4097, 4102, 4105, 4112, 4113, 4114, 4115, 4116, 4117, 4118, 4119, 4120, 4121, 4122,
    4157, 4159, 4160, 4161, 4162, 4163, 4164, 4165, 4180, 10725, 10728, 10731, 10739, 10740,
    10741, 10742, 10743, 10744, 10745, 10746, 10747, 10748, 10749, 10782, 10784, 10785, 10786,
    10787, 10788, 10789, 10802,
]


def hull_perimeter(points: np.ndarray) -> float:
    if len(points) < 3:
        return 0.0
    try:
        return float(ConvexHull(points).area)  # in 2D scipy calls the perimeter "area"
    except QhullError:
        return 0.0


class Measurer:
    """Takes measurements on any mesh sharing the body topology."""

    def __init__(self, faces: np.ndarray, bones: list[str], weight_idx: np.ndarray,
                 weight_val: np.ndarray):
        self.faces = faces
        self.bones = bones
        dominant = weight_idx[np.arange(len(weight_idx)), weight_val.argmax(1)]
        names = np.array(bones)[dominant]
        self.vertex_bone = names

        def mask(prefixes, side=""):
            return np.array([n.startswith(prefixes) and n.endswith(side) for n in names])

        self.is_arm = mask(ARM)
        self.is_head = mask(HEAD)
        self.is_foot = mask(FOOT)
        self.is_leg = {s: mask(("upperleg", "lowerleg"), s) for s in (".L", ".R")}
        self.is_arm_side = {s: mask(ARM, s) for s in (".L", ".R")}
        e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 3]], faces[:, [3, 0]]])
        self.edges = np.unique(np.sort(e, axis=1), axis=0)

        def edges_of(m):
            return self.edges[m[self.edges].all(axis=1)]

        trunk = ~(self.is_arm | self.is_head | self.is_foot)
        self.trunk_edges = edges_of(trunk)
        is_neck = mask(("neck", "head"))
        self.neck_edges = self.edges[is_neck[self.edges].any(axis=1)]
        self.leg_edges = {s: edges_of(m) for s, m in self.is_leg.items()}
        self.arm_edges = {s: edges_of(m) for s, m in self.is_arm_side.items()}
        # vertices where arm and trunk faces meet
        arm_face = self.is_arm[faces].any(1) & ~self.is_arm[faces].all(1)
        self.arm_seam = np.unique(faces[arm_face])
        tri = np.concatenate([faces[:, [0, 1, 2]], faces[:, [0, 2, 3]]])
        self.tri = tri

    @classmethod
    def of(cls, body: Body) -> Measurer:
        return cls(body.faces, body.bones, body.weight_idx, body.weight_val)

    @staticmethod
    def cut(v: np.ndarray, edges: np.ndarray, origin, normal) -> np.ndarray:
        """Points where mesh edges cross a plane."""
        d = (v - origin) @ normal
        a, b = d[edges[:, 0]], d[edges[:, 1]]
        hit = (a <= 0) != (b <= 0)
        e, a, b = edges[hit], a[hit], b[hit]
        t = (a / (a - b))[:, None]
        return v[e[:, 0]] * (1 - t) + v[e[:, 1]] * t

    def slice_z(self, v, edges, z) -> np.ndarray:
        return self.cut(v, edges, np.array([0, 0, z]), np.array([0, 0, 1.0]))[:, :2]

    def crotch_z(self, v: np.ndarray) -> float:
        return float(v[CROTCH, 2].min())

    def armpit_z(self, v: np.ndarray) -> float:
        return float(v[self.arm_seam, 2].min())

    def shoulder_tips(self, v: np.ndarray) -> np.ndarray:
        return v[SHOULDER_TIPS].mean(axis=1)

    def volume(self, v: np.ndarray) -> float:
        a, b, c = v[self.tri[:, 0]], v[self.tri[:, 1]], v[self.tri[:, 2]]
        return float(abs(np.einsum("ij,ij->i", np.cross(a, b), c).sum()) / 6)

    def landmarks(self, v: np.ndarray) -> dict[str, float]:
        """Measuring heights, taken from fixed skin landmarks so they move smoothly with shape."""
        stature = float(np.ptp(v[:, 2]))
        armpit = self.armpit_z(v)
        return {"hip": float(v[SEAT, 2]), "waist": float(v[WAIST_RING, 2].mean() + 0.01 * stature),
                # a tape passes under the arms, and on babies the nipple line is above the armpit
                "chest": min(float(v[NIPPLE, 2]), armpit - 0.002 * stature),
                "crotch": self.crotch_z(v), "armpit": armpit}

    def head(self, v: np.ndarray, heads: np.ndarray) -> float:
        """Around the forehead, above the ears."""
        eye, top = float(heads[self.bones.index("eye.L")][2]), float(v[:, 2].max())
        return max(hull_perimeter(self.slice_z(v, self.edges, eye + t * (top - eye)))
                   for t in (0.25, 0.4))

    def across_back(self, v: np.ndarray) -> float:
        """A tape pulled tight across the back from one shoulder tip to the other.

        A tight tape slides up the back to where the way is shortest, so several tilts are tried.
        """
        a, b = self.shoulder_tips(v)
        straight = float(np.linalg.norm(a - b))
        lengths = []
        for t in np.radians((20, 30, 40, 50, 60)):
            p = self.cut(v, self.edges, a, np.array([0, -np.sin(t), np.cos(t)])) - a
            p = np.stack([p[:, 0] + a[0], p @ [0, np.cos(t), np.sin(t)]], 1)
            p = p[(p[:, 1] > 0) & (np.abs(p[:, 0]) < a[0])]
            lengths.append(hull_perimeter(np.vstack([p, [a[0], 0], [b[0], 0]])) - straight)
        return max(min(lengths), straight)

    def limb(self, v, edges, a, b, ts) -> list[float]:
        axis = (b - a) / np.linalg.norm(b - a)
        ref = np.cross(axis, [0, 1.0, 0])
        ref /= np.linalg.norm(ref)
        other = np.cross(axis, ref)
        out = []
        for t in ts:
            p = self.cut(v, edges, a + (b - a) * t, axis)
            out.append(hull_perimeter(np.stack([p @ ref, p @ other], 1)))
        return out

    def measure(self, v: np.ndarray, heads: np.ndarray, full: bool = True) -> dict[str, float]:
        """All measurements in metres (mass in kg)."""
        bone = {n: heads[i] for i, n in enumerate(self.bones)}
        stature = float(np.ptp(v[:, 2]))
        lm = self.landmarks(v)

        def at(z: float) -> float:
            return hull_perimeter(self.slice_z(v, self.trunk_edges, z))

        m = {
            "stature": stature,
            "chest": at(lm["chest"]),
            "underbust": at(lm["chest"] - 0.045 * stature),
            "waist": at(lm["waist"]),
            "hip": at(lm["hip"]),
            "mass": self.volume(v) * DENSITY,
        }
        crotch = lm["crotch"]
        thigh_z = crotch - 0.015 * stature
        both = self.slice_z(v, self.trunk_edges, thigh_z)
        m["thigh"] = hull_perimeter(both[both[:, 0] > 0])
        up, el, wr = (bone[f"{n}.L"] for n in ("upperarm01", "lowerarm01", "wrist"))
        arms = self.limb(v, self.arm_edges[".L"], up, el, (0.45, 0.55, 0.65))
        m["upper_arm"] = max(arms)
        if not full:
            return m | {f"z_{k}": z for k, z in lm.items()}
        knee_z = float(bone["lowerleg01.L"][2])
        ankle_z = float(bone["foot.L"][2])
        leg = lambda z: hull_perimeter(self.slice_z(v, self.leg_edges[".L"], z))  # noqa: E731
        m["knee"] = leg(knee_z)
        m["calf"] = max(leg(z) for z in np.linspace(ankle_z, knee_z, 9)[3:8])
        m["ankle"] = min(leg(z) for z in np.linspace(ankle_z, knee_z, 12)[1:4])
        m["wrist"] = min(self.limb(v, self.arm_edges[".L"], el, wr, (0.88, 0.93, 0.98)))
        lo, hi = bone["neck01"], bone["head"]
        axis = (hi - lo) / np.linalg.norm(hi - lo)
        side = np.array([1.0, 0, 0])
        depth = np.cross(axis, side)
        neck = []
        for t in np.linspace(0.15, 0.75, 7):
            p = self.cut(v, self.neck_edges, lo + (hi - lo) * t, axis)
            neck.append(hull_perimeter(np.stack([p @ side, p @ depth], 1)))
        m["neck"] = min(n for n in neck if n > 0)
        m["shoulder_width"] = self.across_back(v)
        # as if the arm hung straight down: the tape starts above the joint, at the shoulder tip
        m["sleeve"] = float(self.shoulder_tips(v)[0, 2] - up[2] + np.linalg.norm(el - up)
                            + np.linalg.norm(wr - el))
        nape = float(bone["neck01"][2])
        m["back_length"] = (nape - lm["waist"]) * 1.04
        m["inseam"] = crotch
        m["outseam"] = lm["waist"]
        return m | {f"z_{k}": z for k, z in lm.items()}
