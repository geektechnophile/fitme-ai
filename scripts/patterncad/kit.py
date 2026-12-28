"""Reusable blueprint furniture shared by every garment sheet."""

import os

from .core import (INK, MUTED, LIGHT, NOTCH, GRAIN, FOLD, SA, STITCH, DIM,
                   MONO, FONT, f, write_dxf)
from .sheet import Panel


# --------------------------------------------------------------------------
def brand_header(sheet, title, subtitle, sheet_no="01 / 01", right=None,
                 brand="FITME AI", tagline="2D PATTERN CAD  ·  VECTOR DRAFT"):
    sheet.text(46, 56, brand, 15, weight=700, spacing=4.2, family=MONO)
    sheet.text(46, 82, tagline, 7.6, fill=MUTED, spacing=2.0, family=MONO,
               weight=700)
    sheet.line((232, 34), (232, 100), LIGHT, 0.7)
    sheet.text(252, 68, title, 20, weight=700, spacing=2.0)
    sheet.text(252, 94, subtitle, 8.0, fill=MUTED, spacing=1.0, family=MONO,
               weight=700)
    sheet.text(sheet.w - 46, 52, f"SHEET {sheet_no}", 9.2, anchor="end",
               weight=700, spacing=1.4, family=MONO)
    right = right or ["SCALE 1:1  ·  UNIT MM  ·  REV A  ·  2026-12-28",
                      "DRAFTED TO CLO 3D CAD STANDARD"]
    for i, line_ in enumerate(right):
        sheet.text(sheet.w - 46, 74 + i * 19, line_, 7.8, anchor="end",
                   fill=MUTED, family=MONO, spacing=0.6)
    sheet.line((26, 112), (sheet.w - 26, 112), INK, 0.8)


def title_block(sheet, cells, note, y0=None):
    y0 = y0 or sheet.h - 132
    sheet.line((26, y0), (sheet.w - 26, y0), INK, 0.8)
    cw = (sheet.w - 52) / len(cells)
    for i, (k, v) in enumerate(cells):
        x = 26 + i * cw
        if i:
            sheet.line((x, y0 + 8), (x, sheet.h - 26), LIGHT, 0.5)
        sheet.text(x + 11, y0 + 26, k, 6.8, fill=MUTED, family=MONO,
                   spacing=1.1, weight=700)
        sheet.text(x + 11, y0 + 50, v, 8.6, family=MONO, weight=700,
                   spacing=0.4)
    sheet.text(38, y0 + 78, note, 6.6, fill=MUTED, family=MONO, spacing=0.4)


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
    step = min(34.0, max(14.0, (h - 26 - 40) / max(1, len(rows))))
    for i, (k, label, extra) in enumerate(rows):
        sheet.legend_row(p, 16 + i * step, k, label, extra)
    if scale_bar:
        sheet.scale_bar(x + 16, y + h - 30, blocks=4, unit=50)
    return p


def schedule_panel(sheet, x, y, w, h, pairs, title="SEAM SCHEDULE  ·  MATCH & EASE"):
    p = Panel(sheet, x, y, w, h, title)
    step = min(40.0, max(16.0, (h - 26 - 30) / max(1, len(pairs))))
    for i, (code, a, b, notch) in enumerate(pairs):
        yy = 34 + i * step
        p.text(0, yy, code, 8.6, weight=700, fill=NOTCH)
        p.text(58, yy, a, 7.2, fill=INK)
        p.text(58, yy + 13, "→ " + b, 7.2, fill=MUTED)
        p.text(w - 84, yy, notch, 6.6, fill=MUTED, anchor="end")
        p.rule(yy + 20, 0.4)
    return p


def spec_panel(sheet, x, y, w, h, specs, title="MEASUREMENT SUMMARY", cols=2):
    p = Panel(sheet, x, y, w, h, title)
    colw = (w - 2 * p.pad) / cols - 26
    rows = (len(specs) + cols - 1) // cols
    step = min(31, max(13.0, (h - 26 - 30) / max(1, rows)))
    for i, (k, v) in enumerate(specs):
        col, row = i % cols, i // cols
        xx, yy = col * (colw + 46), 34 + row * step
        p.text(xx, yy, k, 7.0, fill=MUTED)
        p.text(xx + colw, yy, v, 7.4, weight=700, anchor="end")
    return p


def notes_panel(sheet, x, y, w, h, notes, title="NOTES  ·  CONSTRUCTION"):
    p = Panel(sheet, x, y, w, h, title)
    step = min(19.0, max(10.5, (h - 26 - 30) / max(1, len(notes))))
    for i, t in enumerate(notes):
        p.text(0, 20 + i * step, t, 6.6,
               fill=INK if not t.startswith("     ") else MUTED)
    return p


def table_panel(sheet, x, y, w, h, cols, rows, title="CUT LIST", note="",
                row_h=28.0):
    """A real table: column headers, zebra rows, monospace columns.

    *cols* = [(header, width, align)] — widths must sum to the inner width.
    """
    p = Panel(sheet, x, y, w, h, title)
    inner = w - 2 * p.pad
    total = sum(c[1] for c in cols) or 1
    widths = [c[1] * inner / total for c in cols]
    xs, acc = [], 0.0
    for cw in widths:
        xs.append(acc)
        acc += cw
    head_y = 40
    for (head, _cw, align), cw, cx in zip(cols, widths, xs):
        ax = cx + (cw - 4 if align == "end" else 0)
        p.text(ax, head_y, head, 6.6, fill=MUTED, weight=700,
               anchor=align, spacing=0.8)
    p.rule(head_y + 8, 0.6, INK)
    for r, row in enumerate(rows):
        ry = head_y + 16 + r * row_h
        if r % 2 == 0:
            sheet.parts.append(
                f'<rect x="{f(x + 1)}" y="{f(y + 26 + ry - 14)}" '
                f'width="{f(w - 2)}" height="{f(row_h - 2)}" fill="#fafbfc"/>')
        for (head, _cw, align), cw, cx, val in zip(cols, widths, xs, row):
            ax = cx + (cw - 4 if align == "end" else 0)
            p.text(ax, ry, str(val), 7.4, anchor=align, family=MONO,
                   fill=INK if r % 2 == 0 else INK)
    if note:
        p.text(0, head_y + 14 + len(rows) * row_h + 12, note, 6.4,
               fill=MUTED, family=MONO)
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
        "generated": time.strftime("%Y-%m-%d", time.gmtime()),
        "pieces": [{
            "name": pc.name,
            "spec": pc.spec,
            "material": pc.material,
            "seam_allowance_mm": pc.sa,
            "bbox": [round(pc.bbox()[0] + pc.ox, 1), round(pc.bbox()[1] + pc.oy, 1),
                     round(pc.bbox()[2] - pc.bbox()[0], 1),
                     round(pc.bbox()[3] - pc.bbox()[1], 1)],
        } for pc in pieces],
        "geometry": [pc.geometry() for pc in pieces],
    }
    if meta:
        record.update(meta)
    with open(os.path.join(out_dir, stem + ".meta.json"), "w") as fh:
        json.dump(record, fh, indent=2)
    return svg_path, dxf_path
