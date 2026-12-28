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
from patterncad import fitcheck
from patterncad import manifest as manifest_mod                  # noqa: E402
from patterncad.core import INK, MUTED, LIGHT, MONO             # noqa: E402
from patterncad.sheet import Sheet                              # noqa: E402

COL_X = 1560                # right-hand information column
COL_W = 394
CONTENT_LEFT = 62
CONTENT_RIGHT = COL_X - 24   # last x a piece may occupy
CONTENT_TOP = 152
GAP_X = 96
GAP_Y = 120

IN = 25.4                      # mm per inch


def cm(v):
    return f"{v / 10:.1f}"


def cm_in(v):
    return f"{v / 10:.1f} CM / {v / IN:.1f} IN"


def pair(v):
    return f"{v / 10:.1f} / {v / IN:.1f}"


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
    """Width + height on *every* piece, cut-line, in cm — the tailor's numbers."""
    for pc in pieces:
        x0, y0, x1, y1 = pc.bbox()
        ax, ay = pc.ox, pc.oy
        wmm, hmm = x1 - x0, y1 - y0
        if wmm >= 80:
            sheet.dim_h(ax + x0, ax + x1, ay + y0 - 20,
                        f"{wmm / 10:.1f} CM  ({wmm / IN:.1f} IN)",
                        y_ref=ay + y0, size=7.2)
        if hmm >= 40:
            dx = ax + x0 - 22 if (ax + x0 - 22) > 52 else ax + x1 + 22
            sheet.dim_v(ay + y0, ay + y1, dx,
                        f"{hmm / 10:.1f} CM  ({hmm / IN:.1f} IN)",
                        x_ref=ax + x0 if dx < ax + x0 else ax + x1, size=7.2)


def body_specs(spec, pieces):
    """Every body measurement in the chart, cm + inches."""
    M = spec["body"]
    labels = (("CHEST", "chest"), ("WAIST", "waist"), ("HIP", "hip"),
              ("SHOULDER", "shoulder"), ("NECK", "neck"), ("BACK LEN", "back"),
              ("SLEEVE", "sleeve"), ("INSEAM", "inseam"), ("RISE", "rise"),
              ("BODY HT", "height"))
    out = [(k, pair(M[f])) for k, f in labels if f in M]
    longest = max((pc.bbox()[3] - pc.bbox()[1]) for pc in pieces) if pieces else 0
    total_cut = sum(cut_length(pc) for pc in pieces)
    out += [("LONGEST", pair(longest)), ("CUT LEN", pair(total_cut))]
    return out


def cut_length(pc):
    total = 0.0
    for e in pc.edges:
        pts = e.samples()
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            total += (dx * dx + dy * dy) ** 0.5
    return total


def cut_rows(pieces):
    rows = []
    for i, pc in enumerate(pieces, 1):
        x0, y0, x1, y1 = pc.bbox()
        w, h = x1 - x0, y1 - y0
        qty = re.search(r"CUT\s*(\d+)", str(pc.spec).upper())
        rows.append([
            f"{i:02d}",
            pc.name,
            f"{qty.group(1) if qty else '1'}×",
            f"{pc.sa / 10:.1f} CM",
            cm_in(w),
            cm_in(h),
            f"{cut_length(pc) / 10:.1f} CM",
            (pc.material or "SELF")[:32],
        ])
    return rows


STITCH_BASE = [
    "01  CUT all pieces SMALLEST FIRST. Keep the straight-grain arrow on every "
    "piece parallel to the selvedge.",
    "02  MARK notches, CF/CB folds, darts, pocket and button positions with "
    "tailor tacks — do not rely on the print.",
    "03  FUSE interfacing to collar / stand / cuffs / placket before joining "
    "anything.",
]


