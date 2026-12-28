# fitme-ai · 2D Pattern CAD

Parametric **2D pattern-drafting engine** that emits production-ready vector
pattern sheets (SVG) plus DXF-ready cut files, drafted to CLO 3D CAD conventions.

Everything is generated from geometry — no tracings, no raster art, no 3D views.
Curves are true cubic Béziers, piece outlines are closed, seam allowances are
computed as offset curves, and every measurement arrow is derived from the same
draft, so the sheet can never disagree with itself.

```
scripts/
  patterncad/
    core.py      # geometry engine: edges, offsetting, notches, grain, labels, DXF writer
    sheet.py     # blueprint sheet: grid, frame, rulers, dimensions, legend glyphs
    kit.py       # reusable sheet furniture: header, title block, panels, emit()
  build_shirt.py     # Men's Classic Oxford Shirt   (SHEET 01 / 03)
  build_jeans.py     # Men's 5-Pocket Denim Jeans    (SHEET 02 / 03)
  build_hoodie.py    # Men's Pullover Hoodie         (SHEET 03 / 03)
  build_all.py
patterns/
  01_mens_oxford_shirt_M.svg / .dxf
  02_mens_5pocket_jeans_W32.svg / .dxf
  03_mens_pullover_hoodie_M.svg / .dxf
```

## Sheets

| Sheet | Garment | Pieces | Size |
|---|---|---|---|
| 01 | Classic button-front Oxford shirt | 10 (front, back, yoke, collar, collar stand, sleeve, cuff, sleeve placket, front placket, chest pocket) | M / EU 50 |
| 02 | 5-pocket denim jeans | 11 (front leg, back leg, back yoke, waistband, fly, fly shield, pocket bag, coin pocket, back pocket, belt loop, pocket facing) | W32 / L32 |
| 03 | Pullover hoodie | 8 (front, back, sleeve, hood side, hood centre, rib cuff, rib hem band, kangaroo pocket) | M / EU 50 |

## Line conventions (identical on every sheet)

| Convention | Meaning |
|---|---|
| Solid dark 1.15 | **Cut line** — exact piece perimeter |
| Grey dashed 7/4 | **Seam allowance** — offset curve, 1.0 cm (1.2–1.5 cm on hems, labelled per piece) |
| Blue double arrow | **Straight of grain** — warp direction |
| Dark dash-dot | **Fold line** / place-on-fold edge |
| Red ticks | **Notches** — perpendicular to the seam, one per match code |
| Green dash | **Stitch / topstitch** run (0.2 / 0.6 cm from edge) |
| Circles + slots | **Buttons + buttonholes**; squares = **zipper stops** |

## Sheet content

* Landscape blueprint on white, faint 100 mm measurement grid, 1:1 true-size
  scale bar, cm rulers along the frame, registration marks.
* Every piece carries `NAME / CUT QTY / MATERIAL` plus draft data
  (length, quarter chest, finished width, fusing).
* Matched seam pairs are coded **A—A … I—I** on the pieces *and* in the
  seam-schedule panel (with notch counts and ease).
* Real dimension arrows: shoulder, armhole depth, chest/hem flats, body length,
  sleeve cap height, sleeve length, bicep, cuff opening, rise, inseam, outseam,
  yoke drop, hood height/depth, pocket sizes.
* Panels: LEGEND · LINE CONVENTIONS, SEAM SCHEDULE — MATCH & EASE,
  MEASUREMENT SUMMARY, NOTES — CONSTRUCTION (seam allowance, stitch type,
  SPI/density, ease, fusing, trims), title block.

## Regenerate

```bash
python3 scripts/build_all.py        # or an individual builder
```

No third-party dependencies — plain Python 3, standard library only.

## DXF

`write_dxf()` emits an R12 ASCII file in millimetres with one layer per line
convention — `CUT`, `SEAM_ALLOWANCE`, `GRAIN`, `FOLD`, `NOTCH`, `STITCH` — so
the cut file drops straight into CLO 3D, Gerber, Optitex or Lectra without
re-tracing. Piece placement on the sheet is preserved (sheet coordinates).

## Extending

Add a garment by drafting its `Piece` outlines (named `line`/`cubic` edges),
placing them with `piece.place(x, y)`, annotating (`notch`, `grain`, `fold`,
`stitch_path`, `label`) and calling `kit.emit()`. Sheet furniture, legend,
schedule, spec and notes panels come from `patterncad.kit`.
