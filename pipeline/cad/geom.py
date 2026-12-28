"""Geometry kernel: flattening, seam-length measurement, offsets, notches.

Shapely is used when available (mitred, self-intersection-safe offsets). A
bisector offset is used as a documented fallback so Stage 3 still runs in a bare
environment -- it is exact for convex vertices and approximates concave ones,
which is why it emits a warning.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pipeline.cad.svg import Cubic

Point = tuple[float, float]

__all__ = [
    "HAVE_SHAPELY",
    "arc_length",
    "ensure_ccw",
    "flatten",
    "grainline",
    "notch_ticks",
    "offset_polygon",
    "point_at_fraction",
    "polygon_area",
    "self_intersects",
]

try:  # optional but strongly recommended
    from shapely.geometry import LineString
    from shapely.geometry import Polygon as _SPolygon
    from shapely.validation import explain_validity

    HAVE_SHAPELY = True
except Exception:  # pragma: no cover - exercised by the no-shapely test path
    HAVE_SHAPELY = False


# ---------------------------------------------------------------------------
# Flattening
# ---------------------------------------------------------------------------
def flatten(curves: Sequence[Cubic], tol: float = 0.01, max_depth: int = 16) -> list[Point]:
    """Flatten cubic segments to a polyline with ``tol`` cm maximum deviation."""
    if not curves:
        return []
    points: list[Point] = [curves[0].p0]
    for curve in curves:
        _flatten_cubic(curve, tol, 0, max_depth, points)
    return points


def _flatten_cubic(
    curve: Cubic, tol: float, depth: int, max_depth: int, out: list[Point]
) -> None:
    if depth >= max_depth or _is_flat(curve, tol):
        if math.dist(out[-1], curve.p3) > 1e-12:
            out.append(curve.p3)
        return
    left, right = _split(curve)
    _flatten_cubic(left, tol, depth + 1, max_depth, out)
    _flatten_cubic(right, tol, depth + 1, max_depth, out)


def _is_flat(curve: Cubic, tol: float) -> bool:
    ax, ay = curve.p0
    bx, by = curve.p3
    dx, dy = bx - ax, by - ay
    norm = math.hypot(dx, dy)
    if norm < 1e-12:
        return max(math.dist(curve.p1, curve.p0), math.dist(curve.p2, curve.p0)) <= tol
    d1 = abs(dx * (ay - curve.p1[1]) - (ax - curve.p1[0]) * dy) / norm
    d2 = abs(dx * (ay - curve.p2[1]) - (ax - curve.p2[0]) * dy) / norm
    return max(d1, d2) <= tol


def _split(curve: Cubic) -> tuple[Cubic, Cubic]:
    p0, p1, p2, p3 = curve.p0, curve.p1, curve.p2, curve.p3
    mid = lambda a, b: ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)  # noqa: E731
    p01, p12, p23 = mid(p0, p1), mid(p1, p2), mid(p2, p3)
    p012, p123 = mid(p01, p12), mid(p12, p23)
    centre = mid(p012, p123)
    return (
        Cubic(p0, p01, p012, centre),
        Cubic(centre, p123, p23, p3),
    )


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------
def arc_length(points: Sequence[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def cumulative_lengths(points: Sequence[Point]) -> list[float]:
    out = [0.0]
    for a, b in zip(points, points[1:]):
        out.append(out[-1] + math.dist(a, b))
    return out


def point_at_fraction(points: Sequence[Point], fraction: float) -> tuple[Point, Point]:
    """Return ``(point, unit_tangent)`` at ``fraction`` of the polyline length."""
    if len(points) < 2:
        raise ValueError("need at least two points")
    total = arc_length(points)
    if total <= 0:
        return points[0], (1.0, 0.0)
    target = max(0.0, min(1.0, fraction)) * total
    walked = 0.0
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        if seg <= 0:
            continue
        if walked + seg >= target:
            t = (target - walked) / seg
            point = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            tangent = ((b[0] - a[0]) / seg, (b[1] - a[1]) / seg)
            return point, tangent
        walked += seg
    b, a = points[-1], points[-2]
    seg = max(math.dist(a, b), 1e-12)
    return b, ((b[0] - a[0]) / seg, (b[1] - a[1]) / seg)


def polygon_area(points: Sequence[Point]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, list(points[1:]) + list(points[:1])):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def ensure_ccw(points: Sequence[Point]) -> list[Point]:
    pts = list(points)
    return pts if polygon_area(pts) > 0 else list(reversed(pts))


# ---------------------------------------------------------------------------
# Offset (seam allowance)
# ---------------------------------------------------------------------------
@dataclass
class OffsetResult:
    points: list[Point]
    method: str
    warnings: list[str]

    @property
    def area_cm2(self) -> float:
        return abs(polygon_area(self.points))


def offset_polygon(points: Sequence[Point], distance_cm: float) -> OffsetResult:
    """Offset a simple polygon outward by ``distance_cm`` (seam allowance)."""
    warnings: list[str] = []
    pts = ensure_ccw(_dedupe(points))
    if len(pts) < 3 or distance_cm == 0:
        return OffsetResult(pts, "none", warnings)

    if HAVE_SHAPELY:
        poly = _SPolygon(pts)
        if not poly.is_valid:
            fixed = poly.buffer(0)
            warnings.append(f"panel polygon was invalid ({explain_validity(poly)}); repaired before offset")
            poly = fixed if not fixed.is_empty else poly
        buffered = poly.buffer(distance_cm, join_style=2, mitre_limit=5.0, quad_segs=4)
        if buffered.is_empty:
            warnings.append("offset produced an empty polygon; using raw outline")
            return OffsetResult(pts, "shapely", warnings)
        if buffered.geom_type != "Polygon":
            pieces = list(getattr(buffered, "geoms", []))
            pieces.sort(key=lambda g: g.area, reverse=True)
            warnings.append(
                f"offset split into {len(pieces)} pieces (outline self-intersects); kept the largest"
            )
            buffered = pieces[0]
        return OffsetResult([tuple(map(float, xy)) for xy in buffered.exterior.coords[:-1]], "shapely", warnings)

    warnings.append("shapely not installed: using bisector offset (approximate at concave vertices)")
    return OffsetResult(_bisector_offset(pts, distance_cm), "bisector", warnings)


def _bisector_offset(points: Sequence[Point], distance: float) -> list[Point]:
    n = len(points)
    out: list[Point] = []
    for i in range(n):
        prev_pt, cur, next_pt = points[i - 1], points[i], points[(i + 1) % n]
        n1 = _edge_normal(prev_pt, cur)
        n2 = _edge_normal(cur, next_pt)
        bx, by = n1[0] + n2[0], n1[1] + n2[1]
        norm = math.hypot(bx, by)
        if norm < 1e-9:
            out.append((cur[0] + n2[0] * distance, cur[1] + n2[1] * distance))
            continue
        bx, by = bx / norm, by / norm
        cos_half = bx * n1[0] + by * n1[1]
        scale = distance / max(cos_half, 0.35)  # clamp to avoid spikes at sharp corners
        out.append((cur[0] + bx * scale, cur[1] + by * scale))
    return out


def _edge_normal(a: Point, b: Point) -> Point:
    """Outward normal for a CCW polygon."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = math.hypot(dx, dy)
    if norm < 1e-12:
        return (0.0, 0.0)
    return (dy / norm, -dx / norm)


