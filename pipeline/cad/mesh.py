"""Bridge artifact: panels -> a triangulated, sewable mesh (``sim/garment_mesh.json``).

The Blender environment never parses DXF or SVG. Stage 3 writes this file and
Stage 4 only reads JSON, which keeps the two environments independent (the
architectural law: typed files between stages, never shared libraries).

The mesh is deliberately low resolution (0.5 mm simplification, no subdivision):
Stage 4's performance rule is "bake the sim coarse, subdivide after the bake".
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.cad import geom
from pipeline.cad.svg import Pattern
from pipeline.schema import GarmentSpec, StitchGraph

__all__ = ["build_garment_mesh", "simplify_closed", "triangulate", "write_garment_mesh"]

Point = tuple[float, float]

SIMPLIFY_TOL_CM = 0.05  # 0.5 mm: never visible after the render-time subdivision


@dataclass
class PanelMesh:
    panel_id: str
    vertices: list[Point]
    faces: list[tuple[int, int, int]]
    edges: dict[str, list[int]] = field(default_factory=dict)
    area_cm2: float = 0.0

    def as_dict(self) -> dict:
        return {
            "id": self.panel_id,
            "vertices": [[round(x, 4), round(y, 4)] for x, y in self.vertices],
            "faces": [list(f) for f in self.faces],
            "edges": {k: list(v) for k, v in self.edges.items()},
            "area_cm2": round(self.area_cm2, 2),
        }


# ---------------------------------------------------------------------------
# Polygon simplification and triangulation
# ---------------------------------------------------------------------------
def simplify_closed(points: Sequence[Point], tol: float = SIMPLIFY_TOL_CM) -> list[Point]:
    """Douglas-Peucker on the closed ring (split at the two farthest-apart points)."""
    pts = _dedupe(points)
    if len(pts) <= 4 or tol <= 0:
        return pts
    far_a, far_b = _farthest_pair(pts)
    first = pts[far_a:] + pts[:far_a]
    ring = first if far_b >= far_a else list(reversed(first))
    split = far_b - far_a if far_b >= far_a else len(pts) - (far_a - far_b)
    split = max(1, min(len(ring) - 1, split))
    part_a = _douglas_peucker(ring[: split + 1], tol)
    part_b = _douglas_peucker(ring[split:] + [ring[0]], tol)
    out = part_a[:-1] + part_b[:-1]
    return _dedupe(out)


def _douglas_peucker(points: Sequence[Point], tol: float) -> list[Point]:
    if len(points) < 3:
        return list(points)
    first, last = points[0], points[-1]
    index, distance = 0, -1.0
    for i in range(1, len(points) - 1):
        d = _segment_distance(points[i], first, last)
        if d > distance:
            index, distance = i, d
    if distance <= tol:
        return [first, last]
    left = _douglas_peucker(points[: index + 1], tol)
    right = _douglas_peucker(points[index:], tol)
    return left[:-1] + right


def _segment_distance(p: Point, a: Point, b: Point) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    norm = math.hypot(dx, dy)
    if norm < 1e-12:
        return math.dist(p, a)
    return abs(dx * (ay - py) - (ax - px) * dy) / norm


def _farthest_pair(points: Sequence[Point]) -> tuple[int, int]:
    best = (0, 1)
    best_d = -1.0
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            d = math.dist(points[i], points[j])
            if d > best_d:
                best_d, best = d, (i, j)
    return best


def triangulate(points: Sequence[Point]) -> list[tuple[int, int, int]]:
    """Ear-clipping triangulation of a simple polygon (CCW input or not)."""
    if len(points) < 3:
        return []
    polygon = geom.ensure_ccw(list(points))
    indices = list(range(len(polygon)))
    faces: list[tuple[int, int, int]] = []
    guard = 0
    limit = 4 * len(indices) ** 2 + 16

    while len(indices) > 3 and guard < limit:
        guard += 1
        ear_found = False
        for k in range(len(indices)):
            i0 = indices[k - 1]
            i1 = indices[k]
            i2 = indices[(k + 1) % len(indices)]
            a, b, c = polygon[i0], polygon[i1], polygon[i2]
            if _cross(a, b, c) <= 1e-12:
                continue  # reflex or collinear: not an ear
            if any(
                _point_in_triangle(polygon[j], a, b, c)
                for j in indices
                if j not in (i0, i1, i2)
            ):
                continue
            faces.append((i0, i1, i2))
            indices.pop(k)
            ear_found = True
            break
        if not ear_found:
            break  # self-intersecting input: return the partial fan
    if len(indices) == 3:
        faces.append((indices[0], indices[1], indices[2]))
    return faces


def _cross(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_triangle(p: Point, a: Point, b: Point, c: Point) -> bool:
    d1 = _cross(a, b, p)
    d2 = _cross(b, c, p)
    d3 = _cross(c, a, p)
    has_neg = d1 < -1e-12 or d2 < -1e-12 or d3 < -1e-12
    has_pos = d1 > 1e-12 or d2 > 1e-12 or d3 > 1e-12
    return not (has_neg and has_pos)


# ---------------------------------------------------------------------------
# Mesh assembly
# ---------------------------------------------------------------------------
def build_garment_mesh(
    pattern: Pattern,
    graph: StitchGraph,
    spec: GarmentSpec,
    simplify_tol: float = SIMPLIFY_TOL_CM,
) -> dict:
    panels: list[PanelMesh] = []
    for panel_id, panel in pattern.panels.items():
        ring = simplify_closed(panel.polygon(0.01), simplify_tol)
        ring = geom.ensure_ccw(ring)
        vertices = list(ring)
        faces = triangulate(ring)

        # Map each edge onto a contiguous run of ring vertices.
        edges: dict[str, list[int]] = {}
        lookup = {_key(p): i for i, p in enumerate(vertices)}
        for edge in panel.edges:
            pts = geom.flatten(edge.curves, 0.01)
            indices: list[int] = []
            for point in (pts[0], pts[-1]):
                idx = lookup.get(_key(point))
                if idx is None:
                    idx = _nearest_index(vertices, point)
                indices.append(idx)
            run = _ring_run(indices[0], indices[1], len(vertices))
            edges[edge.edge_id] = run

        panels.append(
            PanelMesh(
                panel_id=panel_id,
                vertices=vertices,
                faces=faces,
                edges=edges,
                area_cm2=abs(geom.polygon_area(vertices)),
            )
        )

    index_by_panel = {p.panel_id: p for p in panels}
    sews: list[dict] = []
    for order, pair in enumerate(graph.pairs):
        panel_a, edge_a = pair.edge_a.split(":")
        panel_b, edge_b = pair.edge_b.split(":")
        if panel_a not in index_by_panel or panel_b not in index_by_panel:
            continue
        run_a = index_by_panel[panel_a].edges.get(edge_a)
        run_b = index_by_panel[panel_b].edges.get(edge_b)
        if not run_a or not run_b:
            continue
        sews.append(
            {
                "index": order,
                "stitch": pair.stitch.value,
                "flip": pair.flip,
                "ease_mm": pair.ease_mm,
                "a": {"panel": panel_a, "edge": edge_a, "loop": list(run_a)},
                "b": {"panel": panel_b, "edge": edge_b, "loop": list(run_b)},
                "samples": max(len(run_a), len(run_b)),
            }
        )

    return {
        "schema": "fitme.garment_mesh/1",
        "unit": "cm",
        "up_axis": "Y",
        "job": {"spec_hash": spec.spec_hash(), "size": spec.size, "category": spec.category},
        "simplify_tol_cm": simplify_tol,
        "panels": [panel.as_dict() for panel in panels],
        "sews": sews,
        "notes": [
            "low-resolution sim mesh: subdivide after baking",
            "coordinates are 2D panel space (cm); Stage 4 places each panel around the body",
        ],
    }


def write_garment_mesh(payload: dict, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def _key(point: Point) -> tuple[int, int]:
    return (round(point[0] * 1e4), round(point[1] * 1e4))


def _nearest_index(vertices: Sequence[Point], point: Point) -> int:
    best_i, best_d = 0, float("inf")
    for i, vertex in enumerate(vertices):
        d = math.dist(vertex, point)
        if d < best_d:
            best_i, best_d = i, d
    return best_i


def _ring_run(start: int, end: int, size: int) -> list[int]:
    """Vertex indices walking forward along the ring from ``start`` to ``end``."""
    if start == end:
        return [start]
    run = [start]
    current = start
    while current != end and len(run) <= size:
        current = (current + 1) % size
        run.append(current)
    if len(run) > size // 2:  # prefer the shorter arc
        back = [start]
        current = start
        while current != end and len(back) <= size:
            current = (current - 1) % size
            back.append(current)
        if len(back) < len(run):
            return back
    return run


def _dedupe(points: Sequence[Point], tol: float = 1e-9) -> list[Point]:
    out: list[Point] = []
    for point in points:
        if not out or math.dist(out[-1], point) > tol:
            out.append(point)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= tol:
        out.pop()
    return out
