"""Unstitched garments: cloth that is wrapped, pleated and tucked instead of sewn.

Each drape follows the way it is worn. A saree is a floor-length wrap with a fan of pleats at the
navel, plus the pallu that crosses the chest and falls behind the left shoulder.
"""

from __future__ import annotations

import numpy as np

from fitme.garment.build import Sizer, girth_near, waist_level
from fitme.garment.frame import BodyFrame
from fitme.garment.mesh import (
    Builder,
    Cloth,
    Collider,
    flat_panel,
    folded,
    polyline,
    quarter_ring,
    relax,
    smoothstep,
    tube_ring,
)
from fitme.garment.spec import Drape


def ridge_path(f: BodyFrame, x_front: float, z_front: float, x_top: float, x_back: float,
               z_back: float, off: float, n: int, hang: float) -> np.ndarray:
    """A line that climbs the chest, crosses the shoulder and falls down the back."""
    m = 60
    t = np.linspace(0, 1, m)
    ry, rz = f.ridge(np.array(x_top))
    top = float(rz) + off
    x1 = x_front + (x_top - x_front) * t
    z1 = z_front + (top - z_front) * t
    y1 = f.surface(x1, z1, False) - off
    x2 = x_top + (x_back - x_top) * t
    z2 = top + (z_back - top) * t
    y2 = f.surface(x2, np.maximum(z2, f.surf_z[0]), True) + off
    # cloth hangs free once it leaves the chest or the shoulder blades
    y1 = hanging(y1[::-1], -1, hang)[::-1] if hang else y1
    y2 = hanging(y2, 1, hang) if hang else y2
    y = np.concatenate([y1, y2])
    w = np.exp(-((np.arange(2 * m) - m + 0.5) / 5.0) ** 2)
    y = y * (1 - w) + float(ry) * w
    return polyline(np.stack([np.concatenate([x1, x2]), y, np.concatenate([z1, z2])], 1), n)


def hanging(y: np.ndarray, sign: int, share: float) -> np.ndarray:
    """Limit how far cloth follows a hollow below the fullest point it has passed."""
    far = np.maximum.accumulate(y * sign) * sign
    return y + (far - y) * share


