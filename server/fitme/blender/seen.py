"""What a person looking at a finished outfit would see, found by casting rays at it from all sides.

The clearance check in `fitme.garment.check` counts simulated points inside the skin. This one works
like an eye instead. It finds skin that shows in front of the cloth meant to cover it, an inner layer
that shows through an outer one, and collars, pockets and prints that nobody could see.
"""

from __future__ import annotations

import bpy  # noqa: F401  isort: skip  (must load first: it provides mathutils)
import numpy as np
from scipy.spatial import cKDTree
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from fitme.garment.check import border_vertices
from fitme.garment.finish import PRINTED, Finished, Outfit
from fitme.garment.paint import rgb
from fitme.garment.spec import Piece

VIEWS = (0, 45, 90, 135, 180, 225, 270, 315)  # degrees round the body; 0 is the front
STEP = 0.0030  # distance between rays on an adult, metres
DEEP = 0.012  # how far behind a surface to look for the layer that should have covered it
SHALLOW = 0.0010  # layers closer than this are sewn together or only touching
CLIPPED_CM2 = 0.25  # more than this in any one view is a visible fault, on an adult
NUDGE = 2e-5  # step past a surface before looking for the next one
SHOWN = 0.22  # share of a trim's surface, inside and out, that must be seen from somewhere
SHOWN_FRONT = 0.08  # buttons and zips are small solids with most of their surface inside
PATTERNED = 0.05  # share of the cloth that must differ from its ground colour

POCKETS = {"chest": ("pocket", "pocket welt"), "patch": ("pocket",), "flap": ("pocket flap",),
           "welt": ("pocket welt",), "kangaroo": ("pocket",), "side": ("pocket edge",),
           "back": ("pocket", "pocket welt"), "cargo": ("pocket", "pocket flap")}
FRONTS = {"placket": ("placket", "button"), "buttons": ("button",), "double": ("button",),
          "zip": ("zip tape",), "wrap": ("wrap edge",)}


def asked_for(p: Piece) -> dict[str, tuple[str, ...]]:
    """What the specification asks for that can be pointed at, and the parts that would show it."""
    out: dict[str, tuple[str, ...]] = {}
    if getattr(p, "collar", "none") not in ("none", "hood"):
        out["collar"] = ("collar",)
    if getattr(p, "opening", "none") in FRONTS:
        out[f"{p.opening} front"] = FRONTS[p.opening]
    if getattr(p, "belt", False):
        out["belt"] = ("belt",)
    for kind in getattr(p, "pockets", []):
        out[f"{kind} pocket"] = POCKETS[kind]
    return out


class Solid:
    """Triangles of several named surfaces, ready for rays."""

    def __init__(self, k: float):
        self.k = k
        self.v: list[np.ndarray] = []
        self.f: list[np.ndarray] = []
        self.owner: list[np.ndarray] = []  # which surface, and which of its faces
        self.count = 0
        self.names: list[tuple[int, int]] = []  # piece (-1 for the skin) and part of every surface

    def add(self, piece: int, part: int, v: np.ndarray, quads: np.ndarray, keep=None) -> None:
        q = np.asarray(quads)
        ids = np.arange(len(q)) if keep is None else np.flatnonzero(keep)
        q = q[ids]
        t = np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
        who = np.concatenate([ids, ids])
        real = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])
        self.v.append(v)
        self.f.append(t[real] + self.count)
        self.owner.append(np.stack([np.full(real.sum(), len(self.names)), who[real]], 1))
        self.names.append((piece, part))
        self.count += len(v)

    def build(self) -> Solid:
        self.points, self.tri = np.concatenate(self.v), np.concatenate(self.f)
        self.own = np.concatenate(self.owner)
        self.piece = np.array([p for p, _ in self.names])[self.own[:, 0]]
        self.part = np.array([p for _, p in self.names])[self.own[:, 0]]
        a, b, c = (self.points[self.tri[:, i]] for i in range(3))
        self.area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        self.tree = BVHTree.FromPolygons(self.points.tolist(), self.tri.tolist(), all_triangles=True)
        return self


def rays(turn: float, low: np.ndarray, high: np.ndarray, step: float):
    """Starting points of parallel rays over a box, and their direction."""
    a = np.radians(turn)
    right, way = np.array([np.cos(a), np.sin(a), 0.0]), np.array([-np.sin(a), np.cos(a), 0.0])
    corners = np.array([[x, y] for x in (low[0], high[0]) for y in (low[1], high[1])])
    across = corners @ right[:2]
    x = np.arange(across.min() - step, across.max() + 2 * step, step)
    z = np.arange(low[2] - step, high[2] + 2 * step, step)
    xx, zz = np.meshgrid(x, z)
    start = xx.ravel()[:, None] * right - 3.0 * way
    start[:, 2] = zz.ravel()
    return start, way