def stitch_steps(spec):
    fam = spec["family"]
    name = str(spec["garment"]).lower()
    steps = list(STITCH_BASE)
    if fam in ("top", "dress", "jumpsuit", "poncho", "overalls"):
        steps += [
            "04  JOIN shoulders C—C, press seams open over a curve board.",
            "05  SET sleeves flat A—A / B—B, match notches, then close the "
            "sleeve seam in one pass.",
            "06  CLOSE side seams D—D from hem to armhole, press open.",
            "07  ATTACH collar / neck band F—F, grade and understitch.",
            "08  HEM sleeves and body 3.0 CM; edge-stitch 0.2 CM, topstitch "
            "0.6 CM where scheduled.",
        ]
    if fam in ("pant", "overalls", "jumpsuit"):
        steps += [
            "04  JOIN front rise, then back rise; reinforce with a 301 lock at "
            "the crotch point.",
            "05  CLOSE inseams I—I and outseams D—D, matching the knee notches.",
            "06  SET waistband H—H, sandwiching the fly / elastic as drafted.",
            "07  HEM legs 3.0 CM, blind-stitch or twin-needle topstitch.",
        ]
    if fam == "skirt":
        steps += [
            "04  JOIN side seams D—D, press open.",
            "05  SET waistband / facing H—H, turn and stitch in the ditch.",
            "06  HEM 3.0 CM with a 0.6 CM topstitch; let it hang 24 h before "
            "levelling if the fabric is bias-cut.",
        ]
    if fam in ("inner_bottom", "inner_top", "bra", "slip", "sash"):
        steps += [
            "04  JOIN the main seams with a 4-thread overlock (or zig-zag "
            "2.5/2.0) — no raw edges left open.",
            "05  APPLY elastic under tension per the elastic guide; bar-tack "
            "the ends.",
            "06  TOPSTITCH 0.6 CM where scheduled, trim and press lightly.",
        ]
    if any(k in name for k in ("kimono", "hanbok", "robe", "dangui", "yukata")):
        steps += [
            "04  JOIN the back centre / shoulder seams, then the side seams, "
            "keeping wrap fronts free.",
            "05  ATTACH the neck band F—F continuously from hem to hem; mitre "
            "the corners.",
            "06  FINISH the sash / obi ends with a 1.0 CM turn-back; press the "
            "wrap edge flat.",
        ]
    steps += [
        f"09  CLOSURE: {str(spec['closure']).upper()} — sew buttonholes / "
        "eyelets last, after the final press.",
        "10  FINAL QC: re-measure the finished garment against the table "
        "above (flat, no stretch) before bagging.",
    ]
    return steps


