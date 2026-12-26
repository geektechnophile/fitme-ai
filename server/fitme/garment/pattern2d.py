"""Experimental explicit 2D sewing-pattern model, in millimetres.

Independent of the existing simulation mesh and SVG exporter. Straight edges only;
no claim of professional drafting accuracy, curve support, or production readiness.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import hypot, isfinite


@dataclass(frozen=True)
class Edge:
    id: str
    start: tuple[float, float]
    end: tuple[float, float]

    @property
    def length(self) -> float:
        return hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])


@dataclass(frozen=True)
class Panel:
    id: str
    edges: tuple[Edge, ...]  # ordered, closed stitch-line boundary


@dataclass(frozen=True)
class EdgeRef:
    panel: str
    edge: str
    reversed: bool = False  # sewing direction, preserved for later visualization


@dataclass(frozen=True)
class Seam:
    id: str
    first: tuple[EdgeRef, ...]
    second: tuple[EdgeRef, ...]
    # Signed design ease is first length minus second length, in mm.
    intended_ease_mm: float = 0.0


@dataclass(frozen=True)
class Pattern:
    panels: tuple[Panel, ...]
    seams: tuple[Seam, ...]

    def check(self, tolerance_mm: float = 1.0) -> dict:
        """Validate topology and compare whole seam lengths after specified ease.

        Tolerance is a project target, not a CLO or Marvelous Designer standard.
        A valid result does not assert correct fit, construction, or reference parity.
        """
        if not isfinite(tolerance_mm) or tolerance_mm < 0:
            raise ValueError("tolerance must be finite and non-negative")
        edge_map = {}
        panel_ids = set()
        for panel in self.panels:
            if not panel.id or panel.id in panel_ids:
                raise ValueError("panel IDs must be non-empty and unique")
            panel_ids.add(panel.id)
            if len(panel.edges) < 3:
                raise ValueError(f"{panel.id}: boundary needs at least three edges")
            for i, edge in enumerate(panel.edges):
                key = (panel.id, edge.id)
                if not edge.id or key in edge_map:
                    raise ValueError(f"{panel.id}: edge IDs must be non-empty and unique")
                if len(edge.start) != 2 or len(edge.end) != 2 or not all(
                        isfinite(x) for x in (*edge.start, *edge.end)):
                    raise ValueError(f"{panel.id}/{edge.id}: coordinates must be finite 2D points")
                if edge.length <= 1e-9:
                    raise ValueError(f"{panel.id}/{edge.id}: zero-length edge")
                if edge.end != panel.edges[(i + 1) % len(panel.edges)].start:
                    raise ValueError(f"{panel.id}: boundary is not closed and connected")
                edge_map[key] = edge
            vertices = [e.start for e in panel.edges]
            if abs(sum(a[0]*b[1] - b[0]*a[1] for a, b in
                       zip(vertices, vertices[1:] + vertices[:1], strict=True))) <= 1e-9:
                raise ValueError(f"{panel.id}: boundary has zero area")
            for i, a in enumerate(panel.edges):
                for j in range(i + 1, len(panel.edges)):
                    if j == i + 1 or (i == 0 and j == len(panel.edges) - 1):
                        continue
                    if _intersects(a.start, a.end, panel.edges[j].start, panel.edges[j].end):
                        raise ValueError(f"{panel.id}: boundary self-intersects")
        if not self.panels:
            raise ValueError("pattern must contain a panel")
        seam_ids, used, results = set(), set(), []
        for seam in self.seams:
            if not seam.id or seam.id in seam_ids:
                raise ValueError("seam IDs must be non-empty and unique")
            seam_ids.add(seam.id)
            if not seam.first or not seam.second or not isfinite(seam.intended_ease_mm):
                raise ValueError(f"{seam.id}: seam requires two sides and finite ease")
            totals = []
            for side in (seam.first, seam.second):
                total = 0.0
                for ref in side:
                    key = (ref.panel, ref.edge)
                    if key not in edge_map:
                        raise ValueError(f"{seam.id}: unknown edge {key}")
                    if key in used:
                        raise ValueError(f"{seam.id}: edge is sewn more than once: {key}")
                    used.add(key)
                    total += edge_map[key].length
                totals.append(total)
            difference = totals[0] - totals[1]
            residual = difference - seam.intended_ease_mm
            results.append({"id": seam.id, "first_mm": totals[0], "second_mm": totals[1],
                            "difference_mm": difference, "intended_ease_mm": seam.intended_ease_mm,
                            "residual_mm": residual, "within_tolerance": abs(residual) <= tolerance_mm})
        return {"seams": results, "tolerance_mm": tolerance_mm,
                "all_seams_within_tolerance": bool(results) and all(r["within_tolerance"] for r in results),
                "note": "Geometry check only; sewing direction, completeness and fit require review."}

    def move_vertex(self, panel_id: str, edge_id: str, point: tuple[float, float]) -> Pattern:
        """Move the start of one edge and the preceding edge's end; keep IDs and seams."""
        if len(point) != 2 or not all(isfinite(v) for v in point):
            raise ValueError("point must be finite and two-dimensional")
        panels = list(self.panels)
        for n, panel in enumerate(panels):
            if panel.id != panel_id:
                continue
            index = next((i for i, e in enumerate(panel.edges) if e.id == edge_id), None)
            if index is None:
                raise ValueError("unknown edge")
            edges = list(panel.edges)
            edges[index] = replace(edges[index], start=tuple(point))
            previous = (index - 1) % len(edges)
            edges[previous] = replace(edges[previous], end=tuple(point))
            panels[n] = replace(panel, edges=tuple(edges))
            result = replace(self, panels=tuple(panels))
            result.check()  # reject invalid geometry and dangling seam references
            return result
        raise ValueError("unknown panel")


def _intersects(a, b, c, d):
    def orient(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    def on(p, q, r):
        return (min(p[0], q[0]) <= r[0] <= max(p[0], q[0]) and
                min(p[1], q[1]) <= r[1] <= max(p[1], q[1]))

    x, y, z, w = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return ((x > 0 > y or y > 0 > x) and (z > 0 > w or w > 0 > z)
            or x == 0 and on(a, b, c) or y == 0 and on(a, b, d)
            or z == 0 and on(c, d, a) or w == 0 and on(c, d, b))
