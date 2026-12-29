"""Tiled 1:1 PDF with a 100 mm calibration square and a true-scale matrix page."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm as PT_MM
from reportlab.pdfgen import canvas as rl_canvas

from ..drafter.blocks import Draft
from .layout import layout
from .style import ascii_text as _ascii

# --------------------------------------------------------------------------- #
# 1:1 PDF (A4 tiling)
# --------------------------------------------------------------------------- #

PAGE_W, PAGE_H = A4[0] / PT_MM, A4[1] / PT_MM  # 210 x 297 in millimetres
PDF_MARGIN = 10.0
OVERLAP = 6.0


@dataclass
class Tile:
    col: int
    row: int
    x: float  # left edge in sheet millimetres
    y: float  # top edge in sheet millimetres (y down)


def tiles(width_mm: float, height_mm: float) -> list[Tile]:
    usable_w = PAGE_W - 2 * PDF_MARGIN
    usable_h = PAGE_H - 2 * PDF_MARGIN
    step_x = usable_w - OVERLAP
    step_y = usable_h - OVERLAP
    cols = max(1, math.ceil((width_mm - OVERLAP) / step_x))
    rows = max(1, math.ceil((height_mm - OVERLAP) / step_y))
    return [Tile(c, r, c * step_x, r * step_y) for r in range(rows) for c in range(cols)]


def write_pdf(draft: Draft, path: Path) -> Path:
    place = layout(draft)
    grid = tiles(place.width, place.height)
    c = rl_canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"{draft.spec.name} 1:1 pattern")
    total = len(grid)
    for idx, tile in enumerate(grid, start=1):
        c.saveState()
        # sheet millimetres -> points, then shift so this tile shows its window
        c.translate(PDF_MARGIN * PT_MM, PAGE_H * PT_MM - PDF_MARGIN * PT_MM)
        c.scale(PT_MM, -PT_MM)
        c.translate(-tile.x, -tile.y)
        for panel in draft.panels:
            dx, dy = place.offsets[panel.name]

            # our layout is y-up with y=0 at the top; flip into sheet y-down
            def pt(p, dx=dx, dy=dy):
                return (p[0] + dx, place.height - (p[1] + dy))

            _pdf_poly(c, [pt(p) for p in panel.cut_boundary(0.02)], (0.78, 0.12, 0.12), dash=None)
            _pdf_poly(c, [pt(p) for p in panel.boundary(0.02)], (0.12, 0.37, 0.75), dash=(2, 1.2))
            for a, b in panel.notch_lines():
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(0.25)
                c.line(*pt(a), *pt(b))
            grain = panel.grain_line()
            if grain:
                c.setStrokeColorRGB(0.1, 0.5, 0.2)
                c.setLineWidth(0.3)
                c.line(*pt(grain[0]), *pt(grain[1]))
            lx, ly = panel.label_point()
            px, py = pt((lx, ly))
            c.setFillColorRGB(0.05, 0.05, 0.05)
            c.setFont("Helvetica", 7)
            c.drawCentredString(px, py, _ascii(panel.label))
            c.setFont("Helvetica", 5.5)
            c.drawCentredString(px, py - 8, _ascii(f"{panel.size}  {panel.cut_note()}"))
        c.restoreState()

        # page furniture in real page coordinates
        c.setStrokeColorRGB(0, 0, 0)
        c.setLineWidth(0.4)
        c.setFont("Helvetica", 7)
        c.drawString(PDF_MARGIN * PT_MM, PAGE_H * PT_MM - 14, f"{draft.spec.name} - {draft.body.label}")
        c.drawRightString(
            (PAGE_W - PDF_MARGIN) * PT_MM,
            PAGE_H * PT_MM - 14,
            f"PAGE {idx}/{total}  ROW {tile.row + 1} COL {tile.col + 1}",
        )
        # calibration square, drawn at true scale
        cal_x = PDF_MARGIN
        cal_y = PAGE_H - PDF_MARGIN - 100.0
        c.rect(cal_x * PT_MM, cal_y * PT_MM, 100 * PT_MM, 100 * PT_MM)
        c.setFont("Helvetica", 6)
        c.drawString(cal_x * PT_MM, (cal_y - 6) * PT_MM, "100 mm x 100 mm calibration - print at 100%")
        c.setFont("Helvetica", 5.5)
        c.drawString(
            PDF_MARGIN * PT_MM,
            6 * PT_MM,
            f"print at 100% / actual size - overlap {OVERLAP:.0f} mm between pages - "
            f"allowance {draft.spec.sa_mm:.0f} mm",
        )
        for corner in (
            (PDF_MARGIN, PDF_MARGIN),
            (PAGE_W - PDF_MARGIN, PDF_MARGIN),
            (PDF_MARGIN, PAGE_H - PDF_MARGIN),
            (PAGE_W - PDF_MARGIN, PAGE_H - PDF_MARGIN),
        ):
            x, y = corner
            c.line((x - 4) * PT_MM, y * PT_MM, (x + 4) * PT_MM, y * PT_MM)
            c.line(x * PT_MM, (y - 4) * PT_MM, x * PT_MM, (y + 4) * PT_MM)
        c.showPage()
    c.save()
    return path


def _pdf_poly(c: rl_canvas.Canvas, pts: list[tuple[float, float]], rgb, dash=None) -> None:
    if len(pts) < 2:
        return
    c.saveState()
    c.setStrokeColorRGB(*rgb)
    c.setLineWidth(0.3)
    if dash:
        c.setDash(*dash)
    p = c.beginPath()
    p.moveTo(pts[0][0] * PT_MM, pts[0][1] * PT_MM)
    for x, y in pts[1:]:
        p.lineTo(x * PT_MM, y * PT_MM)
    p.close()
    c.drawPath(p, stroke=1, fill=0)
    c.restoreState()
