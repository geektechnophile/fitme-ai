"""Shelf-pack the pieces onto one sheet (y up; the SVG flips once at the end)."""

from __future__ import annotations

from dataclasses import dataclass

from ..drafter.blocks import Draft
from ..drafter.panel import Panel
from .style import GAP, MARGIN, MAX_ROW

# --------------------------------------------------------------------------- #
# layout (y up; SVG flips once at the end)
# --------------------------------------------------------------------------- #


@dataclass
class Placement:
    offsets: dict[str, tuple[float, float]]
    width: float
    height: float


def layout(draft: Draft, margin: float = MARGIN, gap: float = GAP, max_row: float = MAX_ROW) -> Placement:
    """Shelf-pack the panels. Returns final (y-up) offsets plus the sheet size.

    Offsets are absolute: the placed bounding box always starts at (margin, margin),
    so downstream exporters only have to flip y once and never re-derive bounds.
    """
    placed: list[tuple[Panel, float, float]] = []
    x = 0.0
    y_top = 0.0
    row_h = 0.0
    for panel in draft.panels:
        minx, miny, maxx, maxy = panel.bounds()
        w, h = maxx - minx, maxy - miny
        if x > 0.0 and x + w > max_row:
            x = 0.0
            y_top -= row_h + gap
            row_h = 0.0
        placed.append((panel, x - minx, y_top - maxy))
        x += w + gap
        row_h = max(row_h, h)

    boxes = []
    for panel, dx, dy in placed:
        minx, miny, maxx, maxy = panel.bounds()
        boxes.append((minx + dx, miny + dy, maxx + dx, maxy + dy))
    gminx = min(b[0] for b in boxes)
    gminy = min(b[1] for b in boxes)
    gmaxx = max(b[2] for b in boxes)
    gmaxy = max(b[3] for b in boxes)

    sx = margin - gminx
    sy = margin - gminy
    offsets = {panel.name: (dx + sx, dy + sy) for panel, dx, dy in placed}
    width = (gmaxx - gminx) + 2 * margin
    height = (gmaxy - gminy) + 2 * margin
    return Placement(offsets, width, height)