def right_column(sheet, spec, pieces):
    M = spec["body"]
    y = 124
    kit.legend_panel(sheet, COL_X, y, COL_W, 330)

    schedule = [
        ("A—A", "FRONT ARMHOLE", "SLEEVE CAP FRONT", "2 NOTCH"),
        ("B—B", "BACK ARMHOLE", "SLEEVE CAP BACK", "1 NOTCH"),
        ("C—C", "FRONT SHOULDER", "BACK SHOULDER", "1 NOTCH"),
        ("D—D", "FRONT SIDE SEAM", "BACK SIDE SEAM", "1 NOTCH"),
        ("F—F", "NECKLINE", "COLLAR / BAND", "CTR NOTCH"),
        ("H—H", "WAIST", "WAISTBAND", "CF + SIDE"),
        ("I—I", "INSEAM", "SELF MATCH", "1 NOTCH"),
    ]
    kit.schedule_panel(sheet, COL_X, y + 348, COL_W, 336, schedule)

    specs = [
        ("GARMENT", spec["garment"]),
        ("SIZE", str(spec["size"])),
    ] + body_specs(spec, pieces)

    spec_h = 84 + 30 * ((len(specs) + 1) // 2)
    kit.spec_panel(sheet, COL_X, y + 704, COL_W, spec_h, specs, cols=2,
                   title="BODY + GARMENT MEASUREMENTS  ·  CM / IN")

    notes = [
        f"FABRIC: {spec['fabric'].upper()}  ·  BOLT 1.50 M.",
        f"CLOSURE: {spec['closure'].upper()}  ·  BLOCK: "
        f"{spec['family'].replace('_', ' ').upper()}.",
    ] + spec["notes"][:8]
    notes_y = y + 704 + spec_h + 20
    notes_h = max(120, sheet.h - notes_y - 150)
    kit.notes_panel(sheet, COL_X, notes_y, COL_W, notes_h, notes)


def fabric_panel(sheet, spec, pieces, x, y, w, h):
    """Fabric / cutting data next to the stitch order."""
    area = 0.0
    for pc in pieces:
        x0, y0, x1, y1 = pc.bbox()
        area += max(0.0, (x1 - x0)) * max(0.0, (y1 - y0))
    metres = (area * 1.28) / 1500.0 / 1000.0
    kit.spec_panel(sheet, x, y, w, h, [
        ("FABRIC", spec["fabric"].upper()[:28]),
        ("BOLT WIDTH", "1.50 M / 59 IN"),
        ("EST. LENGTH", f"{metres:.2f} M / {metres / 0.9144:.2f} YD"),
        ("PIECES", str(len(pieces))),
        ("SEAM ALLOWANCE", "1.0 CM / 3/8 IN"),
        ("BLOCK", spec["family"].replace("_", " ").upper()),
    ], cols=1, title="FABRIC & CUTTING")


def build_sheet(spec, pieces):
    pos, content_h = pack(pieces)
    rows = cut_rows(pieces)
    steps = stitch_steps(spec)
    cut_h = 112 + 28 * len(rows)
    stitch_h = 74 + 20 * len(steps)
    tail_h = cut_h + 26 + max(stitch_h, 250)
    height = max(1560, int(CONTENT_TOP + content_h + 60 + tail_h + 170))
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

    y = CONTENT_TOP + content_h + 64
    kit.table_panel(sheet, CONTENT_LEFT, y, 1474, cut_h, [
        ("#", 44, "start"),
        ("PIECE", 360, "start"),
        ("CUT", 80, "start"),
        ("S/A", 96, "start"),
        ("WIDTH", 190, "start"),
        ("HEIGHT", 190, "start"),
        ("CUT LENGTH", 190, "start"),
        ("MATERIAL", 300, "start"),
    ], rows, title="CUT LIST  ·  EVERY PIECE, EVERY MEASURE  ·  CUT-LINE (S/A INCLUDED)",
        note="ALL DIMENSIONS ARE CUT-LINE IN CM / INCHES. MATCH THE CUT QUANTITY "
             "EXACTLY — MIRRORED PAIRS READ LEFT + RIGHT.")

    y2 = y + cut_h + 26
    kit.notes_panel(sheet, CONTENT_LEFT, y2, 900, stitch_h, steps,
                    title="STITCH ORDER  ·  STEP BY STEP")
    fabric_panel(sheet, spec, pieces, CONTENT_LEFT + 926, y2, 548,
                 max(250, stitch_h))

    kit.title_block(sheet, [
        ("GARMENT", spec["garment"].upper()),
        ("AUDIENCE", spec["audience"].upper()),
        ("CATEGORY", spec["category"].upper()),
        ("SIZE", str(spec["size"])),
        ("BLOCK", spec["family"].replace("_", " ").upper()),
        ("PIECES", str(len(pieces))),
    ], "PROPRIETARY — FITME AI CATALOG DRAFT · EVERY MEASURE IS CUT-LINE IN "
       "CM / INCHES · DO NOT SCALE FROM PRINT · CUT 1 SMALLEST FIRST · "
       "SHEET IS THE SOURCE OF TRUTH FOR CUTTING, STITCHING AND QC")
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
        bad, warns, n = [], [], 0
        worst_cap, worst_name = 0.0, ""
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
                        m = fitcheck.measure(pcs, sp["body"])
                        if m["armhole"] and m["cap"]:
                            d = abs(m["cap_delta"])
                            if d > worst_cap:
                                worst_cap, worst_name = d, f"{aud}/{cat}/{g}"
                        issues = fitcheck.problems(m)
                        issues += [f"tiny piece {x}" for x in
                                   fitcheck.tiny_pieces(pcs)]
                        if issues:
                            warns.append((f"{aud}/{cat}/{g}", issues))
                    except Exception as err:            # noqa: BLE001
                        bad.append((aud, cat, g, f"{type(err).__name__}: {err}"))
        print(f"checked {n} garments · {len(bad)} failed · "
              f"{len(warns)} fit warnings")
        print(f"worst sleeve cap/armhole: {worst_cap:.2f}% ({worst_name})")
        for row in bad:
            print("  FAIL", " / ".join(row))
        for name, issues in warns[:20]:
            print("  FIT ", name, "·", "; ".join(issues))
        if len(warns) > 20:
            print(f"  … {len(warns) - 20} more")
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