def look(outfit: Outfit, views=VIEWS) -> list[dict]:
    """One report per piece: what shows through it, and how much of each detail can be seen."""
    k = outfit.body.stature / 1.7
    step = STEP * k
    skin, faces = outfit.body.vertices, outfit.body.faces
    whole = Solid(k)
    whole.add(-1, 0, skin, faces)
    for i, (one, points) in enumerate(zip(outfit.pieces, outfit.points, strict=True)):
        for j, (part, v) in enumerate(zip(one.parts, points, strict=True)):
            whole.add(i, j, v, part.faces, ~one.hidden[j])
    whole.build()
    sheet = [{j for j, part in enumerate(one.parts) if part.name == "cloth"} for one in outfit.pieces]
    rims = []
    for one, points in zip(outfit.pieces, outfit.points, strict=True):
        rim = np.concatenate([points[j][border_vertices(one.cloth)] for j in sheet[len(rims)]]) if sheet[len(rims)] else np.zeros((0, 3))
        rims.append(cKDTree(rim) if len(rim) else None)
    everything = np.concatenate([np.concatenate(p) for p in outfit.points])
    low, high = everything.min(0), everything.max(0)
    through: list[dict] = [{} for _ in outfit.pieces]
    holes = 0.0
    cell = step * step * 1e4  # square centimetres per ray
    cast, piece, part = whole.tree.ray_cast, whole.piece, whole.part
    bare = np.ones(len(piece), bool)
    bare[piece < 0] = outfit.bare[whole.own[piece < 0, 1]]
    # skin on the limbs is meant to be bare below a sleeve or hem, so only torso skin can be "through"
    bnames = np.array(outfit.body.bones)[outfit.body.weight_idx[np.arange(len(skin)), outfit.body.weight_val.argmax(1)]]
    limb = np.array([n.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal",
                                    "upperleg", "lowerleg", "foot", "toe")) for n in bnames])
    torso_face = ~limb[faces].any(1)
    torso = np.ones(len(piece), bool)
    torso[piece < 0] = torso_face[whole.own[piece < 0, 1]]
    top = len(outfit.pieces) - 1
    for turn in views:
        start, way = rays(turn, low, high, step)
        d = Vector(way.tolist())
        spots: dict[tuple[int, str], list] = {}
        gaps = 0
        for o in start.tolist():
            hit, _, t, _ = cast(o, d)
            if hit is None:
                continue
            first, drawn, first_tri = piece[t], True, t
            if first < 0:
                drawn = bare[t]
            elif first == top or part[t] not in sheet[first]:
                continue  # nothing is worn over this, or it is a trim that may lie on top
            at, gone, found = hit, 0.0, False
            for _ in range(6):
                at, n, t, far = cast(at + d * NUDGE, d, DEEP * k - gone)
                if at is None:
                    break
                gone += far + NUDGE
                now, leaving = piece[t], n.dot(d) > 0
                if now > first and (first < 0 or not leaving and gone > SHALLOW):
                    if drawn and first < 0 and not torso[first_tri]:
                        found = True  # bare limb in front of the body, not skin through cloth
                        break
                    if drawn and rims[now] is not None:
                        # skin or an inner layer seen through an opening (armhole, neckline) is not a fault
                        if rims[now].query(np.asarray(hit))[0] < 0.050 * k:
                            found = True
                            break
                    if drawn:
                        spots.setdefault((now, "skin" if first < 0 else "layer"), []).append(hit)
                    found = True
                    break
                if leaving and now == first and (first < 0 or part[t] in sheet[first]):
                    break  # out of the body or the sleeve again, so what follows is behind it
            gaps += not found and not drawn
        holes = max(holes, gaps * cell)
        for (i, what), seen in spots.items():
            if len(seen) * cell > through[i].get(what, (0.0,))[0]:
                centre = np.median(np.array(seen), 0) / outfit.body.stature
                through[i][what] = len(seen) * cell, [turn, *np.round(centre, 3).tolist()]
    out = []
    limit = CLIPPED_CM2 * k * k
    for i, one in enumerate(outfit.pieces):
        shown, share = details_seen(one, outfit.points[i], skin, faces, k, views)
        report = {"piece": one.spec.name, "details_seen": shown, "pattern_seen": share, "clipping": False}
        for what in ("skin", "layer"):
            area, at = through[i].get(what, (0.0, None))
            report[f"{what}_through_cm2"], report[f"{what}_through_at"] = round(area, 2), at
            report["clipping"] |= area > limit
        report["hole_cm2"] = round(holes, 2) if i == 0 else 0.0  # skin left out though nothing covers it
        report["clipping"] |= report["hole_cm2"] > limit
        report["missing"] = [n for n, x in shown.items() if x < (SHOWN_FRONT if n.endswith("front") else SHOWN)]
        if one.spec.look.pattern != "solid" and share < PATTERNED:
            report["missing"].append(f"{one.spec.look.pattern} pattern")
        out.append(report)
    return out


