# fitme-ai · 2D Pattern CAD

Parametric **2D pattern-drafting engine** that emits production-ready vector
pattern sheets (SVG) plus DXF-ready cut files, drafted to CLO 3D CAD conventions.

Everything is generated from geometry — no tracings, no raster art. Curves are
true cubic Béziers, piece outlines are closed, seam allowances are computed as
offset curves, and every measurement arrow is derived from the same draft, so the
sheet can never disagree with itself. (A glossy product render is still not the
deliverable — the **Front / Back** popup draws the garment as two 2D technical
flats from the very same measurements, documented below.)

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
  index.html · app.css · app.js      # viewer UI
  manifest.json                     # sheet + piece metadata (generated)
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
  (length, quarter chest, finished width, fusing) and a **W × H callout in
  cm *and* inches** — dimension arrows on large pieces, an inline
  `× CM / IN` line on strips too thin to carry arrows.
* Type is set at ~1.4× the original drafting size (name 12.5 pt, spec 7.8 pt,
  body 6.6–7.2 pt) and every panel sizes its rows to its own box, so nothing
  overflows its frame.
* Matched seam pairs are coded **A—A … I—I** on the pieces *and* in the
  seam-schedule panel (with notch counts and ease).
* Real dimension arrows: shoulder, armhole depth, chest/hem flats, body length,
  sleeve cap height, sleeve length, bicep, cuff opening, rise, inseam, outseam,
  yoke drop, hood height/depth, pocket sizes.
* Panels: LEGEND · LINE CONVENTIONS, SEAM SCHEDULE — MATCH & EASE,
  MEASUREMENT SUMMARY, NOTES — CONSTRUCTION (seam allowance, stitch type,
  SPI/density, ease, fusing, trims), title block.
* **The sheet is the tailor's single source of truth.** Below the layout it
  carries, on every sheet: a **CUT LIST** (id · piece · cut × · S/A · width ·
  height · cut length · material, totalled), a **STITCH ORDER** (numbered,
  family-specific sequence from lay-out to final press) and a
  **FABRIC & CUTTING** panel (fabric, width, yardage in m and yd, pieces,
  fusing, wadding, seam allowance, block). The right column adds body+garment
  measurements as `cm / in` pairs. Nothing says "see elsewhere" — cut, stitch
  and deliver from this one page.

## Viewer UI

A browser front-end for the generated sheets lives in `patterns/` and is served
by a tiny stdlib dev server (static files + a few JSON endpoints).

```bash
python3 scripts/serve.py                 # → http://localhost:8000/
python3 scripts/serve.py --port 9000     # custom port
```

What the page does:

* left rail — every sheet with thumbnail, piece count and size; hover a card for
  a **✕ delete** button
* stage — the real SVG inlined, so line conventions can be **toggled live**:
  cut · seam allowance · grain · fold · notch · stitch · dims · grid · text
* zoom (scroll / ± / `0` to fit), drag to pan, double-click to zoom in
* right panel — sheet spec, full piece list (`NAME / CUT / MATERIAL`, seam
  allowance, bounding box); **click a piece to zoom to it**
* **+ Create** — opens **CREATE FROM CATALOG straight away** (no drop-down
  menu): audience → category → *origin* chip (all / Korean / Japanese) →
  search → garment → size, then *Generate sheet*. A **Quick** row at the top of
  the dialog still rebuilds the presets (Oxford Shirt, 5-Pocket Jeans, Pullover
  Hoodie, All sheets) and **Rebuild all** (`B`) lives in the header
* **Front / Back** (`V`, the header button or *FRONT / BACK · 2D FLATS* in the
  panel) — two side-by-side **2D technical flats** of the garment on screen:
  `Both / Front / Back`, zoom, **Save SVG**. The flats are drawn server-side from
  the same block options and body chart that draft the pieces, so the silhouette,
  neckline, sleeves, collar, closure, pockets, darts, waistband and fly always
  agree with the sheet. Headless twin: `python3 scripts/preview_flats.py`
