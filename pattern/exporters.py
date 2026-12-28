"""Export a draft: SVG preview, PNG raster, AAMA DXF (R12) and a 1:1 tiled PDF.

Every exporter draws from the same two derived curves - the stitch boundary and the
mitred cut boundary - so what you see, what the cutter gets in DXF and what prints on
paper are the same geometry, only scaled.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path

import ezdxf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm as PT_MM
from reportlab.pdfgen import canvas as rl_canvas

from .blocks import Draft
from .panel import Panel


class _DropInsUnits(logging.Filter):
    """R12 cannot carry $INSUNITS; millimetres are the AAMA convention, so the
    warning ezdxf emits while building an R12 document is noise."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "INSUNITS" not in record.getMessage()


logging.getLogger("ezdxf").addFilter(_DropInsUnits())

#: Layer numbers follow the AAMA/ASTM piece convention. Vendor profiles disagree on
#: individual numbers, so this table is the single place to change them.
LAYERS = {
    "stitch": "1",  # seam (sew) line - the piece perimeter
    "cut": "11",  # cutting line, allowance applied
    "notch": "4",  # notch marks
    "grain": "7",  # grainline
    "text": "8",  # annotation
    "marking": "9",  # internal darts / fold lines
}

SVG_STYLE = {
    "stitch": 'stroke="#1f5fbf" stroke-width="0.35" fill="none"',
    "cut": 'stroke="#c02020" stroke-width="0.5" fill="none"',
    "notch": 'stroke="#000000" stroke-width="0.4"',
    "grain": 'stroke="#1a7f37" stroke-width="0.5"',
    "marking": 'stroke="#7b3fa0" stroke-width="0.35" stroke-dasharray="4 2" fill="none"',
}

MARGIN = 20.0
GAP = 45.0
MAX_ROW = 1500.0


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


# --------------------------------------------------------------------------- #
# SVG
# --------------------------------------------------------------------------- #


def _polyline(points: list[tuple[float, float]], dx: float, dy: float, total_h: float) -> str:
    pts = " ".join(f"{x + dx:.3f},{total_h - (y + dy):.3f}" for x, y in points)
    return f'<polygon points="{pts}" />'


def write_svg(draft: Draft, path: Path) -> Path:
    place = layout(draft)
    total_h = place.height
    out: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{place.width:.1f}mm" '
        f'height="{place.height:.1f}mm" viewBox="0 0 {place.width:.1f} {place.height:.1f}">',
        f"<title>{draft.spec.name} - {draft.body.label}</title>",
        '<rect width="100%" height="100%" fill="#ffffff"/>',
    ]
    for panel in draft.panels:
        dx, dy = place.offsets[panel.name]
        out.append(f'<g id="{panel.name}">')
        out.append(f"<g {SVG_STYLE['cut']}>{_polyline(panel.cut_boundary(0.05), dx, dy, total_h)}</g>")
        out.append(f"<g {SVG_STYLE['stitch']}>{_polyline(panel.boundary(0.05), dx, dy, total_h)}</g>")
        for a, b in panel.notch_lines():
            out.append(
                f'<line {SVG_STYLE["notch"]} x1="{a[0] + dx:.3f}" y1="{total_h - (a[1] + dy):.3f}" '
                f'x2="{b[0] + dx:.3f}" y2="{total_h - (b[1] + dy):.3f}" />'
            )
        grain = panel.grain_line()
        if grain:
            (x0, y0), (x1, y1) = grain
            out.append(
                f'<line {SVG_STYLE["grain"]} x1="{x0 + dx:.3f}" y1="{total_h - (y0 + dy):.3f}" '
                f'x2="{x1 + dx:.3f}" y2="{total_h - (y1 + dy):.3f}" />'
            )
        for pts, _ in panel.markings:
            out.append(f"<g {SVG_STYLE['marking']}>{_polyline(pts, dx, dy, total_h)}</g>")
        lx, ly = panel.label_point()
        out.append(
            f'<text x="{lx + dx:.2f}" y="{total_h - (ly + dy):.2f}" font-family="Helvetica" '
            f'font-size="9" fill="#111" text-anchor="middle">{_xml(panel.label)}</text>'
        )
        out.append(
            f'<text x="{lx + dx:.2f}" y="{total_h - (ly + dy) + 11:.2f}" font-family="Helvetica" '
            f'font-size="7" fill="#444" text-anchor="middle">{panel.size} / {panel.cut_note()}</text>'
        )
        out.append("</g>")
    # calibration square
    cy = place.height - 20.0 - 50.0
    out.append(
        f'<rect x="20" y="{cy:.1f}" width="50" height="50" fill="none" '
        f'stroke="#000" stroke-width="0.4" stroke-dasharray="2 2"/>'
    )
    out.append(
        f'<text x="20" y="{cy + 60:.1f}" font-family="Helvetica" font-size="6">'
        f"50 mm calibration square - 1:1 at A4 tile print</text>"
    )
    out.append("</svg>")
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# --------------------------------------------------------------------------- #
# PNG preview
# --------------------------------------------------------------------------- #


