"""Clearance checks and clean-up for simulated cloth, in plain numpy.

Every number here describes what the simulation produced *before* clean-up, so a poor simulation
is reported even when the clean-up could hide it.
"""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from fitme.body.model import Body
from fitme.garment.mesh import Cloth, laplacian, vertex_normals

SKIN_GAP = 0.0012  # smallest distance kept between cloth and skin, metres
LAYER_GAP = 0.0018  # and between two layers of cloth
INSIDE_SKIN = 0.002  # deeper than this counts as a penetration
INSIDE_LAYER = 0.002

# A torn look in the video: cloth pulled far past its cut — stretched skin-tight, thin and
# deformed. Stretch is the settled edge length over the cut edge length. Measured on real
# bakes (24 Dec): healthy walks stay at median 1.00-1.05 and p95 1.29-1.41, while a garment
# visibly torn on screen read median 1.15 / p95 1.71. stretch_max is NOT used — even a healthy
# garment shows single pin-edge ratios of 3-8 — only the sustained measures count.
TEAR_P95 = 1.55  # sustained over-stretch, past every healthy measurement with margin
TEAR_MEDIAN = 1.15  # the whole garment under tension — healthy walks never pass 1.06

TOO_TORN = ("walk simulation tear risk: {pieces} exceeded the stretch safety limit — "
            "the cause is not confirmed; inspect garment fit, motion and simulation settings. "
            "Consider additional ease or a looser garment before trying again")

SWING_TORN = ("fits standing, but the walk's arm swing would tear it: {pieces} stretch "
              "far past the cut — the garment is too tight for this avatar's walk; add "
              "room (ease) in the Fit tab or choose a looser fit")


def should_abort_tearing(recent: list, needed: int = 2) -> bool:
    """True when the last `needed` measured checkpoints all showed torn cloth.

    `recent` is the per-checkpoint list of torn piece names, newest last. One bad
    checkpoint could be a spike; two in a row is a real tear — stop the bake early
    (owner, 24 Dec: a doomed bake must die in seconds, not after 422 frames)."""
    if needed <= 0 or len(recent) < needed:
        return False
    return all(bool(r) for r in recent[-needed:])


def torn_pieces(rows: list[dict]) -> list[str]:
    """Names of the pieces whose measured stretch reads as torn cloth.

    `rows` are per-piece measurements carrying `piece`, `stretch_p95` and `stretch_median`
    (the bake's own worst-of-frames report). Rows never measured (`measured: False`)
    are not torn — an unmeasured sim has its own fault."""
    out = []
    for r in rows or []:
        if r.get("measured") is False:
            continue
        try:
            if float(r.get("stretch_p95") or 0) > TEAR_P95 \
                    or float(r.get("stretch_median") or 0) > TEAR_MEDIAN:
                out.append(str(r.get("piece", "?")))
        except (TypeError, ValueError):
            continue
    return out


class Surface:
    """Signed distance to one surface from dense samples of it."""

    def __init__(self, v: np.ndarray, faces: np.ndarray, border: np.ndarray | None = None,
                 reach: float = 0.05):
        n = vertex_normals(v, faces)
        mid_n = n[faces].mean(1)
        mid_n /= np.maximum(np.linalg.norm(mid_n, axis=1, keepdims=True), 1e-12)
        self.normals = np.concatenate([n, mid_n])
        self.tree = cKDTree(np.concatenate([v, v[faces].mean(1)]))
        self.reach = reach
        self.border = np.zeros(len(self.normals), bool)
        if border is not None:  # beyond the edge of a garment there is nothing to be inside of
            self.border = np.concatenate([border, border[faces].any(1)])

    def depth(self, p: np.ndarray):
        """Signed distance (negative is inside) and outward normal; 1.0 where nothing is near."""
        dist, i = self.tree.query(p, distance_upper_bound=self.reach, workers=-1)
        near = np.isfinite(dist)
        d = np.ones(len(p))
        n = np.zeros((len(p), 3))
        j = i[near]
        n[near] = self.normals[j]
        d[near] = np.einsum("ij,ij->i", p[near] - self.tree.data[j], n[near])
        d[near] = np.where(self.border[j], 1.0, d[near])
        return d, n

    def pinched(self, p: np.ndarray, n: np.ndarray, gap: float = 0.016) -> np.ndarray:
        """True where the surface faces itself across the point, as skin does in an armpit."""
        if not len(p):
            return np.zeros(0, bool)
        dist, i = self.tree.query(p, k=48, distance_upper_bound=gap, workers=-1)
        ok = np.isfinite(dist)
        other = self.normals[np.where(ok, i, 0)]
        return ((np.einsum("ijk,ik->ij", other, n) < -0.25) & ok).any(1)


