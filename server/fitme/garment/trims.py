"""Collars, openings, pockets, belts and edges, added to a garment once the cloth has settled.

Trims are not simulated. Each one is shaped on the settled cloth and fastened to it, so it follows
the cloth afterwards. Sizes in this file are those of an adult garment and shrink with the wearer.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import LinearNDInterpolator
from scipy.sparse import coo_matrix, csr_matrix, vstack

from fitme.body.model import Body
from fitme.garment.fabrics import PRESETS
from fitme.garment.mesh import Cloth, Collider, polyline
from fitme.garment.spec import Fabric, Piece
from fitme.garment.surface import Part, Sheet, fasten, frames, grid_faces, square

LEGS = {"front.L": "leg.L", "back.L": "leg.L", "front.R": "leg.R", "back.R": "leg.R"}


def unit(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def even(x: np.ndarray, sigma: float, closed: bool) -> np.ndarray:
    return gaussian_filter1d(x, sigma, axis=0, mode="wrap" if closed else "nearest")


class Front(Sheet):
    """Both halves of the front as one piece, which may be open down the middle."""

    def __init__(self, c: Cloth):
        both = Sheet.of(c, "front_right", "front_left", name="front")
        super().__init__("front", both.ids, both.flat, both.points)
        self.half = {".L": Sheet.of(c, "front_left"), ".R": Sheet.of(c, "front_right")}
        self.y = self.half[".L"].flat[:, 0, 1]  # heights of the rows at the centre
        self.shut = self.half[".L"].ids[:, 0] == self.half[".R"].ids[:, -1]

    def fix(self, xy: np.ndarray, lead: str = ""):
        """Points right of the centre go on the right half. With `lead`, open rows follow one half."""
        left = xy[:, 0] >= 0
        if lead:
            left = np.where(np.interp(xy[:, 1], self.y, self.shut) > 0.99, left, lead == ".L")
        at, rest = np.zeros((len(xy), 3)), []
        order = []
        for side, pick in ((".L", left), (".R", ~left)):
            i = np.flatnonzero(pick)
            if len(i):
                a, r = self.half[side].fix(xy[i])
                rest.append(a)
                at[i] = r
                order.append(i)
        back = np.argsort(np.concatenate(order))
        return vstack(rest).tocsr()[back], at


@dataclass
class Path:
    """A free edge of the cloth, with the directions a trim needs at every point."""

    ids: np.ndarray
    closed: bool
    p: np.ndarray  # (C, 3)
    along: np.ndarray
    into: np.ndarray  # into the cloth, across the edge
    out: np.ndarray
    s: np.ndarray  # (C,) distance from the start
    at: csr_matrix  # (C, fine points) soft fastening to the edge
    extra: np.ndarray  # (C,) 1 for points added beyond the ends, else 0

    @property
    def length(self) -> float:
        return float(self.s[-1])

    def cut(self, keep: np.ndarray) -> Path:
        """Some of the points, in the same order, as an open edge."""
        return Path(self.ids[keep], False, self.p[keep], self.along[keep], self.into[keep],
                    self.out[keep], self.s[keep] - self.s[keep][0], self.at[keep], self.extra[keep])

    def longer(self, start: np.ndarray, end: np.ndarray) -> Path:
        """The same edge carried on through the given points before its start and after its end."""
        n = len(start)
        rows = np.concatenate([np.zeros(n, int), np.arange(len(self.p)), np.full(n, len(self.p) - 1)])
        q = np.concatenate([start, self.p, end])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        return Path(self.ids[rows], False, q, self.along[rows], self.into[rows], self.out[rows], s,
                    self.at[rows], np.pad(self.extra, n, constant_values=1.0))


@dataclass
class Mark:
    """Something to paint on a pattern piece."""

    panel: str
    kind: str  # seam | stitch | edge | slot | hole | crease | fade | print
    path: np.ndarray
    size: float = 0.0


class Tailor:
    """Finishes one piece of an outfit."""

    def __init__(self, p: Piece, cloth: Cloth, v: np.ndarray, inner: Collider, body: Body):
        self.p, self.c, self.v, self.body = p, cloth, v, body
        self.axes = frames(cloth, v)
        self.k = float(np.clip(body.stature / 1.7, 0.42, 1.05))
        self.small = 0.35 + 0.65 * self.k  # buttons and zips shrink less than garments
        self.t = max(PRESETS[p.fabric].thickness, 0.0011)
        self.inner = inner  # skin and everything worn underneath
        self.outer = inner.plus(v, cloth.faces)
        self.face = Collider().add(v, cloth.faces)
        self.up = unit(body.bone("head") - body.bone("neck01"))
        self.denim = p.fabric == Fabric.denim
        self.parts: list[Part] = []
        self.marks: list[Mark] = []
        self.sheets = self._sheets()
        f = cloth.faces
        self.inward = np.zeros_like(v)
        mid = v[f].mean(1)
        for i in range(4):
            np.add.at(self.inward, f[:, i], mid - v[f[:, i]])
        n = len(cloth.rest)
        self.kind = np.full(len(f), "fabric", dtype="U8")
        self.panel = np.array([LEGS.get(x, x) for x in cloth.panels], dtype="U12")[cloth.panel]
        self.shift = np.zeros((n, 3))  # small shaping of the cloth itself: creases, quilting

    def _sheets(self) -> dict[str, Sheet]:
        c, g = self.c, self.c.grids
        if "front_left" in g:
            out = {"front": Front(c)}
        elif "front.L" in g:
            return {"leg.L": Sheet.of(c, "front.L", "back.L", name="leg.L"),
                    "leg.R": Sheet.of(c, "back.R", "front.R", name="leg.R"),
                    "inner.L": Sheet.of(c, "inner.L"), "inner.R": Sheet.of(c, "inner.R")}
        else:
            out = {}
        for k in g:
            if k.startswith("sleeve"):  # sleeves are cut from the shoulder down
                out[k] = Sheet(k, g[k][::-1], c.flats[k][::-1], len(c.rest))
            elif k not in ("front_left", "front_right") and k not in out:
                out[k] = Sheet.of(c, k)
        return out

    # ------------------------------------------------------------ fastening helpers

    def _hand(self, at: csr_matrix) -> bool:
        """True where right, up and out of the pattern make a right-handed set on the body."""
        a = np.asarray((at[:1] @ self.axes.reshape(len(self.axes), 9))).reshape(3, 3)
        return float(np.cross(a[0], a[1]) @ a[2]) > 0

    def _add(self, name, faces, kind, panel, flat, at, offset, hand=True) -> Part:
        faces = np.asarray(faces)
        if not hand:
            faces = faces[:, ::-1]
        part = Part(name, faces, np.full(len(faces), kind, dtype="U8"),
                    np.full(len(faces), panel, dtype="U12"), np.asarray(flat, float)[faces], at, offset)
        self.parts.append(part)
        return part

    def lay(self, name: str, sheet: Sheet, xy: np.ndarray, out, kind="fabric", panel=None, flat=None,
            rim=(True, True), **where) -> Part:
        """A raised layer over part of a piece: `xy` (R, C, 2) metres and `out`, its height.

        `rim` sinks the first and last rows and columns into the cloth, which gives the layer a
        thickness. The layer shows the same print as the cloth below unless `flat` says otherwise.
        """
        out = np.broadcast_to(np.asarray(out, float), xy.shape[:2])
        flat = xy if flat is None else flat
        pad = ((int(rim[0]),) * 2, (int(rim[1]),) * 2)
        xy = np.pad(xy, (*pad, (0, 0)), mode="edge")
        flat = np.pad(flat, (*pad, (0, 0)), mode="edge")
        out = np.pad(out, pad, constant_values=-0.0005)
        at, offset = sheet.fix(xy.reshape(-1, 2), **where)
        offset[:, 2] += out.ravel()
        return self._add(name, grid_faces(*xy.shape[:2]), kind, panel or sheet.name, flat.reshape(-1, 2),
                         at, offset, self._hand(at))

    def ribbon(self, name: str, sheet: Sheet, path, across, out, kind="fabric", step=0.006, **more) -> Part:
        """A strip along `path`; `across` are distances to the right of the direction of travel."""
        path = np.asarray(path, float)
        n = max(int(np.linalg.norm(np.diff(path, axis=0), axis=1).sum() / step), 2) + 1
        q = polyline(path, n)
        d = unit(np.gradient(q, axis=0))
        side = np.stack([d[:, 1], -d[:, 0]], 1)
        xy = q[:, None] + side[:, None] * np.asarray(across, float)[None, :, None]
        return self.lay(name, sheet, xy, out, kind, **more)

    def ring(self, name: str, sheet: Sheet, start: float, end: float, out: float, top=False,
             kind="fabric") -> Part:
        """A raised band across a whole piece, between two distances from its lower or upper edge."""
        cols = sheet.ids.shape[1]
        depth = np.linspace(start, end, max(int((end - start) / 0.007), 2) + 1)
        rc = np.array([sheet.across(d, top) for d in depth])
        lift = np.full(len(depth) + 2, float(out))
        lift[-1] = -0.0005
        lift[0] = -self.t if start <= 0 else -0.0005  # folds over the edge
        rc = np.concatenate([rc[:1], rc, rc[-1:]])
        flat = sheet.flat_at(rc.reshape(-1, 2))
        at = sheet.at_cells(rc.reshape(-1, 2))
        offset = np.zeros((at.shape[0], 3))
        offset[:, 2] = np.repeat(lift, cols)
        return self._add(name, grid_faces(len(rc), cols), kind, sheet.name, flat, at, offset,
                         self._hand(at) != top)

    def button(self, sheet: Sheet, xy, radius=0.0056, kind="button", lift=0.0012, holes=True, **where) -> None:
        """A sewn-on button, or a domed metal one."""
        at, shift = sheet.fix(np.array([xy], float), **where)
        r = radius * self.small
        dome = kind == "metal"
        prof = np.array([(0.02, 1.0), (0.45, 0.94), (0.80, 0.74), (0.98, 0.42), (1.0, 0.0)] if dome else
                        [(0.02, 0.55), (0.52, 0.55), (0.68, 0.98), (0.90, 1.0), (1.0, 0.62), (1.0, 0.0)])
        a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        tall = 0.0024 * self.small
        p = np.stack([np.outer(prof[:, 0], np.cos(a)) * r, np.outer(prof[:, 0], np.sin(a)) * r,
                      np.repeat(prof[:, 1:] * tall, len(a), 1)], -1).reshape(-1, 3)
        hand = self._hand(at)
        spot = np.array([0.0, 0.0, lift]) + shift[0]
        faces = grid_faces(len(prof), len(a), closed=True)[:, ::-1]
        self._add("button", faces, kind, "plain", np.zeros((len(p), 2)), at[np.zeros(len(p), int)],
                  p + spot, hand)
        if holes and not dome:
            b = np.linspace(0, 2 * np.pi, 8, endpoint=False)
            for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                q = np.stack([np.outer([0.02, 1], np.cos(b)) * 0.15 * r + 0.24 * r * x,
                              np.outer([0.02, 1], np.sin(b)) * 0.15 * r + 0.24 * r * y,
                              np.full((2, 8), 0.58 * tall)], -1).reshape(-1, 3)
                self._add("button", grid_faces(2, 8, closed=True)[:, ::-1], "dark", "plain",
                          np.zeros((16, 2)), at[np.zeros(16, int)], q + spot, hand)

    def blocks(self, name: str, at: csr_matrix, centre: np.ndarray, size, kind: str) -> None:
        """Small boxes with softened tops, one for each row of `at`: zip teeth, sliders, buckles."""
        w, h, d = (np.broadcast_to(np.asarray(s, float), len(centre)) for s in size)
        ring = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)], float)
        levels = ((1.0, 0.0), (1.0, 0.7), (0.72, 1.0))
        p = np.stack([np.stack([centre[:, 0:1] + ring[:, 0] * f * w[:, None] / 2,
                                centre[:, 1:2] + ring[:, 1] * f * h[:, None] / 2,
                                centre[:, 2:3] + np.full(4, z) * d[:, None]], -1) for f, z in levels], 1)
        one = np.concatenate([grid_faces(3, 4, closed=True), [[8, 9, 10, 11]]])
        faces = (one[None] + 12 * np.arange(len(centre))[:, None, None]).reshape(-1, 4)
        p = p.reshape(-1, 3)
        self._add(name, faces, kind, "plain", np.zeros((len(p), 2)),
                  at[np.repeat(np.arange(len(centre)), 12)], p, self._hand(at))

    def cord(self, name: str, sheet: Sheet, path, radius: float, lift: float, kind="cord") -> None:
        """A round cord lying on the cloth."""
        q = polyline(np.asarray(path, float), max(len(path) * 6, 12))
        d = unit(np.gradient(q, axis=0))
        side = np.stack([d[:, 1], -d[:, 0]], 1)
        a = np.linspace(0, 2 * np.pi, 7, endpoint=False)
        fat = np.full(len(q), radius)
        fat[[0, -1]] *= 0.1
        at, shift = sheet.fix(q)
        off = np.repeat(shift[:, None], len(a), 1)
        off[..., :2] += side[:, None] * (np.cos(a)[None] * fat[:, None])[..., None]
        off[..., 2] += lift + radius + np.sin(a)[None] * fat[:, None]
        n = len(q) * len(a)
        self._add(name, grid_faces(len(q), len(a), closed=True), kind, "plain", np.zeros((n, 2)),
                  at[np.repeat(np.arange(len(q)), len(a))], off.reshape(-1, 3), self._hand(at))

    # ------------------------------------------------------------ painting helpers

    def mark(self, panel: str, kind: str, *paths, size: float = 0.0) -> None:
        self.marks += [Mark(panel, kind, np.asarray(p, float), size) for p in paths]

    def sides(self, sheet: Sheet, y):
        """Left and right edge of a piece at a height, or at several."""
        f = sheet.flat
        return np.interp(y, f[:, 0, 1], f[:, 0, 0]), np.interp(y, f[:, -1, 1], f[:, -1, 0])

    def square_to(self, sheet: Sheet, xy, reach: float):
        """A drawing board held against the cloth at one spot.

        Returns a function that takes points in metres from that spot, right and up as seen from
        outside, to the pattern. Lines drawn on the board stay straight on the finished garment,
        where a straight line on the pattern would follow the curve of the body.
        """
        rc, _ = sheet.locate(np.array([xy], float))
        at = sheet.at_cells(rc)
        spot = (at @ self.v)[0]
        axes = square((at @ self.axes.reshape(len(self.axes), 9)).reshape(-1, 3, 3))[0]
        up = np.array([0, 0, 1.0]) - axes[2] * axes[2, 2]
        if np.linalg.norm(up) > 0.5:  # level with the ground rather than with the threads
            up = up / np.linalg.norm(up)
            right = np.cross(up, axes[2])
            axes = np.stack([right * np.sign(right @ axes[0]), up * np.sign(up @ axes[1]), axes[2]])
        ids = np.maximum(sheet.ids, 0)
        d = (self.v[ids] - spot) @ axes.T
        r, c = np.nonzero((np.linalg.norm(d, axis=-1) < 1.6 * reach) & (sheet.ids >= 0)
                          & ((self.axes[ids, 2] @ axes[2]) > 0.25))
        find = LinearNDInterpolator(d[r, c, :2], np.stack([r, c], 1).astype(float))

        def to_pattern(points: np.ndarray) -> np.ndarray:
            p = np.asarray(points, float)
            rc = find(p.reshape(-1, 2))
            lost = np.isnan(rc).any(1)
            out = np.empty_like(rc)
            out[~lost] = sheet.flat_at(rc[~lost])
            out[lost] = np.asarray(xy) + p.reshape(-1, 2)[lost]
            return out.reshape(p.shape)

        return to_pattern

    def level(self, sheet: Sheet, d: float, kind: str, top=False, size: float = 0.0) -> None:
        """Paint a line that stays `d` metres from the lower or upper edge."""
        self.mark(sheet.name, kind, sheet.flat_at(sheet.across(d, top)), size=size)

    def zone(self, sheet: Sheet, depth: float, kind: str, top=False) -> float:
        """Turn the cloth itself into another material up to a distance from an edge."""
        y = np.abs(sheet.flat[..., 1] - sheet.flat[-1 if top else 0, :, 1]).mean(1)
        rows = np.flatnonzero(y <= depth)
        inside = np.zeros(len(self.v), bool)
        inside[sheet.ids[rows]] = True
        self.kind[inside[self.c.faces].all(1) & (self.panel == sheet.name)] = kind
        return float(y[rows].max())

    # ------------------------------------------------------------ free edges

    def spots(self, sheet: Sheet, xy: np.ndarray, **where) -> np.ndarray:
        """Where points of a pattern piece are in space."""
        at, shift = sheet.fix(np.asarray(xy, float), **where)
        return at @ self.v + np.einsum(
            "ij,ijk->ik", shift, square((at @ self.axes.reshape(len(self.axes), 9)).reshape(-1, 3, 3)))

    def path(self, ids: np.ndarray, closed: bool, smooth: float = 1.5) -> Path:
        p = even(self.v[ids], smooth, closed)
        if not closed:
            p[[0, -1]] = self.v[ids[[0, -1]]]
        nxt = np.roll(p, -1, 0) - p if closed else np.gradient(p, axis=0)
        along = unit(nxt + np.roll(nxt, 1, 0) if closed else nxt)
        out = even(self.axes[ids, 2], smooth, closed)
        out = unit(out - (out * along).sum(1, keepdims=True) * along)
        into = even(unit(self.inward[ids]), smooth, closed)
        into = into - (into * out).sum(1, keepdims=True) * out
        into = unit(into - 0.8 * (into * along).sum(1, keepdims=True) * along)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        n = len(ids)
        j = np.arange(n)[:, None] + np.arange(-5, 6)
        w = np.broadcast_to(np.exp(-0.5 * (np.arange(-5, 6) / 2.0) ** 2), j.shape).copy()
        if closed:
            j = j % n
        else:
            w[(j < 0) | (j >= n)] = 0
            j = np.clip(j, 0, n - 1)
        w /= w.sum(1, keepdims=True)
        at = coo_matrix((w.ravel(), (np.repeat(np.arange(n), 11), ids[j].ravel())),
                        (n, len(self.v))).tocsr()
        return Path(ids, closed, p, along, into, out, s, at, np.zeros(n))

    def neckline(self) -> tuple[np.ndarray, bool]:
        """Edge points from the centre front over the wearer's left shoulder and back round."""
        o = self.c.loops
        back = o["neck_back"][::-1][1:-1]
        if "neck_front.L" in o:
            return np.concatenate([o["neck_front.L"], back, o["neck_front.R"]]), False
        f = o["neck_front"]
        h = len(f) // 2
        return np.concatenate([f[h:], back, f[:h]]), True

    def wall(self, name: str, p: np.ndarray, e: Path, thick: float, kind: str, panel: str,
             face: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """A strip of cloth in space, `p` (R, C, 3) from its seam to its free edge, with a thickness.

        `face` (C, 3) is the side that should look outwards. Returns the outer surface and its faces.
        """
        r, n = p.shape[:2]
        dv = np.gradient(p, axis=0)
        du = (np.roll(p, -1, 1) - np.roll(p, 1, 1)) if e.closed else np.gradient(p, axis=1)
        nor = unit(np.cross(du, dv))
        nor = unit(gaussian_filter1d(nor, 1.2, axis=1, mode="wrap" if e.closed else "nearest"))
        turned = float((nor * (e.out if face is None else face)).sum(-1).mean()) < 0
        if turned:
            nor = -nor
        h = thick / 2
        tip = p[-1] + unit(p[-1] - p[-2]) * h * 0.8
        rows = np.concatenate([p + nor * h, tip[None], (p - nor * h)[::-1]])
        m = len(rows)
        faces = grid_faces(m, n, closed=e.closed)
        if not e.closed:  # close the two ends
            i = np.arange(r)
            caps = []
            for col, turn in ((0, 1), (n - 1, -1)):
                a, b = i * n + col, (m - 1 - i) * n + col
                caps.append(np.stack([a[:-1], a[1:], b[1:], b[:-1]], 1)[:, ::turn])
            faces = np.concatenate([faces, *caps])
        x = np.broadcast_to(e.s, (r, n))
        y = np.concatenate([np.zeros((1, n)), np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=2), 0)])
        flat = np.stack([x, y], -1)
        flat = np.concatenate([flat, flat[-1:], flat[::-1]]).reshape(-1, 2)
        at = e.at[np.tile(np.arange(n), m)]
        pts = rows.reshape(-1, 3)
        self._add(name, faces, kind, panel, flat, at, fasten(at, pts, self.v, self.axes), not turned)
        skin = grid_faces(r, n, closed=e.closed)
        return p + nor * h, skin[:, ::-1] if turned else skin

    def flush(self, q: np.ndarray, lift: float) -> np.ndarray:
        """Bring points onto the outside of this cloth, `lift` above it."""
        for _ in range(2):
            d, n, near = self.face.distance(q)
            q = q - n * np.where(near < 0.02, d - lift, 0)[:, None]
        return q

    def near(self, q: np.ndarray, low, high, closed: bool) -> np.ndarray:
        """Keep a row of points between two distances from the skin and what is worn below."""
        d, n, _ = self.inner.distance(q)
        move = np.clip(low - d, 0, None) - np.clip(d - high, 0, 0.0025)
        move = np.maximum(even(move, 2.0, closed), low - d)
        return q + n * move[:, None]

    def walk(self, start: np.ndarray, way: np.ndarray, far: np.ndarray, lifts, solid: Collider,
             closed: bool) -> np.ndarray:
        """Rows of points that wander over the garment from an edge, `lifts` above it."""
        rows, p, way = [], start, unit(way)
        for lift in lifts:
            q = p + way * (far / len(lifts))[:, None]
            for _ in range(2):
                d, n, near = solid.distance(q)
                q = q - n * np.where(near < 0.03, d - lift, 0)[:, None]
            q = even(q, 0.8, closed)
            way = unit(even(unit(q - p + 1e-9 * way), 1.0, closed)) * 0.7 + way * 0.3
            way = unit(way)
            rows.append(q)
            p = q
        return np.array(rows)