def write_png(
    draft: Draft,
    path: Path,
    px_per_mm: float = 2.0,
    line_width: int = 2,
    font_px: int = 13,
) -> Path:
    """Raster preview. ``line_width`` is in source pixels, so a thumbnail that will be
    downscaled needs a fatter pen to keep the cut line visible."""
    place = layout(draft)
    w = int(place.width * px_per_mm) + 1
    h = int(place.height * px_per_mm) + 1
    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", font_px)
    except OSError:  # pragma: no cover - font availability
        font = ImageFont.load_default()

    def tx(p, dx, dy):
        return ((p[0] + dx) * px_per_mm, (place.height - (p[1] + dy)) * px_per_mm)

    for panel in draft.panels:
        dx, dy = place.offsets[panel.name]
        cut = [tx(p, dx, dy) for p in panel.cut_boundary(0.05)]
        draw.polygon(cut, fill=(252, 246, 246))
        draw.line(cut + [cut[0]], fill=(192, 32, 32), width=line_width)
        stitch = [tx(p, dx, dy) for p in panel.boundary(0.05)]
        draw.line(stitch + [stitch[0]], fill=(31, 95, 191), width=line_width)
        for a, b in panel.notch_lines():
            draw.line([tx(a, dx, dy), tx(b, dx, dy)], fill=(0, 0, 0), width=line_width)
        grain = panel.grain_line()
        if grain:
            draw.line([tx(grain[0], dx, dy), tx(grain[1], dx, dy)], fill=(26, 127, 55), width=line_width)
        for pts, _ in panel.markings:
            draw.line([tx(p, dx, dy) for p in pts], fill=(123, 63, 160), width=1)
        lx, ly = panel.label_point()
        px, py = tx((lx, ly), dx, dy)
        text = panel.label
        tw = draw.textlength(text, font=font)
        draw.text((px - tw / 2, py), text, fill=(17, 17, 17), font=font)
        sub = f"{panel.size} / {panel.cut_note()}"
        sw = draw.textlength(sub, font=font)
        draw.text((px - sw / 2, py + font_px + 2), sub, fill=(68, 68, 68), font=font)
    img.save(path)
    return path


# --------------------------------------------------------------------------- #
# DXF (R12 / AC1009)
# --------------------------------------------------------------------------- #


def _ascii(text: str) -> str:
    """R12 has no Unicode; keep labels inside the ASCII code page."""
    return text.encode("ascii", "replace").decode("ascii")


