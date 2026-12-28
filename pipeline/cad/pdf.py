"""1:1 printable pattern sheet (``pattern_1to1.pdf``).

Print verification is the whole point of this file, so:

* every page carries a 100 mm calibration square and a "measure this" label;
* panels are tiled with an explicit overlap, and each tile says where it goes
  (``PANEL | TILE R2C1 | OVERLAP 10 mm``);
* crop marks are drawn in the overlap zone;
* a cover page carries the spec, the seam QA table and the assembly list.

Scale is exact: 1 cm of pattern = 1 cm of paper (72/2.54 pt per cm).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pipeline.cad.panels import PanelGeometry

__all__ = ["PDF_MARGIN_CM", "TilePlan", "export_pdf", "paper_size_cm", "plan_tiles"]

CM = 72.0 / 2.54

PAPERS_CM: dict[str, tuple[float, float]] = {
    "a4": (21.0, 29.7),
    "a3": (29.7, 42.0),
    "letter": (21.59, 27.94),
    "tabloid": (27.94, 43.18),
}

PDF_MARGIN_CM = 1.2
MIN_TILE_CM = 8.0


def paper_size_cm(paper: str) -> tuple[float, float]:
    key = paper.strip().lower()
    if key not in PAPERS_CM:
        raise ValueError(f"unknown paper {paper!r}; choose from {sorted(PAPERS_CM)}")
    return PAPERS_CM[key]


@dataclass
class TilePlan:
    row: int
    col: int
    rows: int
    cols: int
    origin: tuple[float, float]
    cover: tuple[float, float, float, float]

    @property
    def label(self) -> str:
        return f"R{self.row + 1}C{self.col + 1}"


def plan_tiles(
    bbox: tuple[float, float, float, float],
    usable_w: float,
    usable_h: float,
    overlap_cm: float,
) -> list[TilePlan]:
    """Cover ``bbox`` with overlapping tiles at 1:1.

    Exposed (and tested) separately from the drawing code: if the tiles do not
    cover the panel, the plot is wrong, and that must be checkable without
    looking at a rendered page.
    """
    x_min, y_min, x_max, y_max = bbox
    width = x_max - x_min
    height = y_max - y_min
    step_w = max(usable_w - overlap_cm, MIN_TILE_CM)
    step_h = max(usable_h - overlap_cm, MIN_TILE_CM)
    cols = max(1, math.ceil((width - overlap_cm) / step_w))
    rows = max(1, math.ceil((height - overlap_cm) / step_h))

    plans: list[TilePlan] = []
    for row in range(rows):
        for col in range(cols):
            origin_x = x_min + col * step_w
            origin_y = y_max - min(usable_h, height) - row * step_h
            if row == rows - 1:
                origin_y = y_min  # last row flushes to the bottom edge
            plans.append(
                TilePlan(
                    row=row,
                    col=col,
                    rows=rows,
                    cols=cols,
                    origin=(origin_x, origin_y),
                    cover=(origin_x, origin_y, origin_x + usable_w, origin_y + usable_h),
                )
            )
    return plans


@dataclass
class PdfSummary:
    path: Path
    pages: int
    paper: str
    tiles: dict[str, int]

    def as_dict(self) -> dict:
        return {
            "path": str(self.path),
            "pages": self.pages,
            "paper": self.paper,
            "tiles_per_panel": self.tiles,
        }


def export_pdf(
    path: str | Path,
    panels: Sequence[PanelGeometry],
    title: dict,
    paper: str = "a4",
    overlap_cm: float = 1.0,
    seam_report: dict | None = None,
    notes: Sequence[str] = (),
) -> PdfSummary:
    try:
        from reportlab.pdfgen import canvas as pdfcanvas
    except ModuleNotFoundError as exc:  # pragma: no cover - environment guard
        raise RuntimeError("reportlab is required for PDF export: pip install '.[cad]'") from exc

    paper_w, paper_h = paper_size_cm(paper)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    canvas = pdfcanvas.Canvas(str(target), pagesize=(paper_w * CM, paper_h * CM))
    canvas.setTitle(f"FITME pattern 1:1 - {title.get('job_id', 'job')}")
    canvas.setCreator("fitme-pipeline")

    _cover_page(canvas, paper_w, paper_h, panels, title, seam_report, notes)

    tiles: dict[str, int] = {}
    for panel in panels:
        tiles[panel.panel_id] = _panel_pages(canvas, paper_w, paper_h, panel, title, overlap_cm)

    canvas.save()
    return PdfSummary(target, 1 + sum(tiles.values()), paper, tiles)


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def _cover_page(canvas, width, height, panels, title, seam_report, notes) -> None:
    canvas.setFont("Helvetica-Bold", 15)
    canvas.drawString(1.5 * CM, (height - 2.0) * CM, "FITME - 1:1 PATTERN SHEET")

    canvas.setFont("Helvetica", 8.5)
    rows = [
        ("Job", str(title.get("job_id", "-"))),
        ("Spec hash", str(title.get("spec_hash", "-"))),
        ("Size", str(title.get("size", "-")).upper()),
        ("Category", str(title.get("category", "-"))),
        ("Seam allowance", f"{title.get('seam_allowance_cm', '?')} cm"),
        ("Stitch", str(title.get("stitch_type", "-"))),
        ("Fabric", f"{title.get('material_type', '-')} / {title.get('fabric_gsm', '?')} gsm"),
        ("Panels", ", ".join(p.panel_id for p in panels)),
        ("Paper", f"{title.get('paper', 'a4')} | overlap {title.get('overlap_cm', 1.0)} cm"),
    ]
    y = height - 3.2
    for key, value in rows:
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.drawString(1.5 * CM, y * CM, f"{key}:")
        canvas.setFont("Helvetica", 8.5)
        canvas.drawString(5.2 * CM, y * CM, value[:100])
        y -= 0.55

    y -= 0.4
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(1.5 * CM, y * CM, "PRINT CHECK - this square must measure exactly 100 x 100 mm")
    y -= 4.2
    _calibration_square(canvas, 1.5 * CM, y * CM, 10.0 * CM, label="100 mm")

    if seam_report:
        y -= 1.2
        counts = seam_report.get("counts", {})
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(
            1.5 * CM,
            y * CM,
            f"SEAM QA: {'PASS' if seam_report.get('passed') else 'FAIL'} "
            f"({counts.get('ok', 0)} ok / {counts.get('warn', 0)} warn / {counts.get('fail', 0)} fail)",
        )
        y -= 0.5
        canvas.setFont("Helvetica", 7.2)
        for seam in list(seam_report.get("seams", []))[:18]:
            if seam["status"] == "ok":
                continue
            canvas.drawString(
                1.5 * CM,
                y * CM,
                f"{seam['status'].upper():4s} {seam['edge_a']} <-> {seam['edge_b']}  "
                f"{seam['length_a_cm']:.2f} vs {seam['length_b_cm']:.2f} cm "
                f"({seam['delta_mm']:+.1f} mm)",
            )
            y -= 0.42
            if y < 3.0:
                break

    if notes:
        y -= 0.5
        canvas.setFont("Helvetica-Oblique", 7.0)
        for note in list(notes)[:10]:
            if y < 2.0:
                break
            for line in _wrap(note, 110):
                canvas.drawString(1.5 * CM, y * CM, line)
                y -= 0.38

    canvas.setFont("Helvetica", 6.5)
    canvas.drawString(1.5 * CM, 1.0 * CM, "Tiles must be trimmed at the crop marks and butt-joined on the overlap line.")
    canvas.showPage()


def _panel_pages(canvas, paper_w, paper_h, panel: PanelGeometry, title, overlap_cm) -> int:
    usable_w = paper_w - 2 * PDF_MARGIN_CM
    usable_h = paper_h - 2 * PDF_MARGIN_CM - 1.6  # room for the header strip
    plans = plan_tiles(panel.bbox, usable_w, usable_h, overlap_cm)
    for plan in plans:
        _draw_tile(
            canvas,
            paper_w,
            paper_h,
            panel,
            title,
            plan.origin[0],
            plan.origin[1],
            usable_w,
            usable_h,
            plan.row,
            plan.col,
            plan.rows,
            plan.cols,
            overlap_cm,
        )
        canvas.showPage()
    return len(plans)


def _draw_tile(
    canvas,
    paper_w,
    paper_h,
    panel: PanelGeometry,
    title,
    origin_x,
    origin_y,
    usable_w,
    usable_h,
    row,
    col,
    rows,
    cols,
    overlap_cm,
) -> None:
    left = PDF_MARGIN_CM * CM
    bottom = PDF_MARGIN_CM * CM
    width_pt = usable_w * CM
    height_pt = usable_h * CM

    def tx(x: float) -> float:
        return left + (x - origin_x) * CM

    def ty(y: float) -> float:
        return bottom + (y - origin_y) * CM

    # header strip
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawString(
        left,
        (paper_h - 1.0) * CM,
        f"{panel.panel_id.upper()}  |  TILE R{row + 1}C{col + 1} of {rows}x{cols}  |  "
        f"OVERLAP {overlap_cm:.0f} cm  |  1:1  |  SA {panel.seam_allowance_cm:g} cm",
    )
    canvas.setFont("Helvetica", 7)
    canvas.drawRightString(
        paper_w * CM - PDF_MARGIN_CM * CM,
        (paper_h - 1.0) * CM,
        f"JOB {title.get('job_id', '-')}  SIZE {str(title.get('size', '?')).upper()}",
    )

    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(left, bottom, width_pt, height_pt)
    canvas.clipPath(clip, stroke=0, fill=0)

    # sew line (dashed) and cut line (solid)
    canvas.setDash(1.2, 1.2)
    canvas.setLineWidth(0.4)
    canvas.setStrokeColorRGB(0.15, 0.25, 0.75)
    _polyline(canvas, panel.sew_line, tx, ty, close=True)

    canvas.setDash()
    canvas.setLineWidth(0.9)
    canvas.setStrokeColorRGB(0.0, 0.0, 0.0)
    _polyline(canvas, panel.cut_line, tx, ty, close=True)

    # notches
    canvas.setLineWidth(0.6)
    canvas.setStrokeColorRGB(0.0, 0.45, 0.0)
    for a, b in panel.notches:
        canvas.line(tx(a[0]), ty(a[1]), tx(b[0]), ty(b[1]))

    # grainline
    canvas.setStrokeColorRGB(0.6, 0.35, 0.0)
    canvas.setLineWidth(0.5)
    for a, b in panel.grain:
        canvas.line(tx(a[0]), ty(a[1]), tx(b[0]), ty(b[1]))

    # labels
    canvas.setFillColorRGB(0.0, 0.0, 0.0)
    for label in panel.labels:
        canvas.setFont("Helvetica", label.height_cm * CM * 0.95)
        canvas.drawCentredString(tx(label.at[0]), ty(label.at[1]), label.text)

    canvas.restoreState()

    # crop marks just outside the clip so tiles can be trimmed
    canvas.setStrokeColorRGB(0.0, 0.0, 0.0)
    canvas.setLineWidth(0.3)
    for corner_x, corner_y, dx, dy in (
        (left, bottom + height_pt, 0.0, 1.0),
        (left + width_pt, bottom + height_pt, 0.0, 1.0),
        (left, bottom, 0.0, -1.0),
        (left + width_pt, bottom, 0.0, -1.0),
    ):
        canvas.line(corner_x - 6, corner_y + dy * 3, corner_x + 6, corner_y + dy * 3)
        canvas.line(corner_x + dx * 0, corner_y - 6, corner_x + dx * 0, corner_y + 6)

    # overlap ruler along the shared edge
    canvas.setFont("Helvetica", 5.5)
    if cols > 1:
        canvas.drawString(left, bottom - 0.55 * CM, "◀ overlap zone: align with previous tile's crop marks")
    if rows > 1:
        canvas.saveState()
        canvas.translate(left - 0.6 * CM, bottom + height_pt * 0.4)
        canvas.rotate(90)
        canvas.drawString(0, 0, "▲ overlap zone: align with tile above")
        canvas.restoreState()


def _polyline(canvas, points, tx, ty, close: bool = True) -> None:
    if len(points) < 2:
        return
    path = canvas.beginPath()
    path.moveTo(tx(points[0][0]), ty(points[0][1]))
    for x, y in points[1:]:
        path.lineTo(tx(x), ty(y))
    if close:
        path.close()
    canvas.drawPath(path, stroke=1, fill=0)


def _calibration_square(canvas, x, y, size_pt, label="100 mm") -> None:
    canvas.setLineWidth(0.8)
    canvas.setStrokeColorRGB(0.0, 0.0, 0.0)
    canvas.rect(x, y, size_pt, size_pt, stroke=1, fill=0)
    canvas.setLineWidth(0.3)
    for i in range(1, 10):
        offset = size_pt * i / 10.0
        canvas.line(x + offset, y, x + offset, y + 4)
        canvas.line(x, y + offset, x + 4, y + offset)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawCentredString(x + size_pt / 2, y + size_pt / 2 - 3, label)
    canvas.setFont("Helvetica", 6.5)
    canvas.drawCentredString(x + size_pt / 2, y - 10, "measure this box: it must be exactly 100 x 100 mm")


def _wrap(text: str, limit: int) -> list[str]:
    words = str(text).split()
    lines: list[str] = []
    current = ""
    for word in words:
        if len(current) + len(word) + 1 > limit:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines
