"""PNG raster of the same sheet, so a thumbnail cannot disagree with the DXF."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..drafter.blocks import Draft
from .layout import layout
from .style import (
    CUT_FILL_RGB,
    CUT_RGB,
    GRAIN_RGB,
    INK_RGB,
    MARK_RGB,
    STITCH_RGB,
    SUB_INK_RGB,
)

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
        draw.polygon(cut, fill=CUT_FILL_RGB)
        draw.line(cut + [cut[0]], fill=CUT_RGB, width=line_width)
        stitch = [tx(p, dx, dy) for p in panel.boundary(0.05)]
        draw.line(stitch + [stitch[0]], fill=STITCH_RGB, width=line_width)
        for a, b in panel.notch_lines():
            draw.line([tx(a, dx, dy), tx(b, dx, dy)], fill=(0, 0, 0), width=line_width)
        grain = panel.grain_line()
        if grain:
            draw.line([tx(grain[0], dx, dy), tx(grain[1], dx, dy)], fill=GRAIN_RGB, width=line_width)
        for pts, _ in panel.markings:
            draw.line([tx(p, dx, dy) for p in pts], fill=MARK_RGB, width=1)
        lx, ly = panel.label_point()
        px, py = tx((lx, ly), dx, dy)
        text = panel.label
        tw = draw.textlength(text, font=font)
        draw.text((px - tw / 2, py), text, fill=INK_RGB, font=font)
        sub = f"{panel.size} / {panel.cut_note()}"
        sw = draw.textlength(sub, font=font)
        draw.text((px - sw / 2, py + font_px + 2), sub, fill=SUB_INK_RGB, font=font)
    img.save(path)
    return path
