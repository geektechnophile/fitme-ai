"""Reusable blueprint furniture shared by every garment sheet."""

import os

from .core import (INK, MUTED, LIGHT, NOTCH, GRAIN, FOLD, SA, STITCH, DIM,
                   MONO, FONT, write_dxf)
from .sheet import Panel


# --------------------------------------------------------------------------
def brand_header(sheet, title, subtitle, sheet_no="01 / 01", right=None,
                 brand="FITME AI", tagline="2D PATTERN CAD  ·  VECTOR DRAFT"):
    sheet.text(46, 58, brand, 16, weight=700, spacing=4.6, family=MONO)
    sheet.text(46, 80, tagline, 8.2, fill=MUTED, spacing=2.2, family=MONO,
               weight=700)
    sheet.line((212, 38), (212, 96), LIGHT, 0.7)
    sheet.text(232, 66, title, 24, weight=700, spacing=2.4)
    sheet.text(232, 90, subtitle, 8.4, fill=MUTED, spacing=1.2, family=MONO,
               weight=700)
    sheet.text(sheet.w - 46, 54, f"SHEET {sheet_no}", 10, anchor="end",
               weight=700, spacing=1.6, family=MONO)
    right = right or ["SCALE 1:1  ·  UNIT MM  ·  REV A  ·  2026-12-28",
                      "DRAFTED TO CLO 3D CAD STANDARD"]
    for i, line_ in enumerate(right):
        sheet.text(sheet.w - 46, 70 + i * 14, line_, 8.2, anchor="end",
                   fill=MUTED, family=MONO, spacing=0.8)
    sheet.line((26, 106), (sheet.w - 26, 106), INK, 0.8)


def title_block(sheet, cells, note, y0=None):
    y0 = y0 or sheet.h - 120
    sheet.line((26, y0), (sheet.w - 26, y0), INK, 0.8)
    cw = (sheet.w - 52) / len(cells)
    for i, (k, v) in enumerate(cells):
        x = 26 + i * cw
        if i:
            sheet.line((x, y0 + 6), (x, sheet.h - 30), LIGHT, 0.5)
        sheet.text(x + 10, y0 + 20, k, 7.0, fill=MUTED, family=MONO,
                   spacing=1.2, weight=700)
        sheet.text(x + 10, y0 + 37, v, 8.6, family=MONO, weight=700,
                   spacing=0.5)
    sheet.text(36, y0 + 54, note, 6.8, fill=MUTED, family=MONO, spacing=0.5)


# --------------------------------------------------------------------------
LEGEND_ROWS = [
    ("cut", "CUT LINE — EXACT", "SOLID 1.15"),
    ("sa", "SEAM ALLOWANCE", "1.0 CM"),
    ("grain", "STRAIGHT OF GRAIN", "WARP"),
    ("fold", "FOLD / PLACE ON FOLD", "CUT 1"),
    ("notch", "NOTCH — MATCH PAIRS", "RED"),
    ("stitch", "STITCH / TOPSTITCH", "301"),
    ("topstitch", "SEAM + TOPSTITCH", "0.2 / 0.6"),
    ("button", "BUTTON / BUTTONHOLE", "18L / 12"),
    ("dim", "DIMENSION LINE", "CM"),
]


def legend_panel(sheet, x, y, w, h, rows=None, title="LEGEND  ·  LINE CONVENTIONS",
                 scale_bar=True):
    p = Panel(sheet, x, y, w, h, title)
    rows = rows or LEGEND_ROWS
    for i, (k, label, extra) in enumerate(rows):
        sheet.legend_row(p, 18 + i * 24, k, label, extra)
    if scale_bar:
        sheet.scale_bar(x + 16, y + h - 34, blocks=4, unit=50)
    return p


def schedule_panel(sheet, x, y, w, h, pairs, title="SEAM SCHEDULE  ·  MATCH & EASE"):
    p = Panel(sheet, x, y, w, h, title)
    step = min(27, (h - 40) / max(1, len(pairs)))
    for i, (code, a, b, notch) in enumerate(pairs):
        yy = 30 + i * step
        p.text(0, yy, code, 9.0, weight=700, fill=NOTCH)
        p.text(50, yy, a, 7.4, fill=INK)
        p.text(50, yy + 10, "→ " + b, 7.4, fill=MUTED)
        p.text(w - 108, yy, notch, 7.0, fill=MUTED, anchor="end")
        p.rule(yy + 16, 0.4)
    return p


def spec_panel(sheet, x, y, w, h, specs, title="MEASUREMENT SUMMARY", cols=2):
    p = Panel(sheet, x, y, w, h, title)
    colw = (w - 2 * p.pad) / cols - 24
    rows = (len(specs) + cols - 1) // cols
    step = min(23, (h - 48) / max(1, rows))
    for i, (k, v) in enumerate(specs):
        col, row = i % cols, i // cols
        xx, yy = col * (colw + 42), 28 + row * step
        p.text(xx, yy, k, 7.4, fill=MUTED)
        p.text(xx + colw, yy, v, 7.8, weight=700, anchor="end")
    return p


def notes_panel(sheet, x, y, w, h, notes, title="NOTES  ·  CONSTRUCTION"):
    p = Panel(sheet, x, y, w, h, title)
    step = min(13.4, (h - 40) / max(1, len(notes)))
    for i, t in enumerate(notes):
        p.text(0, 20 + i * step, t, 6.9,
               fill=INK if not t.startswith("     ") else MUTED)
    return p


# --------------------------------------------------------------------------
def emit(sheet, out_dir, stem, title, pieces, meta=None):
    import json
    import time

    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, stem + ".svg")
    with open(svg_path, "w") as fh:
        fh.write(sheet.svg(title))
    dxf_path = os.path.join(out_dir, stem + ".dxf")
    write_dxf(dxf_path, pieces)
    print("wrote", svg_path)
    print("wrote", dxf_path)

    # sidecar metadata consumed by the viewer UI / build manifest
    record = {
        "stem": stem,
        "title": title,
        "file": stem + ".svg",
        "dxf": stem + ".dxf",
        "width_mm": round(sheet.w, 1),
        "height_mm": round(sheet.h, 1),
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pieces": [{
            "name": pc.name,
            "spec": pc.spec,
            "material": pc.material,
            "seam_allowance_mm": pc.sa,
            "bbox": [round(pc.bbox()[0] + pc.ox, 1), round(pc.bbox()[1] + pc.oy, 1),
                     round(pc.bbox()[2] - pc.bbox()[0], 1),
                     round(pc.bbox()[3] - pc.bbox()[1], 1)],
        } for pc in pieces],
    }
    if meta:
        record.update(meta)
    with open(os.path.join(out_dir, stem + ".meta.json"), "w") as fh:
        json.dump(record, fh, indent=2)
    return svg_path, dxf_path