def details_seen(one: Finished, points: list[np.ndarray], skin: np.ndarray, faces: np.ndarray, k: float,
                 views) -> tuple[dict[str, float], float]:
    """How much of every detail shows on this piece alone, without the layers worn over it.

    Returns the share of its surface that some view reaches (of the worst hidden pocket, where there
    are several), and the share of the cloth seen from the front that isn't the ground colour.
    """
    alone = Solid(k)
    alone.add(-1, 0, skin, faces)
    for j, (part, v) in enumerate(zip(one.parts, points, strict=True)):
        alone.add(0, j, v, part.faces)
    alone.build()
    p = np.concatenate(points)
    low, high = p.min(0), p.max(0)
    seen = np.zeros(len(alone.tri), bool)
    colours = []
    picture, ground = np.asarray(one.picture, np.float32) / 255, rgb(one.spec.look.colour)
    cast = alone.tree.ray_cast
    for turn in views:
        start, way = rays(turn, low, high, STEP * k)
        d = Vector(way.tolist())
        found, where = [], []
        for o in start.tolist():
            hit, _, t, _ = cast(o, d)
            if hit is not None:
                found.append(t)
                where.append(hit)
        found = np.array(found, int)
        seen[found] = True
        if turn == 0 and len(found):
            colours.append(sampled(one, alone, found, np.array(where), picture))
    whole, reached = np.zeros(len(one.parts)), np.zeros(len(one.parts))
    mine = alone.piece == 0
    np.add.at(whole, alone.part[mine], alone.area[mine])
    np.add.at(reached, alone.part[mine & seen], alone.area[mine & seen])
    shown = {}
    for name, parts in asked_for(one.spec).items():
        ids = [j for j, part in enumerate(one.parts) if part.name in parts]
        if not ids:
            shown[name] = 0.0
        elif name.endswith("pocket"):  # every single one has to be seen
            shown[name] = round(float((reached[ids] / np.maximum(whole[ids], 1e-12)).min()), 2)
        else:  # a row of buttons counts as one thing
            shown[name] = round(float(reached[ids].sum() / max(whole[ids].sum(), 1e-12)), 2)
    c = np.concatenate(colours) if colours else np.zeros((0, 3))
    share = float((np.linalg.norm(c - ground, axis=1) > 0.06).mean()) if len(c) else 0.0
    return shown, round(share, 3)


def sampled(one: Finished, solid: Solid, t: np.ndarray, p: np.ndarray, picture: np.ndarray) -> np.ndarray:
    """Colours of the garment's picture where rays met its cloth."""
    out = []
    a, b, c = (solid.points[solid.tri[t, i]] for i in range(3))
    n = np.cross(b - a, c - a)
    size = np.maximum((n * n).sum(1), 1e-18)
    w0 = (np.cross(c - b, p - b) * n).sum(1) / size
    w1 = (np.cross(a - c, p - c) * n).sum(1) / size
    w = np.clip(np.stack([w0, w1, 1 - w0 - w1], 1), 0, 1)
    height, width = picture.shape[:2]
    for j, part in enumerate(one.parts):
        if part.name != "cloth":
            continue
        mine = (solid.piece[t] == 0) & (solid.part[t] == j)
        face = solid.own[t[mine], 1]
        ok = np.isin(part.kind[face], PRINTED) & (part.panel[face] != "plain")
        face, corners = face[ok], solid.tri[t[mine][ok]]
        base = sum(len(v) for v in solid.v[: solid.names.index((0, j))])
        # which corner of the four-sided face each corner of the triangle is
        at = np.argmax(part.faces[face][:, None, :] == (corners - base)[:, :, None], 2)
        flat = np.take_along_axis(part.flat[face], at[..., None], 1)
        xy = np.einsum("ij,ijk->ik", w[mine][ok], flat)
        panel = part.panel[face]
        for name in np.unique(panel):
            uv = one.layout.uv(str(name), xy[panel == name])
            x = np.clip((uv[:, 0] * width).astype(int), 0, width - 1)
            y = np.clip(((1 - uv[:, 1]) * height).astype(int), 0, height - 1)
            out.append(picture[y, x])
    return np.concatenate(out) if out else np.zeros((0, 3), np.float32)