# ---------------------------------------------------------------------------
# Notches and grainlines
# ---------------------------------------------------------------------------
def notch_ticks(
    points: Sequence[Point],
    fractions: Iterable[float] = (0.5, 0.25, 0.75),
    inside_cm: float = 0.3,
    outside_cm: float = 0.3,
) -> list[tuple[Point, Point]]:
    """Ticks crossing the sew line at the given fractions of an edge."""
    ticks: list[tuple[Point, Point]] = []
    for fraction in fractions:
        try:
            point, tangent = point_at_fraction(points, fraction)
        except ValueError:
            continue
        normal = (-tangent[1], tangent[0])
        ticks.append(
            (
                (point[0] - normal[0] * inside_cm, point[1] - normal[1] * inside_cm),
                (point[0] + normal[0] * outside_cm, point[1] + normal[1] * outside_cm),
            )
        )
    return ticks


def grainline(
    bbox: tuple[float, float, float, float], inset: float = 0.15
) -> tuple[list[tuple[Point, Point]], list[str]]:
    """Vertical double-arrow grainline plus its label position."""
    x_min, y_min, x_max, y_max = bbox
    x = (x_min + x_max) / 2.0
    height = y_max - y_min
    y0 = y_min + height * inset
    y1 = y_max - height * inset
    lines: list[tuple[Point, Point]] = [((x, y0), (x, y1))]
    head = min(2.0, max(0.8, height * 0.05))
    for tip, direction in ((y1, -1.0), (y0, 1.0)):
        base = tip + direction * head
        lines.append(((x, tip), (x - head * 0.4, base)))
        lines.append(((x, tip), (x + head * 0.4, base)))
    label_at = (x, y1 + head * 1.2)
    return lines, [f"{label_at[0]:.2f},{label_at[1]:.2f}"]


def self_intersects(points: Sequence[Point]) -> bool:
    """True when the polygon boundary crosses itself (seam allowance blow-up)."""
    if HAVE_SHAPELY:
        return not _SPolygon(points).is_valid
    return _brute_force_self_intersection(points)


def _brute_force_self_intersection(points: Sequence[Point]) -> bool:
    pts = list(points)
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_cross(segs[i], segs[j]):
                return True
    return False


def _segments_cross(s1: tuple[Point, Point], s2: tuple[Point, Point]) -> bool:
    def orient(a: Point, b: Point, c: Point) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    o1 = orient(s1[0], s1[1], s2[0])
    o2 = orient(s1[0], s1[1], s2[1])
    o3 = orient(s2[0], s2[1], s1[0])
    o4 = orient(s2[0], s2[1], s1[1])
    return (o1 * o2 < 0) and (o3 * o4 < 0)


def _dedupe(points: Iterable[Point], tol: float = 1e-9) -> list[Point]:
    out: list[Point] = []
    for point in points:
        if not out or math.dist(out[-1], point) > tol:
            out.append(point)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= tol:
        out.pop()
    return out


def bbox_of(points: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def translate(points: Iterable[Point], dx: float, dy: float) -> list[Point]:
    return [(x + dx, y + dy) for x, y in points]


def line_string_length(points: Sequence[Point]) -> float:  # pragma: no cover - shapely helper
    if not HAVE_SHAPELY:
        return arc_length(points)
    return float(LineString(points).length)
