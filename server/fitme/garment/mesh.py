"""Cloth mesh container and the geometry helpers shared by every pattern."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.spatial import cKDTree

from fitme.garment.frame import Tube, offset_ring


@dataclass
class Cloth:
    """One piece of cloth in two states that share a topology.

    `rest` holds the true cut of the garment. `start` holds the same garment opened up just enough
    to surround the wearer. The simulation pulls the cloth from `start` towards `rest` while the
    body pushes back, which is what makes a small size look tight and a large one loose.
    """

    name: str
    faces: np.ndarray  # (F, 4)
    panel: np.ndarray  # (F,) index into panels
    panels: list[str]
    flat: np.ndarray  # (F, 4, 2) flat pattern coordinates in metres
    rest: np.ndarray
    start: np.ndarray
    pin: np.ndarray  # (N,) 0 free .. 1 follows the body exactly
    loops: dict[str, np.ndarray] = field(default_factory=dict)
    grids: dict[str, np.ndarray] = field(default_factory=dict)  # panel name -> (rows, cols) ids
    flats: dict[str, np.ndarray] = field(default_factory=dict)  # same grids in pattern coordinates
    dims: dict[str, float] = field(default_factory=dict)  # finished measurements in metres
    edge: float = 0.015
    # Optional loose sewing constraints; absent from legacy mesh-derived cloth.
    sewing_edges: np.ndarray = field(default_factory=lambda: np.empty((0, 2), dtype=np.int64))

    def save(self, path) -> None:
        import json

        arrays = {f"loop:{k}": v for k, v in self.loops.items()}
        arrays |= {f"grid:{k}": v for k, v in self.grids.items()}
        arrays |= {f"flat:{k}": v.astype(np.float32) for k, v in self.flats.items()}
        meta = {"name": self.name, "panels": self.panels, "dims": self.dims, "edge": self.edge}
        np.savez_compressed(path, faces=self.faces.astype(np.int32), panel=self.panel.astype(np.int16),
                            flat=self.flat.astype(np.float32), rest=self.rest.astype(np.float32),
                            start=self.start.astype(np.float32), pin=self.pin.astype(np.float32),
                            sewing_edges=self.sewing_edges.astype(np.int32), meta=json.dumps(meta), **arrays)

    @classmethod
    def load(cls, path) -> Cloth:
        import json

        with np.load(path, allow_pickle=False) as d:
            meta = json.loads(str(d["meta"]))
            return cls(meta["name"], d["faces"].astype(np.int64), d["panel"], meta["panels"],
                       d["flat"].astype(float), d["rest"].astype(float), d["start"].astype(float),
                       d["pin"].astype(float),
                       {k[5:]: d[k] for k in d.files if k.startswith("loop:")},
                       {k[5:]: d[k] for k in d.files if k.startswith("grid:")},
                       {k[5:]: d[k].astype(float) for k in d.files if k.startswith("flat:")},
                       meta["dims"], meta["edge"],
                       d["sewing_edges"].astype(np.int64) if "sewing_edges" in d else np.empty((0, 2), dtype=np.int64))

    @property
    def edges(self) -> np.ndarray:
        f = self.faces
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 3]], f[:, [3, 0]]])
        e = np.unique(np.sort(e, axis=1), axis=0)
        return e[e[:, 0] != e[:, 1]]


def validate_sewing_edges(cloth: Cloth) -> np.ndarray:
    """Return unique loose sewing edges or reject invalid/face-attached edges.

    Sewing constraints must not coincide with a face edge: Blender treats only
    genuinely loose edges as sewing springs. The validation is independent of
    the renderer and can also be used by other solvers.
    """
    raw = np.asarray(cloth.sewing_edges)
    if raw.ndim != 2 or raw.shape[1] != 2 or raw.dtype.kind not in 'iu':
        raise ValueError('sewing edges must be an integer array of shape (N, 2)')
    if not len(raw):
        return np.empty((0, 2), dtype=np.int64)
    pairs = np.sort(raw.astype(np.int64), axis=1)
    if np.any(pairs < 0) or np.any(pairs >= len(cloth.rest)) or np.any(pairs[:, 0] == pairs[:, 1]):
        raise ValueError('sewing edge contains invalid vertex indices')
    pairs = np.unique(pairs, axis=0)
    surface = {tuple(e) for e in cloth.edges}
    if any(tuple(e) in surface for e in pairs):
        raise ValueError('sewing edge is attached to a surface face')
    return pairs


class Builder:
    """Collects vertices, welded grids and panels while a pattern is laid out."""

    def __init__(self):
        self.n = 0
        self.faces: list[np.ndarray] = []
        self.flat: list[np.ndarray] = []
        self.panel: list[np.ndarray] = []
        self.panels: list[str] = []
        self.grids: dict[str, np.ndarray] = {}
        self.flats: dict[str, np.ndarray] = {}

    def ids(self, *shape: int) -> np.ndarray:
        k = int(np.prod(shape))
        out = np.arange(self.n, self.n + k).reshape(shape)
        self.n += k
        return out

    def add(self, name: str, grid: np.ndarray, flat: np.ndarray, flip: bool = False,
            mask: np.ndarray | None = None) -> None:
        """Quads between neighbouring rows and columns of `grid`; `flat` has one 2D point each."""
        a, b = grid[:-1, :-1], grid[:-1, 1:]
        c, d = grid[1:, 1:], grid[1:, :-1]
        fa, fb, fc, fd = flat[:-1, :-1], flat[:-1, 1:], flat[1:, 1:], flat[1:, :-1]
        q = np.stack([a, b, c, d], -1).reshape(-1, 4)
        t = np.stack([fa, fb, fc, fd], -2).reshape(-1, 4, 2)
        if mask is not None:
            keep = mask.reshape(-1)
            q, t = q[keep], t[keep]
        if flip:
            q, t = q[:, ::-1], t[:, ::-1]
        if name not in self.panels:
            self.panels.append(name)
        self.faces.append(q)
        self.flat.append(t)
        self.panel.append(np.full(len(q), self.panels.index(name)))
        self.grids[name], self.flats[name] = grid, flat

    def finish(self):
        faces = np.concatenate(self.faces)
        used, inverse = np.unique(faces, return_inverse=True)
        remap = np.full(self.n, -1)
        remap[used] = np.arange(len(used))
        return inverse.reshape(faces.shape), np.concatenate(self.flat), np.concatenate(self.panel), \
            used, remap


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def polyline(points: np.ndarray, n: int) -> np.ndarray:
    """`n` points evenly spaced along a polyline, including both ends."""
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    if d[-1] < 1e-9:
        return np.repeat(points[:1], n, 0)
    s = np.linspace(0, d[-1], n)
    return np.stack([np.interp(s, d, points[:, k]) for k in range(points.shape[1])], 1)


def quarter_ring(ring: np.ndarray, q: int) -> np.ndarray:
    """Resample a ring to 4*q points with front, sides and back on exact quarter marks."""
    a = len(ring) // 4
    closed = np.concatenate([ring, ring[:1]])
    return np.concatenate([polyline(closed[k * a:(k + 1) * a + 1], q + 1)[:-1] for k in range(4)])


def even_ring(ring: np.ndarray, n: int, start_fraction: float) -> np.ndarray:
    """Resample a ring to n evenly spaced points, starting at a fraction of its length."""
    closed = np.concatenate([ring, ring[:1]])
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    s = ((np.arange(n) / n + start_fraction) % 1.0) * d[-1]
    return np.stack([np.interp(s, d, closed[:, k]) for k in range(2)], 1)


def folded(ring: np.ndarray, girth: float, count: int, phase: float = 0.0,
           limit: float = 0.35) -> np.ndarray:
    """Add soft radial folds until the ring reaches the wanted girth."""
    now = np.linalg.norm(np.roll(ring, -1, 0) - ring, axis=1).sum()
    if girth <= now * 1.01 or count < 2:
        return ring
    centre = ring.mean(0)
    r = ring - centre
    radius = np.linalg.norm(r, axis=1)
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))]) / now
    wave = np.cos(2 * np.pi * (count * d + phase))
    unit = r / radius[:, None]
    lo, hi = 0.0, float(radius.mean() * limit)
    for _ in range(18):
        amp = (lo + hi) / 2
        p = ring + unit * (amp * (wave + 1))[:, None]
        if np.linalg.norm(np.roll(p, -1, 0) - p, axis=1).sum() < girth:
            lo = amp
        else:
            hi = amp
    return ring + unit * (lo * (wave + 1))[:, None]


def tube_ring(tube: Tube, station: float, girth: float, clearance: float | None) -> np.ndarray:
    """Dense ring in 3D around a tube at a fractional station."""
    c, u, w, h, g = tube.at(np.array([station]))
    p = offset_ring(h[0], girth, g[0], clearance)
    return c[0] + p[:, :1] * u[0] + p[:, 1:] * w[0]


def edge_length(p: np.ndarray, axis: int) -> np.ndarray:
    return np.linalg.norm(np.diff(p, axis=axis), axis=-1)


def flat_panel(p: np.ndarray, centre: int | None = None) -> np.ndarray:
    """Unroll a grid of 3D points (rows, cols, 3) into flat pattern coordinates."""
    across = np.concatenate([np.zeros((p.shape[0], 1)), np.cumsum(edge_length(p, 1), 1)], 1)
    c = p.shape[1] // 2 if centre is None else centre
    across = across - across[:, c:c + 1]
    up = np.concatenate([np.zeros((1, p.shape[1])), np.cumsum(edge_length(p, 0), 0)], 0)
    return np.stack([across, up], -1)


def vertex_normals(v: np.ndarray, faces: np.ndarray) -> np.ndarray:
    a, b, c, d = (v[faces[:, k]] for k in range(4))
    n = np.cross(c - a, d - b)
    out = np.zeros_like(v)
    for k in range(4):
        np.add.at(out, faces[:, k], n)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


class Collider:
    """Signed distance to one or more surfaces, from dense surface samples."""

    def __init__(self):
        self.points: list[np.ndarray] = []
        self.normals: list[np.ndarray] = []
        self.margin: list[np.ndarray] = []
        self.tree: cKDTree | None = None

    def add(self, v: np.ndarray, faces: np.ndarray, margin: float = 0.0) -> Collider:
        n = vertex_normals(v, faces)
        mid = v[faces].mean(1)
        mn = n[faces].mean(1)
        mn /= np.maximum(np.linalg.norm(mn, axis=1, keepdims=True), 1e-12)
        self.points += [v, mid]
        self.normals += [n, mn]
        self.margin += [np.full(len(v) + len(mid), margin)]
        self.tree = cKDTree(np.concatenate(self.points))
        self._n = np.concatenate(self.normals)
        self._m = np.concatenate(self.margin)
        return self

    def plus(self, v: np.ndarray, faces: np.ndarray, margin: float = 0.0) -> Collider:
        """A new collider with one more surface."""
        c = Collider()
        c.points, c.normals, c.margin = list(self.points), list(self.normals), list(self.margin)
        return c.add(v, faces, margin)

    def distance(self, p: np.ndarray):
        dist, i = self.tree.query(p, workers=-1)
        d = np.einsum("ij,ij->i", p - self.tree.data[i], self._n[i])
        return d - self._m[i], self._n[i], dist

    def push_out(self, p: np.ndarray, clearance: float, reach: float = 0.05) -> np.ndarray:
        d, n, dist = self.distance(p)
        move = (dist < reach) & (d < clearance)
        out = p.copy()
        out[move] += n[move] * (clearance - d[move])[:, None]
        return out


def laplacian(n: int, edges: np.ndarray):
    i = np.concatenate([edges[:, 0], edges[:, 1]])
    j = np.concatenate([edges[:, 1], edges[:, 0]])
    a = coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr()
    return diags(1 / np.maximum(np.asarray(a.sum(1)).ravel(), 1)) @ a


def relax(p: np.ndarray, edges: np.ndarray, weight: np.ndarray, steps: int,
          collider: Collider | None = None, clearance: float = 0.0,
          fixed: np.ndarray | None = None) -> np.ndarray:
    """Smooth a mesh where `weight` allows, keeping it outside the collider."""
    lap = laplacian(len(p), edges)
    w = np.clip(weight, 0, 1)[:, None] * 0.5
    if fixed is not None:
        w[fixed] = 0
    p = p.copy()
    for k in range(steps):
        p += w * (lap @ p - p)
        if collider is not None and (k % 2 == 1 or k == steps - 1):
            p = collider.push_out(p, clearance)
    return p