def write_dxf(draft: Draft, path: Path) -> Path:
    doc = ezdxf.new("R12", setup=False)
    # R12 has no reliable units header: AAMA DXF is millimetres by convention, which
    # is exactly why every length in this codebase is a millimetre. Drop the variable
    # rather than write a header value the format cannot carry.
    try:
        del doc.header["$INSUNITS"]
    except (KeyError, ValueError):
        pass
    for name, colour in (
        (LAYERS["stitch"], 5),
        (LAYERS["cut"], 1),
        (LAYERS["notch"], 7),
        (LAYERS["grain"], 3),
        (LAYERS["text"], 2),
        (LAYERS["marking"], 6),
    ):
        doc.layers.add(name, color=colour)

    place = layout(draft)
    msp = doc.modelspace()
    for panel in draft.panels:
        block_name = _ascii(f"{panel.label}_{panel.size}").replace(" ", "_")[:31].upper()
        blk = doc.blocks.new(name=block_name)
        blk.add_polyline2d(panel.boundary(0.02), dxfattribs={"layer": LAYERS["stitch"]}, close=True)
        blk.add_polyline2d(panel.cut_boundary(0.02), dxfattribs={"layer": LAYERS["cut"]}, close=True)
        for a, b in panel.notch_lines():
            blk.add_line(a, b, dxfattribs={"layer": LAYERS["notch"]})
        grain = panel.grain_line()
        if grain:
            blk.add_line(grain[0], grain[1], dxfattribs={"layer": LAYERS["grain"]})
            gx, gy = grain[0]
            blk.add_text("GRAIN", height=6.0, dxfattribs={"layer": LAYERS["grain"]}).set_placement(
                (gx + 3, gy + 3)
            )
        for pts, _ in panel.markings:
            blk.add_polyline2d(pts, dxfattribs={"layer": LAYERS["marking"]})
        lx, ly = panel.label_point()
        blk.add_text(_ascii(panel.label), height=8.0, dxfattribs={"layer": LAYERS["text"]}).set_placement(
            (lx - 12, ly - 4)
        )
        blk.add_text(
            _ascii(f"SIZE {panel.size}  {panel.cut_note()}"), height=5.0, dxfattribs={"layer": LAYERS["text"]}
        ).set_placement((lx - 12, ly - 12))
        dx, dy = place.offsets[panel.name]
        msp.add_blockref(block_name, insert=(dx, dy))

    doc.saveas(path)
    return path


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


# --------------------------------------------------------------------------- #
# measurement chart
# --------------------------------------------------------------------------- #


def measurements(draft: Draft, report) -> dict:
    panels = []
    for p in draft.panels:
        panels.append(
            {
                "name": p.name,
                "label": p.label,
                "cut": p.cut_note(),
                "area_mm2": round(p.area(), 1),
                "cut_area_mm2": round(p.cut_polygon().area, 1),
                "edges": {k: round(v, 2) for k, v in p.lengths().items()},
            }
        )
    return {
        "spec_id": draft.spec.id,
        "garment": draft.spec.name,
        "avatar": draft.body.label,
        "body_mm": draft.body.as_dict(),
        "ease_mm": {
            "bust": round(draft.ease.bust, 2),
            "waist": round(draft.ease.waist, 2),
            "hip": round(draft.ease.hip, 2),
            "cap": round(draft.ease.cap, 2),
        },
        "finished_mm": {k: round(v, 2) for k, v in draft.measures.items()},
        "panels": panels,
        "seam_qa": report.to_dict(),
    }


def write_chart_csv(chart: dict, path: Path) -> Path:
    rows = [("body", "bust_chest", chart["body_mm"]["bust_chest"])]
    rows += [("body", k, v) for k, v in chart["body_mm"].items() if isinstance(v, (int, float))]
    rows += [("finished", k, v) for k, v in chart["finished_mm"].items()]
    rows += [("seam", s["label"], s["net_mm"]) for s in chart["seam_qa"]["seams"]]
    with path.open("w", encoding="utf-8") as fh:
        fh.write("category,measure,value\n")
        for cat, name, value in rows:
            fh.write(f"{cat},{name},{value}\n")
    return path


__all__ = [
    "LAYERS",
    "layout",
    "write_svg",
    "write_png",
    "write_dxf",
    "write_pdf",
    "write_chart_csv",
    "measurements",
    "tiles",
    "Placement",
]


def panel_outline(panel: Panel, tol: float = 0.02) -> list[tuple[float, float]]:  # pragma: no cover
    return panel.cut_boundary(tol)
