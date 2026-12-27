"""Turns a settled outfit into finished garments: smooth cloth, trims, prints and materials."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

from fitme.body.model import Body
from fitme.garment import details
from fitme.garment.check import Checker, border_vertices
from fitme.garment.fabrics import PRESETS
from fitme.garment.mesh import Cloth, Collider, smoothstep, vertex_normals
from fitme.garment.paint import Canvas, Layout, emblem, hexa, light, mix, rgb, weave
from fitme.garment.spec import Fabric, Piece
from fitme.garment.surface import Part, frames, refine, stiffen
from fitme.garment.trims import Mark, Tailor

PRINTED = ("fabric", "rib", "gather")  # materials that show the garment's own picture


@dataclass
class Finished:
    """One piece of an outfit, ready to export or render."""

    spec: Piece
    cloth: Cloth  # fine
    mix: csr_matrix  # fine points from simulated points
    parts: list[Part]
    layout: Layout
    picture: Image.Image
    colours: dict[str, str]  # of the materials without a picture
    hidden: list[np.ndarray] = field(default_factory=list)  # faces covered by other layers, per part

    def points(self, v: np.ndarray) -> list[np.ndarray]:
        """Where every part is when the simulated cloth is at `v`."""
        fine = self.mix @ v
        axes = frames(self.cloth, fine)
        return [p.place(fine, axes) for p in self.parts]


@dataclass
class Outfit:
    body: Body
    pieces: list[Finished]
    settled: list[np.ndarray]  # simulated points, cleaned up
    points: list[list[np.ndarray]]  # finished points of every part of every piece
    report: list[dict]  # clearance of the finished cloth
    bare: np.ndarray  # body faces to draw: skin that cloth covers completely is left out


def flat_colours(p: Piece) -> dict[str, str]:
    """Buttons, zips and cords in a colour that suits the cloth."""
    ground = rgb(p.look.colour)
    pale = light(p.look.colour) > 0.55
    wool = p.fabric == Fabric.wool
    return {
        "button": "#e9e4d8" if pale and not wool else "#4a3524" if wool else hexa(ground * 0.45 + 0.03),
        "dark": "#1a1713",
        "metal": "#b98a55" if p.fabric == Fabric.denim else "#c2c4c8",
        "tape": hexa(ground * 0.62) if not pale else hexa(mix(ground, rgb("#8d9299"), 0.45)),
        "cord": hexa(mix(ground, rgb("#ffffff"), 0.55 if not pale else 0.0) * (0.86 if pale else 1.0)),
    }


def paint(p: Piece, parts: list[Part], marks: list[Mark], k: float) -> tuple[Layout, Image.Image]:
    boxes: dict[str, list[float]] = {}
    for part in parts:
        for name in np.unique(part.panel):
            if name == "plain":
                continue
            f = part.flat[part.panel == name].reshape(-1, 2)
            lo, hi = f.min(0), f.max(0)
            b = boxes.setdefault(str(name), [*lo, *hi])
            b[:2] = np.minimum(b[:2], lo)
            b[2:] = np.maximum(b[2:], hi)
    layout = Layout.pack({n: tuple(float(x) for x in b) for n, b in boxes.items()})
    sheet = Image.new("RGB", layout.size)
    ground = rgb(p.look.colour)
    denim = p.fabric == Fabric.denim
    thread = rgb("#c98f4e") if denim else ground * 0.78 if light(p.look.colour) > 0.45 \
        else mix(ground, np.ones(3, np.float32), 0.24)
    knit = p.fabric in (Fabric.jersey, Fabric.wool, Fabric.fleece) or getattr(p, "collar", "") in ("rib", "polo")
    for i, (name, b) in enumerate(boxes.items()):
        left, top, _, _, w, h = layout.place[name]
        c = Canvas(b, layout.density, (w, h))
        c.cloth(p.look, p.fabric, across=knit, k=k, seed=17 * i + 3, plain=name == "trim")
        mine: dict[str, list[Mark]] = {}
        for m in marks:
            if m.panel == name:
                mine.setdefault(m.kind, []).append(m)
        path = lambda kind: [m.path for m in mine.get(kind, [])]  # noqa: E731
        for m in mine.get("fade", []):
            c.blend(c.area(m.path, 0.035 * k), mix(ground, np.ones(3), 0.42), m.size)
        for m in mine.get("print", []):
            xx, yy = np.meshgrid(c.x - m.path[0, 0], c.y - m.path[0, 1])
            colour, cover = emblem(xx, yy, 1 / layout.density, p.look, m.size)
            c.rgb = mix(c.rgb, colour, (0.96 * cover)[..., None])
        faint = 0.55 if light(p.look.colour) > 0.6 else 1.0  # lines stand out more on pale cloth
        strong = [m.path for m in mine.get("seam", []) if m.size == 0]
        weak = [m.path for m in mine.get("seam", []) if m.size]
        if strong:
            c.shade(c.lines(strong, 0.0014, blur=0.0009), 0.55 * faint)
        if weak:
            c.shade(c.lines(weak, 0.0014, blur=0.0010), 0.20 * faint)
        if "edge" in mine:
            c.shade(c.lines(path("edge"), 0.0026, blur=0.0018), 0.42 * faint)
        if "slot" in mine:
            c.shade(c.lines(path("slot"), 0.0030, blur=0.0010), 0.75 * faint)
        if "crease" in mine:
            c.shade(c.lines(path("crease"), 0.0020, blur=0.0016), -0.12)
        if "stitch" in mine:
            c.blend(c.lines(path("stitch"), 0.0008 if denim else 0.0006, (0.0030, 0.0013)), thread, 0.95)
        if "hole" in mine:
            c.blend(c.lines(path("hole"), 0.0020), thread, 0.8)
            c.shade(c.lines(path("hole"), 0.0007), 0.6)
        sheet.paste(Image.fromarray((np.clip(c.rgb, 0, 1) * 255).round().astype(np.uint8)), (left, top))
    return layout, sheet


def surface_kind(kind: str, p: Piece) -> tuple[Image.Image, float]:
    """The fine weave of a printed material."""
    f = PRESETS[p.fabric]
    return weave(kind if kind in ("rib", "gather") else f.weave, f.weave_scale, f.bump)


def art(t: Tailor) -> list[Mark]:
    """Prints and wear that sit in one place on the garment."""
    p, k = t.p, t.k
    out = []
    if p.look.pattern == "print" and p.kind == "top":
        y = t.c.dims["length"] - t.c.dims["armhole_depth"] - 0.015 * k
        out.append(Mark("front", "print", np.array([[0.0, y]]), 0.105 * k * (1.12 if p.fit == "oversized" else 1)))
    if t.denim and p.kind == "trousers":  # faded where the cloth rubs
        for name, s in (("leg.L", -1), ("leg.R", 1)):
            sheet = t.sheets[name]
            top = float(sheet.flat[-1, 0, 1])
            a = np.linspace(0, 2 * np.pi, 40)
            for x, y, w, h, size in ((0.5 * s, top - 0.30 * k, 0.055, 0.17, 0.55), (0.5 * s, top - 0.56 * k, 0.05, 0.08, 0.35),
                                     (-0.55 * s, top - 0.20 * k, 0.06, 0.09, 0.40)):
                edge = abs(t.sides(sheet, y)[0 if x < 0 else 1])
                out.append(Mark(name, "fade", np.stack([x * edge + w * k * np.cos(a), y + h * k * np.sin(a)], 1), size))
    return out


class Cover:
    """A layer that hides what is under it."""

    def __init__(self, v: np.ndarray, faces: np.ndarray, rim: np.ndarray):
        normal = vertex_normals(v, faces)
        middle = normal[faces].mean(1)
        middle /= np.maximum(np.linalg.norm(middle, axis=1, keepdims=True), 1e-12)
        self.tree = cKDTree(np.concatenate([v, v[faces].mean(1)]))
        self.normal = np.concatenate([normal, middle])
        self.rim = cKDTree(rim) if len(rim) >= 24 else None

    def hides(self, p: np.ndarray, n: np.ndarray, k: float, slack: float, margin: float) -> np.ndarray:
        """Points with some of the layer straight above them, away from its edges.

        `n` is the way each point faces, which keeps a sleeve from counting as covered by the vest it
        hangs beside. A point may stick out by `slack`, as cloth pressed into an armpit does.
        """
        dist, i = self.tree.query(p, k=48, distance_upper_bound=0.035 * k, workers=-1)
        near = np.isfinite(dist)
        i = np.where(near, i, 0)
        gap, way = self.tree.data[i] - p[:, None], self.normal[i]
        above = np.einsum("ijk,ijk->ij", gap, way)
        beside = np.linalg.norm(gap - above[:, :, None] * way, axis=2)
        same = np.einsum("ik,ijk->ij", n, way) > 0.3
        out = (near & same & (above > -slack * k) & (above < 0.005 * k) & (beside < 0.010 * k)).any(1)
        if self.rim is not None:  # a hem may hang well away from the leg, so measure along the skin
            dist, i = self.rim.query(p, k=24, distance_upper_bound=0.060 * k, workers=-1)
            near = np.isfinite(dist)
            gap = self.rim.data[np.where(near, i, 0)] - p[:, None]
            along = np.linalg.norm(gap - np.einsum("ijk,ik->ij", gap, n)[:, :, None] * n[:, None], axis=2)
            out &= ~(near & (along < margin * k)).any(1)
        return out


def bare_skin(body: Body, layers: list[Cover]) -> np.ndarray:
    """Which faces of the body to draw: all but the skin that something worn hides.

    Where an arm presses on the chest there is no room for cloth between them, so skin would come
    through in the armpit. Nobody sees that skin on a real person either. Hands and head stay.
    """
    v, n = body.vertices, vertex_normals(body.vertices, body.faces)
    names = np.array(body.bones)[body.weight_idx[np.arange(len(v)), body.weight_val.argmax(1)]]
    never = ("head", "eye", "neck02", "neck03", "wrist", "finger", "metacarpal")
    may = np.array([not x.startswith(never) for x in names])
    hidden = np.zeros(len(v), bool)
    for c in layers:
        hidden |= c.hides(v, n, body.stature / 1.7, 0.008, 0.020)
    return ~(hidden & may)[body.faces].all(1)


def join_waist(v: np.ndarray, c: Cloth, top: np.ndarray, top_cloth: Cloth, k: float) -> np.ndarray:
    """Bring the waist of a one-piece suit onto the top it is sewn to, so that only a seam shows."""
    on = Collider().add(top, top_cloth.faces)
    away = cKDTree(v[c.loops["waist"]]).query(v)[0]
    near = np.flatnonzero(away < 0.035 * k)
    d, n, _ = on.distance(v[near])
    w = 1 - smoothstep(away[near] / (0.035 * k))
    out = v.copy()
    out[near] -= n * (np.clip(d - 0.0004, 0, 0.02) * w)[:, None]
    return out


def finish(ordered: list[Piece], piece_of: list[int], cloths: list[Cloth], settled: list[np.ndarray],
           body: Body) -> Outfit:
    """`settled` holds the simulated points of every cloth, from the skin outwards."""
    fine = [refine(c) for c in cloths]
    for i, (c, m) in enumerate(fine):
        firm = stiffen(c, body.stature / 1.7)
        if firm is not None:
            fine[i] = c, firm @ m
    check = Checker([f for f, _ in fine], body.faces, body.stature)
    v = check.tidy([m @ s for (_, m), s in zip(fine, settled, strict=True)], body.vertices)
    joined = False
    for i, c in enumerate(cloths):
        p = ordered[piece_of[i]]
        if p.kind == "trousers" and p.waistband == "joined":
            for j in range(i):
                if ordered[piece_of[j]].kind == "top":
                    v[i] = join_waist(v[i], fine[i][0], v[j], fine[j][0], body.stature / 1.7)
                    joined = True
    # Joining moves vertices after the first clearance pass; recheck the actual
    # resulting geometry, not the pre-join mesh. Unresolved faults remain visible.
    before_join_cleanup = check.measure(v, body.vertices) if joined else None
    if joined:
        v = check.tidy(v, body.vertices)
    report = check.measure(v, body.vertices)
    inner = Collider().add(body.vertices, body.faces)
    pieces, points = [], []
    for (cloth, m), i, x in zip(fine, piece_of, v, strict=True):
        p = ordered[i]
        t = details.finish(Tailor(p, cloth, x, inner, body))
        layout, picture = paint(p, t.parts, t.marks + art(t), t.k)
        placed = [part.place(x, t.axes) for part in t.parts]
        pieces.append(Finished(p, cloth, m, t.parts, layout, picture, flat_colours(p)))
        points.append(placed)
        for part, q in zip(t.parts, placed, strict=True):
            if part.name in ("cloth", "collar", "lapel", "belt"):
                inner = inner.plus(q, part.faces)
    k = body.stature / 1.7
    layers = [Cover(x, c.faces, x[border_vertices(c)]) for (c, _), x in zip(fine, v, strict=True)]
    for i, one in enumerate(pieces):
        normal, own = vertex_normals(v[i], one.cloth.faces), cKDTree(v[i])
        cover = [np.zeros(len(q), bool) for q in points[i]]
        for outer in layers[i + 1:]:
            for n, q in enumerate(points[i]):  # a trim faces the way of the cloth it sits on
                cover[n] |= outer.hides(q, normal[own.query(q, workers=-1)[1]], k, 0.012, 0.028)
        one.hidden = [cv[p.faces].all(1) for cv, p in zip(cover, one.parts, strict=True)]
    feet = [Cover(q, part.faces, q[:0]) for one, placed in zip(pieces, points, strict=True)
            for part, q in zip(one.parts, placed, strict=True) if part.name == "foot"]
    outfit = Outfit(body, pieces, v, points, report, bare_skin(body, layers + feet))
    outfit.before_join_cleanup = before_join_cleanup
    return outfit
