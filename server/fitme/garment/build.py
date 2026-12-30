"""Parametric patterns: turns a piece specification and a body into cloth."""

from __future__ import annotations

import numpy as np

from fitme.garment.frame import BodyFrame
from fitme.garment.mesh import (
    Builder,
    Cloth,
    Collider,
    even_ring,
    flat_panel,
    folded,
    polyline,
    quarter_ring,
    relax,
    smoothstep,
    tube_ring,
)
from fitme.garment.spec import EASE, Fit, Skirt, Top, Trousers

class Sizer:
    """Converts style words into metres for one body: the cutter's measurement sheet."""

    def __init__(self, frame: BodyFrame, ease: dict[str, float] | None = None, extra: float = 0.0):
        self.f = frame
        self.k = float(np.clip(frame.girth["chest"] / 0.95, 0.4, 1.35))  # ease grows with the body
        self.h = frame.stature / 1.7
        self.override = ease or {}
        self.extra = float(extra)  # added room on top of whatever the base ease is

    def ease(self, fit: Fit, part: str, layer: int = 1) -> float:
        extra = 0.0 if fit == Fit.skin else 0.035 * (layer - 1)
        return self.override.get(part, EASE[fit][part] * self.k) + extra * self.k + self.extra

    def level(self, hem: str) -> float:
        z, st = self.f.z, self.f.stature
        return {
            "crop": z["waist"] + 0.30 * (z["chest"] - z["waist"]),
            "waist": z["waist"] - 0.005 * st,
            "high_hip": (z["waist"] + z["hip"]) / 2,
            "hip": z["hip"] - 0.012 * st,
            "brief": z["crotch"] - 0.012 * st,
            "thigh": z["crotch"] - 0.30 * (z["crotch"] - z["knee"]),
            "knee": z["knee"] + 0.01 * st,
            "midi": z["knee"] - 0.30 * (z["knee"] - z["ankle"]),
            "calf": z["knee"] - 0.55 * (z["knee"] - z["ankle"]),
            "ankle": z["ankle"] + 0.022 * st,
            "floor": 0.026 * st,
        }[hem]


# ---------------------------------------------------------------- tops


def top_dims(p: Top, s: Sizer) -> dict[str, float]:
    f, g = s.f, s.f.girth
    st = f.stature
    neck_x = f.neck_x * p.neck_width
    shoulder_z = float(f.ridge(neck_x)[1])
    strap = p.neckline == "straps"
    drop = {Fit.skin: 0.004, Fit.slim: 0.010, Fit.regular: 0.018, Fit.relaxed: 0.030,
            Fit.oversized: 0.055}[p.fit] * s.h + 0.008 * (p.layer - 1) * s.h
    wide = {Fit.skin: 0.94, Fit.slim: 0.98, Fit.regular: 1.03, Fit.relaxed: 1.10,
            Fit.oversized: 1.24}[p.fit] + 0.03 * (p.layer - 1)
    if p.sleeve == "none":
        wide = min(wide, 0.92) if p.layer == 1 else min(wide, 1.0)
    chest = g["chest"] + s.ease(p.fit, "chest", p.layer)
    waist = g["waist"] + s.ease(p.fit, "waist", p.layer)
    hip = g["hip"] + s.ease(p.fit, "hip", p.layer)
    if p.fit != Fit.skin:
        straight = max(chest, waist)
        waist = straight + (waist - straight) * (1.0 if p.waist_seam else p.waist_shape)
    hem_z = s.level(p.hem)
    d = {
        "neck_half_width": neck_x,
        "neck_drop_front": shoulder_z - (f.neck_front_z - p.neck_depth * s.h),
        "neck_drop_back": shoulder_z - f.neck_back_z + (0.25 * p.neck_depth * s.h
                                                       if p.neckline in ("scoop", "straps") else 0.0),
        "shoulder_half_width": max(f.tip_x * wide, neck_x + 0.02 * st),
        "armhole_depth": shoulder_z - f.z["armpit"] + drop,
        "chest_girth": chest, "waist_girth": waist, "hip_girth": hip,
        "waist_drop": shoulder_z - f.z["waist"], "hip_drop": shoulder_z - f.z["hip"],
        "length": shoulder_z - hem_z,
    }
    if strap:
        d["armhole_depth"] = shoulder_z - (f.z["armpit"] - 0.004 * st)
        d["neck_drop_front"] = d["armhole_depth"] - 0.030 * st
        d["neck_drop_back"] = d["armhole_depth"] - 0.004 * st
    if d["length"] >= d["hip_drop"]:
        d["hem_girth"] = hip * (1 + p.flare)
    else:
        t = np.clip((d["length"] - d["waist_drop"]) / (d["hip_drop"] - d["waist_drop"]), 0, 1)
        d["hem_girth"] = (waist + (hip - waist) * t) * (1 + p.flare)
    if p.rib_hem:
        d["hem_girth"] *= 0.90
    if p.tucked:
        d["length"] = shoulder_z - (f.z["waist"] - 0.030 * st)
        d["hem_girth"] = girth_near(f, shoulder_z - d["length"]) + 0.006 * s.k
    if p.sleeve != "none":
        reach = {"cap": 0.10, "short": 0.36, "elbow": 0.54, "three_quarter": 0.78, "long": 1.0}[p.sleeve]
        arm = f.arm[".L"]
        arm_ease = s.ease(p.fit, "arm", p.layer)
        at = lambda t: float(np.interp(t, np.linspace(0, 1.03, len(arm.girth)), arm.girth))  # noqa: E731
        d["sleeve_length"] = f.arm_len * reach
        d["bicep_girth"] = at(0.25) + arm_ease
        end = at(reach) + arm_ease * (0.8 if reach > 0.7 else 1.0)
        shape = {"fitted": 0.72, "straight": 1.0, "loose": 1.35, "bell": 1.9, "puff": 0.75}[p.sleeve_shape]
        if p.sleeve_shape == "fitted":
            end = at(reach) + arm_ease * 0.35
        elif p.sleeve_shape == "loose":
            d["bicep_girth"] *= 1.10
            end *= 1.2
        elif p.sleeve_shape == "puff":
            d["bicep_girth"] *= 1.30
            end = at(reach) + 0.02 * s.k
        else:
            end *= shape
        if reach > 0.9 and p.cuff != "plain" and p.sleeve_shape != "bell":
            end = max(at(1.0) + 0.045 * s.k, at(1.0) * 1.12) + 0.01 * (p.layer - 1)
        d["sleeve_end_girth"] = end
    return d


