"""Component 3 - the CAD exporter: ezdxf + shapely.

Its one job: take the drafter's **net** panels and make them cuttable and shippable -
seam allowances, notches, grainlines, labels - then write AAMA/ASTM DXF R12, a tiled
1:1 PDF with a calibration square, an SVG and a PNG of the same geometry.

It reads ``panels.json`` (+ ``spec.json``) and nothing else: no drafting, no model, no
QA of seams. That is why ``fitme cad`` can re-export last week's job exactly.

    allowances  cut line, notches, grainline, label placement
    checks      cut polygon validity, allowance width, stitch containment
    layout      shelf-pack the pieces onto one sheet
    svg png dxf pdf chart   the writers, one format per module
"""

from __future__ import annotations

from . import allowances, checks
from .chart import measurements, panel_outline, write_chart_csv
from .checks import verify_draft, verify_panel, write_cut_report
from .dxf import write_dxf
from .layout import Placement, layout
from .pdf import OVERLAP, PAGE_H, PAGE_W, PDF_MARGIN, Tile, tiles, write_pdf
from .png import write_png
from .style import LAYERS, SVG_STYLE
from .svg import write_svg

__all__ = [
    "LAYERS",
    "OVERLAP",
    "PAGE_H",
    "PAGE_W",
    "PDF_MARGIN",
    "SVG_STYLE",
    "Placement",
    "Tile",
    "allowances",
    "checks",
    "layout",
    "measurements",
    "panel_outline",
    "tiles",
    "verify_draft",
    "verify_panel",
    "write_chart_csv",
    "write_cut_report",
    "write_dxf",
    "write_pdf",
    "write_png",
    "write_svg",
]
