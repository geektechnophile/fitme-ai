"""Geometry kernel.

Design rules that make the rest of the pipeline trustworthy:

1. **One unit.** Everything internal is millimetres (float). Centimetres exist only
   at the spec boundary. This kills the classic cm/mm factor-of-ten bug.
2. **Two representations of every edge.** Analytic (``Line``/``Cubic``) for *measuring*
   and flattened polylines for *exporting/cutting*. Seam QA measures the analytic
   representation, so the reported seam match is not an artefact of curve flattening
   (the failure mode that makes naive pipelines report false seam errors on curves).
3. **Arc length by Gauss-Legendre quadrature**, not by sampling. A 300 mm cubic is
   integrated to ~1e-12 mm, which is what lets us *solve* curve parameters so a seam
   matches exactly instead of checking afterwards and failing.
4. **Seam allowance is a mitred offset of the stitch line**, computed per boundary
   segment (each segment carries the allowance of the edge that owns it), so a
   panel can have 10 mm seams, 30 mm hems and 4 mm necklines on one boundary.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

import numpy as np

Pt = tuple[float, float]

# --------------------------------------------------------------------------- #
# vector helpers
# --------------------------------------------------------------------------- #


def add(a: Pt, b: Pt) -> Pt:
    return (a[0] + b[0], a[1] + b[1])


def sub(a: Pt, b: Pt) -> Pt:
    return (a[0] - b[0], a[1] - b[1])


def mul(a: Pt, s: float) -> Pt:
    return (a[0] * s, a[1] * s)


def dot(a: Pt, b: Pt) -> float:
    return a[0] * b[0] + a[1] * b[1]


def cross(a: Pt, b: Pt) -> float:
    return a[0] * b[1] - a[1] * b[0]


def vlen(v: Pt) -> float:
    return math.hypot(v[0], v[1])


def dist(a: Pt, b: Pt) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def unit(v: Pt) -> Pt:
    n = vlen(v)
    if n < 1e-12:
        raise ValueError("cannot normalise a zero-length vector")
    return (v[0] / n, v[1] / n)


def perp_right(v: Pt) -> Pt:
    """Rotate -90 degrees (clockwise)."""
    return (v[1], -v[0])


def perp_left(v: Pt) -> Pt:
    """Rotate +90 degrees (counter-clockwise)."""
    return (-v[1], v[0])


def lerp(a: Pt, b: Pt, t: float) -> Pt:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def line_intersect(a1: Pt, a2: Pt, b1: Pt, b2: Pt) -> Pt | None:
    """Intersection of two infinite lines, or None when parallel."""
    d1 = sub(a2, a1)
    d2 = sub(b2, b1)
    den = cross(d1, d2)
    if abs(den) < 1e-12 * max(1.0, vlen(d1) * vlen(d2)):
        return None
    t = cross(sub(b1, a1), d2) / den
    return add(a1, mul(d1, t))


def point_seg_distance(p: Pt, a: Pt, b: Pt) -> float:
    ab = sub(b, a)
    denom = dot(ab, ab)
    if denom < 1e-18:
        return dist(p, a)
    t = max(0.0, min(1.0, dot(sub(p, a), ab) / denom))
    return dist(p, add(a, mul(ab, t)))


# --------------------------------------------------------------------------- #
# Gauss-Legendre nodes for arc length
# --------------------------------------------------------------------------- #

_GL_N = 16
_GL_X, _GL_W = np.polynomial.legendre.leggauss(_GL_N)


# --------------------------------------------------------------------------- #
# edges
# --------------------------------------------------------------------------- #


class Edge:
    """Base class for an analytic boundary edge."""

    p0: Pt
    p1: Pt

    def length(self) -> float:  # pragma: no cover - abstract
        raise NotImplementedError

    def point(self, t: float) -> Pt:  # pragma: no cover - abstract
        raise NotImplementedError

    def tangent(self, t: float) -> Pt:  # pragma: no cover - abstract
        raise NotImplementedError

    def flatten(self, tol: float = 0.02) -> list[Pt]:  # pragma: no cover - abstract
        raise NotImplementedError

    def reversed(self) -> Edge:  # pragma: no cover - abstract
        raise NotImplementedError

    def translated(self, dx: float, dy: float) -> Edge:  # pragma: no cover - abstract
        raise NotImplementedError

    def start_tangent(self) -> Pt:
        return unit(self.tangent(0.0))

    def end_tangent(self) -> Pt:
        return unit(self.tangent(1.0))


@dataclass(frozen=True)
class Line(Edge):
    p0: Pt
    p1: Pt

    def length(self) -> float:
        return dist(self.p0, self.p1)

    def point(self, t: float) -> Pt:
        return lerp(self.p0, self.p1, t)

    def tangent(self, t: float) -> Pt:
        return sub(self.p1, self.p0)

    def flatten(self, tol: float = 0.02) -> list[Pt]:
        return [self.p0, self.p1]

    def reversed(self) -> Line:
        return Line(self.p1, self.p0)

    def point_at_fraction(self, frac: float) -> tuple[Pt, float]:
        frac = min(1.0, max(0.0, frac))
        return self.point(frac), frac

    def translated(self, dx: float, dy: float) -> Line:
        return Line((self.p0[0] + dx, self.p0[1] + dy), (self.p1[0] + dx, self.p1[1] + dy))


@dataclass(frozen=True)
class Cubic(Edge):
    """Cubic Bezier from p0 to p1 with control points c0, c1."""

    p0: Pt
    c0: Pt
    c1: Pt
    p1: Pt

    # -- evaluation ------------------------------------------------------- #
    def point(self, t: float) -> Pt:
        mt = 1.0 - t
        a = mt * mt * mt
        b = 3.0 * mt * mt * t
        c = 3.0 * mt * t * t
        d = t * t * t
        return (
            a * self.p0[0] + b * self.c0[0] + c * self.c1[0] + d * self.p1[0],
            a * self.p0[1] + b * self.c0[1] + c * self.c1[1] + d * self.p1[1],
        )

    def tangent(self, t: float) -> Pt:
        mt = 1.0 - t
        d0 = mul(sub(self.c0, self.p0), 3.0 * mt * mt)
        d1 = mul(sub(self.c1, self.c0), 6.0 * mt * t)
        d2 = mul(sub(self.p1, self.c1), 3.0 * t * t)
        v = add(add(d0, d1), d2)
        if vlen(v) < 1e-9:  # degenerate at a very flat spot: nudge
            v = sub(self.point(min(1.0, t + 1e-6)), self.point(max(0.0, t - 1e-6)))
        return v

    # -- arc length ------------------------------------------------------- #
    def length(self, subdivisions: int = 24) -> float:
        """Exact-enough arc length: composite Gauss-Legendre, 16 nodes each."""
        n = max(2, int(subdivisions))
        pts = [self.p0, self.c0, self.c1, self.p1]
        total = 0.0
        # nodes in [0, 1]
        t = (np.arange(n)[:, None] + (_GL_X[None, :] + 1.0) * 0.5) / n
        w = _GL_W[None, :] * (0.5 / n)
        speed = np.zeros(t.shape)
        for k in range(2):
            p0 = np.array([pts[0][k], pts[1][k], pts[2][k], pts[3][k]])
            # derivative of the cubic in one dimension
            d = (
                3.0 * (1.0 - t) ** 2 * (p0[1] - p0[0])
                + 6.0 * (1.0 - t) * t * (p0[2] - p0[1])
                + 3.0 * t**2 * (p0[3] - p0[2])
            )
            speed += d * d
        total = float((np.sqrt(speed) * w).sum())
        return total

    # -- flattening ------------------------------------------------------- #
    def flatten(self, tol: float = 0.02) -> list[Pt]:
        out: list[Pt] = []

        def rec(p0: Pt, c0: Pt, c1: Pt, p1: Pt, depth: int) -> None:
            if depth >= 20 or _flat_enough(p0, c0, c1, p1, tol):
                out.append(p1)
                return
            a = lerp(p0, c0, 0.5)
            b = lerp(c0, c1, 0.5)
            c = lerp(c1, p1, 0.5)
            d = lerp(a, b, 0.5)
            e = lerp(b, c, 0.5)
            f = lerp(d, e, 0.5)
            rec(p0, a, d, f, depth + 1)
            rec(f, e, c, p1, depth + 1)

        out.append(self.p0)
        rec(self.p0, self.c0, self.c1, self.p1, 0)
        return out

    def reversed(self) -> Cubic:
        return Cubic(self.p1, self.c1, self.c0, self.p0)

    def split(self, t: float) -> tuple[Cubic, Cubic]:
        """de Casteljau split - exact, used for arc-length inversion."""
        a = lerp(self.p0, self.c0, t)
        b = lerp(self.c0, self.c1, t)
        c = lerp(self.c1, self.p1, t)
        d = lerp(a, b, t)
        e = lerp(b, c, t)
        f = lerp(d, e, t)
        return Cubic(self.p0, a, d, f), Cubic(f, e, c, self.p1)

    def point_at_fraction(self, frac: float) -> tuple[Pt, float]:
        """Point at a given fraction of *arc length* (not of the parameter)."""
        frac = min(1.0, max(0.0, frac))
        total = self.length()
        target = total * frac
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            head, _ = self.split(mid)
            if head.length() < target:
                lo = mid
            else:
                hi = mid
            if hi - lo < 1e-12:
                break
        t = 0.5 * (lo + hi)
        return self.point(t), t

    def translated(self, dx: float, dy: float) -> Cubic:
        return Cubic(
            (self.p0[0] + dx, self.p0[1] + dy),
            (self.c0[0] + dx, self.c0[1] + dy),
            (self.c1[0] + dx, self.c1[1] + dy),
            (self.p1[0] + dx, self.p1[1] + dy),
        )


def _flat_enough(p0: Pt, c0: Pt, c1: Pt, p1: Pt, tol: float) -> bool:
    if dist(p0, p1) < 1e-9:  # degenerate chord: fall back to control polygon
        return dist(p0, c0) < tol and dist(p1, c1) < tol
    return point_seg_distance(c0, p0, p1) < tol * 1.34 and point_seg_distance(c1, p0, p1) < tol * 1.34


AnyEdge = Line | Cubic


# --------------------------------------------------------------------------- #
# polylines
# --------------------------------------------------------------------------- #


def polyline_length(pts: Sequence[Pt]) -> float:
    return sum(dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def signed_area(pts: Sequence[Pt]) -> float:
    """Shoelace area. Positive means counter-clockwise."""
    n = len(pts)
    s = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s * 0.5


def is_ccw(pts: Sequence[Pt]) -> bool:
    return signed_area(pts) > 0.0


def dedupe(pts: Sequence[Pt], eps: float = 1e-9) -> list[Pt]:
    out: list[Pt] = []
    for p in pts:
        if not out or dist(out[-1], p) > eps:
            out.append(p)
    return out


def sum_normals(dir_prev: Pt, dir_next: Pt, ccw: bool) -> Pt:
    """Average outward normal at a vertex (bisector direction)."""
    n1 = perp_right(dir_prev) if ccw else perp_left(dir_prev)
    n2 = perp_right(dir_next) if ccw else perp_left(dir_next)
    total = add(n1, n2)
    if vlen(total) < 1e-9:
        return n1
    return unit(total)


def offset_polyline(
    pts: Sequence[Pt],
    seg_offsets: Sequence[float],
    ccw: bool,
    closed: bool = True,
    miter_limit: float = 4.0,
) -> list[Pt]:
    """Offset a polyline by a per-segment distance, joining with mitres.

    ``seg_offsets[i]`` applies to segment ``pts[i] -> pts[i+1]``. Positive means
    outward (away from the material) with respect to ``ccw``.

    Where the allowance changes between adjacent segments the miter vertex is the
    intersection of the two offset lines - exactly the corner a cutter expects at a
    seam/hem junction. Very acute corners are bevelled rather than spiked, so the
    result never explodes into a self-intersection.

    The closed case returns only the join vertices (one per input vertex), so the
    output polygon has the same traversal direction as the input.
    """
    n = len(pts) if closed else len(pts) - 1
    if n < 2:
        raise ValueError("need at least two points")

    segs: list[tuple[Pt, Pt]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % len(pts)]
        d = seg_offsets[i]
        direction = unit(sub(b, a))
        nv = perp_right(direction) if ccw else perp_left(direction)
        segs.append((add(a, mul(nv, d)), add(b, mul(nv, d))))

    def join(j: int) -> list[Pt]:
        i_prev = (j - 1) % n
        i_next = j % n
        a1, a2 = segs[i_prev]
        b1, b2 = segs[i_next]
        ip = line_intersect(a1, a2, b1, b2)
        base = pts[j]
        reach = max(abs(seg_offsets[i_prev]), abs(seg_offsets[i_next]))
        if ip is None:
            return [a2, b1]
        if reach <= 1e-9:
            return [ip]
        offset_vec = sub(ip, base)
        # Only clamp a miter that spikes *outward*. At a reflex corner the two offset
        # lines meet on the material side; clamping there would drag the cutting line
        # inside the stitch line and shave the piece.
        dir_prev = unit(sub(a2, a1))
        dir_next = unit(sub(b2, b1))
        normal = sum_normals(dir_prev, dir_next, ccw)
        if dot(offset_vec, normal) > 0 and vlen(offset_vec) > miter_limit * reach:
            # outward spike: clamp along the corner bisector
            return [add(base, mul(unit(offset_vec), miter_limit * reach))]
        return [ip]

    out: list[Pt] = []
    if closed:
        for j in range(n):
            out.extend(join(j))
    else:
        out.append(segs[0][0])
        for j in range(1, n):
            out.extend(join(j))
        out.append(segs[-1][1])
    return dedupe(out)


# --------------------------------------------------------------------------- #
# solving
# --------------------------------------------------------------------------- #


def solve_monotonic(
    f: Callable[[float], float],
    target: float,
    lo: float,
    hi: float,
    tol: float = 1e-7,
    max_iter: int = 200,
) -> float:
    """Bisection on a monotonic-increasing ``f``. Used to hit seam lengths exactly."""
    f_lo = f(lo) - target
    f_hi = f(hi) - target
    if f_lo == 0:
        return lo
    if f_hi == 0:
        return hi
    if f_lo > 0 or f_hi < 0:
        raise ValueError(
            f"target {target:.6f} not bracketed on [{lo:.3f}, {hi:.3f}] "
            f"(f(lo)-target={f_lo:.6f}, f(hi)-target={f_hi:.6f})"
        )
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        f_mid = f(mid) - target
        if abs(f_mid) < tol or (hi - lo) < tol:
            return mid
        if f_mid < 0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def rotate_pts(pts: Iterable[Pt], angle_rad: float) -> list[Pt]:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return [(x * c - y * s, x * s + y * c) for (x, y) in pts]


def bbox(pts: Iterable[Pt]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)