class TopPattern:
    def __init__(self, p: Top, dims: dict[str, float], e: float):
        self.p, self.d, self.e = p, dims, e
        half = max(dims["chest_girth"], 0.9 * dims["hip_girth"]) / 4
        nc = int(np.clip(round(half / e), 10, 22))
        neck = dims["neck_half_width"]
        self.nn = int(np.clip(round(nc * neck / dims["shoulder_half_width"] * 1.05), 4, nc - 4))
        self.nc = nc
        self.up = int(np.clip(round(dims["armhole_depth"] * 1.05 / e), 7, 16))
        self.low = max(int(round((dims["length"] - dims["armhole_depth"]) / e)), 4)
        self.sl = max(int(round(dims.get("sleeve_length", 0) / e)), 3) if p.sleeve != "none" else 0
        self.straps = p.neckline == "straps"
        self._topology()

    # -- topology ------------------------------------------------------
    def _topology(self):
        p, nc, nn = self.p, self.nc, self.nn
        b = self.b = Builder()
        rows = self.rows = self.low + self.up + 1
        ja = self.low
        cols = 2 * nc + 1
        self.F = b.ids(rows, cols)
        self.B = b.ids(rows, cols)
        slit = int(round(p.side_slit * self.low))
        for c in (0, cols - 1):
            self.B[slit:ja + 1, c] = self.F[slit:ja + 1, c]
        if not self.straps:
            for c in range(cols):
                if abs(c - nc) >= nn:
                    self.B[rows - 1, c] = self.F[rows - 1, c]
        # centre front opening: two edges, joined where the garment is fastened
        self.FL = self.F.copy()  # wearer's left half uses this centre column
        lo, hi = self._fastened()
        self.open_rows = [j for j in range(rows) if not lo <= j <= hi]
        if p.opening != "none" and self.open_rows:
            extra = b.ids(len(self.open_rows))
            self.FL[self.open_rows, nc] = extra
        self.n_body = b.n
        self.S = {}
        if self.sl:
            for side, c in ((".L", cols - 1), (".R", 0)):
                loop = np.concatenate([self.F[ja:rows, c], self.B[ja + 1:rows - 1, c][::-1]])
                body = b.ids(self.sl, len(loop))
                self.S[side] = np.concatenate([loop[None], body])
        self.strap_ids = {}
        if self.straps:
            self._strap_topology()

    def _fastened(self) -> tuple[int, int]:
        """First and last row where the two fronts are joined."""
        p, top = self.p, self.rows - 1
        if p.opening == "none":
            return 0, top
        if p.opening == "open":
            return 1, 0
        if p.opening == "placket":
            return 0, int(round(top - 0.30 * top * max(p.open_from, 0.15) / 0.5))
        hi = int(round(top * (1 - 0.75 * p.open_from)))
        lo = 0
        if p.opening in ("buttons", "double") and p.layer >= 2 and p.collar in ("notch", "peak"):
            lo = int(0.30 * self.low)  # jackets fall open below the last button
        return lo, hi

    def _strap_topology(self):
        n = max(int(round(self.d["armhole_depth"] * 1.5 / self.e)), 10)
        off = max(int(round(self.nc * 0.42)), 2)
        for side, s in ((".L", 1), (".R", -1)):
            c = self.nc + s * off
            a, z = self.F[self.rows - 1, [c - 1, c, c + 1]], self.B[self.rows - 1, [c - 1, c, c + 1]]
            mid = self.b.ids(n - 1, 3)
            self.strap_ids[side] = np.concatenate([a[None], mid, z[None]])

    # -- geometry ------------------------------------------------------
    def girth_at(self, drop: np.ndarray) -> np.ndarray:
        d, p = self.d, self.p
        x = [0.0, d["armhole_depth"], d["waist_drop"], d["hip_drop"]]
        y = [d["chest_girth"], d["chest_girth"], d["waist_girth"], d["hip_girth"]]
        if p.waist_seam and d["length"] > d["waist_drop"]:
            t = 0.055 * self.d["length"]
            total = d["length"] - d["waist_drop"]
            grown = d["waist_girth"] + (d["hem_girth"] - d["waist_girth"]) * 0.45
            x, y = x[:3], y[:3]
            x += [d["waist_drop"] + t, d["waist_drop"] + total]
            y += [max(grown, d["waist_girth"]), d["hem_girth"]]
        elif d["length"] > d["hip_drop"] * 1.02:
            x.append(d["length"])
            y.append(d["hem_girth"])
        g = np.interp(drop, x, y)
        if self.p.tucked:  # blouses softly, then closes at the waistband
            g = np.interp(drop, [d["armhole_depth"], d["length"] * 0.90, d["length"]],
                          [d["chest_girth"], max(d["waist_girth"], d["hem_girth"]), d["hem_girth"]])
        if self.p.rib_hem:
            band = d["length"] - 0.045 * d["length"] / 0.65
            g = np.where(drop > band, np.minimum(g, d["hem_girth"]), g)
        return g

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        """All vertices around the body `f`; clearance None gives the true cut."""
        p, d, nc, nn = self.p, self.d, self.nc, self.nn
        st = f.stature
        out = np.full((self.b.n, 3), np.nan)
        cl = clearance if clearance is not None else 0.004 * st / 1.7
        neck_x = d["neck_half_width"]
        z0 = float(f.ridge(neck_x)[1])
        z_arm = z0 - d["armhole_depth"]
        z_hem = max(z0 - d["length"], 0.008 * st)
        u = np.linspace(-1, 1, 2 * nc + 1)
        a = np.abs(u)

        # rings from the hem to the armhole level
        lv = np.linspace(z_hem - 0.02 * st, z_arm + 0.02 * st, max(self.low * 2, 24))
        q = nc
        rings = []
        full = self.p.flare >= 0.35 or self.p.waist_seam
        folds = int(np.clip(round(6 + 7 * self.p.flare), 7, 18))
        for z in lv:
            g = float(self.girth_at(np.array(z0 - z)))
            k = float(f.trunk_station(max(z, f.trunk_z[0])))
            drop = z0 - d["waist_drop"] - z
            if clearance is not None and full and drop > 0:
                body = float(f.trunk.at(np.array([k]))[4][0])
                cap = body + 2 * np.pi * (cl + 0.45 * drop)
                ring = tube_ring(f.trunk, k, min(g, cap), cl)
                r2 = quarter_ring(ring[:, :2], q)
                r2 = folded(r2, g, folds)
                ring = np.concatenate([r2, np.full((len(r2), 1), z)], 1)
            else:
                ring = tube_ring(f.trunk, k, g, clearance)
                ring = quarter_ring(ring, q)
                ring[:, 2] = z
            rings.append(ring)
        rings = np.array(rings)  # (L, 4q, 3): front centre, left side, back centre, right side

        def ring_at(z, idx):
            t = np.interp(z, lv, np.arange(len(lv)))
            i = np.minimum(t.astype(int), len(lv) - 2)
            w = (t - i)[..., None]
            pt = rings[i, idx] * (1 - w) + rings[i + 1, idx] * w
            pt[..., 2] = z
            return pt

        front_idx = np.arange(-nc, nc + 1) % (4 * q)
        back_idx = (2 * q - np.arange(-nc, nc + 1)) % (4 * q)

        # neckline and shoulder, the upper edge of each panel
        xt = np.empty_like(u)
        zt_f, zt_b = np.empty_like(u), np.empty_like(u)
        sh = d["shoulder_half_width"]
        un = nn / nc
        neck = a < un - 1e-9
        t = np.clip(a / un, 0, 1)
        zf0, zb0 = z0 - d["neck_drop_front"], z0 - d["neck_drop_back"]
        if self.straps:
            wide = np.sin(np.clip(a, 0, 1) * np.pi / 2)
            xt[:] = np.sign(u) * wide * (0.96 * f.tip_x)
            sweep = smoothstep((a - 0.45) / 0.55)
            zt_f[:] = zf0 + (z_arm + 0.004 * st - zf0) * sweep
            zt_b[:] = zb0 + (z_arm + 0.004 * st - zb0) * sweep
            top_f = top_b = None
        else:
            xn = {"v": t, "square": np.minimum(t * 1.35, 1.0) ** 0.9}.get(
                p.neckline, np.sin(t * np.pi / 2))
            depth = {"v": 1 - t, "square": 1 - smoothstep((t - 0.72) / 0.28),
                     "boat": 1 - t**1.4}.get(p.neckline, np.cos(t * np.pi / 2))
            xt = np.where(neck, xn * neck_x, neck_x + (a - un) / (1 - un) * (sh - neck_x)) * np.sign(u)
            ry, rz = f.ridge(xt)
            shoulder_z = rz + cl
            zt_f = np.where(neck, z0 + cl - d["neck_drop_front"] * depth, shoulder_z)
            zt_b = np.where(neck, z0 + cl - d["neck_drop_back"] * np.cos(t * np.pi / 2), shoulder_z)
            top_f = np.where(neck, np.nan, ry)
            top_b = top_f

        # rows up to the armhole; columns under a deep neckline end lower
        def lower(zt):
            return np.minimum(z_arm, zt - 0.32 * np.maximum(z0 - z_arm, 0.02) * (zt < z_arm + 0.05 * st))

        low_t = np.linspace(0, 1, self.low + 1)[:, None]
        for grid, idx, zt, top_y, back in ((self.F, front_idx, zt_f, top_f, False),
                                           (self.B, back_idx, zt_b, top_b, True)):
            za = lower(zt)
            za[0] = za[-1] = z_arm
            zz = z_hem + (za - z_hem) * low_t
            pts = ring_at(zz, np.broadcast_to(idx, zz.shape))
            out[grid[:self.low + 1]] = pts
            base = pts[-1]
            # rows over the chest and shoulder, following the body's own surface
            tau = np.linspace(0, 1, 26)[:, None]
            x = base[:, 0] + (xt - base[:, 0]) * (tau if not self.straps else tau)
            z = za + (zt - za) * tau
            sgn = 1 if back else -1
            y = f.surface(x, z, back) + sgn * cl
            y += (base[:, 1] - y[0]) * (1 - smoothstep(tau * 1.6))
            if top_y is not None:
                w = smoothstep((tau - 0.6) / 0.4) * ~np.isnan(top_y)
                y = y * (1 - w) + np.nan_to_num(top_y) * w
            fine = np.stack([x, y, z], -1)
            for c in range(len(u)):
                out[grid[self.low:, c]] = polyline(fine[:, c], self.up + 1)
        # both centre columns start in the same place
        out[self.FL[:, nc]] = np.where(np.isnan(out[self.FL[:, nc]]), out[self.F[:, nc]],
                                       out[self.FL[:, nc]])
        if p.opening in ("open",):
            gap = 0.012 * st / 1.7
            out[self.FL[:, nc], 0] += gap
            out[self.F[:, nc], 0] -= gap
        for side, grid in self.S.items():
            self._sleeve(out, f, side, grid, clearance)
        for side, grid in self.strap_ids.items():
            self._strap(out, f, grid, cl)
        return out

    def _sleeve(self, out, f, side, grid, clearance):
        d = self.d
        n = grid.shape[1]
        tube = f.arm[side]
        loop = out[grid[0]]
        centre = loop.mean(0)
        # where along the arm the armhole sits
        d0 = tube.centre - centre
        begin = float(np.argmin((d0**2).sum(1)))
        k_per_m = (len(tube.centre) - 1) / (f.arm_len * 1.03)
        t = np.arange(1, self.sl + 1) / self.sl
        base = begin / k_per_m
        end = min(base + d["sleeve_length"], f.arm_len * 1.02) if d["sleeve_length"] > 0.55 * f.arm_len \
            else base + d["sleeve_length"]
        cap = d["sleeve_length"] < 0.15 * f.arm_len
        g_top = max(np.linalg.norm(np.roll(loop, -1, 0) - loop, axis=1).sum(), d["bicep_girth"])
        for k, tk in enumerate(t):
            station = min((base + (end - base) * tk) * k_per_m, len(tube.centre) - 1.0)
            swell = smoothstep(tk / 0.30)
            g = g_top * (1 - swell) + d["bicep_girth"] * swell
            if tk > 0.3:
                w = (tk - 0.3) / 0.7
                shape = self.p.sleeve_shape
                w = w**2.2 if shape == "bell" else (smoothstep((w - 0.7) / 0.3) if shape == "puff" else w)
                g = d["bicep_girth"] + (d["sleeve_end_girth"] - d["bicep_girth"]) * w
            if self.p.cuff != "plain" and self.p.sleeve == "long" and self.p.sleeve_shape != "bell":
                g = np.interp(tk, [0, 0.3, 0.88, 0.93, 1.0],
                              [g_top, d["bicep_girth"], d["sleeve_end_girth"] * 1.45,
                               d["sleeve_end_girth"], d["sleeve_end_girth"]])
            ring = tube_ring(tube, station, g, clearance)
            # column 0 is the armpit, half way round is the shoulder point (angle 0 of the tube)
            pts = even_ring_3d(ring, n, 0.5)
            if not cap:
                w = smoothstep(tk * self.sl / 5.0)
                pts = pts * w + (loop + (pts.mean(0) - centre)) * (1 - w)
            else:
                pts = loop + (pts.mean(0) - centre) + (loop - centre) * 0.03
            out[grid[k + 1]] = pts

    def _strap(self, out, f, grid, cl):
        a, b = out[grid[0]], out[grid[-1]]
        n = len(grid)
        for j in range(3):
            x = np.linspace(a[j, 0], b[j, 0], 40)
            x = x + (np.sign(x) * f.neck_x * 1.75 + (j - 1) * self.e * 0.7 - x) * np.sin(
                np.linspace(0, np.pi, 40)) ** 0.6
            ry, rz = f.ridge(x)
            half = 20
            zf = np.linspace(a[j, 2], rz[half] + cl, half)
            zb = np.linspace(rz[half] + cl, b[j, 2], half)
            yf = f.surface(x[:half], zf, False) - cl
            yb = f.surface(x[half:], zb, True) + cl
            y = np.concatenate([yf, yb])
            w = np.exp(-((np.arange(40) - 19.5) / 4) ** 2)
            y = y * (1 - w) + ry * w
            path = np.stack([x, y, np.concatenate([zf, zb])], 1)
            path[0], path[-1] = a[j], b[j]
            out[grid[1:-1, j]] = polyline(path, n)[1:-1]

    def cloth(self, rest_frame: BodyFrame, start_frame: BodyFrame, clearance: float,
              collider: Collider | None) -> Cloth:
        b, p, nc = self.b, self.p, self.nc
        rest = self.positions(rest_frame, None)
        start = self.positions(start_frame, clearance)
        rows = self.rows
        # panels
        left = np.concatenate([self.FL[:, nc:nc + 1], self.F[:, nc + 1:]], 1)
        right = self.F[:, :nc + 1]
        flat_f = flat_panel(rest[self.F], nc)
        flat_b = flat_panel(rest[self.B], nc)
        b.add("front", left, flat_f[:, nc:])
        b.add("front", right, flat_f[:, :nc + 1])
        b.grids["front_right"], b.grids["front_left"] = right, left
        b.flats["front_right"], b.flats["front_left"] = flat_f[:, :nc + 1], flat_f[:, nc:]
        if not p.front_only:
            b.add("back", self.B[:, ::-1], flat_b[:, ::-1] * [-1, 1])
        for side, grid in self.S.items():
            closed = np.concatenate([grid, grid[:, :1]], 1)
            fl = flat_panel(rest[closed], grid.shape[1] // 2)
            fl[..., 1] = fl[-1:, :, 1] - fl[..., 1]  # the cuff is straight and the cap is curved
            b.add("sleeve" + side, closed, fl, flip=side == ".L")
        for side, grid in self.strap_ids.items():
            fl = flat_panel(rest[grid], 1)
            b.add("strap" + side, grid, fl)
        faces, flat, panel, used, remap = b.finish()
        c = Cloth(p.name, faces, panel, b.panels, flat, rest[used], start[used],
                  np.zeros(len(used)), edge=self.e, dims=dict(self.d))
        top = rows - 1
        nn = self.nn
        neck_front = self.F[top, nc - nn:nc + nn + 1]
        neck_back = self.B[top, nc - nn:nc + nn + 1]
        loops = {"hem_front": self.F[0], "hem_back": self.B[0],
                 "front_edge.L": self.FL[:, nc], "front_edge.R": self.F[:, nc],
                 "shoulder.L": self.F[top, nc + nn:], "shoulder.R": self.F[top, :nc - nn + 1]}
        if not self.straps:
            loops["neck_front"], loops["neck_back"] = neck_front, neck_back
            if self.FL[top, nc] != self.F[top, nc]:
                loops["neck_front.L"] = np.concatenate([[self.FL[top, nc]], neck_front[nn + 1:]])
                loops["neck_front.R"] = neck_front[:nn + 1]
        for side, grid in self.S.items():
            loops["cuff" + side] = grid[-1]
            loops["armhole" + side] = grid[0]
        c.grids, c.flats = {k: remap[x] for k, x in b.grids.items()}, dict(b.flats)
        # seams between rows and the armhole need easing into a smooth surface
        w = np.zeros(b.n)
        w[self.F[self.low - 1:]] = 0.8
        w[self.B[self.low - 1:]] = 0.8
        for grid in self.S.values():
            w[grid[:5]] = 0.8
        fixed = np.zeros(b.n, bool)
        for g in (self.F[top], self.B[top]):
            fixed[g] = True
        w, fixed = w[used], fixed[used]
        remap_all, remap = remap, np.where(remap < 0, 0, remap)  # a bib has no back vertices
        c.loops = {k: remap_all[x][remap_all[x] >= 0] for k, x in loops.items()}
        edges = c.edges
        c.rest = relax(c.rest, edges, w, 6, fixed=fixed)
        c.start = relax(c.start, edges, np.maximum(w, 0.10 if collider else 0), 10, collider, clearance)
        # soft guidance keeps a garment from creeping round the body during a long walk
        hold = {Fit.skin: 0.20, Fit.slim: 0.08, Fit.regular: 0.05, Fit.relaxed: 0.04,
                Fit.oversized: 0.03}[p.fit]
        c.pin[remap[self.F[self.low:]]] = c.pin[remap[self.B[self.low:]]] = hold
        below = np.linspace(0, 1, self.low + 1)[:, None] ** 2 * hold
        c.pin[remap[self.F[:self.low + 1]]] = below
        c.pin[remap[self.B[:self.low + 1]]] = below
        if p.fit == Fit.skin:
            c.pin[:] = hold
        for grid in self.S.values():
            c.pin[remap[grid[1:]]] = hold * 1.4
        # the shoulder seam carries the garment
        c.pin[remap[self.F[top]]] = c.pin[remap[self.B[top]]] = 0.35 if not self.straps else 0.5
        if self.straps:
            for grid in self.strap_ids.values():
                c.pin[remap[grid]] = 0.8
        if p.front_only:
            c.pin[:] = 0
            c.pin[c.loops["shoulder.L"]] = c.pin[c.loops["shoulder.R"]] = 1.0
        if p.tucked:
            c.pin[remap[self.F[:2]]] = c.pin[remap[self.B[:2]]] = 1.0
        return c


# ---------------------------------------------------------------- skirts


def waist_level(f: BodyFrame, where: str) -> float:
    w, h = f.z["waist"], f.z["hip"]
    return w - {"natural": 0.0, "high": 0.0, "mid": 0.36, "low": 0.55}[where] * (w - h)


def girth_near(f: BodyFrame, z: float) -> float:
    return float(np.interp(z, f.trunk_z, f.trunk.girth))


def skirt_dims(p: Skirt, s: Sizer) -> dict[str, float]:
    f = s.f
    top = waist_level(f, p.waist)
    hip = f.girth["hip"] + max(s.ease(p.fit, "hip", p.layer), 0.0 if p.fit == Fit.skin else 0.03)
    return {"waist_girth": girth_near(f, top) + 0.012 * s.k, "hip_girth": hip,
            "hip_drop": top - f.z["hip"], "length": top - s.level(p.hem),
            "hem_girth": hip * (1 + p.flare)}


class SkirtPattern:
    def __init__(self, p: Skirt, dims: dict[str, float], e: float):
        self.p, self.d, self.e = p, dims, e
        around = max(dims["hip_girth"], min(dims["hem_girth"] * 0.55, dims["hip_girth"] * 1.5))
        self.q = int(np.clip(round(around / e / 4), 14, 34))
        if p.pleats:  # enough columns to draw every pleat
            self.q = int(np.clip(max(self.q, p.pleats * 5 / 4), 14, 44))
        self.rows = max(int(round(dims["length"] / e)), 6) + 1
        b = self.b = Builder()
        self.G = b.ids(self.rows, 4 * self.q)

    def girth_at(self, drop):
        d = self.d
        x = [0.0, d["hip_drop"], d["length"]]
        y = [d["waist_girth"], d["hip_girth"], d["hem_girth"]]
        if self.p.flare > 0.6:  # full skirts leave the waist straight away
            k = d["hip_drop"] / d["length"]
            y[1] = max(y[1], d["waist_girth"] + (d["hem_girth"] - d["waist_girth"]) * k)
        return np.interp(drop, x, y)

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        p, d = self.p, self.d
        z0 = waist_level(f, p.waist)
        out = np.empty((self.b.n, 3))
        cl = clearance or 0.004 * f.stature / 1.7
        folds = p.pleats or int(np.clip(round(6 + 6 * p.flare), 6, 20))
        for j, t in enumerate(np.linspace(0, 1, self.rows)):
            drop = t * d["length"]
            z = max(z0 - drop, 0.010 * f.stature)
            g = float(self.girth_at(drop))
            k = float(f.trunk_station(z))
            body = float(f.trunk.at(np.array([k]))[4][0])
            grown = smoothstep(drop / (0.12 * f.stature))
            if clearance is None and not p.pleats:
                ring = quarter_ring(tube_ring(f.trunk, k, g, None)[:, :2], self.q)
            else:
                slope = 0.12 if p.pleats else 0.42
                cap = min(g, body + 2 * np.pi * (cl + slope * drop))
                ring = quarter_ring(tube_ring(f.trunk, k, cap, clearance)[:, :2], self.q)
                extra = g
                if p.pleats:
                    extra = cap * (1 + 1.1 * grown)
                ring = folded(ring, extra, folds, limit=0.30)
            out[self.G[j]] = np.concatenate([ring, np.full((len(ring), 1), z)], 1)
        return out

    def cloth(self, rest_frame, start_frame, clearance, collider) -> Cloth:
        b, q = self.b, self.q
        rest = self.positions(rest_frame, None)
        start = self.positions(start_frame, clearance)
        g = self.G
        half = np.arange(-q, q + 1) % (4 * q)
        rear = np.arange(q, 3 * q + 1)
        for name, cols in (("front", half), ("back", rear)):
            grid = g[:, cols]
            fl = flat_panel(rest[grid], q)
            fl[..., 1] = fl[..., 1].max() - fl[..., 1]
            b.add(name, grid[::-1], fl[::-1])
        faces, flat, panel, used, remap = b.finish()
        c = Cloth(self.p.name, faces, panel, b.panels, flat, rest[used], start[used],
                  np.zeros(len(used)), edge=self.e, dims=dict(self.d))
        c.loops = {"waist": remap[g[0]], "hem": remap[g[-1]]}
        c.grids, c.flats = {k: remap[x] for k, x in b.grids.items()}, dict(b.flats)
        c.pin[remap[g[0]]] = 1.0
        c.pin[remap[g[1]]] = 0.7
        c.start = relax(c.start, c.edges, np.full(len(used), 0.08), 6, collider, clearance)
        return c


# ---------------------------------------------------------------- trousers


def trouser_dims(p: Trousers, s: Sizer) -> dict[str, float]:
    f = s.f
    top = waist_level(f, p.rise)
    st = f.stature
    hem_z = s.level(p.hem)
    if p.hem == "ankle":
        hem_z = f.z["ankle"] + 0.004 * st
    leg = f.leg[".L"]
    at = lambda z: float(np.interp(z, f.leg_z, leg.girth))  # noqa: E731
    hip = f.girth["hip"] + s.ease(p.fit, "hip", p.layer)
    knee_z, crotch = f.z["knee"], f.z["crotch"]
    calf = max(at(z) for z in np.linspace(f.z["ankle"], knee_z, 8))
    thigh = f.girth["thigh"] + s.ease(p.fit, "thigh", p.layer)
    ec = s.ease(p.fit, "calf", p.layer)
    foot = 0.185 * st  # a hem must let the heel through
    knee, hem = {
        "fitted": (at(knee_z) + ec * 0.6, max(at(hem_z) + ec * 0.6, 0.0)),
        "tapered": (calf + ec, max(calf * 0.80 + ec * 0.6, foot)),
        "straight": (max(calf + ec, thigh * 0.76), max(thigh * 0.70, foot)),
        "wide": (thigh * 1.02, thigh * 1.10),
        "flared": (thigh * 0.95, thigh * 2.6),
        "churidar": (at(knee_z) + 0.05 * s.k, at(f.z["ankle"] + 0.02 * st) + 0.05 * s.k),
        "salwar": (thigh * 1.15, foot * 1.10),
    }[p.leg]
    if p.leg in ("salwar", "wide"):
        thigh = thigh + 0.10 * s.k
    if p.cuff == "rib":
        hem = at(max(hem_z, f.z["ankle"] + 0.02 * st)) + 0.04 * s.k
    if hem_z > knee_z:  # shorts end above the knee
        t = np.clip((crotch - hem_z) / (crotch - knee_z), 0, 1)
        hem = max(thigh + (knee - thigh) * t * 0.5, at(min(hem_z, crotch)) + 0.02 * s.k)
        if p.fit == Fit.skin or p.leg == "fitted":
            hem = at(min(hem_z, crotch - 0.01 * st)) + ec * 0.5
        elif p.cuff == "rib" or p.hem == "brief":  # elastic round the leg
            hem = at(min(hem_z, crotch - 0.02 * st)) + 0.012 * s.k
    waist = girth_near(f, top) + (0.012 if p.waistband == "plain" else -0.01) * s.k
    seat_drop = 0.004 * st + {Fit.skin: 0.0, Fit.slim: 0.004, Fit.regular: 0.010, Fit.relaxed: 0.018,
                              Fit.oversized: 0.030}[p.fit] * s.h
    if p.leg == "salwar":
        seat_drop += 0.03 * st
    return {"waist_girth": waist, "hip_girth": hip, "hip_drop": top - f.z["hip"],
            "rise": top - crotch + seat_drop, "thigh_girth": thigh, "knee_girth": knee,
            "hem_girth": hem, "length": top - hem_z, "knee_drop": top - knee_z}


class TrouserPattern:
    def __init__(self, p: Trousers, dims: dict[str, float], e: float):
        self.p, self.d, self.e = p, dims, e
        self.q = q = int(np.clip(round(dims["hip_girth"] / e / 4), 12, 24))
        self.c = max(int(round(0.16 * dims["hip_girth"] / e)), 5)  # quads across the crotch
        self.up = max(int(round(dims["rise"] / e)), 6)
        self.down = max(int(round((dims["length"] - dims["rise"]) / e)), 2)
        b = self.b = Builder()
        self.W = b.ids(self.up + 1, 4 * q)
        self.K = b.ids(self.c - 1)  # front to back along the crotch seam
        w = self.W[-1]
        left0 = np.concatenate([w[:2 * q + 1], self.K[::-1]])
        right0 = np.concatenate([w[2 * q:], w[:1], self.K])
        self.L = {".L": np.concatenate([left0[None], b.ids(self.down, len(left0))]),
                  ".R": np.concatenate([right0[None], b.ids(self.down, len(right0))])}

    def leg_girth(self, drop):
        d = self.d
        x = [d["rise"], d["knee_drop"], d["length"]]
        y = [d["thigh_girth"], d["knee_girth"], d["hem_girth"]]
        if d["length"] <= d["knee_drop"]:
            x, y = [d["rise"], d["length"]], [d["thigh_girth"], d["hem_girth"]]
        g = np.interp(drop, x, y)
        if self.p.cuff == "rib" and self.p.hem in ("thigh", "knee"):  # bloomers stay full to the elastic
            t = (drop - d["rise"]) / (d["length"] - d["rise"])
            g = d["thigh_girth"] * 1.06 if t < 0.72 else d["hem_girth"]
        if self.p.cuff == "rib" and self.p.hem == "ankle":
            t = (drop - d["rise"]) / (d["length"] - d["rise"])
            full = np.interp(t, [0, 0.55, 1.0], [d["thigh_girth"], d["knee_girth"], d["knee_girth"] * 0.92])
            g = full if t < 0.92 else d["hem_girth"]
        return g

    def positions(self, f: BodyFrame, clearance: float | None) -> np.ndarray:
        d, q = self.d, self.q
        st = f.stature
        out = np.empty((self.b.n, 3))
        cl = clearance or 0.003 * st / 1.7
        z0 = waist_level(f, self.p.rise)
        zc = z0 - d["rise"]
        hip_z = z0 - d["hip_drop"]
        for j, t in enumerate(np.linspace(0, 1, self.up + 1)):
            z = z0 + (zc - z0) * t
            seat = d["hip_girth"] + 0.06 * d["hip_girth"] * np.clip((hip_z - z) / max(hip_z - zc, 1e-6), 0, 1)
            g = np.interp(z0 - z, [0, d["hip_drop"], d["rise"]], [d["waist_girth"], d["hip_girth"], seat])
            if self.p.waistband != "plain" and j == 1:
                g = d["waist_girth"]
            ring = tube_ring(f.trunk, float(f.trunk_station(max(z, f.z["crotch"] - 0.02 * st))), g, clearance)
            ring = quarter_ring(ring, q)
            ring[:, 2] = z
            out[self.W[j]] = ring
        # crotch seam: a shallow curve under the body
        cf, cb = out[self.W[-1, 0]], out[self.W[-1, 2 * q]]
        s = np.arange(1, self.c) / self.c
        under = f.z["crotch"] - cl - 0.004 * st
        depth = max(zc - min(under, zc), 0)
        out[self.K] = np.stack([np.zeros_like(s), cf[1] + (cb[1] - cf[1]) * s,
                                zc - depth * np.sin(np.pi * s) ** 0.5], 1)
        # upper rows bend down to meet the seam at the centre
        n = 2 * q + self.c
        for side, sign in ((".L", 1), (".R", -1)):
            grid = self.L[side]
            tube = f.leg[side]
            loop = out[grid[0]]
            for k in range(1, self.down + 1):
                drop = d["rise"] + (d["length"] - d["rise"]) * k / self.down
                z = max(z0 - drop, 0.012 * st)
                g = float(self.leg_girth(drop))
                ring = tube_ring(tube, float(f.leg_station(z)), g, clearance)
                ring[:, 2] = z
                if side == ".L":  # front inner corner first, round the outside to the back
                    pts = even_ring_3d(ring, n, -self.c / (2 * n))
                else:
                    pts = even_ring_3d(ring, n, 0.5 - self.c / (2 * n))
                w = smoothstep(k / 5.0)
                pts = pts * w + (loop + [0, 0, z - zc]) * (1 - w)
                pts[:, 0] = sign * np.maximum(sign * pts[:, 0], 0.0018 * min(k, 3) * st / 1.7)
                pts[:, 2] = pts[:, 2] * min(w * 1.5, 1) + np.minimum(pts[:, 2], z + (loop[:, 2] - zc)) * (
                    1 - min(w * 1.5, 1))
                out[grid[k]] = pts
        if self.p.hem == "brief":  # cut away over the hips
            for side, cols in ((".L", np.arange(0, 2 * q + 1)), (".R", np.arange(2 * q, 4 * q + 1) % (4 * q))):
                ids = np.concatenate([self.W[:, cols], self.L[side][1:, :2 * q + 1]])
                z = out[ids, 2]
                share = np.clip((hip_z + 0.02 * st - z) / (hip_z + 0.02 * st - z[-1]), 0, 1)
                arch = np.abs(np.sin(np.linspace(0, np.pi, 2 * q + 1))) ** 1.5  # sin(pi) can round below 0
                out[ids, 2] = z + 0.050 * st * arch * share
        return out

    def cloth(self, rest_frame, start_frame, clearance, collider) -> Cloth:
        b, q = self.b, self.q
        rest = self.positions(rest_frame, None)
        start = self.positions(start_frame, clearance)
        n = 2 * q + self.c
        for side in (".L", ".R"):
            cols = np.arange(0, 2 * q + 1) if side == ".L" else np.arange(2 * q, 4 * q + 1) % (4 * q)
            hip = self.W[:, cols]
            grid = self.L[side]
            closed = np.concatenate([grid, grid[:, :1]], 1)
            # outer leg plus hip block form one panel per side; the inner leg is its own strip
            front, back = (0, q) if side == ".L" else (q, 2 * q)
            outer = np.concatenate([hip, grid[1:, :2 * q + 1]])
            fl = flat_panel(rest[outer], q)
            fl[..., 1] = fl[..., 1].max() - fl[..., 1]
            mid = slice(front, back + 1)
            other = slice(q, 2 * q + 1) if side == ".L" else slice(0, q + 1)
            b.add("front" + side, outer[::-1, mid], fl[::-1, mid])
            b.add("back" + side, outer[::-1, other], fl[::-1, other])
            inner = closed[:, 2 * q:n + 1]
            fi = flat_panel(rest[inner], self.c // 2)
            fi[..., 1] = fi[..., 1].max() - fi[..., 1]
            b.add("inner" + side, inner[::-1], fi[::-1])
        faces, flat, panel, used, remap = b.finish()
        c = Cloth(self.p.name, faces, panel, b.panels, flat, rest[used], start[used],
                  np.zeros(len(used)), edge=self.e, dims=dict(self.d))
        c.loops = {"waist": remap[self.W[0]], "hem.L": remap[self.L[".L"][-1]],
                   "hem.R": remap[self.L[".R"][-1]], "crotch": remap[self.K]}
        c.grids, c.flats = {k: remap[x] for k, x in b.grids.items()}, dict(b.flats)
        # every leg of the trousers is softly tied to its own leg; loose cuts swing more freely
        hold = {Fit.skin: 0.30, Fit.slim: 0.16, Fit.regular: 0.12, Fit.relaxed: 0.10,
                Fit.oversized: 0.08}[self.p.fit]
        if self.p.leg in ("wide", "flared"):
            hold = 0.07
        c.pin[:] = hold
        for g in self.L.values():  # the inner thigh has no room to move, so hold it closer
            c.pin[remap[g[:, 2 * q:]]] = hold * 1.8
        c.pin[remap[self.K]] = 0.45
        c.pin[remap[self.W[-3:]]] = np.maximum(c.pin[remap[self.W[-3:]]], 0.18)
        c.pin[remap[self.W[0]]] = 1.0
        c.pin[remap[self.W[1]]] = 0.8
        w = np.full(b.n, 0.06)
        w[self.W[-4:]] = 0.7
        w[self.K] = 0.7
        for g in self.L.values():
            w[g[:7]] = 0.7
        fixed = np.zeros(b.n, bool)
        fixed[self.W[0]] = True
        edges = c.edges
        c.rest = relax(c.rest, edges, np.where(w[used] > 0.1, w[used], 0), 8, fixed=fixed[used])
        c.start = relax(c.start, edges, w[used], 12, collider, clearance, fixed=fixed[used])
        return c


# ---------------------------------------------------------------- entry point


def make_pattern(p, sizer: Sizer, edge: float):
    """Pattern object with its finished dimensions, for the body behind `sizer`."""
    kinds = {"top": (top_dims, TopPattern), "skirt": (skirt_dims, SkirtPattern),
             "trousers": (trouser_dims, TrouserPattern)}
    dims, pattern = kinds[p.kind]
    return pattern(p, dims(p, sizer), edge)


def even_ring_3d(ring: np.ndarray, n: int, start: float) -> np.ndarray:
    closed = np.concatenate([ring, ring[:1]])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    s = ((np.arange(n) / n + start) % 1.0) * d[-1]
    return np.stack([np.interp(s, d, closed[:, k]) for k in range(3)], 1)


__all__ = ["Sizer", "SkirtPattern", "TopPattern", "TrouserPattern", "even_ring", "make_pattern"]
