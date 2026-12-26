"""Experimental explicit 2D sewing-pattern model, in millimetres.

Independent of the existing simulation mesh and SVG exporter. Supports straight
segments and cubic Bézier curves; not a professional or production-ready pattern.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from math import hypot, isfinite
import warnings

from scipy.integrate import IntegrationWarning, quad


@dataclass(frozen=True)
class Edge:
    id: str
    start: tuple[float, float]
    end: tuple[float, float]
    controls: tuple[tuple[float, float], tuple[float, float]] | None = None

    @property
    def length(self) -> float:
        if self.controls is None:
            return hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])
        p0, p3 = self.start, self.end
        p1, p2 = self.controls

        def speed(t):
            x = 3*((1-t)**2*(p1[0]-p0[0]) + 2*(1-t)*t*(p2[0]-p1[0]) + t*t*(p3[0]-p2[0]))
            y = 3*((1-t)**2*(p1[1]-p0[1]) + 2*(1-t)*t*(p2[1]-p1[1]) + t*t*(p3[1]-p2[1]))
            return hypot(x, y)

        with warnings.catch_warnings():
            warnings.simplefilter("error", IntegrationWarning)
            try:
                length, error = quad(speed, 0, 1, epsabs=1e-6, epsrel=1e-12, limit=150)
            except IntegrationWarning as exc:
                raise ValueError(f"{self.id}: curve length did not converge") from exc
        if not isfinite(length) or error > 1e-4:
            raise ValueError(f"{self.id}: curve length did not converge")
        return length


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
                if edge.controls is not None and (len(edge.controls) != 2 or any(
                        len(p) != 2 or not all(isfinite(x) for x in p) for p in edge.controls)):
                    raise ValueError(f"{panel.id}/{edge.id}: controls must be finite 2D points")
                if edge.length <= 1e-9:
                    raise ValueError(f"{panel.id}/{edge.id}: zero-length edge")
                if edge.end != panel.edges[(i + 1) % len(panel.edges)].start:
                    raise ValueError(f"{panel.id}: boundary is not closed and connected")
                edge_map[key] = edge
            # Flatten cubic curves for a conservative, approximate topology check;
            # this is not an exact curve-intersection or sewing certification.
            vertices = []
            for edge in panel.edges:
                vertices.extend(_flatten(edge)[:-1])
            if len(vertices) > 2048:
                raise ValueError(f"{panel.id}: too many segments for topology check")
            if abs(sum(a[0]*b[1] - b[0]*a[1] for a, b in
                       zip(vertices, vertices[1:] + vertices[:1], strict=True))) <= 1e-9:
                raise ValueError(f"{panel.id}: boundary has zero area")
            for i, a in enumerate(vertices):
                b = vertices[(i + 1) % len(vertices)]
                for j in range(i + 1, len(vertices)):
                    if j == i + 1 or (i == 0 and j == len(vertices) - 1):
                        continue
                    if _intersects(a, b, vertices[j], vertices[(j + 1) % len(vertices)]):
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
                previous_panel, previous_end = None, None
                for ref in side:
                    if not isinstance(ref.reversed, bool):
                        raise ValueError(f"{seam.id}: sewing direction must be boolean")
                    key = (ref.panel, ref.edge)
                    if key not in edge_map:
                        raise ValueError(f"{seam.id}: unknown edge {key}")
                    if key in used:
                        raise ValueError(f"{seam.id}: edge is sewn more than once: {key}")
                    used.add(key)
                    edge = edge_map[key]
                    start, end = (edge.end, edge.start) if ref.reversed else (edge.start, edge.end)
                    if previous_panel == ref.panel and previous_end != start:
                        raise ValueError(f"{seam.id}: ordered edges on {ref.panel} are not connected in sewing direction")
                    previous_panel, previous_end = ref.panel, end
                    total += edge.length
                totals.append(total)
            difference = totals[0] - totals[1]
            residual = difference - seam.intended_ease_mm
            results.append({"id": seam.id, "first_mm": totals[0], "second_mm": totals[1],
                            "difference_mm": difference, "intended_ease_mm": seam.intended_ease_mm,
                            "residual_mm": residual, "within_tolerance": abs(residual) <= tolerance_mm})
        return {"seams": results, "tolerance_mm": tolerance_mm,
                "all_seams_within_tolerance": bool(results) and all(r["within_tolerance"] for r in results),
                "note": "Approximate topology check only; seam orientation, completeness and fit require review."}

    def to_json(self) -> str:
        """Serialize a validated experimental pattern; coordinates remain in mm."""
        self.check()
        return json.dumps({"schema": "fitme.pattern2d/1", "units": "mm",
                           "panels": [asdict(panel) for panel in self.panels],
                           "seams": [asdict(seam) for seam in self.seams]},
                          allow_nan=False, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Pattern:
        """Read the experimental schema; fail closed on unknown fields or units."""
        try:
            data = json.loads(text, parse_constant=lambda v: (_ for _ in ()).throw(ValueError(v)))
            _keys(data, {"schema", "units", "panels", "seams"})
            if data["schema"] != "fitme.pattern2d/1" or data["units"] != "mm":
                raise ValueError("unsupported pattern schema or units")
            panels = []
            for p in data["panels"]:
                _keys(p, {"id", "edges"})
                edges = []
                for e in p["edges"]:
                    _keys(e, {"id", "start", "end", "controls"})
                    controls = e["controls"]
                    edges.append(Edge(_name(e["id"]), _point(e["start"]), _point(e["end"]),
                                      None if controls is None else _controls(controls)))
                panels.append(Panel(_name(p["id"]), tuple(edges)))
            seams = []
            for seam in data["seams"]:
                _keys(seam, {"id", "first", "second", "intended_ease_mm"})
                def refs(side):
                    out = []
                    for r in side:
                        _keys(r, {"panel", "edge", "reversed"})
                        if not isinstance(r["reversed"], bool):
                            raise ValueError("sewing direction must be boolean")
                        out.append(EdgeRef(_name(r["panel"]), _name(r["edge"]), r["reversed"]))
                    return tuple(out)
                ease = _number(seam["intended_ease_mm"])
                seams.append(Seam(_name(seam["id"]), refs(seam["first"]), refs(seam["second"]), ease))
            pattern = cls(tuple(panels), tuple(seams))
            pattern.check()
            return pattern
        except (KeyError, TypeError, OverflowError) as exc:
            raise ValueError("invalid pattern document") from exc

    def move_control(self, panel_id: str, edge_id: str, control: int,
                     point: tuple[float, float]) -> Pattern:
        """Edit one Bézier handle, rejecting invalid resulting boundaries."""
        if type(control) is not int or control not in (0, 1):
            raise ValueError("control must be 0 or 1")
        point = _point(point)
        panels = list(self.panels)
        for n, panel in enumerate(panels):
            if panel.id != panel_id:
                continue
            edges = list(panel.edges)
            index = next((i for i, edge in enumerate(edges) if edge.id == edge_id), None)
            if index is None:
                raise ValueError("unknown edge")
            if edges[index].controls is None:
                raise ValueError("edge has no Bézier controls")
            controls = list(edges[index].controls)
            controls[control] = point
            edges[index] = replace(edges[index], controls=tuple(controls))
            panels[n] = replace(panel, edges=tuple(edges))
            result = replace(self, panels=tuple(panels))
            result.check()
            return result
        raise ValueError("unknown panel")

    def set_seam(self, seam: Seam) -> Pattern:
        """Add or replace a named seam, validating its refs, order and ease."""
        if not isinstance(seam, Seam) or not isinstance(seam.id, str) or not seam.id:
            raise ValueError("seam needs a non-empty ID")
        seams = list(self.seams)
        index = next((i for i, old in enumerate(seams) if old.id == seam.id), None)
        if index is None:
            seams.append(seam)
        else:
            seams[index] = seam
        result = replace(self, seams=tuple(seams))
        result.check()
        return result

    def remove_seam(self, seam_id: str) -> Pattern:
        """Remove a seam explicitly; it will not be silently inferred again."""
        if not any(seam.id == seam_id for seam in self.seams):
            raise ValueError("unknown seam")
        result = replace(self, seams=tuple(seam for seam in self.seams if seam.id != seam_id))
        result.check()
        return result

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
            old = edges[index].start
            delta = (point[0] - old[0], point[1] - old[1])
            controls = edges[index].controls
            if controls:
                controls = (_plus(controls[0], delta), controls[1])
            edges[index] = replace(edges[index], start=tuple(point), controls=controls)
            previous = (index - 1) % len(edges)
            controls = edges[previous].controls
            if controls:
                controls = (controls[0], _plus(controls[1], delta))
            edges[previous] = replace(edges[previous], end=tuple(point), controls=controls)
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


def _keys(obj, keys):
    if not isinstance(obj, dict) or set(obj) != keys:
        raise ValueError("unexpected or missing pattern fields")


def _name(value):
    if not isinstance(value, str) or not value:
        raise ValueError("IDs must be non-empty strings")
    return value


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("coordinates and ease must be finite numbers")
    return float(value)


def _point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("expected a 2D point")
    return (_number(value[0]), _number(value[1]))


def _controls(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("expected two Bézier control points")
    return (_point(value[0]), _point(value[1]))


def _plus(a, b):
    return (a[0] + b[0], a[1] + b[1])


def _flatten(edge, tolerance=0.02):
    """Approximate a cubic by lines; used only for approximate topology checking."""
    if edge.controls is None:
        return [edge.start, edge.end]
    out = [edge.start]

    def midpoint(a, b):
        return ((a[0] + b[0])/2, (a[1] + b[1])/2)

    def visit(a, b, c, d, depth):
        chord = hypot(d[0]-a[0], d[1]-a[1])
        net = hypot(b[0]-a[0], b[1]-a[1]) + hypot(c[0]-b[0], c[1]-b[1]) + hypot(d[0]-c[0], d[1]-c[1])
        if net-chord <= tolerance:
            out.append(d)
            if len(out) > 2048:
                raise ValueError(f"{edge.id}: too many segments for topology check")
            return
        if depth >= 18:
            raise ValueError(f"{edge.id}: curve too complex for topology check")
        ab, bc, cd = midpoint(a, b), midpoint(b, c), midpoint(c, d)
        abc, bcd = midpoint(ab, bc), midpoint(bc, cd)
        mid = midpoint(abc, bcd)
        visit(a, ab, abc, mid, depth+1)
        visit(mid, bcd, cd, d, depth+1)

    visit(edge.start, *edge.controls, edge.end, 0)
    return out


def from_flat_cloth(cloth) -> Pattern:
    """Experimental adapter: mesh outlines in metres -> editable mm stitch lines.

    Shared mesh topology is NOT a reliable source of sewing instructions, so no
    seams are inferred. This adapter currently rejects multiple outlines/holes.
    Generated edge IDs are stable only while the source mesh and panel order stay
    unchanged. Extracted lines are sampled polygon edges, not recovered CAD curves.
    """
    from fitme.garment.drawing import outline

    panels = []
    if len(set(cloth.panels)) != len(cloth.panels):
        raise ValueError("source panel names must be unique")
    for i, name in enumerate(cloth.panels):
        flat = cloth.flat[cloth.panel == i] * 1000.0
        if not len(flat):
            raise ValueError(f"{name}: no flat faces")
        loops = outline(flat)
        if len(loops) != 1 or len(loops[0]) < 4 or not (loops[0][0] == loops[0][-1]).all():
            raise ValueError(f"{name}: expected one closed outline (holes and disconnected outlines unsupported)")
        points = [tuple(float(x) for x in pt) for pt in loops[0]]
        panels.append(Panel(name, tuple(Edge(f"edge-{j:04d}", points[j], points[j + 1])
                                        for j in range(len(points) - 1))))
    pattern = Pattern(tuple(panels), ())
    pattern.check()
    return pattern


def main(argv=None):
    import argparse
    from pathlib import Path
    from fitme.garment.mesh import Cloth

    parser = argparse.ArgumentParser(description="Extract experimental editable outlines from one cloth NPZ; no seams are inferred.")
    parser.add_argument("cloth_npz", help="FitMe Cloth.save NPZ input")
    parser.add_argument("output_json", help="experimental 2D pattern JSON output")
    args = parser.parse_args(argv)
    pattern = from_flat_cloth(Cloth.load(args.cloth_npz))
    Path(args.output_json).write_text(pattern.to_json(), encoding="utf-8")
    print(f"Exported {len(pattern.panels)} outlines; 0 inferred seams. Not production validated.")


if __name__ == "__main__":
    main()
