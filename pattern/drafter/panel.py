"""A panel: a closed loop of tagged analytic edges, plus the metadata to cut it.

This is the drafter's output type, and it is deliberately a **net** object: the stitch
line (where the seam is sewn) is the only geometry the drafter is responsible for.
Seam allowances, notches, grainlines and label placement are the CAD stage's job
(:mod:`pattern.cad.allowances`); the small accessors below delegate to it so callers do
not have to care which component owns the math, and so there is exactly one
implementation of it.

Because the cut line is *derived* from this boundary, it can never drift out of sync
with the seam lines. Every seam-length claim downstream rests on that.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shapely.geometry import Polygon

from .geom import (
    AnyEdge,
    Cubic,
    Line,
    Pt,
    dist,
    is_ccw,
    perp_left,
    perp_right,
    signed_area,
    unit,
)


class EdgeContinuityError(ValueError):
    """Raised when a panel boundary is not a closed, connected loop."""


def _point_at_arc(edge: AnyEdge, frac: float) -> tuple[Pt, float]:
    """Point at a fraction of one edge's arc length.

    ``point_at_fraction`` maps to the Bezier *parameter*, which is not proportional
    to arc length on an asymmetric curve. Notches have to be placed by distance
    along the seam, so this inverts the arc length properly: a coarse cumulative
    table, then bisection inside the interval (exact for lines).
    """
    frac = min(max(frac, 0.0), 1.0)
    if isinstance(edge, Line):
        return edge.point_at_fraction(frac)
    if not isinstance(edge, Cubic):
        return edge.point_at_fraction(frac)
    steps = 8
    cum = [0.0]
    for i in range(1, steps + 1):
        cum.append(edge.split(i / steps)[0].length())
    target = cum[-1] * frac
    lo, hi = 0.0, 1.0
    for i in range(1, steps + 1):
        if cum[i] >= target or i == steps:
            lo, hi = (i - 1) / steps, i / steps
            break
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        if edge.split(mid)[0].length() < target:
            lo = mid
        else:
            hi = mid
    t = 0.5 * (lo + hi)
    return edge.point(t), t


@dataclass
class Panel:
    """One pattern piece.

    ``tags`` runs parallel to ``edges``; duplicate tags are allowed (a waist split by
    a dart is two edges). ``sa`` maps a tag to its seam allowance in mm.
    """

    name: str
    edges: list[AnyEdge]
    tags: list[str]
    sa: dict[str, float]
    default_sa: float = 10.0
    cut_count: int = 2
    on_fold: bool = False
    grain: str = "vertical"  # vertical | horizontal | none
    label: str = ""
    size: str = ""
    notes: list[str] = field(default_factory=list)
    # (tag, arc-length fraction) -> a notch will be cut normal to the seam
    notch_specs: list[tuple[str, float]] = field(default_factory=list)
    # internal marks: (polyline, label) - darts, fold lines, pocket placement
    markings: list[tuple[list[Pt], str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if len(self.edges) != len(self.tags):
            raise ValueError(f"{self.name}: {len(self.edges)} edges vs {len(self.tags)} tags")
        for i, e in enumerate(self.edges):
            nxt = self.edges[(i + 1) % len(self.edges)]
            if dist(e.p1, nxt.p0) > 1e-6:
                raise EdgeContinuityError(
                    f"{self.name}: edge {i} ({self.tags[i]}) ends at {e.p1} "
                    f"but edge {i + 1} ({self.tags[(i + 1) % len(self.edges)]}) starts at {nxt.p0}"
                )
        if not self.label:
            self.label = self.name.upper().replace("_", " ")

    # ------------------------------------------------------------------ #
    # seam allowances
    # ------------------------------------------------------------------ #
    def sa_of(self, tag: str) -> float:
        return float(self.sa.get(tag, self.default_sa))

    def sa_per_edge(self) -> list[float]:
        return [self.sa_of(t) for t in self.tags]

    # ------------------------------------------------------------------ #
    # measurement (analytic - never the flattened version)
    # ------------------------------------------------------------------ #
    def edge_length(self, tag: str) -> float:
        return sum(e.length() for e, t in zip(self.edges, self.tags, strict=True) if t == tag)

    def has_tag(self, tag: str) -> bool:
        return tag in self.tags

    def length_of(self, tags: list[str]) -> float:
        for tag in tags:
            if tag not in self.tags:
                raise KeyError(f"{self.name}: no edge tagged {tag!r}")
        return sum(self.edge_length(t) for t in tags)

    def lengths(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for e, t in zip(self.edges, self.tags, strict=True):
            out[t] = out.get(t, 0.0) + e.length()
        return out

    def _edge(self, tag: str) -> AnyEdge:
        for e, t in zip(self.edges, self.tags, strict=True):
            if t == tag:
                return e
        raise KeyError(f"{self.name}: no edge tagged {tag!r}")

    # ------------------------------------------------------------------ #
    # geometry
    # ------------------------------------------------------------------ #
    def boundary(self, tol: float = 0.02) -> list[Pt]:
        """Flattened closed stitch boundary (duplicate joints removed)."""
        pts: list[Pt] = [self.edges[0].p0]
        for e in self.edges:
            for p in e.flatten(tol)[1:]:
                if dist(pts[-1], p) > 1e-9:
                    pts.append(p)
        if dist(pts[0], pts[-1]) < 1e-9:
            pts.pop()
        return pts

    def segment_tags(self, tol: float = 0.02) -> list[str]:
        """Tag per boundary segment (segment i joins boundary points i and i+1)."""
        out: list[str] = []
        for e, t in zip(self.edges, self.tags, strict=True):
            n = max(1, len(e.flatten(tol)) - 1)
            out.extend([t] * n)
        while len(out) < len(self.boundary(tol)):
            out.append(self.tags[-1])
        return out

    def stitch_polygon(self, tol: float = 0.02) -> Polygon:
        poly = Polygon(self.boundary(tol))
        return poly if poly.is_valid else poly.buffer(0)

    def ccw(self, tol: float = 0.02) -> bool:
        return is_ccw(self.boundary(tol))

    # -- cut geometry: owned by pattern.cad.allowances, delegated here ------ #
    def cut_boundary(self, tol: float = 0.02, miter_limit: float = 4.0) -> list[Pt]:
        from ..cad.allowances import cut_boundary

        return cut_boundary(self, tol, miter_limit)

    def cut_polygon(self, tol: float = 0.02) -> Polygon:
        from ..cad.allowances import cut_polygon

        return cut_polygon(self, tol)

    def allowance_widths(self) -> tuple[float, float]:
        from ..cad.allowances import allowance_width

        return allowance_width(self)

    def area(self, tol: float = 0.02) -> float:
        return abs(signed_area(self.boundary(tol)))

    def bounds(self) -> tuple[float, float, float, float]:
        pts = self.boundary(0.05)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    # ------------------------------------------------------------------ #
    # markings
    # ------------------------------------------------------------------ #
    def tag_edges(self, tag: str) -> list[AnyEdge]:
        """Every edge carrying ``tag`` - a seam is often more than one curve."""
        return [e for e, t in zip(self.edges, self.tags, strict=True) if t == tag]

    def outward_normal(self, tag: str, t: float, edge: AnyEdge | None = None) -> Pt:
        e = edge if edge is not None else self.tag_edges(tag)[0]
        tan = unit(e.tangent(t))
        return perp_right(tan) if self.ccw() else perp_left(tan)

    def point_at_arc_fraction(self, tag: str, frac: float) -> tuple[Pt, float]:
        """Point at a fraction of the *whole* seam's arc length.

        Walking every edge with the tag matters: a seam split into a crotch-to-knee
        and a knee-to-hem curve must put its half-way notch at half of the seam, not
        half of the first curve, or the two sides of a seam get notches at different
        places and the notch guarantee is a lie.
        """
        segs = self.tag_edges(tag)
        if not segs:
            raise KeyError(f"{self.name}: no edge tagged {tag!r}")
        frac = min(max(frac, 0.0), 1.0)
        lengths = [e.length() for e in segs]
        total = sum(lengths)
        target = total * frac
        acc = 0.0
        for e, length in zip(segs, lengths, strict=True):
            if acc + length >= target - 1e-9 or e is segs[-1]:
                local = 0.0 if length <= 0 else (target - acc) / length
                return _point_at_arc(e, local)
            acc += length
        return _point_at_arc(segs[-1], 1.0)

    def point_and_normal(self, tag: str, frac: float) -> tuple[Pt, Pt]:
        """Point and outward normal at a fraction of the whole seam's arc length."""
        segs = self.tag_edges(tag)
        lengths = [e.length() for e in segs]
        total = sum(lengths) or 1.0
        target = total * min(max(frac, 0.0), 1.0)
        acc = 0.0
        for e, length in zip(segs, lengths, strict=True):
            if acc + length >= target - 1e-9 or e is segs[-1]:
                local = 0.0 if length <= 0 else (target - acc) / length
                point, t = _point_at_arc(e, min(max(local, 0.0), 1.0))
                return point, self.outward_normal(tag, t, e)
            acc += length
        e = segs[-1]
        point, t = _point_at_arc(e, 1.0)
        return point, self.outward_normal(tag, t, e)

    def notch_lines(self) -> list[tuple[Pt, Pt]]:
        """Notch slits - cut into the allowance by the CAD stage."""
        from ..cad.allowances import notch_lines

        return notch_lines(self)

    def grain_line(self, trim: float = 12.0) -> tuple[Pt, Pt] | None:
        """Grainline - the CAD stage's marking, derived from the cut shape."""
        from ..cad.allowances import grain_line

        return grain_line(self, trim)

    def label_point(self) -> Pt:
        """A point inside the cut shape, for the piece label."""
        from ..cad.allowances import label_point

        return label_point(self)

    def cut_note(self) -> str:
        return f"CUT {self.cut_count} ON FOLD" if self.on_fold else f"CUT {self.cut_count}"

    # ------------------------------------------------------------------ #
    # constructors
    # ------------------------------------------------------------------ #
    @staticmethod
    def from_points(name: str, points: list[Pt], tags: list[str], **kwargs) -> Panel:
        edges: list[AnyEdge] = [Line(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]
        return Panel(name=name, edges=edges, tags=tags, **kwargs)

    @staticmethod
    def rect(name: str, width: float, height: float, **kwargs) -> Panel:
        pts = [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]
        return Panel.from_points(name, pts, ["lower", "right", "upper", "left"], **kwargs)

    def translated(self, dx: float, dy: float) -> Panel:
        return Panel(
            name=self.name,
            edges=[e.translated(dx, dy) for e in self.edges],
            tags=list(self.tags),
            sa=dict(self.sa),
            default_sa=self.default_sa,
            cut_count=self.cut_count,
            on_fold=self.on_fold,
            grain=self.grain,
            label=self.label,
            size=self.size,
            notes=list(self.notes),
            notch_specs=list(self.notch_specs),
            markings=[([(x + dx, y + dy) for (x, y) in pts], lab) for pts, lab in self.markings],
        )


__all__ = ["Panel", "EdgeContinuityError"]
