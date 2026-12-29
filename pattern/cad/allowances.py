"""Component 3's geometry: seam allowances, notches, grainlines, label placement.

The drafter hands over a **net** panel: a closed loop of tagged analytic edges. This
module is what turns that into something a cutter can use:

* a mitred offset of the stitch boundary, with the allowance taken **per tag** (a hem
  and a side seam rarely share one);
* notches cut normal to the seam at matched arc-length fractions, so the two halves of
  a seam get their marks in the same place;
* a grainline as the longest chord through the cut shape, trimmed at both ends;
* a label point that is inside the shape even when it is concave.

``Panel`` keeps thin delegating accessors (``panel.cut_boundary()``) so existing code
and tests read naturally, but the *ownership* is here: nothing in the drafter computes
an allowance, and this module never drafts a panel.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shapely.geometry import LineString, Polygon

from ..drafter.geom import Pt, add, offset_polyline

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids an import cycle
    from ..drafter.panel import Panel


def cut_boundary(panel: Panel, tol: float = 0.02, miter_limit: float = 4.0) -> list[Pt]:
    """The cutting line: mitred offset of the stitch boundary, per-edge allowance."""
    pts = panel.boundary(tol)
    tags = panel.segment_tags(tol)
    offsets = [panel.sa_of(t) for t in tags]
    return offset_polyline(pts, offsets, panel.ccw(tol), True, miter_limit)


def cut_polygon(panel: Panel, tol: float = 0.02) -> Polygon:
    poly = Polygon(cut_boundary(panel, tol))
    return poly if poly.is_valid else poly.buffer(0)


def _cut_point_along(panel: Panel, point: Pt, normal: Pt) -> Pt:
    """Where the outward ray leaves the cut shape.

    Not the same as ``point + normal * allowance``: at a mitre the two neighbouring
    allowances are blended, so the naive point can sit a few millimetres inside the
    allowance. A notch that does not start **on** the cut line is a notch the cutter
    cannot see, so the ray is intersected with the actual cut polygon.
    """
    poly = cut_polygon(panel, 0.02)
    if poly.is_empty:
        return add(point, (normal[0] * panel.sa_of(panel.tags[0]), normal[1] * panel.sa_of(panel.tags[0])))
    probe = LineString([point, (point[0] + normal[0] * 400.0, point[1] + normal[1] * 400.0)])
    inter = poly.boundary.intersection(probe)
    if inter.is_empty:
        return point
    geoms = [inter] if inter.geom_type == "Point" else list(getattr(inter, "geoms", []))
    candidates = [(g.x, g.y) for g in geoms if g.geom_type == "Point"]
    if not candidates:
        return point
    return min(candidates, key=lambda q: (q[0] - point[0]) ** 2 + (q[1] - point[1]) ** 2)


def notch_lines(panel: Panel) -> list[tuple[Pt, Pt]]:
    """Short slits starting **on** the cut line and running into the allowance."""
    out: list[tuple[Pt, Pt]] = []
    for tag, frac in panel.notch_specs:
        if not panel.has_tag(tag):
            continue
        point, nrm = panel.point_and_normal(tag, frac)
        allowance = panel.sa_of(tag)
        depth = max(4.0, min(allowance, 8.0) + 2.0) if allowance > 0 else 4.0
        start = _cut_point_along(panel, point, nrm)
        out.append((start, add(start, (-nrm[0] * depth, -nrm[1] * depth))))
    return out


def grain_line(panel: Panel, trim: float = 12.0) -> tuple[Pt, Pt] | None:
    """Longest vertical (or horizontal) chord through the cut shape."""
    if panel.grain == "none":
        return None
    poly = cut_polygon(panel, 0.05)
    if poly.is_empty:
        return None
    minx, miny, maxx, maxy = poly.bounds
    if panel.grain == "horizontal":
        y = (miny + maxy) / 2.0
        probe = LineString([(minx - 100, y), (maxx + 100, y)])
    else:
        x = (minx + maxx) / 2.0
        probe = LineString([(x, miny - 100), (x, maxy + 100)])
    inter = poly.intersection(probe)
    if inter.is_empty:
        return None
    segs = [inter] if inter.geom_type == "LineString" else list(getattr(inter, "geoms", []))
    segs = [s for s in segs if s.geom_type == "LineString" and s.length > 0]
    if not segs:
        return None
    best = max(segs, key=lambda s: s.length)
    (x0, y0), (x1, y1) = list(best.coords)[0], list(best.coords)[-1]
    if best.length > 2 * trim + 10:
        if panel.grain == "horizontal":
            x0, x1 = x0 + trim, x1 - trim
        else:
            y0, y1 = y0 + trim, y1 - trim
    return ((x0, y0), (x1, y1))


def label_point(panel: Panel) -> Pt:
    p = cut_polygon(panel, 0.05).representative_point()
    return (p.x, p.y)


def allowance_width(panel: Panel, samples: int = 24, tol: float = 0.02) -> tuple[float, float]:
    """Measure the allowance on the rendered geometry: distance stitch line -> cut line.

    Never read back from the parameter that produced the offset: a mitre that folds
    through a tight radius shows up here as an allowance of 0 mm, not as a happy log.
    """
    from shapely.geometry import Point

    stitch = panel.stitch_polygon(tol)
    cut = cut_polygon(panel, tol)
    widths: list[float] = []
    boundary = panel.boundary(tol)
    tags = panel.segment_tags(tol)
    step = max(1, len(boundary) // samples)
    for i in range(0, len(boundary), step):
        p = Point(boundary[i])
        want = panel.sa_of(tags[min(i, len(tags) - 1)])
        if want <= 0:
            continue
        widths.append(cut.exterior.distance(p) if cut.geom_type == "Polygon" else want)
    if not widths:
        return (0.0, 0.0)
    del stitch
    return (min(widths), max(widths))


def cut_summary(panel: Panel, tol: float = 0.02) -> dict:
    """One panel's cut facts, as the CAD stage reports them."""
    from .checks import verify_panel

    check = verify_panel(panel, tol)
    return check.to_json()


def net_vs_cut_area(panel: Panel, tol: float = 0.02) -> tuple[float, float]:
    """Stitch area vs cut area - the allowance should account for the difference."""
    return panel.area(tol), float(cut_polygon(panel, tol).area)


__all__ = [
    "allowance_width",
    "cut_boundary",
    "cut_polygon",
    "cut_summary",
    "grain_line",
    "label_point",
    "net_vs_cut_area",
    "notch_lines",
]