class WrapPattern:
    """Floor-length wrap with a pleat fan at the front: saree lower, veshti."""

    def __init__(self, p: Drape, s: Sizer, e: float, layer: int):
        f = s.f
        top = waist_level(f, "natural") - 0.018 * f.stature
        hip = f.girth["hip"] + 0.06 * s.k
        self.p, self.e = p, e
        self.fan = 0.42 if p.style != "veshti" else 0.24  # half width of the pleat fan, radians/pi
        self.d = {"waist_girth": girth_near(f, top) + 0.02 * s.k + 0.02 * (layer - 1),
                  "hip_girth": hip, "hip_drop": top - f.z["hip"],
                  "length": top - 0.026 * f.stature, "hem_girth": hip * 1.10,
                  "pleat_depth": 0.030 * s.h}
        self.q = int(np.clip(round(hip * 1.25 / e / 4), 18, 32))
        self.rows = max(int(round(self.d["length"] / e)), 10) + 1
        self.b = Builder()
        self.G = self.b.ids(self.rows, 4 * self.q)

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        d, q = self.d, self.q
        z0 = waist_level(f, "natural") - 0.018 * f.stature
        out = np.empty((self.b.n, 3))
        cl = clearance or 0.004 * f.stature / 1.7
        i = np.arange(4 * q)
        ang = (i + 0.5) / (4 * q)
        ang = np.where(ang > 0.5, ang - 1, ang) * 2  # -1..1, 0 at the front
        centre = 0.05
        window = np.clip(1 - np.abs(ang - centre) / self.fan, 0, 1) ** 0.5
        for j, t in enumerate(np.linspace(0, 1, self.rows)):
            drop = t * d["length"]
            z = max(z0 - drop, 0.012 * f.stature)
            g = float(np.interp(drop, [0, d["hip_drop"], d["length"]],
                                [d["waist_girth"], d["hip_girth"], d["hem_girth"]]))
            k = float(f.trunk_station(z))
            ring = quarter_ring(tube_ring(f.trunk, k, g, cl)[:, :2], q)
            c = ring.mean(0)
            unit = (ring - c) / np.linalg.norm(ring - c, axis=1)[:, None]
            grow = 0.25 + 0.75 * smoothstep(t / 0.35)
            phase = (ang - centre) / self.fan * (self.p.pleats or 1) * np.pi
            fold = (0.5 + 0.5 * np.cos(phase)) if self.p.pleats else 0
            ring = ring + unit * (window * d["pleat_depth"] * grow * (0.35 + fold))[:, None]
            out[self.G[j]] = np.concatenate([ring, np.full((4 * q, 1), z)], 1)
        return out

    def cloth(self, rest_frame, start_frame, clearance, collider) -> Cloth:
        b, q, g = self.b, self.q, self.G
        rest, start = self.positions(rest_frame, None), self.positions(start_frame, clearance)
        for name, cols in (("front", np.arange(-q, q + 1) % (4 * q)), ("back", np.arange(q, 3 * q + 1))):
            grid = g[:, cols]
            fl = flat_panel(rest[grid], q)
            fl[..., 1] = fl[..., 1].max() - fl[..., 1]
            b.add(name, grid[::-1], fl[::-1])
        c = finish(b, self.p.name + " wrap", rest, start, self.e, self.d,
                   {"waist": g[0], "hem": g[-1]})
        ids = c.loops["waist"]
        c.pin[ids] = 1.0
        c.pin[c.grids["front"][-2]] = c.pin[c.grids["back"][-2]] = 0.8
        c.start = relax(c.start, c.edges, np.full(len(c.start), 0.05), 4, collider, clearance)
        return c


