"""AAMA/ASTM DXF R12, millimetres, one block per piece, layer numbers from the table."""

from __future__ import annotations

import logging
from pathlib import Path

import ezdxf

from ..drafter.blocks import Draft
from .layout import layout
from .style import LAYERS, ascii_text


class _DropInsUnits(logging.Filter):
    """R12 cannot carry $INSUNITS; millimetres are the AAMA convention, so the
    warning ezdxf emits while building an R12 document is noise."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "INSUNITS" not in record.getMessage()


logging.getLogger("ezdxf").addFilter(_DropInsUnits())


# --------------------------------------------------------------------------- #
# DXF (R12 / AC1009)
# --------------------------------------------------------------------------- #


_ascii = ascii_text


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
