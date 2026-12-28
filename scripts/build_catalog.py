#!/usr/bin/env python3
"""Generate a pattern sheet for any garment in the catalog.

    python3 scripts/build_catalog.py --audience men --category outerwear \
        --garment "Oxford Shirt" --size M

Every garment (men / women / girls / boys × outerwear / innerwear) resolves to
a drafting block, so the viewer can create a sheet for any of them.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "patterns")
sys.path.insert(0, HERE)

from patterncad import catalog, garments, blocks, kit            # noqa: E402
from patterncad import manifest as manifest_mod                  # noqa: E402
from patterncad.core import INK, MUTED, LIGHT, MONO             # noqa: E402
from patterncad.sheet import Sheet                              # noqa: E402

COL_X = 1560                # right-hand information column
COL_W = 394
CONTENT_LEFT = 62
CONTENT_RIGHT = COL_X - 24   # last x a piece may occupy
CONTENT_TOP = 152
GAP_X = 74
GAP_Y = 86


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s or "sheet"


def pack(pieces):
    """Shelf-pack pieces into the content column -> (positions, total height)."""
    usable = CONTENT_RIGHT - CONTENT_LEFT
    order = sorted(pieces, key=lambda p: -(p.bbox()[3] - p.bbox()[1]))
    pos, x, y, row_h = {}, 0.0, 0.0, 0.0
    for pc in order:
        x0, y0, x1, y1 = pc.bbox()
        w, h = x1 - x0, y1 - y0
        if w > usable:                       # never overflow the column
            continue
        if x + w > usable and x > 0:
            x, y, row_h = 0.0, y + row_h + GAP_Y, 0.0
        pos[id(pc)] = (CONTENT_LEFT + x, CONTENT_TOP + y)
        x += w + GAP_X
        row_h = max(row_h, h)
    return pos, y + row_h


def place_all(pieces, pos):
    for pc in pieces:
        p = pos.get(id(pc))
        if p:
            pc.place(p[0], p[1])


def add_dims(sheet, pieces):
    """A couple of honest dimensions on the two biggest pieces."""
    big = sorted(pieces, key=lambda p: -((p.bbox()[2] - p.bbox()[0]) *
                                         (p.bbox()[3] - p.bbox()[1])))[:2]
    for i, pc in enumerate(big):
        x0, y0, x1, y1 = pc.bbox()
        ax, ay = pc.ox, pc.oy
        wmm, hmm = x1 - x0, y1 - y0
        sheet.dim_h(ax + x0, ax + x1, ay + y0 - 22,
                    f"{pc.name}  {wmm / 10:.1f} CM", y_ref=ay + y0, size=8.0)
        if i == 0:
            dx = ax + x0 - 26 if (ax + x0 - 26) > 48 else ax + x1 + 26
            sheet.dim_v(ay + y0, ay + y1, dx, f"{hmm / 10:.1f} CM",
                        x_ref=ax + x0 if dx < ax + x0 else ax + x1, size=8.0)


def right_column(sheet, spec, pieces):
    M = spec["body"]
    y = 124
    kit.legend_panel(sheet, COL_X, y, COL_W, 296)

    schedule = [
        ("A—A", "FRONT ARMHOLE", "SLEEVE CAP FRONT", "2 NOTCH"),
        ("B—B", "BACK ARMHOLE", "SLEEVE CAP BACK", "1 NOTCH"),
        ("C—C", "FRONT SHOULDER", "BACK SHOULDER", "1 NOTCH"),
        ("D—D", "FRONT SIDE SEAM", "BACK SIDE SEAM", "1 NOTCH"),
        ("F—F", "NECKLINE", "COLLAR / BAND", "CTR NOTCH"),
        ("H—H", "WAIST", "WAISTBAND", "CF + SIDE"),
        ("I—I", "INSEAM", "SELF MATCH", "1 NOTCH"),
    ]
    kit.schedule_panel(sheet, COL_X, y + 316, COL_W, 292, schedule)

    def cm(v):
        return f"{v / 10:.1f}"

    specs = [
        ("AUDIENCE", spec["audience"].title()),
        ("GARMENT", spec["garment"]),
        ("SIZE", str(spec["size"])),
        ("BLOCK", spec["family"].replace("_", " ").upper()),
        ("CHEST", cm(M["chest"])),
        ("WAIST", cm(M["waist"])),
        ("HIP", cm(M["hip"])),
        ("SHOULDER", cm(M["shoulder"])),
        ("BACK LEN", cm(M["back"])),
        ("SLEEVE", cm(M["sleeve"])),
        ("INSEAM", cm(M["inseam"])),
        ("PIECES", str(len(pieces))),
    ]
    kit.spec_panel(sheet, COL_X, y + 628, COL_W, 210, specs, cols=2,
                   title="MEASUREMENT SUMMARY  ·  BODY + BLOCK")

    notes = spec["notes"] + [
        f"FABRIC SUGGESTION: {spec['fabric'].upper()}.",
        f"CLOSURE: {spec['closure'].upper()}.",
    ][:10]
    notes_h = min(250, max(150, sheet.h - (y + 858) - 150))
    kit.notes_panel(sheet, COL_X, y + 858, COL_W, notes_h, notes)


def fabric_panel(sheet, spec, pieces, y):
    """Fill the leftover space with fabric / cutting data (only if it fits)."""
    limit = sheet.h - 150
    if y + 150 > limit:
        return
    area = 0.0
    for pc in pieces:
        x0, y0, x1, y1 = pc.bbox()
        area += max(0.0, (x1 - x0)) * max(0.0, (y1 - y0))
    metres = (area * 1.28) / 1500.0 / 1000.0
    h = min(170, limit - y)
    kit.spec_panel(sheet, CONTENT_LEFT, y, 720, h, [
        ("FABRIC", spec["fabric"].upper()[:34]),
        ("BOLT WIDTH", "1.50 M"),
        ("EST. LENGTH", f"{metres:.2f} M"),
        ("PIECES / CUTS", str(len(pieces))),
        ("BLOCK", spec["family"].replace("_", " ").upper()),
        ("CLOSURE", spec["closure"].upper()),
    ], cols=2, title="FABRIC & CUTTING  ·  LAY PLAN ESTIMATE")


def build_sheet(spec, pieces):
    pos, content_h = pack(pieces)
    height = max(1300, int(CONTENT_TOP + content_h + 250))
    sheet = Sheet(2000, height)
    sheet.background()
    sheet.grid()
    sheet.frame()
    sheet.ruler()
    kit.brand_header(
        sheet,
        f"{spec['garment']}  ·  {spec['audience'].title()}",
        f"{spec['category'].upper()}  ·  BLOCK {spec['family'].replace('_', ' ').upper()}"
        f"  ·  SIZE {spec['size']}  ·  {spec['fabric'].upper()}",
        sheet_no="CATALOG")

    place_all(pieces, pos)
    for pc in pieces:
        sheet.parts.append(pc.render())
    add_dims(sheet, pieces)
    right_column(sheet, spec, pieces)
    fabric_panel(sheet, spec, pieces, CONTENT_TOP + content_h + 56)

    kit.title_block(sheet, [
        ("GARMENT", spec["garment"].upper()),
        ("AUDIENCE", spec["audience"].upper()),
        ("CATEGORY", spec["category"].upper()),
        ("SIZE", str(spec["size"])),
        ("BLOCK", spec["family"].replace("_", " ").upper()),
        ("PIECES", str(len(pieces))),
    ], "PROPRIETARY — FITME AI CATALOG DRAFT · ALL DIMENSIONS IN CM UNLESS "
       "NOTED · DO NOT SCALE FROM PRINT · CUT 1 SMALLEST FIRST")
    return sheet


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audience", default="men")
    ap.add_argument("--category", default="outerwear")
    ap.add_argument("--garment", default="Oxford Shirt")
    ap.add_argument("--size", default=None)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--check", action="store_true",
                    help="draft every catalog garment once and report failures")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.check:
        bad, n = [], 0
        for aud in catalog.audiences():
            for cat in catalog.categories(aud):
                for g in catalog.garments(aud, cat):
                    n += 1
                    try:
                        sp = garments.resolve(g, aud, cat)
                        pcs = []
                        for part in sp["parts"]:
                            pcs += blocks.build_part(part, sp["body"], sp["fabric"])
                        if not pcs:
                            raise ValueError("no pieces")
                        build_sheet(sp, pcs)
                    except Exception as err:            # noqa: BLE001
                        bad.append((aud, cat, g, f"{type(err).__name__}: {err}"))
        print(f"checked {n} garments · {len(bad)} failed")
        for row in bad:
            print("  FAIL", " / ".join(row))
        return 1 if bad else 0

    spec = garments.resolve(args.garment, args.audience, args.category, args.size)
    pieces = []
    for part in spec["parts"]:
        pieces += blocks.build_part(part, spec["body"], spec["fabric"])
    if not pieces:
        print("no pieces drafted", file=sys.stderr)
        return 1

    sheet = build_sheet(spec, pieces)
    stem = f"cat_{spec['audience']}_{spec['category']}_{slug(spec['garment'])}_{spec['size']}"
    title = f"{spec['garment']} — {spec['audience'].title()} 2D Pattern Sheet"
    kit.emit(sheet, args.out, stem, title, pieces, meta={
        "garment": spec["garment"],
        "audience": spec["audience"],
        "category": spec["category"],
        "family": spec["family"],
        "sheet_no": "CATALOG",
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "closure": spec["closure"],
        "notes": "; ".join(spec["notes"][:3]),
        "catalog": True,
        "stem_key": stem,
    })
    manifest_mod.write(args.out)          # keep the viewer manifest current
    if not args.quiet:
        print(f"{spec['garment']} · {spec['audience']} · {spec['category']} · "
              f"{spec['size']} -> {stem}.svg ({len(pieces)} pieces)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
