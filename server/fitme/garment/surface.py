"""The finished surface of a garment, and how trims are fastened to it.

The simulated cloth has cells of about 2 cm. `refine` rounds it into a mesh fine enough to look at.
Every fine point is a fixed mix of simulated points, and every trim point is fastened to a spot on
the fine mesh, so collars, pockets and buttons follow the cloth wherever a simulation takes it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.sparse import coo_matrix, csr_matrix, diags, identity, vstack
from scipy.spatial import cKDTree

from fitme.garment.mesh import Cloth, smoothstep, vertex_normals


def _pairs(faces: np.ndarray) -> np.ndarray:
    return np.sort(np.stack([faces, np.roll(faces, -1, 1)], -1), -1)


def refine(c: Cloth) -> tuple[Cloth, csr_matrix]:
    """One round of Catmull-Clark smoothing: the finer cloth, and the mix that produces it."""
    n, m = len(c.rest), len(c.faces)
    pair = _pairs(c.faces)
    code = pair[..., 0] * n + pair[..., 1]
    keys, inverse, count = np.unique(code, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(m, 4)
    e = np.stack([keys // n, keys % n], 1)
    k = len(e)
    real = e[:, 0] != e[:, 1]  # a triangle is stored as a quad with one point repeated
    edge = real & (count == 1)

    def sparse(value, rows, cols, shape):
        return coo_matrix((np.broadcast_to(value, len(rows)).astype(float), (rows, cols)), shape).tocsr()

    def share(a):
        return diags(1 / np.maximum(np.asarray(a.sum(1)).ravel(), 1)) @ a

    owner = np.repeat(np.arange(m), 4)
    middle = sparse(0.25, owner, c.faces.ravel(), (m, n))
    half = sparse(0.5, np.repeat(np.arange(k), 2), e.ravel(), (k, n))
    around = share(sparse(1, inverse.ravel(), owner, (k, m))) @ middle
    inner = diags((real & ~edge).astype(float))
    on_edge = half + 0.5 * (inner @ (around - half))

    touches = sparse(1, c.faces.ravel(), owner, (n, m))
    lines = sparse(1, e[real].ravel(), np.repeat(np.flatnonzero(real), 2), (n, k))
    degree = np.maximum(np.asarray(lines.sum(1)).ravel(), 1)
    smooth = diags(1 / degree) @ (share(touches) @ middle + 2 * share(lines) @ half) \
        + diags((degree - 3) / degree)
    rim = sparse(1, e[edge].ravel(), np.repeat(np.flatnonzero(edge), 2), (n, k))
    borders = np.asarray(rim.sum(1)).ravel()
    corner = (borders > 0) & ((borders != 2) | (np.asarray(touches.sum(1)).ravel() == 1))
    along = 0.5 * identity(n) + 0.5 * share(rim) @ half
    kind = np.where(corner, 2, np.where(borders > 0, 1, 0))
    points = diags((kind == 0).astype(float)) @ smooth + diags((kind == 1).astype(float)) @ along \
        + diags((kind == 2).astype(float))
    mix = vstack([points, on_edge, middle]).tocsr()

    ei, fi = inverse + n, np.arange(m) + n + k
    faces = np.stack([np.stack([c.faces[:, i], ei[:, i], fi, ei[:, i - 1]], 1) for i in range(4)], 1)
    t = c.flat
    te = (t + np.roll(t, -1, 1)) / 2
    tm = t.mean(1)
    flat = np.stack([np.stack([t[:, i], te[:, i], tm, te[:, i - 1]], 1) for i in range(4)], 1)

    def edge_id(a, b):
        code = np.minimum(a, b) * n + np.maximum(a, b)
        i = np.minimum(np.searchsorted(keys, code), k - 1)
        return np.where(keys[i] == code, i + n, -1)

    cell = {tuple(sorted(f)): i for i, f in enumerate(c.faces.tolist())}
    grids, flats = {}, {}
    for name, g in c.grids.items():
        r, w = g.shape
        out = np.empty((2 * r - 1, 2 * w - 1), np.int64)
        out[::2, ::2] = g
        out[::2, 1::2] = edge_id(g[:, :-1], g[:, 1:])
        out[1::2, ::2] = edge_id(g[:-1], g[1:])
        quads = np.stack([g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]], -1).reshape(-1, 4)
        ids = np.array([cell.get(tuple(sorted(q)), -1) for q in quads.tolist()]).reshape(r - 1, w - 1)
        out[1::2, 1::2] = np.where(ids >= 0, ids + n + k, -1)
        grids[name] = out
        x = np.empty((2 * r - 1, 2 * w - 1, 2))
        f = c.flats[name]
        x[::2, ::2], x[::2, 1::2] = f, (f[:, :-1] + f[:, 1:]) / 2
        x[1::2, ::2] = (f[:-1] + f[1:]) / 2
        x[1::2, 1::2] = (f[:-1, :-1] + f[:-1, 1:] + f[1:, 1:] + f[1:, :-1]) / 4
        flats[name] = x
    loops = {}
    for name, ids in c.loops.items():
        if len(ids) < 2:
            loops[name] = ids
            continue
        path = np.empty(2 * len(ids) - 1, np.int64)
        path[::2], path[1::2] = ids, edge_id(ids[:-1], ids[1:])
        loops[name] = path[path >= 0]
    fine = replace(c, faces=faces.reshape(-1, 4), panel=np.repeat(c.panel, 4), flat=flat.reshape(-1, 4, 2),
                   rest=mix @ c.rest, start=mix @ c.start, pin=mix @ c.pin, loops=loops, grids=grids,
                   flats=flats, edge=c.edge / 2)
    return fine, mix


def stiffen(c: Cloth, k: float) -> csr_matrix | None:
    """Keeps the cloth beside an open neck smooth, as the interfacing in a real button band does.

    The simulated corners tend to fold over. The result multiplies the fine points and replaces
    those near the opening by a weighted fit of the cloth around them, so it works in every frame.
    """
    if "front_left" not in c.grids:
        return None
    halves = ((c.grids["front_left"], c.flats["front_left"], 0),
              (c.grids["front_right"], c.flats["front_right"], -1))
    shut = np.flatnonzero(halves[0][0][:, 0] == halves[1][0][:, -1])
    if not len(shut) or shut[-1] > len(halves[0][0]) - 3:
        return None
    n = len(c.rest)
    change = csr_matrix((n, n))
    for ids, xy, centre in halves:
        x = np.abs(xy[..., 0] - xy[shut[-1], centre, 0])
        y = xy[..., 1] - xy[shut[-1], centre, 1]
        length = float(y[-1, centre])
        use = (x < 0.075 * k) & (y > -0.04 * k) & (ids >= 0)
        free = np.minimum(x, y[-1] - y)[use]  # distance from the two free edges
        x, y, at = x[use], y[use], ids[use]
        weight = 0.1 + smoothstep(free / (0.022 * k))
        a, b = 2 * x / (0.075 * k) - 1, 2 * y / length - 1
        terms = [np.ones(len(x)), a, b, a * a, a * b, b * b]
        if length > 0.12 * k:  # a long opening also follows the curve of the chest
            terms += [b**3, a * b * b]
        terms = np.stack(terms, 1)
        left = terms.T * weight
        fit = terms @ np.linalg.solve(left @ terms + 1e-6 * np.eye(terms.shape[1]) * weight.sum(), left)
        share = (1 - smoothstep((x - 0.018 * k) / (0.035 * k))) \
            * smoothstep(y / min(0.025 * k, 0.6 * length))
        rows, cols = np.nonzero(np.broadcast_to(share[:, None] > 1e-3, fit.shape))
        moved = (fit - np.eye(len(x))) * share[:, None]
        change = change + coo_matrix((moved[rows, cols], (at[rows], at[cols])), (n, n)).tocsr()
    return (identity(n) + change).tocsr()


def frames(c: Cloth, v: np.ndarray) -> np.ndarray:
    """(N, 3, 3) axes at every point: right and up on the flat pattern, and out of the cloth."""
    f = c.faces
    n = vertex_normals(v, f)
    a, b = v[f[:, 2]] - v[f[:, 0]], v[f[:, 3]] - v[f[:, 1]]
    p, q = c.flat[:, 2] - c.flat[:, 0], c.flat[:, 3] - c.flat[:, 1]
    det = p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]
    sign = np.sign(det)[:, None]  # the size of det is the area, which makes a good weight
    right = (a * q[:, 1:] - b * p[:, 1:]) * sign
    up = (b * p[:, :1] - a * q[:, :1]) * sign
    out = np.zeros((len(v), 3, 3))
    for k in range(4):
        np.add.at(out[:, 0], f[:, k], right)
        np.add.at(out[:, 1], f[:, k], up)
    out[:, 2] = n
    return square(out)


def square(axes: np.ndarray) -> np.ndarray:
    """Make averaged axes perpendicular again, keeping `out` and then `right`."""
    def unit(x):
        return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)

    n = unit(axes[:, 2])
    r = axes[:, 0] - (axes[:, 0] * n).sum(-1, keepdims=True) * n
    weak = np.linalg.norm(r, axis=1) < 1e-9
    r[weak] = np.cross(n[weak], [0.0, 0.0, 1.0]) + [1e-9, 0, 0]
    r = unit(r)
    u = np.cross(n, r)
    return np.stack([r, u * np.where((u * axes[:, 1]).sum(-1, keepdims=True) < 0, -1, 1), n], 1)


@dataclass
class Part:
    """Some of the finished garment, fastened to the fine cloth."""

    name: str
    faces: np.ndarray  # (F, 4)
    kind: np.ndarray  # (F,) material: fabric, rib, gather, button, dark, metal, tape or cord
    panel: np.ndarray  # (F,) pattern piece each face is cut from
    flat: np.ndarray  # (F, 4, 2) where on that piece, metres
    at: csr_matrix  # (N, fine points)
    offset: np.ndarray  # (N, 3) metres to the right, up and out from there

    def place(self, v: np.ndarray, axes: np.ndarray) -> np.ndarray:
        """Where the points are when the cloth is at `v` with `axes` from `frames`."""
        r = square((self.at @ axes.reshape(len(axes), 9)).reshape(-1, 3, 3))
        return self.at @ v + np.einsum("ij,ijk->ik", self.offset, r)


def fasten(at: csr_matrix, p: np.ndarray, v: np.ndarray, axes: np.ndarray) -> np.ndarray:
    """Offsets that put points fastened at `at` exactly where they are now, at `p`."""
    r = square((at @ axes.reshape(len(axes), 9)).reshape(-1, 3, 3))
    return np.einsum("ijk,ik->ij", r, p - at @ v)


def join(name: str, parts: list[Part]) -> Part:
    start = np.cumsum([0] + [len(p.offset) for p in parts])
    return Part(name, np.concatenate([p.faces + s for p, s in zip(parts, start[:-1], strict=True)]),
                *(np.concatenate([getattr(p, k) for p in parts]) for k in ("kind", "panel", "flat")),
                vstack([p.at for p in parts]).tocsr(), np.concatenate([p.offset for p in parts]))


def grid_faces(rows: int, cols: int, closed: bool = False) -> np.ndarray:
    """Quads of a (rows, cols) grid of points, facing out when rows go up and columns to the right."""
    i = np.arange(rows * cols).reshape(rows, cols)
    j = np.concatenate([i, i[:, :1]], 1) if closed else i
    return np.stack([j[:-1, :-1], j[:-1, 1:], j[1:, 1:], j[1:, :-1]], -1).reshape(-1, 4)


class Sheet:
    """One pattern piece that can be addressed in metres: x to the right and y up from the hem."""

    def __init__(self, name: str, ids: np.ndarray, flat: np.ndarray, points: int):
        self.name, self.ids, self.flat = name, ids, flat  # (R, C) fine points, (R, C, 2) metres
        self.points = points  # number of fine points in the cloth
        self._find = None

    @classmethod
    def of(cls, c: Cloth, *names: str, name: str | None = None) -> Sheet:
        """One grid, or several side by side that share their edge columns."""
        ids = [c.grids[n][:, bool(i):] for i, n in enumerate(names)]
        flat = [c.flats[n][:, bool(i):] for i, n in enumerate(names)]
        return cls(name or names[0], np.concatenate(ids, 1), np.concatenate(flat, 1), len(c.rest))

    @property
    def box(self) -> tuple[float, float, float, float]:
        x, y = self.flat[..., 0], self.flat[..., 1]
        return float(x.min()), float(y.min()), float(x.max()), float(y.max())

    def _search(self):
        if self._find is None:
            r, c = self.ids.shape
            rc = np.stack(np.meshgrid(np.arange(r), np.arange(c), indexing="ij"), -1).reshape(-1, 2)
            xy = self.flat.reshape(-1, 2)
            self._find = (LinearNDInterpolator(xy, rc.astype(float)), cKDTree(xy), rc.astype(float), xy)
        return self._find

    def locate(self, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Row and column (fractional) under each point, and what is left when it lies outside."""
        inside, tree, rc, flat = self._search()
        out = inside(xy)
        rest = np.zeros_like(xy)
        lost = np.isnan(out).any(1)
        if lost.any():
            i = tree.query(xy[lost])[1]
            out[lost], rest[lost] = rc[i], xy[lost] - flat[i]
        return out, rest

    def at_cells(self, rc: np.ndarray) -> csr_matrix:
        """Fastening to fractional rows and columns."""
        r, c = self.ids.shape
        rc = np.clip(rc, 0, [r - 1, c - 1])
        i = np.minimum(rc.astype(int), [r - 2, c - 2])
        t = rc - i
        rows, cols, val = [], [], []
        for dr in (0, 1):
            for dc in (0, 1):
                rows.append(np.arange(len(rc)))
                cols.append(self.ids[i[:, 0] + dr, i[:, 1] + dc])
                val.append(np.abs(1 - dr - t[:, 0]) * np.abs(1 - dc - t[:, 1]))
        cols, val = np.concatenate(cols), np.concatenate(val)
        val[cols < 0] = 0  # a cell the pattern leaves open
        a = coo_matrix((val, (np.concatenate(rows), np.maximum(cols, 0))), (len(rc), self.points)).tocsr()
        return diags(1 / np.maximum(np.asarray(a.sum(1)).ravel(), 1e-9)) @ a

    def fix(self, xy: np.ndarray) -> tuple[csr_matrix, np.ndarray]:
        """Fastening for points given in metres, and the in-plane offset for those outside."""
        rc, rest = self.locate(xy)
        return self.at_cells(rc), np.concatenate([rest, np.zeros((len(xy), 1))], 1)

    def flat_at(self, rc: np.ndarray) -> np.ndarray:
        r, c = self.ids.shape
        rc = np.clip(rc, 0, [r - 1, c - 1])
        i = np.minimum(rc.astype(int), [r - 2, c - 2])
        t = rc - i
        f, a, b = self.flat, t[:, :1], t[:, 1:]
        x, y = i[:, 0], i[:, 1]
        return (f[x, y] * (1 - a) * (1 - b) + f[x, y + 1] * (1 - a) * b
                + f[x + 1, y] * a * (1 - b) + f[x + 1, y + 1] * a * b)

    def across(self, d: float, top: bool = False) -> np.ndarray:
        """(C, 2) rows and columns of a line that stays `d` metres from the lower or upper edge."""
        rows, cols = self.ids.shape
        y = self.flat[..., 1]
        want = y[-1] - d if top else y[0] + d
        r = [np.interp(want[c], y[:, c], np.arange(rows)) for c in range(cols)]
        return np.stack([np.array(r), np.arange(cols)], 1)