def border_vertices(c: Cloth) -> np.ndarray:
    f = c.faces
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 3]], f[:, [3, 0]]]), axis=1)
    e, count = np.unique(e, axis=0, return_counts=True)
    out = np.zeros(len(c.rest), bool)
    out[e[(count == 1) & (e[:, 0] != e[:, 1])]] = True
    return out


class Checker:
    """Measures and tidies the layers of one outfit, frame after frame."""

    def __init__(self, cloths: list[Cloth], faces: np.ndarray, stature: float):
        self.cloths, self.faces, self.stature = cloths, faces, stature
        self.border = [border_vertices(c) for c in cloths]
        self.lap = [laplacian(len(c.rest), c.edges) for c in cloths]
        self.cut = []
        for c in cloths:
            e = c.edges
            cut = np.linalg.norm(c.rest[e[:, 0]] - c.rest[e[:, 1]], axis=1)
            real = cut > 0.3 * np.median(cut)
            self.cut.append((e[real], cut[real]))

    def surfaces(self, layers: list[np.ndarray], skin: np.ndarray) -> list[Surface]:
        return [Surface(skin, self.faces)] + [
            Surface(v, c.faces, b) for v, c, b in zip(layers, self.cloths, self.border, strict=True)]

    def measure(self, layers: list[np.ndarray], skin: np.ndarray) -> list[dict]:
        out = []
        for v in layers:
            if not np.isfinite(v).all():
                return [failed(len(w)) for w in layers]
        surf = self.surfaces(layers, skin)
        for i, v in enumerate(layers):
            d, n = surf[0].depth(v)
            bad = np.flatnonzero(d < -INSIDE_SKIN)
            squeezed = surf[0].pinched(v[bad], n[bad])
            shown = bad[~squeezed]
            layer = 0
            for s in surf[1:i + 1]:
                g, m = s.depth(v)
                hit = np.flatnonzero((g < -INSIDE_LAYER) & (g > -0.03))
                layer += int((~s.pinched(v[hit], m[hit], 0.008)).sum())
            e, cut = self.cut[i]
            s = np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1) / cut
            spread = float(np.abs(v - np.median(v, 0)).max())
            out.append({
                "exploded": bool(spread > 1.3 * self.stature or np.percentile(s, 99) > 2.5),
                "penetration_count": len(shown),
                "penetration_mm": round(float(-d[shown].min() * 1000), 1) if len(shown) else 0.0,
                "pinched_count": int(squeezed.sum()),
                "layer_penetration_count": layer,
                "stretch_median": round(float(np.median(s)), 3),
                "stretch_p95": round(float(np.percentile(s, 95)), 3),
                "stretch_max": round(float(s.max()), 2),
                "lowest_z": round(float(v[:, 2].min()), 4),
                "vertices": len(v),
            })
        return out

    def tidy(self, layers: list[np.ndarray], skin: np.ndarray) -> list[np.ndarray]:
        """Lift points that ended up inside the skin or an inner layer back outside.

        Shifts are smoothed over the neighbouring cloth so no spikes appear. Points squeezed
        between two parts of the body are left alone: there is no outside to move them to.
        Deep points are lifted in capped steps over several passes, so even a point buried
        centimetres deep comes out without one tearing jump (agent-3a5427c195).
        """
        k = self.stature / 1.7
        below = [(Surface(skin, self.faces), SKIN_GAP * k)]
        out = []
        for i, v in enumerate(layers):
            v = v.copy()
            for _ in range(5):
                moved = False
                for s, gap in below:
                    d, n = s.depth(v)
                    hit = np.flatnonzero((d < gap) & (d > -0.075 * k))
                    if len(hit):
                        hit = hit[~s.pinched(v[hit], n[hit], 0.010 * k)]
                    if not len(hit):
                        continue
                    moved = True
                    shift = np.zeros_like(v)
                    shift[hit] = n[hit] * np.minimum(gap - d[hit], 0.03 * k)[:, None]
                    soft = shift
                    for _ in range(3):
                        soft = 0.5 * soft + 0.5 * (self.lap[i] @ soft)
                    soft[hit] = shift[hit]
                    v += soft
                if not moved:
                    break
            out.append(v)
            below.append((Surface(v, self.cloths[i].faces, self.border[i]), LAYER_GAP * k))
        return out