* **Delete** — from the rail ✕ or the panel button; a confirm dialog names the
  exact files, then the SVG, DXF and metadata are removed and `manifest.json` is
  rewritten. Deleting everything is fine: the stage shows an empty state and
  **Rebuild all** brings the sheets back
* **Delete all** — the *Delete all (n)* button above the rail clears every sheet
  (SVG + DXF + metadata, `patterns/` UI assets untouched) after a confirm that
  states the sheet and file count; the empty state then offers **Rebuild all**
* Print → A3 landscape PDF of the current sheet; SVG / DXF download buttons

UI type is iPadOS-flavoured: the `-apple-system / SF Pro Text · SF Pro Display`
stack, tight headline tracking, translucent blurred chrome, segmented controls,
10–12 px corner radii, and 44 pt touch targets on coarse-pointer devices (iPad).
The sheet SVGs use the same font stack, so on-device text matches the viewer.

Endpoints (only available through `serve.py`):

| | |
|---|---|
| `GET /api/health` | server alive |
| `GET /api/sheets` | `patterns/manifest.json` (sheets, pieces, bboxes) |
| `GET /api/targets` | what `/api/build` can create |
| `GET /api/catalog` | the garment catalog (audiences, categories, garments, size runs) |
| `POST /api/build` | body `{"target": "all" \| "shirt" \| "jeans" \| "hoodie"}` → `{ok, log, seconds, sheets}` |
| `POST /api/build` | body `{"target": "catalog", "audience": "women", "category": "outerwear", "garment": "Wrap Dress", "size": "M"}` → drafts that garment, returns its `stem` |
| `GET /api/flat/<stem>?view=front\|back` | 2D technical flat (SVG) of one sheet, front or back elevation |
| `DELETE /api/sheets/<stem>` | removes `<stem>.svg/.dxf/.meta.json`, rewrites the manifest |
| `DELETE /api/sheets` | removes **every** sheet (returns the deleted file list) |

Served by any plain static server the page still works read-only — Create and
Delete then explain the CLI command instead of running.

## Catalog generator — any garment, any size

`scripts/patterncad/catalog.json` holds the full garment menu — **2 293 garments**
(≈520–600 per audience) across `men`, `women`, `girl`, `boy` × `outerwear`,
`innerwear`. It spans western tailoring and streetwear, Indian and world
traditional dress, technical/outdoor shells, swim, workwear, martial-arts
uniforms, corsetry, shapewear and every underwear/base-layer variant.

```bash
python3 scripts/build_catalog.py --audience women --category outerwear \
    --garment "Wrap Dress" --size M          # -> patterns/cat_women_outerwear_wrap-dress_M.svg
python3 scripts/build_catalog.py --check     # draft all 2 293 garments, report failures
python3 scripts/preview_flats.py --check     # ... and their front/back flats (0 failed)
```

Sizes: men `S–XL` · women `XS–XL` · girls/boys `4Y–14Y` (nearest size on a miss).

How it works: every garment resolves to a **drafting block** —
`top` (shirt/tee/polo/knit/hoodie/jacket/coat/vest), `pant`, `skirt`, `dress`,
`inner_bottom` (brief/trunk/boxer/thong/compression/shaping), `inner_top`
(vest/cami/compression), `bra`, `slip`, `jumpsuit`, `overalls`, `poncho` — plus
style options (sleeve, neckline, collar, closure, hem, pleats, leg opening …)
driven by keywords in the garment name, and real body measurements per size.

Composite garments are drafted as multiple blocks on one sheet: saree =
blouse + petticoat, lehenga = choli + skirt, anarkali = kurta + churidar,
sharara/gharara = kurta + wide pant, salwar kameez = kurta + salwar,
suit = jacket + trousers, track/sweat/co-ord sets = jacket + trouser,
ski suit = shell + ski pant, wetsuit = suit top + suit leg, school uniform =
shirt + trouser, thermal set = top + bottom, overalls = bib + straps + trousers.

