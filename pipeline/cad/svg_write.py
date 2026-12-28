"""Write canonical ``panels_raw.svg`` (and the sewing graph) from draft geometry.

This is the inverse of :mod:`pipeline.cad.svg`. Stage 2 backends that generate
panels in Python (the procedural block generator) use it, and third-party
adapters can use it to normalise a model's output before handing it to Stage 3.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.cad import geom
from pipeline.cad.svg import Cubic, Point
from pipeline.schema import StitchGraph, StitchPair, StitchType

__all__ = ["DraftEdge", "DraftPanel", "DraftPattern", "write_pattern_svg"]


@dataclass
class DraftEdge:
    edge_id: str
    curves: list[Cubic]
    name: str = ""

    @property
    def start(self) -> Point:
        return self.curves[0].p0

    @property
    def end(self) -> Point:
        return self.curves[-1].p3


@dataclass
class DraftPanel:
    panel_id: str
    edges: list[DraftEdge]
    cut_count: int = 2
    grain: str = "lengthwise"
    note: str = ""

    def points(self, tol: float = 0.01) -> list[Point]:
        pts: list[Point] = []
        for edge in self.edges:
            seg = geom.flatten(edge.curves, tol)
            pts.extend(seg if not pts else seg[1:])
        return pts

    def bbox(self) -> tuple[float, float, float, float]:
        return geom.bbox_of(self.points())

    def edge_ids(self) -> list[str]:
        return [edge.edge_id for edge in self.edges]

    def points_of_edge(self, edge_id: str, tol: float = 0.01) -> list[Point]:
        for edge in self.edges:
            if edge.edge_id == edge_id:
                return geom.flatten(edge.curves, tol)
        raise KeyError(f"{self.panel_id}: no edge {edge_id}")


@dataclass
class DraftPattern:
    panels: dict[str, DraftPanel]
    notes: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    # ---- geometry ------------------------------------------------------
    def bbox(self) -> tuple[float, float, float, float]:
        boxes = [panel.bbox() for panel in self.panels.values()]
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def translated(self, dx: float, dy: float) -> DraftPattern:
        def move(curves: Sequence[Cubic]) -> list[Cubic]:
            matrix = (1.0, 0.0, 0.0, 1.0, dx, dy)
            return [c.transformed(matrix) for c in curves]

        panels = {
            key: DraftPanel(
                panel_id=panel.panel_id,
                edges=[DraftEdge(e.edge_id, move(e.curves), e.name) for e in panel.edges],
                cut_count=panel.cut_count,
                grain=panel.grain,
                note=panel.note,
            )
            for key, panel in self.panels.items()
        }
        return DraftPattern(panels, list(self.notes), dict(self.meta))

    def seam_length(self, ref: str, tol: float = 0.01) -> float:
        panel_id, edge_id = ref.split(":", 1)
        return geom.arc_length(self.panels[panel_id].points_of_edge(edge_id, tol))

    def to_svg(self, margin_cm: float = 5.0) -> str:
        """Serialise to the canonical 1:1 cm, Y-up SVG contract."""
        x_min, y_min, x_max, y_max = self.bbox()
        width = (x_max - x_min) + 2 * margin_cm
        height = (y_max - y_min) + 2 * margin_cm
        shifted = self.translated(margin_cm - x_min, margin_cm - y_min)

        lines: list[str] = []
        lines.append('<?xml version="1.0" encoding="UTF-8"?>')
        lines.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" '
            f'width="{width:.2f}cm" height="{height:.2f}cm" '
            f'viewBox="0 0 {width:.2f} {height:.2f}" '
            f'data-units="cm" data-origin="bottom-left" data-generator="fitme-pipeline">'
        )
        meta = {
            "units": "cm",
            "scale": "1:1",
            "notes": self.notes,
            **self.meta,
            "panels": {
                key: {
                    "cut_count": panel.cut_count,
                    "grain": panel.grain,
                    "note": panel.note,
                    "edges": [{"id": e.edge_id, "name": e.name} for e in panel.edges],
                }
                for key, panel in shifted.panels.items()
            },
        }
        lines.append(f"  <metadata>{json.dumps(meta)}</metadata>")
        for panel_id, panel in shifted.panels.items():
            lines.append(
                f'  <g id="{_esc(panel_id)}" data-panel="1" data-cut="{panel.cut_count}" '
                f'data-grain="{_esc(panel.grain)}">'
            )
            for edge in panel.edges:
                lines.append(
                    f'    <path id="{_esc(edge.edge_id)}" data-name="{_esc(edge.name)}" '
                    f'd="{_path_data(edge.curves)}"/>'
                )
            lines.append("  </g>")
        lines.append("</svg>")
        return "\n".join(lines) + "\n"

    def write_svg(self, path: str | Path, margin_cm: float = 5.0) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_svg(margin_cm), encoding="utf-8")
        return target

    # ---- sewing graph --------------------------------------------------
    def stitch_graph(
        self,
        seams: Iterable[tuple[str, str] | tuple[str, str, str, bool]],
        stitch: StitchType | str = StitchType.lockstitch,
        notes: str | None = None,
    ) -> StitchGraph:
        pairs: list[StitchPair] = []
        for seam in seams:
            if len(seam) == 2:
                edge_a, edge_b = seam  # type: ignore[misc]
                stitch_type, flip = stitch, False
            else:
                edge_a, edge_b, stitch_type, flip = seam  # type: ignore[misc]
            pairs.append(
                StitchPair(edge_a=edge_a, edge_b=edge_b, stitch=StitchType(stitch_type), flip=flip)
            )
        return StitchGraph(pairs=pairs, notes=notes)


def write_pattern_svg(pattern: DraftPattern, path: str | Path, margin_cm: float = 5.0) -> Path:
    return pattern.write_svg(path, margin_cm)


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def _path_data(curves: Sequence[Cubic]) -> str:
    if not curves:
        return ""
    parts = [f"M {curves[0].p0[0]:.4f},{curves[0].p0[1]:.4f}"]
    for curve in curves:
        if curve.is_line(1e-6):
            parts.append(f"L {curve.p3[0]:.4f},{curve.p3[1]:.4f}")
        else:
            parts.append(
                f"C {curve.p1[0]:.4f},{curve.p1[1]:.4f} "
                f"{curve.p2[0]:.4f},{curve.p2[1]:.4f} "
                f"{curve.p3[0]:.4f},{curve.p3[1]:.4f}"
            )
    return " ".join(parts)


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
