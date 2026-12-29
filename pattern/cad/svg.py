"""SVG sheet: stitch lines solid, cut lines dashed, notches, grainlines, labels."""

from __future__ import annotations

from pathlib import Path

from ..drafter.blocks import Draft
from .layout import layout
from .style import SVG_STYLE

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
