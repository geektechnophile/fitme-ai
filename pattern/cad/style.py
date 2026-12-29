"""Drawing conventions: one place for layer numbers, pens and sheet metrics.

The AAMA/ASTM layer table is the thing a vendor profile will disagree with you about,
so it lives alone, with a comment saying so.
"""

from __future__ import annotations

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

#: raster pens, matching the SVG colours above
CUT_RGB = (192, 32, 32)
STITCH_RGB = (31, 95, 191)
GRAIN_RGB = (26, 127, 55)
MARK_RGB = (123, 63, 160)
INK_RGB = (17, 17, 17)
SUB_INK_RGB = (68, 68, 68)
CUT_FILL_RGB = (252, 246, 246)


def ascii_text(text: str) -> str:
    """R12 and Helvetica have no Unicode: keep labels inside the ASCII code page."""
    return text.encode("ascii", "replace").decode("ascii")


MARGIN = 20.0
GAP = 45.0
MAX_ROW = 1500.0

__all__ = [
    "CUT_FILL_RGB",
    "CUT_RGB",
    "GAP",
    "GRAIN_RGB",
    "INK_RGB",
    "LAYERS",
    "MARGIN",
    "MARK_RGB",
    "MAX_ROW",
    "STITCH_RGB",
    "SUB_INK_RGB",
    "SVG_STYLE",
    "ascii_text",
]
