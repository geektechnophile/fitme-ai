#!/usr/bin/env python3
"""
Men's Classic Button-Front Oxford Shirt — CLO 3D CAD-style 2D pattern sheet.

    python3 scripts/build_shirt.py

Writes patterns/01_mens_oxford_shirt_M.svg  (and .dxf)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patterncad.core import (Piece, line, cubic, f, add, sub, mul, unit, perp,
                             vlen, arrow_line, arrow_head, cr_open_path,
                             write_dxf,
                             INK, SA, GRAIN, FOLD, NOTCH, STITCH, DIM, MUTED,
                             LIGHT, ACCENT, FONT, MONO, esc)
from patterncad.sheet import Sheet
from patterncad import kit

W, H = 1900, 1350
sheet = Sheet(W, H)
P = sheet.parts.append

# type scale (mm on a 1:1 sheet)
T_TITLE, T_NAME, T_SPEC, T_EXTRA = 24, 17, 10.4, 8.4
T_DIM, T_NOTE, T_SMALL = 8.4, 7.6, 7.4

# ==========================================================================
# 1.  DRAFT GEOMETRY  (mm, true 1:1)
# ==========================================================================
BACK_L, FRONT_L = 780.0, 760.0
ARM_DEPTH, ARM_DEPTH_F = 240.0, 255.0
SHOULDER_HALF = 230.0
CHEST_HALF_B, CHEST_HALF_F = 283.0, 280.0
YOKE_DEPTH = 125.0
NECK_W = 80.0
NECK_DROP_B, NECK_DROP_F = 25.0, 100.0

back = Piece("BACK", "CUT 1 ON FOLD", "SELF", sa=10.0)
back.outline(
    cubic("neck", (0, NECK_DROP_B), (28, 15), (56, 6), (NECK_W, 2)),
    line("shoulder", (NECK_W, 2), (SHOULDER_HALF, 35)),
    cubic("armhole", (SHOULDER_HALF, 35), (268, 58), (283, 122),
          (CHEST_HALF_B, ARM_DEPTH)),
    cubic("side", (CHEST_HALF_B, ARM_DEPTH), (281, 400), (279, 600),
          (280, 758)),
    cubic("hem", (280, 758), (186, 764), (74, 779), (0, BACK_L)),
    line("cb", (0, BACK_L), (0, NECK_DROP_B)),
)

front = Piece("FRONT", "CUT 2", "SELF", sa=10.0)
front.outline(
    line("cfe", (0, 105), (0, FRONT_L)),
    cubic("hem", (0, FRONT_L), (100, 752), (210, 741), (305, 738)),
    cubic("side", (305, 738), (306, 600), (305, 420), (304, ARM_DEPTH_F)),
    cubic("armhole", (304, ARM_DEPTH_F), (302, 140), (266, 58), (228, 37)),
    line("shoulder", (228, 37), (78, 2)),
    cubic("neck", (78, 2), (58, 12), (34, 52), (25, NECK_DROP_F)),
    line("plkt", (25, NECK_DROP_F), (0, 105)),
)

sleeve = Piece("SLEEVE", "CUT 2", "SELF", sa=10.0)
sleeve.outline(
    cubic("cap_f", (0, 0), (-78, 2), (-190, 62), (-215, 170)),
    cubic("side_f", (-215, 170), (-196, 320), (-150, 520), (-130, 655)),
    cubic("cuff", (-130, 655), (-44, 661), (44, 661), (130, 655)),
    cubic("side_b", (130, 655), (150, 520), (196, 320), (215, 170)),
    cubic("cap_b", (215, 170), (190, 62), (78, 2), (0, 0)),
)

yh = back.x_at_y("armhole", YOKE_DEPTH)
yoke = Piece("YOKE", "CUT 2", "SELF", sa=10.0)
yoke.outline(
    cubic("armhole_l", (-yh, YOKE_DEPTH), (-yh + 1, 105), (-268, 58),
          (-SHOULDER_HALF, 35)),
    line("shoulder_l", (-SHOULDER_HALF, 35), (-NECK_W, 2)),
    cubic("neck_l", (-NECK_W, 2), (-56, 6), (-28, 15), (0, NECK_DROP_B)),
    cubic("neck_r", (0, NECK_DROP_B), (28, 15), (56, 6), (NECK_W, 2)),
    line("shoulder_r", (NECK_W, 2), (SHOULDER_HALF, 35)),
    cubic("armhole_r", (SHOULDER_HALF, 35), (268, 58), (yh - 1, 105),
          (yh, YOKE_DEPTH)),
    cubic("bottom", (yh, YOKE_DEPTH), (yh * 0.55, YOKE_DEPTH + 5),
          (-yh * 0.55, YOKE_DEPTH + 5), (-yh, YOKE_DEPTH)),
)

collar = Piece("COLLAR", "CUT 2 (PAIR)", "SELF + 1 INTERLINING", sa=10.0)
collar.outline(
    cubic("neck", (0, 0), (70, 2), (150, 8), (215, 16)),
    line("end", (215, 16), (241, 35)),
    cubic("fall", (241, 35), (186, 70), (84, 94), (0, 86)),
    line("cb", (0, 86), (0, 0)),
)

stand = Piece("COLLAR STAND", "CUT 2 (PAIR)", "SELF + 1 INTERLINING", sa=10.0)
stand.outline(
    line("cb", (0, 0), (0, 32)),
    cubic("top", (0, 32), (70, 33), (150, 31), (212, 28)),
    line("end", (212, 28), (212, 0)),
    cubic("bottom", (212, 0), (150, 3), (70, 1), (0, 0)),
)

cuff = Piece("CUFF", "CUT 4 (2 PAIRS)", "SELF + 2 INTERLINING", sa=10.0)
cuff.outline(
    line("top", (0, 0), (240, 0)),
    cubic("corner_t", (240, 0), (249, 0), (256, 6), (256, 14)),
    line("end", (256, 14), (256, 54)),
    cubic("corner_b", (256, 54), (256, 62), (249, 68), (240, 68)),
    line("hem", (240, 68), (0, 68)),
    line("fold", (0, 68), (0, 0)),
)

splk = Piece("SLEEVE PLACKET", "CUT 2", "SELF + 2 INTERLINING", sa=10.0)
splk.outline(
    line("edge_l", (0, 14), (0, 50)),
    line("tip", (0, 14), (24, 0)),
    line("top", (24, 0), (220, 0)),
    line("end", (220, 0), (220, 50)),
    line("bottom", (220, 50), (0, 50)),
)

fplk = Piece("FRONT PLACKET", "CUT 2", "SELF + 1 INTERLINING", sa=10.0)
fplk.outline(
    line("left", (0, 0), (0, 760)),
    line("top", (0, 0), (70, 0)),
    line("right", (70, 0), (70, 760)),
    line("bottom", (70, 760), (0, 760)),
)

pocket = Piece("CHEST POCKET", "CUT 2", "SELF", sa=10.0)
pocket.outline(
    line("top", (0, 0), (130, 0)),
    line("right", (130, 0), (130, 110)),
    line("pt_r", (130, 110), (65, 140)),
    line("pt_l", (65, 140), (0, 110)),
    line("left", (0, 110), (0, 0)),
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
    "MEN'S CLASSIC OXFORD SHIRT",
    "BUTTON-FRONT  ·  LONG SLEEVE  ·  SHAPED HEM  ·  SIZE M / EU 50  ·  "
    "TRUE 1:1 BLUEPRINT",
    sheet_no="01 / 03")

kit.title_block(sheet, [
    ("GARMENT", "MEN'S CLASSIC OXFORD SHIRT"),
    ("STYLE", "BUTTON-FRONT · 7 BTN"),
    ("SIZE", "M / EU 50"),
    ("FABRIC", "OXFORD COTTON 140 G/M²"),
    ("SEAM ALLOWANCE", "1.0 CM ALL EDGES"),
    ("STITCH", "301 LOCK · SPI 12"),
    ("SCALE", "1:1"),
    ("SHEET", "01 / 03"),
], "PROPRIETARY — FITME AI GENERATED DRAFT · ALL DIMENSIONS IN CM UNLESS "
   "NOTED · DO NOT SCALE FROM PRINT · CUT 1 SMALLEST FIRST")


# ==========================================================================
# 3.  PLACEMENT
# ==========================================================================
back.place(80, 150)
fplk.place(405, 150)
front.place(520, 150)
sleeve.place(880, 150)
yoke.place(860, 840)
collar.place(860, 1030)
stand.place(1120, 1030)
cuff.place(70, 1010)
pocket.place(400, 1005)
splk.place(620, 1010)


# ==========================================================================
# 4.  PIECE ANNOTATION
# ==========================================================================
# ---------------------------------------------------------------- BACK ----
yoke_x = back.x_at_y("armhole", YOKE_DEPTH)
back.add(f'<line x1="0" y1="{f(YOKE_DEPTH)}" x2="{f(yoke_x)}" '
         f'y2="{f(YOKE_DEPTH)}" stroke="{INK}" stroke-width="0.9" '
         f'stroke-dasharray="22 4 3 4"/>')
back.text(yoke_x / 2, YOKE_DEPTH - 10, "YOKE SEAM — CUT BACK HERE", 8.0,
          anchor="middle", family=MONO, spacing=1.0, fill=INK, weight=700)
back.add(f'<line x1="7" y1="{f(YOKE_DEPTH - 7)}" x2="7" y2="{f(YOKE_DEPTH + 7)}" '
         f'stroke="{NOTCH}" stroke-width="1.2"/>')
back.text(20, YOKE_DEPTH + 22, "E", 8.5, anchor="middle",
          fill=NOTCH, family=MONO, weight=700)

# inverted box pleat below the yoke
back.fold(30, 145, 30, 430, None)
back.add(f'<path d="M2,430 L28,430" stroke="{INK}" stroke-width="0.7" '
         f'stroke-dasharray="5 4" fill="none"/>')
back.add(arrow_line((4, 470), (26, 470), MUTED, 0.7, both=True, size=4))
back.text(15, 488, "PLEAT", 6.8, anchor="middle", family=MONO, fill=MUTED)
back.text(44, 300, "BOX PLEAT 5.0 AT CB", 7.4, family=MONO, fill=MUTED,
          weight=700, rotate=-90)

back.fold(0, 60, 0, 740, "PLACE ON FOLD", 15, 640, rotate=-90)
back.grain(170, 200, 520, "STRAIGHT GRAIN")
back.notch("shoulder", 0.38, "C")
back.notch("armhole", 0.80, "A")
back.notch("side", 0.30, "D")
back.notch("side", 0.62, "D")
back.notch("hem", 0.5)
back.label(150, 640, "BACK", "CUT 1 ON FOLD", "SELF",
           ["LENGTH 78.0  ·  1/2 CHEST 28.3", "CUT BELOW YOKE AT 12.5"])

# --------------------------------------------------------------- FRONT ----
front.fold(25, 110, 25, 756, "CF FOLD", 44, 470, rotate=-90)
front.add(f'<path d="{front.stitch_path(["cfe"], 2.5)}" class="stitch"/>')
front.add(f'<path d="{front.stitch_path(["cfe"], 22.5)}" class="stitch"/>')
front.add(f'<path d="{front.stitch_path(["neck", "shoulder"], 6)}" '
          f'class="stitch"/>')
for i in range(7):
    front.buttonhole(25, 150 + i * 95, 18, 3.6)
front.text(25, 137, "BH ×7 @ 9.5", 7.0, anchor="middle", fill=MUTED,
           family=MONO)
front.button(11, 160, 4.6, "")
front.button(11, 700, 4.6, "")
front.text(11, 742, "BTN", 6.6, anchor="middle", fill=MUTED, family=MONO)

front.add(f'<rect x="70" y="215" width="130" height="140" fill="none" '
          f'stroke="{INK}" stroke-width="0.65" stroke-dasharray="6 4"/>')
for (px, py) in [(70, 215), (200, 215), (70, 355), (200, 355)]:
    front.add(f'<line x1="{f(px - 6)}" y1="{f(py)}" x2="{f(px + 6)}" '
              f'y2="{f(py)}" stroke="{NOTCH}" stroke-width="1.1"/>')
front.text(135, 292, "POCKET PLACEMENT", 7.0, anchor="middle", family=MONO,
           fill=MUTED, spacing=0.8)

front.grain(195, 430, 640, "STRAIGHT GRAIN")
front.notch("shoulder", 0.38, "C")
front.notch("armhole", 0.40, "B", count=2, gap=8)
front.notch("side", 0.30, "D")
front.notch("side", 0.66, "D")
front.notch("neck", 0.5, "G", txt_side=-1)
front.text(150, 672, "TOPSTITCH 0.2 — 2 ROWS ON PLACKET", 7.0, anchor="middle",
           family=MONO, fill=STITCH, spacing=0.5)
front.label(150, 560, "FRONT", "CUT 2", "SELF",
            ["LENGTH 76.0  ·  1/2 CHEST 28.0", "PLACKET 2.5 TURNED"])

# -------------------------------------------------------------- SLEEVE ----
sleeve.grain(0, 100, 600, "STRAIGHT GRAIN")
sleeve.notch("cap_b", 0.42, "A")
sleeve.notch("cap_f", 0.38, "B", count=2, gap=8, txt_side=-1)
sleeve.notch("side_b", 0.55, "I")
sleeve.notch("cuff", 0.5, "H")
sleeve.text(-186, 300, "EASE 0.6", 7.2, family=MONO, fill=MUTED,
            spacing=0.8, rotate=-90)
sleeve.text(186, 300, "EASE 0.6", 7.2, family=MONO, fill=MUTED,
            spacing=0.8, rotate=-90)

# placket opening: two lines inset from the back underarm seam
a = sleeve.inset_pts("side_b", 0.62, 0.93, 16)
b = sleeve.inset_pts("side_b", 0.62, 0.93, 38)
box = a + list(reversed(b))
sleeve.add(f'<path d="{cr_open_path(box)} Z" fill="none" stroke="{INK}" '
           f'stroke-width="0.7" stroke-dasharray="6 4"/>')
sleeve.add(f'<line x1="{f(a[0][0])}" y1="{f(a[0][1])}" x2="{f(b[0][0])}" '
           f'y2="{f(b[0][1])}" stroke="{NOTCH}" stroke-width="1.2"/>')
sleeve.text(48, 604, "PLACKET", 6.9, family=MONO, fill=MUTED, spacing=0.8)
sleeve.text(48, 616, "2.2 × 14.0", 6.9, family=MONO, fill=MUTED)
sleeve.label(-170, 320, "SLEEVE", "CUT 2", "SELF",
             ["ONE-PIECE · CAP HT 17.0", "LENGTH 66.0 · BICEP 43.0"])

# ---------------------------------------------------------------- YOKE ----
yoke.notch("shoulder_l", 0.5, "C")
yoke.notch("shoulder_r", 0.5, "C")
yoke.notch("bottom", 0.5, "E")
yoke.notch("bottom", 0.05)
yoke.notch("bottom", 0.95)
yoke.add(f'<path d="{yoke.stitch_path(["bottom"], 9)}" class="stitch"/>')
yoke.grain(0, 60, 112, "STRAIGHT GRAIN")
yoke.label(-252, 46, "YOKE", "CUT 2", "SELF",
           ["WIDTH 56.4 · DEPTH 12.5", "SEW TO BACK YOKE LINE  E—E"])

# -------------------------------------------------------------- COLLAR ----
collar.add(f'<path d="{collar.stitch_path(["fall"], 2)}" class="stitch"/>')
collar.add(f'<path d="{collar.stitch_path(["fall"], 7)}" class="stitch"/>')
roll = collar.inset_pts("neck", 0.0, 0.76, 32)
collar.add(f'<path d="{cr_open_path(roll)}" fill="none" stroke="{INK}" '
           f'stroke-width="1.0" stroke-dasharray="14 3 2.5 3"/>')
collar.text(26, 22, "ROLL LINE — FOLD", 6.8, family=MONO, fill=MUTED,
            weight=700, rotate=4)
collar.grain(142, 26, 96, "")
collar.text(30, 24, "GRAIN", 6.6, family=MONO, fill=GRAIN, spacing=1.4)
collar.notch("neck", 0.04, "F")
collar.notch("neck", 0.52, "F")
collar.notch("fall", 0.5)
collar.label(104, 130, "COLLAR", "CUT 2 (PAIR)", "SELF + FUSE",
             ["HALF PATTERN · CB SEAM", "EDGE STITCH 0.2 / 0.6"])

# ---------------------------------------------------------- COLLAR STAND ----
stand.grain(62, 8, 26, "GRAIN")
stand.notch("bottom", 0.03, "G")
stand.notch("bottom", 0.5, "G")
stand.notch("top", 0.5, "F", txt_side=-1)
stand.buttonhole(196, 14, 16, 3.4, vertical=True)
stand.label(100, 84, "COLLAR STAND", "CUT 2 (PAIR)", "SELF + FUSE",
            ["HEIGHT 3.2 FINISHED", "CB → SHOULDER: F—F / G—G"])

# ----------------------------------------------------------------- CUFF ----
cuff.grain(120, 16, 52, "GRAIN")
cuff.buttonhole(214, 22, 17, 3.4)
cuff.buttonhole(214, 46, 17, 3.4)
cuff.notch("top", 0.5, "H")
cuff.label(126, 95, "CUFF", "CUT 4 (2 PAIRS)", "SELF + 2 FUSE",
           ["6.8 FINISHED · 2 × 16L BTN"])

# -------------------------------------------------------- SLEEVE PLACKET ----
splk.fold(0, 14, 0, 50, None)
splk.button(30, 25, 4.4, "")
splk.add(f'<path d="{splk.stitch_path(["top"], 6)}" class="stitch"/>')
splk.add(f'<path d="{splk.stitch_path(["bottom"], 6)}" class="stitch"/>')
splk.text(120, 32, "SLEEVE PLACKET  2.2 × 14.0", 7.6, anchor="middle",
          family=MONO, weight=700, spacing=1.0)

# ------------------------------------------------------- FRONT PLACKET ----
fplk.fold(25, 0, 25, 760, "CF FOLD", 31, 380, rotate=-90)
fplk.add(f'<path d="{fplk.stitch_path(["left"], 2.5)}" class="stitch"/>')
fplk.add(f'<path d="{fplk.stitch_path(["right"], 47.5)}" class="stitch"/>')
fplk.text(24, 620, "FRONT PLACKET", 10.6, family=MONO, weight=700,
          rotate=-90, spacing=2.6)
fplk.text(42, 620, "CUT 2 / SELF + 1 FUSE", 7.6, family=MONO, weight=700,
          rotate=-90, spacing=1.0)
fplk.text(58, 520, "7.0 × 76.0 · CF FOLD", 6.6, family=MONO, fill=MUTED,
          rotate=-90, spacing=0.6)

# --------------------------------------------------------------- POCKET ----
pocket.add(f'<path d="{pocket.stitch_path(["top", "right", "pt_r", "pt_l"], 6)}" class="stitch"/>')
pocket.add(f'<path d="{pocket.stitch_path(["top", "right", "pt_r", "pt_l"], 2)}" class="stitch"/>')
pocket.text(65, 58, "POCKET", 8.4, anchor="middle", family=MONO, weight=700,
            spacing=2.0)
pocket.text(65, 72, "13.0 × 14.0", 7.0, anchor="middle", family=MONO,
            fill=MUTED)
pocket.label(2, 160, "CHEST POCKET", "CUT 2", "SELF",
             ["POINTED BASE · 0.6 HEM"])

for pc in (back, front, sleeve, yoke, collar, stand, cuff, splk, fplk, pocket):
    P(pc.render())

# ==========================================================================
# 5.  DIMENSIONS
# ==========================================================================
# BACK
sheet.dim_v(150, 930, 62, "BACK LENGTH 78.0", x_ref=80, size=T_DIM)
sheet.dim_seg((80, 150), (310, 185), "SHOULDER 23.0  (FULL 46.0)", gap=22,
              size=T_DIM)
sheet.dim_v(150, 390, 382, "ARMHOLE DEPTH 24.0", x_ref=363, size=T_DIM)
sheet.dim_h(80, 363, 946, "1/2 CHEST 28.3  ·  FLAT 56.6", size=T_DIM)
sheet.dim_h(80, 360, 972, "1/2 HEM 28.0  ·  SWEEP 56.0", size=T_DIM)

# FRONT
sheet.dim_v(150, 910, 852, "FRONT LENGTH 76.0", x_ref=825, size=T_DIM)
sheet.dim_v(150, 250, 498, "NECK DROP 10.0", x_ref=520, size=T_DIM)
sheet.dim_seg((598, 152), (748, 187), "SHOULDER 21.5", gap=22, size=T_DIM)
sheet.dim_h(520, 825, 946, "1/2 CHEST 28.0  ·  FLAT 56.0", size=T_DIM)
sheet.dim_h(520, 825, 972, "1/2 HEM 30.5  ·  SWEEP 61.0", size=T_DIM)

# SLEEVE
sheet.dim_v(150, 805, 1332, "SLEEVE LENGTH 66.0", x_ref=1310, size=T_DIM)
sheet.dim_v(150, 320, 866, "CAP HT 17.0", x_ref=880, size=T_DIM)
sheet.dim_h(880, 1310, 322, "BICEP 43.0  ·  1/2 21.5", size=T_DIM)
sheet.dim_h(965, 1225, 826, "CUFF OPENING 26.0", y_ref=805, size=T_DIM)

# DETAIL PIECES
sheet.dim_h(860, 1424, 1014, "YOKE WIDTH 56.4", y_ref=965, size=T_DIM)
sheet.dim_h(860, 1083, 1140, "COLLAR HALF 22.3  ·  FULL 44.6", y_ref=1118,
            size=T_DIM)
sheet.dim_h(1120, 1332, 1084, "STAND HALF 21.2  ·  FULL 42.4", y_ref=1062,
            size=T_DIM)
sheet.dim_h(70, 328, 996, "CUFF 25.6  +  OVERLAP", y_ref=1078, size=T_DIM)
sheet.dim_v(1010, 1078, 344, "6.8", x_ref=328, flip=True, size=T_DIM)
sheet.dim_h(400, 530, 991, "POCKET 13.0", size=T_DIM)
sheet.dim_v(1005, 1145, 548, "14.0", x_ref=530, flip=True, size=T_DIM)
sheet.dim_h(620, 840, 996, "PLACKET 22.0", y_ref=1010, size=T_DIM)

# ==========================================================================
# 6.  RIGHT COLUMN
# ==========================================================================
kit.legend_panel(sheet, 1460, 124, 414, 300)

kit.schedule_panel(sheet, 1460, 440, 414, 300, [
    ("A—A", "BACK ARMHOLE (BELOW YOKE)", "SLEEVE CAP BACK", "1 NOTCH"),
    ("B—B", "FRONT ARMHOLE", "SLEEVE CAP FRONT", "2 NOTCH"),
    ("C—C", "FRONT SHOULDER", "YOKE SHOULDER", "1 NOTCH"),
    ("D—D", "FRONT SIDE SEAM", "BACK SIDE SEAM", "2 NOTCH"),
    ("E—E", "BACK YOKE LINE", "YOKE BOTTOM EDGE", "CB NOTCH"),
    ("F—F", "COLLAR NECK EDGE", "STAND TOP EDGE", "CB + SHLDR"),
    ("G—G", "STAND BOTTOM EDGE", "YOKE NECKLINE", "CB NOTCH"),
    ("H—H", "SLEEVE OPENING", "CUFF ATTACH EDGE", "CTR NOTCH"),
    ("I—I", "SLEEVE UNDERARM", "SELF MATCH", "1 NOTCH"),
])

kit.spec_panel(sheet, 1460, 756, 414, 222, [
    ("CHEST (BODY)", "108.0"), ("WAIST", "100.0"), ("SEAT", "106.0"),
    ("SHOULDER WIDTH", "46.0"), ("BACK LENGTH", "78.0"),
    ("FRONT LENGTH", "76.0"), ("SLEEVE LENGTH", "66.0"),
    ("BICEP", "43.0"), ("CUFF OPENING", "26.0"), ("COLLAR", "42.4"),
    ("ARMHOLE DEPTH", "24.0"), ("EASE CHEST", "+9.0"),
], title="MEASUREMENT SUMMARY  ·  SIZE M")

kit.notes_panel(sheet, 1460, 992, 414, 212, [
    "01  SEAM ALLOWANCE 1.0 CM ALL EDGES UNLESS NOTED;",
    "     HEM 1.5 CM, COLLAR EDGE 0.8 CM, CUFF 1.0 CM.",
    "02  STITCH 301 LOCKSTITCH, SPI 12 (2.1 MM), TKT 120/2.",
    "03  TOPSTITCH 0.2 CM FROM EDGE; DOUBLE ROW 0.6 CM",
    "     ON YOKE, PLACKET, COLLAR AND CUFF.",
    "04  EASE: 0.6 CM PER ARMHOLE SIDE; SLEEVE CAP EASE",
    "     1.2 CM TOTAL, SPLIT ACROSS NOTCH A—A AND B—B.",
    "05  FUSE 1 LAYER WOVEN INTERLINING: COLLAR, STAND,",
    "     CUFF, FRONT PLACKET, POCKET MOUTH.",
    "06  BUTTONS: 7 × 18L ON CF AT 9.5 CM CENTRES, 1 × 18L",
    "     ON STAND, 2 × 16L PER CUFF, 1 × 16L PER PLACKET.",
    "07  GRAIN: ALL PIECES ON WARP. YOKE MAY RUN ±2°",
    "     CROSS-GRAIN ONLY IF FABRIC IS NON-DIRECTIONAL.",
    "08  NOTCH DEPTH 0.5 CM, CUT OUTWARD; MATE A—A TO I—I.",
])


# ==========================================================================
# 7.  WRITE
# ==========================================================================
out_dir = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "patterns")
kit.emit(sheet, out_dir, "01_mens_oxford_shirt_M",
         "Men's Classic Oxford Shirt — 2D Pattern Sheet",
         [back, front, sleeve, yoke, collar, stand, cuff, splk, fplk, pocket],
         meta={"garment": "Shirt", "sheet_no": "01 / 03", "size": "M / EU 50",
               "fabric": "Oxford cotton 140 g/m²",
               "garment_key": "Oxford Shirt", "audience": "men", "category": "outerwear",
               "notes": "Button-front, 7 buttons, shaped hem"})
