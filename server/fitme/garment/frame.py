"""What a pattern cutter needs to know about a body.

Everything here is measured on the body in the fitting pose: the envelope a tape would follow at
any height, the front and back surfaces up to the shoulder ridge, and slices along the limbs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import ConvexHull, QhullError

from fitme.body.measure import Measurer
from fitme.body.model import Body


def convex(points: np.ndarray) -> np.ndarray:
    """Counter-clockwise convex hull, or an empty array."""
    if len(points) < 4:
        return np.zeros((0, 2))
    try:
        return points[ConvexHull(points).vertices]
    except QhullError:
        return np.zeros((0, 2))


def perimeter(poly: np.ndarray) -> float:
    return float(np.linalg.norm(np.roll(poly, -1, 0) - poly, axis=1).sum())


def support(poly: np.ndarray, angles: np.ndarray) -> np.ndarray:
    """Support function of a convex polygon: how far it reaches in each direction."""
    d = np.stack([np.cos(angles), np.sin(angles)])
    return (poly @ d).max(0)


@dataclass
class Tube:
    """Convex slices along a path, each stored as a support function in its own plane."""

    centre: np.ndarray  # (K, 3)
    u: np.ndarray  # (K, 3) in-plane axis for angle 0
    w: np.ndarray  # (K, 3) in-plane axis for angle 90
    h: np.ndarray  # (K, A) support values
    girth: np.ndarray  # (K,)

    ANGLES = np.linspace(0, 2 * np.pi, 144, endpoint=False)

    def at(self, k: np.ndarray):
        """Interpolated centre, axes, support and girth at fractional stations."""
        k = np.clip(np.asarray(k, float), 0, len(self.centre) - 1)
        i = np.minimum(k.astype(int), len(self.centre) - 2)
        t = (k - i)[..., None]
        mix = lambda a: a[i] * (1 - t) + a[i + 1] * t  # noqa: E731
        u, w = mix(self.u), mix(self.w)
        u /= np.linalg.norm(u, axis=-1, keepdims=True)
        w -= (w * u).sum(-1, keepdims=True) * u
        w /= np.linalg.norm(w, axis=-1, keepdims=True)
        return mix(self.centre), u, w, mix(self.h), mix(self.girth[:, None])[..., 0]


def offset_ring(h: np.ndarray, girth: float, body_girth: float, clearance: float | None):
    """Points (A, 2) of a convex ring with the wanted girth around a support function.

    Growing a convex curve by d lengthens it by 2*pi*d, so the offset follows from the girth. When
    `clearance` is given the ring never comes closer to the body than that.
    """
    a = Tube.ANGLES
    d = (girth - body_girth) / (2 * np.pi)
    if clearance is not None:
        d = max(d, clearance)
    if d < 0:  # tighter than the body: shrink the shape instead of folding it through itself
        k = girth / body_girth
        h, d = h * k, 0.0
    h = h + d
    da = a[1] - a[0]
    dh = (np.roll(h, -1) - np.roll(h, 1)) / (2 * da)
    c, s = np.cos(a), np.sin(a)
    return np.stack([h * c - dh * s, h * s + dh * c], 1)


@dataclass
class BodyFrame:
    body: Body
    stature: float
    z: dict[str, float]
    girth: dict[str, float]
    trunk: Tube  # from the floor to the armpits, one station per level
    trunk_z: np.ndarray
    leg: dict[str, Tube]
    leg_z: np.ndarray
    arm: dict[str, Tube]
    arm_len: float
    surf_x: np.ndarray  # shoulder surface maps
    surf_z: np.ndarray
    front: np.ndarray  # (Z, X) y of the front envelope
    back: np.ndarray
    ridge_z: np.ndarray  # (X,) height of the shoulder ridge
    ridge_y: np.ndarray
    tip_x: float  # shoulder point, half width
    neck_x: float  # side neck point, half width
    neck_front_z: float
    neck_back_z: float
    extra: dict = field(default_factory=dict)

    @classmethod
    def of(cls, body: Body, measures: dict[str, float]) -> BodyFrame:
        v = body.vertices
        m = Measurer.of(body)
        st = body.stature
        lm = m.landmarks(v)
        bone = body.bone
        edges = m.edges
        trunk_only = m.trunk_edges
        a = Tube.ANGLES

        # trunk and joined legs, floor to armpit
        armpit = lm["armpit"]
        zs = np.linspace(0.02 * st, armpit, 90)
        cen, sup, gir = [], [], []
        foot_free = edges[~(m.is_arm | m.is_head)[edges].any(1)]
        for z in zs:
            low = z < lm["crotch"]
            p = convex(m.slice_z(v, foot_free if low else trunk_only, z))
            c = np.array([0.0, (p[:, 1].min() + p[:, 1].max()) / 2])
            cen.append([0, c[1], z])
            sup.append(support(p - c, a))
            gir.append(perimeter(p))
        # angle 0 is the front (-Y), angle 90 the left side (+X)
        k = len(zs)
        u = np.tile([0, -1.0, 0], (k, 1))
        w = np.tile([1.0, 0, 0], (k, 1))
        sup = np.array([support_rotate(h) for h in sup])
        cen = gaussian_filter1d(np.array(cen), 1.0, axis=0, mode="nearest")
        trunk = Tube(cen, u, w, gaussian_filter1d(sup, 1.0, axis=0, mode="nearest"), np.array(gir))

        # single legs, ankle to crotch
        lz = np.linspace(0.045 * st, lm["crotch"] - 0.004 * st, 60)
        legs = {}
        for side in (".L", ".R"):
            cen, sup, gir = [], [], []
            for z in lz:
                p = m.slice_z(v, foot_free, z)
                p = convex(p[p[:, 0] * (1 if side == ".L" else -1) > 0])
                c = (p.min(0) + p.max(0)) / 2
                cen.append([c[0], c[1], z])
                sup.append(support_rotate(support(p - c, a)))
                gir.append(perimeter(p))
            legs[side] = Tube(gaussian_filter1d(np.array(cen), 1.5, axis=0, mode="nearest"),
                              np.tile([0, -1.0, 0], (len(lz), 1)), np.tile([1.0, 0, 0], (len(lz), 1)),
                              gaussian_filter1d(np.array(sup), 1.5, axis=0, mode="nearest"),
                              gaussian_filter1d(np.array(gir), 1.5, mode="nearest"))

        # arms, shoulder joint to wrist
        arms = {}
        for side in (".L", ".R"):
            s0, e0, w0 = bone("upperarm01" + side), bone("lowerarm01" + side), bone("wrist" + side)
            l1, l2 = np.linalg.norm(e0 - s0), np.linalg.norm(w0 - e0)
            ts = np.linspace(0, 1.03, 44)
            cen, us, ws, sup, gir = [], [], [], [], []
            d1, d2 = (e0 - s0) / l1, (w0 - e0) / l2
            for t in ts:
                q = t * (l1 + l2)
                p0 = s0 + d1 * q if q < l1 else e0 + d2 * (q - l1)
                blend = np.clip((q - l1) / (0.12 * l1) * 0.5 + 0.5, 0, 1)
                d = d1 * (1 - blend) + d2 * blend
                d /= np.linalg.norm(d)
                up = np.array([0, 0, 1.0]) - d[2] * d
                up /= np.linalg.norm(up)
                fr = np.cross(up, d) * (1 if side == ".L" else -1)  # towards the front
                e = m.arm_edges[side] if t > 0.16 else edges
                pts = m.cut(v, e, p0, d) - p0
                pts = pts[np.linalg.norm(pts, axis=1) < 0.075 * st]
                poly = convex(np.stack([pts @ up, pts @ fr], 1))
                c = (poly.min(0) + poly.max(0)) / 2
                cen.append(p0 + up * c[0] + fr * c[1])
                us.append(up)
                ws.append(fr)
                sup.append(support(poly - c, a))
                gir.append(perimeter(poly))
            f = lambda x: gaussian_filter1d(np.array(x), 1.5, axis=0, mode="nearest")  # noqa: E731
            arms[side] = Tube(f(cen), f(us), f(ws), f(sup), f(gir))

        # shoulder region: front and back envelopes over an (x, z) grid
        neck = bone("neck01")
        joint = bone("upperarm01.L")
        tip_x = float(joint[0] * 1.0)
        clip = joint[0] * 1.3
        top = neck[2] + 0.05 * st
        sz = np.linspace(lm["crotch"], top, 120)
        sx = np.linspace(-clip, clip, 121)
        front = np.full((len(sz), len(sx)), np.nan)
        back = front.copy()
        no_head = m.edges[~(m.is_head & (v[:, 2] > neck[2] + 0.06 * st))[m.edges].any(1)]
        for i, z in enumerate(sz):
            e = trunk_only if z < armpit else no_head
            p = m.slice_z(v, e, z)
            p = p[np.abs(p[:, 0]) <= clip * 1.03]
            hull = convex(p)
            if not len(hull):
                continue
            front[i], back[i] = envelope(hull, sx)
        ridge_z = np.empty(len(sx))
        ridge_y = np.empty(len(sx))
        body_part = ~m.is_head & (v[:, 2] > armpit - 0.02 * st)
        bx = v[body_part]
        for j, x in enumerate(sx):
            near = bx[np.abs(bx[:, 0] - x) < 0.008 * st]
            i = near[:, 2].argmax()
            ridge_z[j], ridge_y[j] = near[i, 2], near[i, 1]
        ridge_z = gaussian_filter1d(ridge_z, 2)
        ridge_y = gaussian_filter1d(ridge_y, 3)

        neck_girth = measures.get("neck", 0.2 * st)
        neck_x = neck_girth / (2 * np.pi) * 1.12
        # a baby's head sits so low that a tape round the neck catches it, so look for the narrowest level
        no_arm = m.edges[~m.is_arm[m.edges].any(1)]
        narrow = min(float(np.abs(m.slice_z(v, no_arm, neck[2] + t * st)[:, 0]).max())
                     for t in np.linspace(-0.01, 0.04, 6))
        neck_x = min(neck_x, max(narrow, 0.48 * tip_x))
        return cls(body, st, lm | {"neck": float(neck[2]), "ankle": float(bone("foot.L")[2]),
                                   "knee": float(bone("lowerleg01.L")[2])},
                   {k: float(x) for k, x in measures.items() if not k.startswith("z_")},
                   trunk, zs, legs, lz, arms,
                   float(np.linalg.norm(bone("lowerarm01.L") - joint)
                         + np.linalg.norm(bone("wrist.L") - bone("lowerarm01.L"))),
                   sx, sz, front, back, ridge_z, ridge_y, tip_x, neck_x,
                   neck_front_z=float(neck[2] - 0.036 * st), neck_back_z=float(neck[2] + 0.006 * st))

    def ridge(self, x):
        return (np.interp(x, self.surf_x, self.ridge_y), np.interp(x, self.surf_x, self.ridge_z))

    def surface(self, x, z, back: bool):
        """y of the front or back envelope at (x, z), continued smoothly past the edges."""
        g = self.back if back else self.front
        i = np.clip((z - self.surf_z[0]) / (self.surf_z[1] - self.surf_z[0]), 0, len(self.surf_z) - 1.001)
        j = np.clip((x - self.surf_x[0]) / (self.surf_x[1] - self.surf_x[0]), 0, len(self.surf_x) - 1.001)
        i0, j0 = i.astype(int), j.astype(int)
        a, b = i - i0, j - j0
        filled = self.extra.setdefault("back" if back else "front", fill(g))
        return ((1 - a) * ((1 - b) * filled[i0, j0] + b * filled[i0, j0 + 1])
                + a * ((1 - b) * filled[i0 + 1, j0] + b * filled[i0 + 1, j0 + 1]))

    def cape(self) -> tuple[np.ndarray, Tube]:
        """Envelope of the torso together with the arms down to the elbows, for wraps."""
        if "cape" not in self.extra:
            v, st = self.body.vertices, self.stature
            m = Measurer.of(self.body)
            reach = abs(self.body.bone("lowerarm01.L")[0]) * 1.02
            zs = np.linspace(0.012 * st, self.z["neck"] - 0.004 * st, 90)
            cen, sup, gir = [], [], []
            keep = m.edges[~m.is_head[m.edges].any(1)]
            for z in zs:
                q = m.slice_z(v, keep, z)
                p = convex(q[np.abs(q[:, 0]) < reach])
                c = np.array([0.0, (p[:, 1].min() + p[:, 1].max()) / 2])
                cen.append([0, c[1], z])
                sup.append(support_rotate(support(p - c, Tube.ANGLES)))
                gir.append(perimeter(p))
            f = lambda x: gaussian_filter1d(np.array(x), 1.2, axis=0, mode="nearest")  # noqa: E731
            n = len(zs)
            self.extra["cape"] = (zs, Tube(f(cen), np.tile([0, -1.0, 0], (n, 1)),
                                           np.tile([1.0, 0, 0], (n, 1)), f(sup), f(gir)))
        return self.extra["cape"]

    def trunk_station(self, z):
        return np.interp(z, self.trunk_z, np.arange(len(self.trunk_z)))

    def leg_station(self, z):
        return np.interp(z, self.leg_z, np.arange(len(self.leg_z)))


def support_rotate(h: np.ndarray) -> np.ndarray:
    """From world angle (0 = +X, counter-clockwise) to garment angle (0 = front, 90 = left)."""
    n = len(h)
    # garment angle t points to (sin t, -cos t) in world x, y, which is world angle t - 90 degrees
    return np.roll(h, n // 4)


def envelope(hull: np.ndarray, xs: np.ndarray):
    """Lower and upper y of a convex polygon at each x, NaN outside it."""
    a, b = hull, np.roll(hull, -1, 0)
    lo = np.full(len(xs), np.nan)
    hi = np.full(len(xs), np.nan)
    for p, q in zip(a, b, strict=True):
        x0, x1 = sorted((p[0], q[0]))
        if x1 - x0 < 1e-9:
            continue
        s = (xs >= x0) & (xs <= x1)
        y = p[1] + (xs[s] - p[0]) / (q[0] - p[0]) * (q[1] - p[1])
        lo[s] = np.fmin(lo[s], y)
        hi[s] = np.fmax(hi[s], y)
    return lo, hi


def fill(g: np.ndarray) -> np.ndarray:
    """Replace NaN by the nearest valid value, sideways first, then down."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter

    idx = distance_transform_edt(np.isnan(g), sampling=(1.0, 0.4), return_distances=False,
                                 return_indices=True)
    return gaussian_filter(g[tuple(idx)], 1.0, mode="nearest")