class StripPattern:
    """A long strip laid over the shoulder: pallu and dupatta."""

    def __init__(self, p: Drape, s: Sizer, e: float, pallu: bool):
        f, st = s.f, s.f.stature
        self.p, self.e, self.pallu = p, e, pallu
        self.cols = int(np.clip(round(0.30 * st / e), 18, 30)) + 1
        self.d = {"back_drop": (0.40 if pallu else 0.38) * st, "front_drop": 0.36 * st,
                  "width": p.width * s.h, "fold_depth": 0.007 * s.h}
        length = (0.85 if pallu else 0.80) * st
        self.rows = int(round(length / e)) + 1
        self.b = Builder()
        self.G = self.b.ids(self.rows, self.cols)

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        st, tip = f.stature, f.tip_x
        off = (clearance or 0.004 * st / 1.7) + 0.004 * st / 1.7
        out = np.empty((self.b.n, 3))
        w = np.linspace(0, 1, self.cols)  # 0 = edge towards the neck, 1 = outer edge
        zw, zc = f.z["waist"], f.z["chest"]
        lines = []
        for t in w:
            x_top = (0.50 + 0.42 * t) * tip
            x_back = (0.05 + 0.95 * t) * tip
            z_back = f.ridge(np.array(x_top))[1] - self.d["back_drop"]
            if self.pallu:
                side = 0.985 * self._half_width(f, zw)
                n1 = 40
                s = np.linspace(0, 1, n1)
                # upper edge covers the right breast, lower edge follows the waist to the left side
                start_z = zw + (0.050 - 0.075 * t) * st
                mid = np.array([[-side, start_z], [-0.45 * side + 0.55 * side * t, zw + (0.085 - 0.095 * t) * st
                                                  + (1 - t) * 0.35 * (zc - zw)],
                                [(0.10 + 0.72 * t) * side, zc + (0.018 - 0.075 * t) * st]])
                bez = ((1 - s) ** 2)[:, None] * mid[0] + (2 * s * (1 - s))[:, None] * mid[1] \
                    + (s**2)[:, None] * mid[2]
                y = f.surface(bez[:, 0], bez[:, 1], False) - off
                low = np.stack([bez[:, 0], y, bez[:, 1]], 1)
                up = ridge_path(f, mid[2, 0], mid[2, 1], x_top, x_back, z_back, off, 80, 0.75)
                line = np.concatenate([low, up[1:]])
                k = np.exp(-((np.arange(len(line)) - n1) / 5.0) ** 2)[:, None]
                soft = np.stack([np.convolve(np.pad(line[:, a], 6, "edge"), np.ones(13) / 13, "valid")
                                 for a in range(3)], 1)
                line = line * (1 - k) + soft * k
            else:
                x_front = (0.30 + 0.75 * t) * tip
                z_front = f.ridge(np.array(x_top))[1] - self.d["front_drop"]
                line = ridge_path(f, x_front, z_front, x_top, x_back, z_back, off, 90, 0.75)
            lines.append(polyline(line, self.rows))
        p = np.stack(lines, 1)  # rows, cols, 3
        # soft pleats running along the strip, deepest on the shoulder
        n = np.cross(np.gradient(p, axis=0), np.gradient(p, axis=1))
        n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9)
        ref = p - np.array([0, float(f.trunk.centre[-1, 1]), f.z["chest"]])
        n *= np.sign((n * ref).sum(-1, keepdims=True).mean() or 1)
        out_dir = np.where((n * (p - [0, float(f.trunk.centre[-1, 1]), 0])).sum(-1, keepdims=True) < 0, -n, n)
        r = np.linspace(0, 1, self.rows)[:, None]
        top = 0.62 if self.pallu else 0.5
        depth = np.interp(r, [0, top - 0.25, top, 1], [0.35, 0.7, 1.0, 0.9]) if self.pallu \
            else np.interp(r, [0, top, 1], [0.8, 1.0, 0.9])
        wave = 0.5 + 0.5 * np.cos(2 * np.pi * w[None] * 5)
        out[self.G] = p + out_dir * (depth * wave * self.d["fold_depth"] * 2)[..., None]
        return out

    @staticmethod
    def _half_width(f: BodyFrame, z: float) -> float:
        k = float(f.trunk_station(z))
        h = f.trunk.at(np.array([k]))[3][0]
        return float(h[len(h) // 4])

    def cloth(self, rest_frame, start_frame, clearance, collider) -> Cloth:
        b, g = self.b, self.G
        rest, start = self.positions(rest_frame, None), self.positions(start_frame, clearance)
        fl = flat_panel(rest[g], self.cols // 2)
        b.add("pallu" if self.pallu else "dupatta", g, fl)
        c = finish(b, self.p.name + (" pallu" if self.pallu else " dupatta"), rest, start, self.e,
                   self.d, {"end": g[-1], "start": g[0], "edge.L": g[:, 0], "edge.R": g[:, -1]})
        top = int(np.argmax(start[g].mean(1)[:, 2]))
        for k in range(-2, 3):
            c.pin[g[top + k]] = 0.9 - 0.2 * abs(k)
        if self.pallu:
            c.pin[g[0]] = 1.0
            c.pin[g[1]] = 0.7
        c.start = relax(c.start, c.edges, np.full(len(c.start), 0.05), 6, collider, clearance)
        return c


class CapePattern:
    """Cloth wrapped round the shoulders: shawl, stole and the infant swaddle."""

    def __init__(self, p: Drape, s: Sizer, e: float):
        f, st = s.f, s.f.stature
        self.p, self.e = p, e
        self.closed = p.style == "swaddle"
        zs, tube = f.cape()
        top = f.z["neck"] - (0.022 if not self.closed else 0.030) * st
        low = f.z["waist"] - 0.02 * st if not self.closed else 0.014 * st
        self.d = {"length": top - low, "top_drop": f.z["neck"] - top, "ease": 0.05 * s.k}
        widest = float(tube.girth.max())
        self.q = int(np.clip(round(widest / e / 4 / (1.5 if not self.closed else 1.2)), 16, 30))
        self.rows = max(int(round(self.d["length"] / e)), 8) + 1
        self.b = Builder()
        self.G = self.b.ids(self.rows, 4 * self.q)
        self.edge = self.b.ids(self.rows)  # second front edge when the wrap is open

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        st = f.stature
        zs, tube = f.cape()
        cl = (clearance or 0.004 * st / 1.7) + 0.004 * st / 1.7
        out = np.empty((self.b.n, 3))
        z0 = f.z["neck"] - self.d["top_drop"]
        prev = None
        for j, t in enumerate(np.linspace(0, 1, self.rows)):
            z = max(z0 - t * self.d["length"], 0.012 * st)
            k = float(np.interp(z, zs, np.arange(len(zs))))
            body = float(tube.at(np.array([k]))[4][0])
            g = body + 2 * np.pi * cl + self.d["ease"] * t
            if not self.closed and prev is not None:
                g = max(g, prev)  # falls straight from the elbows
            prev = g
            ring = quarter_ring(tube_ring(tube, k, g, cl)[:, :2], self.q)
            if not self.closed:
                ring = folded(ring, g * (1 + 0.06 * t), 9, limit=0.1)
            out[self.G[j]] = np.concatenate([ring, np.full((len(ring), 1), z)], 1)
            c = out[self.G[j, 0]].copy()
            out[self.edge[j]] = c
            if not self.closed:
                gap = (0.02 + 0.03 * t) * st / 1.7
                out[self.edge[j], 0] = c[0] + gap
                out[self.G[j, 0], 0] = c[0] - gap
        return out

    def cloth(self, rest_frame, start_frame, clearance, collider) -> Cloth:
        b, q, g = self.b, self.q, self.G
        rest, start = self.positions(rest_frame, None), self.positions(start_frame, clearance)
        first = self.edge if not self.closed else g[:, 0]
        left = np.concatenate([first[:, None], g[:, 1:2 * q + 1]], 1)
        right = np.concatenate([g[:, 2 * q:], g[:, :1]], 1)
        for name, grid in (("wrap.L", left), ("wrap.R", right)):
            fl = flat_panel(rest[grid], q)
            fl[..., 1] = fl[..., 1].max() - fl[..., 1]
            b.add(name, grid[::-1], fl[::-1])
        c = finish(b, self.p.name, rest, start, self.e, self.d,
                   {"neck": np.concatenate([[first[0]], g[0, 1:], g[0, :1]]), "hem": g[-1],
                    "edge.L": first, "edge.R": g[:, 0]})
        for k, w in enumerate((0.9, 0.6, 0.3)):
            c.pin[c.grids["wrap.L"][-1 - k]] = w
            c.pin[c.grids["wrap.R"][-1 - k]] = w
        c.start = relax(c.start, c.edges, np.full(len(c.start), 0.1), 6, collider, clearance)
        return c


def finish(b: Builder, name, rest, start, e, dims, loops) -> Cloth:
    faces, flat, panel, used, remap = b.finish()
    c = Cloth(name, faces, panel, b.panels, flat, rest[used], start[used], np.zeros(len(used)),
              edge=e, dims=dict(dims))
    c.loops = {k: remap[v] for k, v in loops.items()}
    c.grids, c.flats = {k: remap[v] for k, v in b.grids.items()}, dict(b.flats)
    return c


def make_drapes(p: Drape, s: Sizer, edge: float) -> list:
    """Patterns for one drape, from the inside out."""
    if p.style == "saree":
        return [WrapPattern(p, s, edge, p.layer), StripPattern(p, s, edge, True)]
    if p.style == "half_saree":
        return [StripPattern(p, s, edge, True)]
    if p.style == "dupatta":
        return [StripPattern(p, s, edge, False)]
    if p.style == "veshti":
        return [WrapPattern(p, s, edge, p.layer)]
    return [CapePattern(p, s, edge)]


__all__ = ["CapePattern", "Collider", "StripPattern", "WrapPattern", "make_drapes"]