def failed(n: int) -> dict:
    return {"exploded": True, "penetration_count": n, "penetration_mm": 999.0, "pinched_count": 0,
            "layer_penetration_count": 0, "stretch_median": 99.0, "stretch_p95": 99.0,
            "stretch_max": 99.0, "lowest_z": 0.0, "vertices": n}


def unmeasured(n: int) -> dict:
    """No frame was ever measured: the sim stopped before the first recorded frame."""
    return {"exploded": False, "measured": False, "penetration_count": 0, "penetration_mm": 0.0,
            "pinched_count": 0, "layer_penetration_count": 0, "stretch_median": 1.0,
            "stretch_p95": 1.0, "stretch_max": 1.0, "lowest_z": 0.0, "vertices": n}


def worst(reports: list[dict]) -> dict:
    """The poorest value of every measure over several frames."""
    if not reports:
        return unmeasured(0)
    return {k: (min if k == "lowest_z" else max)(r[k] for r in reports) for k in reports[0]}


def merge_walk_frame_checks(raw: list[dict], tidied: list[dict]) -> list[dict]:
    """Keep the worse raw or exported-frame result for every cloth layer.

    Clearance cleanup moves vertices before they are cached. Measuring only the
    solver output can miss stretching or an explosion introduced by cleanup.
    """
    return [worst([before, after]) for before, after in zip(raw, tidied, strict=True)]


class Guard:
    """Detects a limb that has left its sleeve or trouser leg.

    Rings of cloth that surround a limb at the start must still surround it later.
    """

    LIMBS = {"inner.L": ("upperleg01.L", "lowerleg01.L", "foot.L"),
             "inner.R": ("upperleg01.R", "lowerleg01.R", "foot.R"),
             "sleeve.L": ("upperarm01.L", "lowerarm01.L", "wrist.L"),
             "sleeve.R": ("upperarm01.R", "lowerarm01.R", "wrist.R")}

    def __init__(self, c: Cloth, v: np.ndarray, body: Body):
        self.rings = []
        for name, bones in self.LIMBS.items():
            if name not in c.grids:
                continue
            side = name[-2:]
            if name.startswith("inner"):  # inner strip plus outer panel make one closed ring
                first, second = ("front", "back") if side == ".L" else ("back", "front")
                outer = np.concatenate([c.grids[first + side], c.grids[second + side][:, 1:]], 1)
                inner = c.grids[name]
                rows = [np.concatenate([outer[r], inner[r][1:-1]]) for r in range(0, len(inner), 3)]
            else:
                rows = [g[:-1] for g in c.grids[name][3::3]]
            ids = [body.bones.index(b) for b in bones]
            for ring in rows:
                centre = v[ring].mean(0)
                best = min(range(2), key=lambda k, m=centre: segment_distance(
                    m, body.heads[ids[k]], body.heads[ids[k + 1]]))
                self.rings.append((ring, ids[best], ids[best + 1]))

    def escaped(self, v: np.ndarray, p: np.ndarray) -> int:
        bad = 0
        for ring, a, b in self.rings:
            pts = v[ring]
            c = pts.mean(0)
            d = p[b] - p[a]
            length = np.linalg.norm(d)
            d = d / length
            t = np.clip((c - p[a]) @ d, -0.1 * length, 1.1 * length)
            r = pts - (p[a] + d * t)
            r = r - (r @ d)[:, None] * d
            u = np.cross(d, [0.0, 1.0, 0.1])
            u /= np.linalg.norm(u)
            w = np.cross(d, u)
            ang = np.arctan2(r @ w, r @ u)
            step = (np.diff(np.append(ang, ang[0])) + np.pi) % (2 * np.pi) - np.pi
            bad += abs(step.sum()) < np.pi  # the ring no longer winds round the bone
        return int(bad)


def segment_distance(x, a, b) -> float:
    d = b - a
    t = np.clip((x - a) @ d / (d @ d), 0, 1)
    return float(np.linalg.norm(x - a - t * d))