Traditional dress maps to its own shapes rather than a generic top: kilt /
sarong / dhoti / lungi / pareo → wrap skirt, hakama → pleated wide pant,
kaftan / agbada / thobe / jellabiya / robe → long wrap robe, kimono / yukata /
haori → wrap kimono, gi / dobok → wrap gi top, bandhgala / sherwani / achkan →
long mandarin jacket, bundi / sadri / koti / gilet → vest.

### Korean (hanbok) and Japanese (wa) dress

`scripts/patterncad/collections.json` tags every non-western name with its
origin (`Korean` / `Japanese`), which is what the *origin* chips in the Create
dialog filter on. Each family drafts as real pieces, not a renamed shirt:

| name family | sheet |
|---|---|
| `Hanbok`, `Chima-Jeogori`, `Saekdong-Chima` | **JEOGORI** (short wrap top, band collar + hem) **+ CHIMA** (circle skirt, 2 panels, band waist) |
| `Jeogori*`, `Sok-Jeogori`, `Hoegok` | JEOGORI top: cropped body, wrap closure, neck band, long sleeve |
| `Chima`, `Sseugae/Geodeul/Heori/Kkeori/Majeok-Jikryeong-Chima` | CHIMA skirt: `*1.35` length, 1.9 sweep, 2 panels, band waist |
| `Baji`, `Neoreun-Baji`, `Dari-Baji` | BAJI — wide-leg gathered trouser, drawcord waist, cuff |
| `Mompe` | MOMPE — gathered wide culotte, elastic waist, cuff |
| `Durumagi`, `Dopo`, `Cheollik`, `Jungchimak`, `Jikryeong`, `Dallyeong`, `Wonsam`, `Hwarot`, `Dangui` | ROBE — back + 33 cm, wrap front, neck band, **+ WAIST sash** |
| `Baeja`, `Jeonbok`, `Gwaeja`, `Mune-Ate` | BAEJA — sleeveless wrap vest |
| `Magoja`, `Dapja`, `Sang` | MAGOJA — short wrap jacket |
| `Furisode`, `Tomesode`, `Homongi`, `Komon`, `Yukata*`, `Kosode`, `Awase` | KIMONO — long wrap body (back + 33 cm), kimono sleeve, **+ OBI** |
| `Uchikake`, `Shiromuku`, `Hikizuri`, `Junihitoe`, `Mofuku` | ROBE + OBI (formal outer gown) |
| `Haori`, `Hanten`, `Happi`, `Dotera`, `Michiyuki`, `Kappogi` | MAGOJA / jacket |
| `Hakama`, `Tatsuke-Bakama` | pleated wide pant |
| `Jinbei`, `Samue` | top + wide pant set |
| `Juban`, `Nagajuban`, `Hanjuban`, `Hadajuban`, `Susoyoke`, `Koshita` | JUBAN slip (innerwear) |
| `Fundoshi` | brief; `Susoyoke`/`Suteteko`/`Momohiki` → compression bottom |
| `Sokgot`, `Sogeot`, `Sok-Baji`, `Bae-Sok` | inner brief / long drawers |
| `Jeoksam`, `Sok-Jeogori` | inner cami-top with long sleeve |
| `Obi`, `Datejime`, `Koshihimo`, `Sarashi`, `Korin-Belt`, `Kyahan`, `Tekko` | SASH / OBI strip block |

Each generated sheet is a full CAD sheet: cut line + seam allowance, grain
arrows, notches, fold lines, dimensions, seam schedule, measurement summary,
fabric/cutting estimate and construction notes — same furniture as the
hand-drafted preset sheets.

Catalog sheets are written as `patterns/cat_<audience>_<category>_<garment>_<size>.*`
and are git-ignored (generated on demand); `manifest.json` is refreshed after
every build so the viewer lists them.

## Front / back flats — the 2D twin of the sheet

`scripts/patterncad/flat.py` draws the garment twice — a flat **front** elevation
and a flat **back** elevation — from the same spec the blocks are drafted with
(`family`, `parts[].opts`, body chart). Nothing is traced: shoulder slope, chest /
waist / hip widths, armhole depth, sleeve length and angle, neckline shape,
collar, closure, pockets, darts, bands, waistband, fly, pleats and hem are all
computed, so the drawing cannot drift from the cutting sheet.

