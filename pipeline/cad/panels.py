"""Turn parsed panels into plottable geometry: sew line, cut line, marks.

Both the DXF exporter and the 1:1 PDF exporter consume :class:`PanelGeometry`,
so what a cutter plots on paper and what an engineer opens in Seamly2D are the
same numbers by construction.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from pipeline.cad import geom
from pipeline.cad.svg import Pattern
from pipeline.schema import GarmentSpec

Point = tuple[float, float]

__all__ = ["Label", "PanelGeometry", "build_panel_geometry", "panel_label"]


@dataclass
class Label:
    text: str
    at: Point
    height_cm: float = 0.6
    align: str = "centre"


@dataclass
class PanelGeometry:
    panel_id: str
    sew_line: list[Point]
    cut_line: list[Point]
    edges: dict[str, list[Point]] = field(default_factory=dict)
    notches: list[tuple[Point, Point]] = field(default_factory=list)
    grain: list[tuple[Point, Point]] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    seam_allowance_cm: float = 1.0
    offset_method: str = "shapely"
    warnings: list[str] = field(default_factory=list)
    cut_count: int = 2

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.cut_line]
        ys = [p[1] for p in self.cut_line]
        return (min(xs), min(ys), max(xs), max(ys))

    @property
    def sew_area_cm2(self) -> float:
        return abs(geom.polygon_area(self.sew_line))

    @property
    def cut_area_cm2(self) -> float:
        return abs(geom.polygon_area(self.cut_line))

    def translated(self, dx: float, dy: float) -> PanelGeometry:
        def move(points: Sequence[Point]) -> list[Point]:
            return [(x + dx, y + dy) for x, y in points]

        return PanelGeometry(
            panel_id=self.panel_id,
            sew_line=move(self.sew_line),
            cut_line=move(self.cut_line),
            edges={k: move(v) for k, v in self.edges.items()},
            notches=[(move([a])[0], move([b])[0]) for a, b in self.notches],
            grain=[(move([a])[0], move([b])[0]) for a, b in self.grain],
            labels=[
                Label(label.text, move([label.at])[0], label.height_cm, label.align)
                for label in self.labels
            ],
            seam_allowance_cm=self.seam_allowance_cm,
            offset_method=self.offset_method,
            warnings=list(self.warnings),
            cut_count=self.cut_count,
        )

    def summary(self) -> dict:
        return {
            "panel_id": self.panel_id,
            "edges": len(self.edges),
            "cut_count": self.cut_count,
            "sew_area_cm2": round(self.sew_area_cm2, 2),
            "cut_area_cm2": round(self.cut_area_cm2, 2),
            "seam_allowance_cm": self.seam_allowance_cm,
            "offset_method": self.offset_method,
            "notches": len(self.notches),
            "bbox": [round(v, 3) for v in self.bbox],
            "warnings": list(self.warnings),
        }


def panel_label(panel_id: str) -> str:
    text = re.sub(r"[_\-]+", " ", panel_id).strip().upper()
    return text


def build_panel_geometry(
    pattern: Pattern,
    spec: GarmentSpec,
    seam_allowance_cm: float | None = None,
    notch_fractions: Sequence[float] = (0.25, 0.5, 0.75),
    sew_edges: set[str] | None = None,
    flatten_tol: float = 0.01,
) -> dict[str, PanelGeometry]:
    """Compute cut lines (with seam allowance), notches, grainlines and labels."""
    sa = spec.seam_allowance_cm if seam_allowance_cm is None else seam_allowance_cm
    sew_edges = sew_edges or set()
    out: dict[str, PanelGeometry] = {}

    for panel_id, panel in pattern.panels.items():
        warnings: list[str] = []
        outline = panel.polygon(flatten_tol)
        if len(outline) < 3:
            raise ValueError(f"panel {panel_id!r} degenerated to {len(outline)} points")

        offset = geom.offset_polygon(outline, sa)
        warnings.extend(offset.warnings)
        if geom.self_intersects(offset.points):
            warnings.append(
                f"cut line for {panel_id!r} self-intersects at {sa:g} cm seam allowance; "
                "reduce the allowance or fix the outline in Seamly2D"
            )
        if abs(geom.polygon_area(offset.points)) < abs(geom.polygon_area(outline)):
            warnings.append(f"seam allowance did not grow {panel_id!r}; check outline orientation")

        edges = {edge.edge_id: geom.flatten(edge.curves, flatten_tol) for edge in panel.edges}

        notches: list[tuple[Point, Point]] = []
        for edge_id, points in edges.items():
            fractions = notch_fractions if f"{panel_id}:{edge_id}" in sew_edges else (0.5,)
            notches.extend(
                geom.notch_ticks(points, fractions, inside_cm=0.3, outside_cm=sa + 0.25)
            )

        bbox = geom.bbox_of(offset.points)
        grain, _ = geom.grainline(bbox)
        x_min, y_min, x_max, y_max = bbox
        labels = [
            Label(panel_label(panel_id), ((x_min + x_max) / 2, y_min + 1.4), 0.75),
            Label(
                f"CUT {panel.cut_count} | SIZE {spec.size.upper()}",
                ((x_min + x_max) / 2, y_min + 0.6),
                0.45,
            ),
            Label(
                f"SA {sa:g}cm | {spec.stitch_type.value.upper()} | {spec.material_type.value.upper()}",
                ((x_min + x_max) / 2, y_max - 0.8),
                0.4,
            ),
        ]

        geo = PanelGeometry(
            panel_id=panel_id,
            sew_line=outline,
            cut_line=offset.points,
            edges=edges,
            notches=notches,
            grain=grain,
            labels=labels,
            seam_allowance_cm=sa,
            offset_method=offset.method,
            warnings=warnings,
            cut_count=panel.cut_count,
        )
        out[panel_id] = geo
    return out
