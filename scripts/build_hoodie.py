#!/usr/bin/env python3
"""
Men's Pullover Hoodie — CLO 3D CAD-style 2D pattern sheet.

    python3 scripts/build_hoodie.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patterncad.core import (Piece, line, cubic, f, add, mul, cr_open_path,
                             arrow_line, INK, SA, GRAIN, FOLD, NOTCH, STITCH,
                             DIM, MUTED, LIGHT, MONO)
from patterncad.sheet import Sheet
from patterncad import kit

W, H = 2000, 1300
sheet = Sheet(W, H)
P = sheet.parts.append
T_DIM = 8.4

# ==========================================================================
# 1.  DRAFT GEOMETRY  (mm, size M)
# ==========================================================================
BODY_L, BODY_LB = 700.0, 720.0
HALF_CHEST = 305.0
SHOULDER = 240.0

# --------------------------------------------------------------- FRONT ----
front = Piece("FRONT", "CUT 1 ON FOLD", "SELF", sa=10.0)
front.outline(
    cubic("neck", (0, 85), (32, 42), (58, 12), (85, 0)),
    line("shoulder", (85, 0), (SHOULDER, 30)),
    cubic("armhole", (SHOULDER, 30), (292, 60), (305, 150), (305, 265)),
    cubic("side", (305, 265), (302, 430), (300, 560), (300, BODY_L)),
    cubic("hem", (300, BODY_L), (200, 706), (100, 706), (0, BODY_L)),
    line("cf", (0, BODY_L), (0, 85)),
)

# ---------------------------------------------------------------- BACK ----
back = Piece("BACK", "CUT 1 ON FOLD", "SELF", sa=10.0)
back.outline(
    cubic("neck", (0, 30), (30, 16), (58, 6), (85, 4)),
    line("shoulder", (85, 4), (SHOULDER, 32)),
    cubic("armhole", (SHOULDER, 32), (292, 64), (305, 155), (305, 275)),
    cubic("side", (305, 275), (302, 450), (300, 580), (300, BODY_LB)),
    cubic("hem", (300, BODY_LB), (200, 726), (100, 726), (0, BODY_LB)),
    line("cb", (0, BODY_LB), (0, 30)),
)

# -------------------------------------------------------------- SLEEVE ----
sleeve = Piece("SLEEVE", "CUT 2", "SELF", sa=10.0)
sleeve.outline(
    cubic("cap_f", (0, 0), (-84, 4), (-205, 66), (-230, 178)),
    cubic("side_f", (-230, 178), (-208, 330), (-160, 480), (-140, 620)),
    cubic("cuff", (-140, 620), (-48, 626), (48, 626), (140, 620)),
    cubic("side_b", (140, 620), (160, 480), (208, 330), (230, 178)),
    cubic("cap_b", (230, 178), (205, 66), (84, 4), (0, 0)),
)

# ------------------------------------------------------------ HOOD SIDE ----
hood = Piece("HOOD SIDE", "CUT 2 (MIRROR)", "SELF", sa=10.0)
hood.outline(
    cubic("face", (0, 0), (-6, 70), (0, 150), (10, 215)),
    cubic("neck", (10, 215), (55, 236), (110, 245), (165, 250)),
    cubic("back", (165, 250), (186, 200), (200, 132), (205, 70)),
    cubic("crown", (205, 70), (160, -14), (58, -26), (0, 0)),
)

# ---------------------------------------------------------- HOOD CENTRE ----
hcentre = Piece("HOOD CENTRE", "CUT 1 ON FOLD", "SELF", sa=10.0)
hcentre.outline(
    cubic("top", (0, 0), (22, -4), (44, -4), (66, 0)),
    cubic("right", (66, 0), (62, 62), (58, 122), (54, 182)),
    cubic("bottom", (54, 182), (36, 187), (18, 187), (0, 182)),
    line("fold", (0, 182), (0, 0)),
)

# ---------------------------------------------------------------- CUFF ----
cuff = Piece("CUFF (RIB)", "CUT 2", "RIB 2×2", sa=10.0)
cuff.outline(
    line("top", (0, 0), (230, 0)),
    cubic("r1", (230, 0), (238, 0), (242, 4), (242, 9)),
    line("end", (242, 9), (242, 72)),
    cubic("r2", (242, 72), (242, 77), (238, 81), (230, 81)),
    line("bottom", (230, 81), (0, 81)),
    line("fold", (0, 81), (0, 0)),
)

# ------------------------------------------------------------ HEM BAND ----
band = Piece("HEM BAND (RIB)", "CUT 1 ON FOLD", "RIB 2×2", sa=10.0)
band.outline(
    line("top", (0, 0), (312, 0)),
    line("end", (312, 0), (312, 94)),
    line("bottom", (312, 94), (0, 94)),
    line("fold", (0, 94), (0, 0)),
)

# ------------------------------------------------------- KANGAROO POCKET ----
pocket = Piece("KANGAROO POCKET", "CUT 1", "SELF", sa=10.0)
pocket.outline(
    line("ang_l", (0, 44), (34, 0)),
    line("top", (34, 0), (346, 0)),
    line("ang_r", (346, 0), (380, 44)),
    line("side_r", (380, 44), (380, 190)),
    line("bottom", (380, 190), (0, 190)),
    line("side_l", (0, 190), (0, 44)),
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
    "MEN'S PULLOVER HOODIE",
    "KANGAROO POCKET  ·  RIB CUFF + HEM  ·  THREE-PANEL HOOD  ·  SIZE M  ·  "
    "TRUE 1:1 BLUEPRINT",
    sheet_no="03 / 03")

kit.title_block(sheet, [
    ("GARMENT", "MEN'S PULLOVER HOODIE"),
    ("STYLE", "PULLOVER · 3-PANEL HOOD"),
    ("SIZE", "M / EU 50"),
    ("FABRIC", "BRUSHED FLEECE 320 G/M²"),
    ("SEAM ALLOWANCE", "1.0 CM ALL EDGES"),
    ("STITCH", "301 + 3-THREAD COVER"),
    ("SCALE", "1:1"),
    ("SHEET", "03 / 03"),
], "PROPRIETARY — FITME AI GENERATED DRAFT · ALL DIMENSIONS IN CM UNLESS "
   "NOTED · DO NOT SCALE FROM PRINT · CUT 1 SMALLEST FIRST",
    y0=1180)

# ==========================================================================
# 3.  PLACEMENT
# ==========================================================================
front.place(70, 150)
back.place(430, 150)
sleeve.place(790, 150)
hood.place(1300, 200)
hcentre.place(1300, 560)
cuff.place(70, 930)
band.place(350, 930)
pocket.place(740, 880)

# ==========================================================================
# 4.  PIECE ANNOTATION
# ==========================================================================
# --------------------------------------------------------------- FRONT ----
front.fold(0, 100, 0, 690, "CF FOLD", 14, 600, rotate=-90)
front.add(f'<path d="{front.stitch_path(["neck"], 8)}" class="stitch"/>')
front.add(f'<path d="{front.stitch_path(["hem"], 12)}" class="stitch"/>')
front.grain(180, 250, 620, "STRAIGHT GRAIN")
front.notch("shoulder", 0.4, "C")
front.notch("armhole", 0.42, "A")
front.notch("armhole", 0.55, "A")
front.notch("side", 0.32, "D")
front.notch("neck", 0.5, "F")

# kangaroo pocket placement (centred on CF)
front.add(f'<path d="M0,420 L190,420 L190,610 L0,610" fill="none" '
          f'stroke="{INK}" stroke-width="0.65" stroke-dasharray="6 4"/>')
for py in (420, 610):
    front.add(f'<line x1="6" y1="{py}" x2="20" y2="{py}" stroke="{NOTCH}" '
              f'stroke-width="1.1"/>')
front.text(96, 508, "KANGAROO POCKET", 7.2, anchor="middle", family=MONO,
           fill=MUTED, spacing=0.8)
front.text(96, 524, "CENTRE ON CF · 38 × 19", 6.6, anchor="middle",
           family=MONO, fill=MUTED)
front.text(96, 540, "OPEN EDGES — DOUBLE NEEDLE 0.6", 6.4, anchor="middle",
           family=MONO, fill=STITCH)
front.text(150, 630, "COVERSTITCH HEM 2.5", 7.0, anchor="middle",
           family=MONO, fill=MUTED, spacing=0.5)
front.label(150, 300, "FRONT", "CUT 1 ON FOLD", "SELF",
            ["LENGTH 70.0 · 1/2 CHEST 30.5", "HOOD ATTACH AT NECKLINE"])

# ---------------------------------------------------------------- BACK ----
back.fold(0, 45, 0, 710, "CB FOLD", 14, 620, rotate=-90)
back.add(f'<path d="{back.stitch_path(["hem"], 12)}" class="stitch"/>')
back.add(f'<path d="{back.stitch_path(["neck"], 8)}" class="stitch"/>')
back.grain(180, 250, 640, "STRAIGHT GRAIN")
back.notch("shoulder", 0.4, "C")
back.notch("armhole", 0.42, "B")
back.notch("side", 0.32, "D")
back.notch("neck", 0.5, "F")
back.text(150, 630, "COVERSTITCH HEM 2.5", 7.0, anchor="middle",
          family=MONO, fill=MUTED, spacing=0.5)
back.label(148, 300, "BACK", "CUT 1 ON FOLD", "SELF",
           ["LENGTH 72.0 · 1/2 CHEST 30.5", "YOKE-FREE · CB FOLD"])

# -------------------------------------------------------------- SLEEVE ----
sleeve.grain(0, 110, 560, "STRAIGHT GRAIN")
sleeve.notch("cap_f", 0.42, "A", count=2, gap=9)
sleeve.notch("cap_b", 0.42, "B")
sleeve.notch("cuff", 0.5, "G")
sleeve.notch("side_b", 0.5, "I")
sleeve.text(-206, 300, "EASE 0.8", 7.2, family=MONO, fill=MUTED,
            spacing=0.8, rotate=-90)
sleeve.text(206, 300, "EASE 0.8", 7.2, family=MONO, fill=MUTED,
            spacing=0.8, rotate=-90)
sleeve.text(0, 520, "CUFF ATTACH 22.0 — NO GATHER", 6.8, anchor="middle",
            family=MONO, fill=MUTED, spacing=0.5)
sleeve.label(-190, 300, "SLEEVE", "CUT 2", "SELF",
             ["CAP HT 17.8 · LENGTH 62.0", "BICEP 46.0 · CUFF 22.0"])

# ------------------------------------------------------------ HOOD SIDE ----
hood.grain(110, 90, 200, "GRAIN")
hood.notch("back", 0.5, "E")
hood.notch("neck", 0.5, "F")
hood.notch("face", 0.5, "H")
hood.text(96, 118, "HOOD SIDE", 7.6, anchor="middle", family=MONO,
          weight=700, spacing=1.6)
hood.label(0, 292, "HOOD SIDE", "CUT 2 (MIRROR)", "SELF",
           ["FACE 24.0 · CROWN 25.0 · E—E"])

# ---------------------------------------------------------- HOOD CENTRE ----
hcentre.grain(26, 60, 150, "GRAIN")
hcentre.notch("right", 0.5, "E")
hcentre.notch("bottom", 0.5, None)
hcentre.text(24, 96, "CENTRE", 7.4, anchor="middle", family=MONO,
             fill=MUTED, rotate=-90, spacing=1.2)
hcentre.label(0, 230, "HOOD CENTRE", "CUT 1 ON FOLD", "SELF",
              ["WIDTH 6.6 HALF · CB PANEL"])

# ---------------------------------------------------------------- CUFF ----
cuff.grain(112, 14, 66, "GRAIN")
cuff.add(f'<path d="{cuff.stitch_path(["top"], 10)}" class="stitch"/>')
cuff.add(f'<path d="{cuff.stitch_path(["bottom"], 10)}" class="stitch"/>')
cuff.text(112, 44, "RIB 2×2 · 4.0 FINISHED", 7.0, anchor="middle",
          family=MONO, fill=MUTED, spacing=0.5)
cuff.label(0, 137, "CUFF", "CUT 2", "RIB 2×2",
           ["22.0 CIRC · 8.1 FLAT", "G—G TO SLEEVE HEM"])

# ------------------------------------------------------------ HEM BAND ----
band.grain(150, 12, 82, "GRAIN")
band.fold(0, 0, 0, 94, None)
band.text(156, 42, "RIB 2×2 · 4.7 FINISHED", 7.0, anchor="middle",
          family=MONO, fill=MUTED, spacing=0.5)
band.label(0, 148, "HEM BAND", "CUT 1 ON FOLD", "RIB 2×2",
           ["31.2 + 2.0 RECOVERY", "H—H TO BODY HEM"])

# ------------------------------------------------------- KANGAROO POCKET ----
pocket.add(f'<path d="{pocket.stitch_path(["ang_l", "top", "ang_r"], 14)}" class="stitch"/>')
pocket.add(f'<path d="{pocket.stitch_path(["ang_l", "top", "ang_r"], 26)}" class="stitch"/>')
pocket.grain(190, 40, 150, "STRAIGHT GRAIN")
pocket.text(190, 96, "KANGAROO POCKET", 8.0, anchor="middle", family=MONO,
            weight=700, spacing=1.6)
pocket.label(0, 240, "KANGAROO POCKET", "CUT 1", "SELF",
             ["38.0 × 19.0 · BAG 0.6 TOPSTITCH"])

for pc in (front, back, sleeve, hood, hcentre, cuff, band, pocket):
    P(pc.render())

# ==========================================================================
# 5.  DIMENSIONS
# ==========================================================================
sheet.dim_v(150, 850, 52, "BODY LENGTH 70.0", x_ref=70, size=T_DIM)
sheet.dim_seg((70, 150), (310, 180), "SHOULDER 24.0  (FULL 48.0)", gap=22,
              size=T_DIM)
sheet.dim_v(150, 415, 390, "ARMHOLE DEPTH 26.5", x_ref=375, size=T_DIM)
sheet.dim_h(70, 375, 872, "1/2 CHEST 30.5  ·  FLAT 61.0", y_ref=850,
            size=T_DIM)
sheet.dim_v(150, 255, 500, "NECK DROP 8.5", x_ref=470, size=T_DIM)

sheet.dim_v(150, 870, 752, "BACK LENGTH 72.0", x_ref=735, size=T_DIM)
sheet.dim_h(430, 735, 892, "1/2 CHEST 30.5  ·  FLAT 61.0", y_ref=870,
            size=T_DIM)

sheet.dim_v(150, 770, 1252, "SLEEVE LENGTH 62.0", x_ref=1230, size=T_DIM)
sheet.dim_v(150, 328, 776, "CAP HT 17.8", x_ref=790, size=T_DIM)
sheet.dim_h(790, 1250, 336, "BICEP 46.0  ·  1/2 23.0", size=T_DIM)
sheet.dim_h(1058, 1206, 792, "CUFF OPENING 22.0", y_ref=770, size=T_DIM)

sheet.dim_v(200, 450, 1524, "HOOD HT 25.0", x_ref=1505, size=T_DIM)
sheet.dim_h(1300, 1505, 184, "HOOD DEPTH 20.5", y_ref=200, size=T_DIM)
sheet.dim_h(1300, 1366, 546, "6.6", y_ref=560, size=T_DIM)
sheet.dim_v(560, 742, 1384, "18.2", x_ref=1366, flip=True, size=T_DIM)
sheet.dim_h(70, 312, 1027, "CUFF 24.2 FLAT", y_ref=1011, size=T_DIM)
sheet.dim_v(930, 1011, 330, "8.1", x_ref=312, flip=True, size=T_DIM)
sheet.dim_h(350, 662, 1040, "HEM BAND 31.2 HALF", y_ref=1024, size=T_DIM)
sheet.dim_v(930, 1024, 680, "9.4", x_ref=662, flip=True, size=T_DIM)
sheet.dim_h(740, 1120, 1086, "POCKET 38.0", y_ref=1070, size=T_DIM)
sheet.dim_v(880, 1070, 1136, "19.0", x_ref=1120, flip=True, size=T_DIM)

# ==========================================================================
# 6.  RIGHT COLUMN
# ==========================================================================
kit.legend_panel(sheet, 1560, 124, 394, 300)

kit.schedule_panel(sheet, 1560, 440, 394, 300, [
    ("A—A", "FRONT ARMHOLE", "SLEEVE CAP FRONT", "2 NOTCH"),
    ("B—B", "BACK ARMHOLE", "SLEEVE CAP BACK", "1 NOTCH"),
    ("C—C", "FRONT SHOULDER", "BACK SHOULDER", "1 NOTCH"),
    ("D—D", "FRONT SIDE SEAM", "BACK SIDE SEAM", "1 NOTCH"),
    ("E—E", "HOOD SIDE BACK EDGE", "HOOD CENTRE EDGE", "1 NOTCH"),
    ("F—F", "HOOD NECKLINE", "BODY NECKLINE", "CB + SHLDR"),
    ("G—G", "SLEEVE HEM", "CUFF", "CTR NOTCH"),
    ("H—H", "BODY HEM", "HEM BAND", "CF + SIDE"),
    ("I—I", "SLEEVE UNDERARM", "SELF MATCH", "1 NOTCH"),
])

kit.spec_panel(sheet, 1560, 756, 394, 200, [
    ("CHEST (BODY)", "116.0"), ("LENGTH HPS", "70.0"),
    ("SHOULDER", "48.0"), ("SLEEVE", "62.0"),
    ("BICEP", "46.0"), ("CUFF OPENING", "22.0"),
    ("HEM BAND", "62.4"), ("HOOD HEIGHT", "25.0"),
    ("HOOD DEPTH", "20.5"), ("POCKET", "38 × 19"),
    ("ARMHOLE DEPTH", "26.5"), ("EASE CHEST", "+12.0"),
], title="MEASUREMENT SUMMARY  ·  SIZE M")

kit.notes_panel(sheet, 1560, 972, 394, 200, [
    "01  SEAM ALLOWANCE 1.0 CM ALL EDGES; RIB SEAMS 1.0 CM.",
    "02  STITCH 301 LOCK, SPI 12 (2.1 MM), TKT 120/2.",
    "03  HEMS AND CUFF JOINTS: 3-THREAD COVERSTITCH, 6 MM.",
    "04  TOPSTITCH 0.6 CM ON POCKET, HOOD SEAM AND",
    "     SHOULDER SEAMS; DOUBLE NEEDLE ON NECKLINE.",
    "05  EASE: 0.8 CM PER ARMHOLE SIDE; CAP EASE 1.6 TOTAL.",
    "06  HOOD: 2 SIDE PANELS + CENTRE PANEL, EYELETS AT 6.0",
    "     APART, DRAWCORD 120 CM, CORD ENDS BAR-TACKED.",
    "07  GRAIN: ALL PIECES ON WARP; RIB ON GREATEST STRETCH.",
    "08  NOTCH DEPTH 0.5 CM CUT OUTWARD; MATE A—A TO I—I.",
])

# ==========================================================================
# 7.  WRITE
# ==========================================================================
out_dir = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "patterns")
kit.emit(sheet, out_dir, "03_mens_pullover_hoodie_M",
         "Men's Pullover Hoodie — 2D Pattern Sheet",
         [front, back, sleeve, hood, hcentre, cuff, band, pocket],
         meta={"garment": "Hoodie", "sheet_no": "03 / 03", "size": "M / EU 50",
               "fabric": "Brushed fleece 320 g/m²",
               "garment_key": "Pullover Hoodie", "audience": "men", "category": "outerwear",
               "notes": "Pullover, three-panel hood, rib trims"})