```bash
python3 scripts/preview_flats.py --stem 01_mens_oxford_shirt_M --view both --out /tmp/shirt
python3 scripts/preview_flats.py --garment "Wrap Dress" --audience women --view back
python3 scripts/preview_flats.py --check      # front + back for all 2 293 garments
```

## The flat agent — five nodes, closed loop, any pattern

`scripts/patterncad/agent/` turns a drafted sheet into production flats without
a human in the loop. It is a graph of five nodes, run as a retrying loop by
`pipeline.py`:

| node | module | job |
| --- | --- | --- |
| 1 | `manifest_node.py` | parse the sheet sidecar (`geometry`, piece specs, labels, stitch / hardware notes) into a strict **Garment Feature Manifest** — garment, category, size, fabric, every piece with its cut quantity and size, and the make-up cues (`2 ROWS 0.6`, `HEM 1.2 - TWIN NEEDLE`, `1 BH`, `CUT 7`, …) |
| 2 | `assembly.py` | map the manifest onto a **Front / Back layer graph** in real-world millimetres — silhouette, seams, topstitch, collar, placket, pockets, fly, hardware — each layer with an id, a kind and a documented z-order |
| 3 | `render.py` | draw the layer graph as orthographic SVG: silhouette / structural seam solid 1.45 px, topstitch dashed 0.7 px offset from the seam, vector glyphs for buttons, buttonholes, rivets and bar tacks; nothing is scaled, so every sub-component keeps its drafted proportion |
| 4 | `critic.py` | deterministic checklist against the manifest (`back_yoke_present`, `coin_pocket_size`, `belt_loop_count == 7`, `back_pockets_count`, `hem_twin_needle_present`, `metadata_matches_header`, …); defects come back as structured hints and the loop re-renders, 3–5 attempts |
| 5 | `pipeline.py` | at ≥ 95 % pass (or when the retry budget is spent) export `<stem>.flat-front-back.svg` plus `<stem>.qa-audit.json` — every piece, layer id, pass/fail and the attempt log |

Trousers assemble from the sheet's own legs, yoke and waistband; tops from the
drafted body panels, sleeves, cuffs, collar, placket and trims; a dress joins
its drafted skirt at the waistband. When a sheet carries no exported geometry
the agent drafts the resolved spec instead and marks the report accordingly.

```bash
python3 scripts/flat_agent.py --stem 02_mens_5pocket_jeans_W32   # one sheet
python3 scripts/flat_agent.py --all                              # every sheet
python3 scripts/flat_agent.py --stem 01_mens_oxford_shirt_M --manifest
python3 scripts/flat_agent.py --stem 02_mens_5pocket_jeans_W32 --json
```

The viewer runs the same loop:

| endpoint | returns |
| --- | --- |
| `GET /api/flat/<stem>?view=front\|back` | the agent's elevation for the live preview card |
| `GET /api/agent/<stem>` | verdict, score, retries, checklist, layers, metadata |
| `GET /api/audit/<stem>` | the full QA report |
| `GET /api/export/<stem>` | `flat-front-back.svg` (both views, one document) |

The flat modal shows a QA badge (score + pass/review) and a drawer listing every
check, green or red, straight from the audit.

## Fit checks — pieces that agree with each other

`scripts/patterncad/fitcheck.py` measures the emitted geometry the way a sample
room would:

* **sleeve cap ↔ armhole** — the cap is solved numerically so its arc matches the
  drafted front + back armhole (target +3 % cap ease; worst case across the
  catalog is **0.88 %**);
* **collar / neck band ↔ neckline** — lengths come from the drafted neck edges,
  not from the body chart;
* **cuff band ↔ sleeve opening**, plus a guard against pieces too small to cut.

`build_catalog.py --check` prints `0 failed · N fit warnings` and the worst cap
deviation, so a regression in the blocks shows up immediately.

## Regenerate

```bash
python3 scripts/build_all.py        # all three sheets + patterns/manifest.json
python3 scripts/build_shirt.py      # or one at a time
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
