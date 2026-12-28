#!/usr/bin/env python3
"""
Men's 5-Pocket Denim Jeans — CLO 3D CAD-style 2D pattern sheet.

    python3 scripts/build_jeans.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patterncad.core import (Piece, line, cubic, f, add, mul, cr_open_path,
                             arrow_line, INK, SA, GRAIN, FOLD, NOTCH, STITCH,
                             DIM, MUTED, LIGHT, MONO)
from patterncad.sheet import Sheet
from patterncad import kit

W, H = 2000, 1450
sheet = Sheet(W, H)
P = sheet.parts.append
T_DIM = 8.4

# ==========================================================================
# 1.  DRAFT GEOMETRY  (mm, W32 / L32)
# ==========================================================================
# ---------------------------------------------------------- FRONT LEG ----
FRONT_TOP, FRONT_HEM = 0.0, 1060.0
front = Piece("FRONT LEG", "CUT 2 (MIRROR)", "SELF", sa=10.0)
front.outline(
    cubic("waist", (0, 0), (70, -3), (140, -3), (205, 0)),
    cubic("outseam", (205, 0), (234, 28), (252, 140), (252, 300)),
    cubic("outseam", (252, 300), (248, 560), (242, 820), (234, 1060)),
    cubic("hem", (234, 1060), (172, 1066), (108, 1066), (46, 1060)),
    cubic("inseam", (46, 1060), (48, 860), (52, 650), (52, 470)),
    cubic("crotch", (52, 470), (50, 380), (28, 318), (0, 268)),
    line("cf", (0, 268), (0, 0)),
)

# ----------------------------------------------------------- BACK LEG ----
back = Piece("BACK LEG", "CUT 2 (MIRROR)", "SELF", sa=10.0)
back.outline(
    cubic("yoke", (0, 100), (80, 94), (160, 84), (238, 78)),
    cubic("outseam", (238, 78), (262, 110), (274, 220), (274, 380)),
    cubic("outseam", (274, 380), (268, 600), (256, 840), (248, 1060)),
    cubic("hem", (248, 1060), (182, 1066), (100, 1066), (34, 1060)),
    cubic("inseam", (34, 1060), (36, 840), (40, 620), (34, 470)),
    cubic("backrise", (34, 470), (28, 380), (12, 300), (0, 100)),
)

# --------------------------------------------------------------- YOKE ----
yoke = Piece("BACK YOKE", "CUT 2", "SELF", sa=10.0)
yoke.outline(
    cubic("waist", (0, 0), (80, -5), (160, -3), (238, 0)),
    line("side", (238, 0), (238, 78)),
    cubic("yoke", (238, 78), (160, 84), (80, 94), (0, 100)),
    line("cb", (0, 100), (0, 0)),
)

# ----------------------------------------------------------- WAISTBAND ----
band = Piece("WAISTBAND", "CUT 2 (PAIR)", "SELF + 1 INTERLINING", sa=10.0)
band.outline(
    line("top", (0, 0), (240, 0)),
    line("end", (240, 0), (240, 65)),
    line("bottom", (240, 65), (0, 65)),
    line("fold_cb", (0, 65), (0, 0)),
)

# ----------------------------------------------------------- FLY PIECE ----
fly = Piece("FLY PIECE", "CUT 1", "SELF + 1 INTERLINING", sa=10.0)
fly.outline(
    line("top", (0, 0), (62, 0)),
    cubic("front", (62, 0), (66, 70), (60, 140), (44, 196)),
    line("bottom", (44, 196), (0, 196)),
    line("cf", (0, 196), (0, 0)),
)

# ---------------------------------------------------------- FLY SHIELD ----
shield = Piece("FLY SHIELD", "CUT 1", "SELF", sa=10.0)
shield.outline(
    line("top", (0, 0), (52, 0)),
    cubic("front", (52, 0), (54, 70), (46, 150), (26, 186)),
    line("bottom", (26, 186), (0, 186)),
    line("cf", (0, 186), (0, 0)),
)

# ------------------------------------------------------ FRONT POCKET BAG ----
bag = Piece("FRONT POCKET BAG", "CUT 2", "SELF + 2 POCKETING", sa=10.0)
bag.outline(
    line("top", (0, 0), (160, 0)),
    line("side", (160, 0), (160, 200)),
    cubic("bottom", (160, 200), (110, 218), (48, 208), (0, 172)),
    line("open", (0, 172), (0, 0)),
)

# ----------------------------------------------------------- COIN POCKET ----
coin = Piece("COIN POCKET", "CUT 1", "SELF", sa=10.0)
coin.outline(
    line("top", (0, 0), (80, 0)),
    line("side", (80, 0), (80, 56)),
    line("pt_r", (80, 56), (40, 76)),
    line("pt_l", (40, 76), (0, 56)),
    line("side_l", (0, 56), (0, 0)),
)

# ----------------------------------------------------------- BACK POCKET ----
bpack = Piece("BACK POCKET", "CUT 2", "SELF + 2 LINING", sa=10.0)
bpack.outline(
    line("top", (0, 0), (150, 0)),
    line("side_r", (150, 0), (150, 112)),
    line("pt_r", (150, 112), (75, 150)),
    line("pt_l", (75, 150), (0, 112)),
    line("side_l", (0, 112), (0, 0)),
)

# --------------------------------------------------------- POCKET FACING ----
facing = Piece("POCKET FACING", "CUT 2", "SELF + 1 INTERLINING", sa=10.0)
facing.outline(
    line("top", (0, 0), (45, 0)),
    line("right", (45, 0), (45, 180)),
    line("bottom", (45, 180), (0, 180)),
    line("left", (0, 180), (0, 0)),
)

# --------------------------------------------------------- POCKET FACING ----
# ------------------------------------------------------------ BELT LOOP ----
loop = Piece("BELT LOOP", "CUT 7", "SELF + 1 INTERLINING", sa=10.0)
loop.outline(
    line("top", (0, 0), (25, 0)),
    line("right", (25, 0), (25, 90)),
    line("bottom", (25, 90), (0, 90)),
    line("left", (0, 90), (0, 0)),
)

# ==========================================================================
# 2.  SHEET FURNITURE
# ==========================================================================
sheet.background()
sheet.grid(100)
sheet.frame()
sheet.ruler(100)

kit.brand_header(
    sheet,
    "MEN'S 5-POCKET DENIM JEANS",
    "STRAIGHT LEG  ·  ZIP FLY  ·  YOKED BACK  ·  W32 / L32  ·  TRUE 1:1 "
    "BLUEPRINT",
    sheet_no="02 / 03")

kit.title_block(sheet, [
    ("GARMENT", "MEN'S 5-POCKET DENIM JEANS"),
    ("STYLE", "STRAIGHT LEG · ZIP FLY"),
    ("SIZE", "W32 / L32"),
    ("FABRIC", "14 OZ RHT DENIM"),
    ("SEAM ALLOWANCE", "1.0 CM · HEM 1.2"),
    ("STITCH", "301 LOCK · SPI 10"),
    ("SCALE", "1:1"),
    ("SHEET", "02 / 03"),
], "PROPRIETARY — FITME AI GENERATED DRAFT · ALL DIMENSIONS IN CM UNLESS "
   "NOTED · DO NOT SCALE FROM PRINT · CUT 1 SMALLEST FIRST",
    y0=1330)

# ==========================================================================
# 3.  PLACEMENT
# ==========================================================================
front.place(70, 150)
back.place(390, 150)
yoke.place(740, 170)
band.place(740, 372)
fly.place(740, 540)
shield.place(920, 540)
bag.place(1120, 540)
coin.place(1330, 540)
bpack.place(740, 870)
loop.place(1000, 880)
facing.place(1180, 870)

# ==========================================================================
# 4.  PIECE ANNOTATION
# ==========================================================================
# ---------------------------------------------------------- FRONT LEG ----
front.add(f'<path d="M45,0 L45,142 C45,172 32,188 14,196" fill="none" '
          f'stroke="{STITCH}" stroke-width="0.9" stroke-dasharray="5 3"/>')
for zy, tag in ((24, "ZIP TOP STOP"), (176, "ZIP BTM STOP")):
    front.add(f'<rect x="41" y="{zy - 4}" width="8" height="8" fill="none" '
              f'stroke="{INK}" stroke-width="0.9"/>')
    front.text(56, zy + 3, tag, 6.4, family=MONO, fill=MUTED,
               weight=700)
front.text(30, 150, "FLY — J STITCH 0.6", 6.8, family=MONO, fill=STITCH,
           rotate=-90, spacing=0.4)

# front pocket opening + facing stitch + rivets
front.add(f'<path d="M198,26 C178,78 142,136 106,172" fill="none" '
          f'stroke="{INK}" stroke-width="1.0"/>')
front.add(f'<path d="M198,26 C178,78 142,136 106,172" fill="none" '
          f'stroke="{STITCH}" stroke-width="0.7" stroke-dasharray="5 3" '
          f'transform="translate(10,0)"/>')
for (rx, ry) in ((202, 22), (102, 176)):
    front.add(f'<circle cx="{rx}" cy="{ry}" r="3.6" fill="none" '
              f'stroke="{INK}" stroke-width="0.9"/>')
front.text(150, 98, "POCKET OPENING", 7.0, family=MONO, fill=MUTED,
           rotate=-52, spacing=0.5)
front.text(210, 190, "RIVET", 6.2, family=MONO, fill=MUTED, rotate=-52)

# pocket bag ghost
bagpath = [(96, 196), (86, 350), (186, 350), (204, 258), (204, 70)]
front.add(f'<path d="{cr_open_path(bagpath)}" fill="none" stroke="{INK}" '
          f'stroke-width="0.6" stroke-dasharray="6 4"/>')
front.text(145, 300, "POCKET BAG", 6.8, anchor="middle", family=MONO,
           fill=MUTED, spacing=0.8)

# coin pocket placement
front.add(f'<rect x="134" y="14" width="58" height="44" fill="none" '
          f'stroke="{INK}" stroke-width="0.6" stroke-dasharray="6 4"/>')
front.text(163, 42, "COIN", 6.4, anchor="middle", family=MONO, fill=MUTED)

front.add(f'<path d="{front.stitch_path(["hem"], 14)}" class="stitch"/>')
front.add(f'<path d="{front.stitch_path(["cf"], 12)}" class="stitch"/>')
front.add(f'<line x1="52" y1="700" x2="240" y2="700" stroke="{INK}" '
          f'stroke-width="0.55" stroke-dasharray="10 6"/>')
front.text(66, 692, "KNEE LINE", 6.4, family=MONO, fill=MUTED)
front.grain(160, 520, 840, "STRAIGHT GRAIN / WARP")
front.notch("outseam", 0.30, "A")
front.notch("outseam", 0.60, "A")
front.notch("inseam", 0.35, "B")
front.notch("inseam", 0.65, "B")
front.notch_at(52, 700, 90, "K")            # knee, inseam side
front.notch_at(241, 700, 55, "K")           # knee, outseam side
front.notch_at(26, 318, 35, "R")            # front rise / crotch notch
front.text(16, 430, "CF", 7.2, family=MONO, fill=MUTED, weight=700,
           rotate=-90)
front.text(140, 1012, "HEM 1.2 — TWIN NEEDLE 0.6", 7.0, anchor="middle",
           family=MONO, fill=MUTED, spacing=0.5)
front.label(56, 900, "FRONT LEG", "CUT 2 (MIRROR)", "SELF",
            ["OUTSEAM 106.0 · RISE 26.8", "FLY 17.0 · POCKET AS MARKED"])

# ----------------------------------------------------------- BACK LEG ----
back.add(f'<path d="{back.stitch_path(["yoke"], 12)}" class="stitch"/>')
back.add(f'<path d="{back.stitch_path(["hem"], 14)}" class="stitch"/>')
back.add(f'<path d="{back.stitch_path(["backrise"], 12)}" class="stitch"/>')
back.add(f'<path d="M52,238 L200,238 L200,350 L126,390 L52,350 Z" '
         f'fill="none" stroke="{INK}" stroke-width="0.65" '
         f'stroke-dasharray="6 4"/>')
back.text(126, 300, "BACK POCKET", 7.0, anchor="middle", family=MONO,
          fill=MUTED, spacing=0.8)
back.text(126, 316, "2 ROWS 0.6", 6.4, anchor="middle", family=MONO,
          fill=MUTED)
back.add(f'<line x1="40" y1="700" x2="252" y2="700" stroke="{INK}" '
          f'stroke-width="0.55" stroke-dasharray="10 6"/>')
back.text(54, 692, "KNEE LINE", 6.4, family=MONO, fill=MUTED)
back.grain(170, 520, 840, "STRAIGHT GRAIN / WARP")
back.notch("outseam", 0.30, "A")
back.notch("outseam", 0.60, "A")
back.notch("inseam", 0.35, "B")
back.notch("inseam", 0.65, "B")
back.notch("yoke", 0.5, "C")
back.notch_at(36, 700, 90, "K")             # knee, inseam side
back.notch_at(252, 700, 55, "K")            # knee, outseam side
back.notch_at(16, 300, 30, "R")             # back rise notch
back.text(14, 200, "CB", 7.2, family=MONO, fill=MUTED, weight=700,
          rotate=-90)
back.text(144, 1012, "HEM 1.2 — TWIN NEEDLE 0.6", 7.0, anchor="middle",
          family=MONO, fill=MUTED, spacing=0.5)
back.label(56, 900, "BACK LEG", "CUT 2 (MIRROR)", "SELF",
           ["OUTSEAM 106.0 · RISE 36.0", "SEAT 104.0 · CB SEAM 0.6"])

# ---------------------------------------------------------------- YOKE ----
yoke.add(f'<path d="{yoke.stitch_path(["yoke"], 12)}" class="stitch"/>')
yoke.grain(120, 16, 64, "GRAIN")
yoke.notch("yoke", 0.5, "C")
yoke.notch("waist", 0.06, "D")
yoke.label(112, 118, "BACK YOKE", "CUT 2", "SELF",
           ["DROP 10.0 CB / 7.8 SIDE · 2 ROWS 0.6"])

# ----------------------------------------------------------- WAISTBAND ----
band.text(108, 30, "WAISTBAND  4.5 FINISHED", 7.6, anchor="middle",
          family=MONO, weight=700, spacing=1.0)
band.buttonhole(220, 32, 18, 3.6)
band.notch("bottom", 0.5, "D")
band.notch("bottom", 0.08, None)
band.grain(210, 10, 55, "G")
band.label(84, 92, "WAISTBAND", "CUT 2 (PAIR)", "SELF + FUSE",
           ["24.0 + 3.0 OVERLAP · 4.5 FIN · 1 BH"])

# ------------------------------------------------------------ FLY PIECE ----
fly.grain(30, 24, 176, "GRAIN")
fly.text(30, 120, "FLY", 7.6, anchor="middle", family=MONO, weight=700,
         rotate=-90, spacing=1.6)
fly.label(0, 246, "FLY PIECE", "CUT 1", "SELF + FUSE",
          ["6.0 × 19.6 FINISHED"])

# ----------------------------------------------------------- FLY SHIELD ----
shield.grain(26, 22, 166, "GRAIN")
shield.text(26, 104, "SHIELD", 7.2, anchor="middle", family=MONO,
            weight=700, rotate=-90, spacing=1.2)
shield.label(0, 236, "FLY SHIELD", "CUT 1", "SELF",
             ["GUARD BEHIND ZIP"])

# ------------------------------------------------------ FRONT POCKET BAG ----
bag.add(f'<path d="{bag.stitch_path(["bottom", "side"], 10)}" class="stitch"/>')
bag.grain(140, 22, 186, "G")
bag.text(80, 92, "POCKET BAG", 8.0, anchor="middle", family=MONO,
         weight=700, spacing=1.4)
bag.text(80, 108, "POCKETING", 6.8, anchor="middle", family=MONO,
         fill=MUTED)
bag.text(80, 150, "FF MATCH", 6.2, anchor="middle", family=MONO,
         fill=MUTED)
bag.label(0, 250, "POCKET BAG", "CUT 2", "SELF + POCKETING",
          ["16.0 × 22.0"])

# ----------------------------------------------------------- COIN POCKET ----
coin.add(f'<path d="{coin.stitch_path(["top"], 8)}" class="stitch"/>')
coin.grain(56, 16, 62, "")
coin.text(20, 36, "COIN", 6.6, anchor="middle", family=MONO, fill=MUTED)
coin.label(0, 122, "COIN POCKET", "CUT 1", "SELF",
           ["8.0 × 7.6 POINTED"])

# ----------------------------------------------------------- BACK POCKET ----
bpack.add(f'<path d="{bpack.stitch_path(["top", "side_r", "pt_r", "pt_l", "side_l"], 12)}" class="stitch"/>')
bpack.add(f'<path d="{bpack.stitch_path(["top", "side_r", "pt_r", "pt_l", "side_l"], 4)}" class="stitch"/>')
bpack.grain(130, 14, 108, "GRAIN")
for bx in (7.0, 143.0):
    bpack.add(f'<line x1="{bx}" y1="0" x2="{bx}" y2="9" stroke="{INK}" '
              f'stroke-width="3.2" stroke-linecap="round"/>')
bpack.text(75, 56, "BACK POCKET", 8.0, anchor="middle", family=MONO,
           weight=700, spacing=1.4)
bpack.text(75, 72, "15.0 × 15.0", 6.8, anchor="middle", family=MONO,
           fill=MUTED)
bpack.label(0, 196, "BACK POCKET", "CUT 2", "SELF + LINING",
            ["POINTED · BAR TACKED"])

# --------------------------------------------------------- POCKET FACING ----
# --------------------------------------------------------- POCKET FACING ----
facing.grain(22, 20, 160, "GRAIN", flip=True)
facing.text(22, 92, "FACING", 7.0, anchor="middle", family=MONO,
            fill=MUTED, rotate=-90, spacing=1.4)
facing.label(0, 214, "POCKET FACING", "CUT 2", "SELF + FUSE",
             ["4.5 × 18.0 · EDGE STITCH 0.6"])

# ------------------------------------------------------------ BELT LOOP ----
loop.grain(18, 10, 80, "")
loop.text(12, 48, "LOOP", 6.4, anchor="middle", family=MONO, fill=MUTED,
          rotate=-90)
loop.label(0, 128, "BELT LOOP", "CUT 7", "SELF + FUSE",
           ["2.5 × 9.0 · 0.6 EDGE"])

for pc in (front, back, yoke, band, fly, shield, bag, coin, bpack, loop, facing):
    P(pc.render())

# ==========================================================================
# 5.  DIMENSIONS
# ==========================================================================
sheet.dim_v(150, 1210, 50, "OUTSEAM 106.0", x_ref=70, size=T_DIM)
sheet.dim_h(70, 275, 134, "1/2 WAIST 20.5", y_ref=150, size=T_DIM)
sheet.dim_v(150, 418, 342, "FRONT RISE 26.8", x_ref=322, size=T_DIM)
sheet.dim_v(450, 1210, 342, "INSEAM 76.0", size=T_DIM)
sheet.dim_h(116, 304, 1232, "HEM 18.8", y_ref=1210, size=T_DIM)

sheet.dim_h(390, 628, 134, "1/2 WAIST 20.5", y_ref=150, size=T_DIM)
sheet.dim_v(150, 532, 682, "BACK RISE 36.0", x_ref=662, size=T_DIM)
sheet.dim_v(560, 1210, 682, "INSEAM 76.0", size=T_DIM)
sheet.dim_h(424, 638, 1232, "HEM 21.4", y_ref=1210, size=T_DIM)

sheet.dim_h(740, 978, 156, "YOKE 23.8", y_ref=170, size=T_DIM)
sheet.dim_v(170, 270, 996, "10.0 / 7.8", x_ref=978, flip=True, size=T_DIM)
sheet.dim_h(740, 980, 362, "WAISTBAND 24.0  +  3.0 OVERLAP", y_ref=372,
            size=T_DIM)
sheet.dim_v(372, 437, 998, "6.5", x_ref=980, flip=True, size=T_DIM)
sheet.dim_v(540, 736, 724, "19.6", x_ref=740, flip=True, size=T_DIM)
sheet.dim_h(740, 802, 522, "6.2", y_ref=540, size=T_DIM)
sheet.dim_v(540, 726, 906, "18.6", x_ref=920, flip=True, size=T_DIM)
sheet.dim_h(920, 972, 522, "5.2", y_ref=540, size=T_DIM)
sheet.dim_h(1070, 1230, 522, "16.0", y_ref=540, size=T_DIM)
sheet.dim_v(540, 740, 1246, "22.0", x_ref=1230, flip=True, size=T_DIM)
sheet.dim_h(1260, 1340, 522, "8.0", y_ref=540, size=T_DIM)
sheet.dim_v(540, 616, 1356, "7.6", x_ref=1340, flip=True, size=T_DIM)
sheet.dim_h(740, 890, 852, "15.0", y_ref=870, size=T_DIM)
sheet.dim_v(870, 1020, 906, "15.0", x_ref=890, flip=True, size=T_DIM)
sheet.dim_h(990, 1015, 852, "2.5", y_ref=870, size=T_DIM)
sheet.dim_v(870, 960, 1031, "9.0", x_ref=1015, flip=True, size=T_DIM)

# ==========================================================================
# 6.  RIGHT COLUMN
# ==========================================================================
kit.legend_panel(sheet, 1560, 124, 394, 300)

kit.schedule_panel(sheet, 1560, 440, 394, 310, [
    ("A—A", "FRONT OUTSEAM", "BACK OUTSEAM", "2 NOTCH"),
    ("B—B", "FRONT INSEAM", "BACK INSEAM", "2 NOTCH"),
    ("C—C", "BACK YOKE SEAM", "BACK LEG TOP EDGE", "CTR NOTCH"),
    ("D—D", "WAISTBAND", "YOKE + FRONT WAIST", "CB NOTCH"),
    ("E—E", "FLY PIECE", "FRONT FLY CURVE", "ZIP STOPS"),
    ("F—F", "POCKET BAG", "POCKET FACING", "SELF MATCH"),
    ("G—G", "BACK POCKET", "BACK LEG PANEL", "PLACEMENT"),
    ("H—H", "BELT LOOP", "WAISTBAND", "7 POSITIONS"),
])

kit.spec_panel(sheet, 1560, 766, 394, 202, [
    ("WAIST (BODY)", "82.0"), ("SEAT", "104.0"), ("THIGH", "62.0"),
    ("KNEE", "44.0"), ("HEM", "38.0"), ("FRONT RISE", "26.8"),
    ("BACK RISE", "36.0"), ("INSEAM", "76.0"), ("OUTSEAM", "106.0"),
    ("WAISTBAND", "4.5"), ("YOKE DROP", "10.0"), ("EASE SEAT", "+2.0"),
], title="MEASUREMENT SUMMARY  ·  W32 / L32")

kit.notes_panel(sheet, 1560, 984, 394, 320, [
    "01  SEAM ALLOWANCE 1.0 CM; HEM 1.2 CM; WAISTBAND 1.0 CM.",
    "02  STITCH 301 LOCK, SPI 10 (2.5 MM), TKT 80/3 CORD.",
    "03  TOPSTITCH 0.6 CM TWIN NEEDLE; TWO ROWS ON YOKE,",
    "     FLY J-CURVE, OUTSEAM AND INSEAM.",
    "04  ZIPPER: METAL #4.5, STOPS AT 2.2 AND 17.2 CM FROM",
    "     WAIST SEAM; FLY SHIELD BEHIND TEETH.",
    "05  BAR TACKS AT POCKET CORNERS, FLY BASE AND EACH",
    "     BELT LOOP; RIVETS AT FRONT POCKET ENDS.",
    "06  FUSE 1 LAYER: WAISTBAND, FLY PIECE, POCKET FACING.",
    "07  GRAIN: ALL PIECES ON WARP. LEGS CUT 2 MIRRORED —",
    "     REVERSE EVERY SECOND PANEL FOR RHT TWILL.",
    "08  NOTCH DEPTH 0.5 CM CUT OUTWARD. EASE 0.5 CM OF",
    "     WAIST INTO THE BAND AT SIDE SEAMS (D—D).",
    "09  BELT LOOPS: 7 TOTAL — CF, 2 FRONT, 2 SIDE, CB +2.",
    "10  PRESS ALL SEAMS OPEN, TOPSTITCH AFTER PRESSING.",
])
# ==========================================================================
# 7.  WRITE
# ==========================================================================
out_dir = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "patterns")
kit.emit(sheet, out_dir, "02_mens_5pocket_jeans_W32",
         "Men's 5-Pocket Denim Jeans — 2D Pattern Sheet",
         [front, back, yoke, band, fly, shield, bag, coin, bpack, loop, facing],
         meta={"garment": "Jeans", "sheet_no": "02 / 03", "size": "W32 / L32",
               "fabric": "14 oz RHT denim",
               "garment_key": "5-Pocket Jeans", "audience": "men", "category": "outerwear",
               "notes": "Straight leg, zip fly, yoked back"})
