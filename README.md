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

What the page does — **one centred console, four pictogram steps, no words**:

* **step 1 · who** — four silhouettes (men / women / boy / girl)
* **step 2 · which group** — outerwear or innerwear
* **step 3 · which garment** — one glyph per garment, 24 to a page
  (`◂ ▸` and ↑↓ page it, the magnifier opens a local filter — the only text
  input on the page), the whole 2 293-garment catalog
* **step 4 · which size** — a pip ladder (one pip = XS, two = S, …), audience
  aware; no letters
* **▶** runs `POST /api/generate` for exactly that one garment, then the console
  shows the **2D pattern sheet** and, under it, the **front and back 2D flats**
  (`/api/flat/<stem>?view=front|back`) side by side, each pane carrying the
  Step-2 / Step-3 gate lamp
* the icon bar under the drawing: **copy log** · save the sheet SVG · save the
  front/back flats · save the DXF · zoom − · zoom + · **create again**. The
  copy button puts the whole validation log (both gates, all three engines,
  every retry with its defects, the files written) on the clipboard; on a
  refused run the same button copies the run that failed, which is the one you
  actually want
* **create again** (the circular arrow) throws the run away and returns to
  step 1 — nothing is kept: no sheet rail, no manifest replay, no
  `localStorage`, no cached drawing. Reload and you start at step 1 again
* a run that stops at a gate shows a cross instead of a drawing, a red lamp in
  the header and the log button — never a stale or invented sheet

The pictograms are **real drawings, not abstractions**: each person and each
garment is a black-and-white ink plate in `patterns/icons/<key>.webp` — 256 px,
greyscale, trimmed to the ink and re-squared on white, **under 5 KB each**
(1.9–4.9 KB; the whole set is ~70 KB). `scripts/icon_plates.py` produces them
from the raw drawings: it forces the paper to pure white, squares the plate and
walks the quality ladder until the file fits the byte budget, so nothing can
ship oversized.

The plates are `mix-blend-mode: multiply` on cream, so the white paper
disappears and only the line work sits on the console — a man reads as a man, a
blazer reads as a blazer. Choosing one inverts the plate into a paper-on-ink
negative.

All **25 keys** are drawn: `man · woman · boy · girl` and `tee · shirt ·
hoodie · blazer · coat · dress · skirt · jeans · trousers · shorts · jumpsuit ·
bra · brief · slip · robe · poncho · apron · sash · sock · swim · hat`. Every one
of the 2 293 catalog garments resolves to one of them — the rule table plus a
suffix pass (`"Bishop-Sleeve Top"` → tee, `"Half-Tight"` → trousers, `"Tsumugi"`
and the kimono ranks → robe …) leaves **zero** garments on the abstract
fallback. Variants of a family deliberately share the family plate (all 75 bra
cuts show the bra); hovering names the exact one.

### The icon agent

A plate should not need a human every time a family is added, so
`scripts/icon_agent.py` keeps `patterns/icons/` complete and inside the byte
budget on its own:

* **plan** — compare `icons.js` against `patterns/icons/_cache.json`, skip what
  is already cached and verified, resume wherever the last run stopped
* **draw** — ask a backend, best first: `images` (any OpenAI-compatible
  `/v1/images/generations` — sd.cpp, LocalAI, a ComfyUI bridge; SD-Turbo at
  512 px fp16 peaks ≈1.6 GB), `llm` (any OpenAI-compatible chat model that can
  emit SVG — Qwen2.5-Coder-0.5B Q4_K_M ≈400 MB, TinyLlama-1.1B Q4 ≈700 MB, both
  comfortably inside 2 GB), or `sketch` (built-in deterministic vector art, no
  model and no network — what runs on a bare machine)
* **gate** — a candidate must be a well-formed SVG of real primitives, put
  0.4–45 % ink on the canvas, keep 3 px clear of the frame, compress under 5 KB,
  and not overlap an existing plate (32 × 32 ink mask; IoU > 0.90 means "the
  same drawing")
* **repair** — a rejection becomes the next prompt ("the drawing bleeds off the
  canvas"), up to `--retries`; after that the key is quarantined with its reason
* **remember** — the plate lands as WebP and `_cache.json` records file,
  sha256, bytes, mask, backend, model, attempts and timestamp. Commit both: that
  is what makes the set static and reusable, and makes the next run a no-op

```bash
python3 scripts/icon_agent.py --status      # cached / missing, with sizes
python3 scripts/icon_agent.py               # draw whatever is missing
python3 scripts/icon_agent.py --verify      # icons.js ↔ cache ↔ disk, and the budget
python3 scripts/icon_agent.py --selftest    # prove the gate rejects bad drawings
FITME_ICON_LLM=http://127.0.0.1:8080 python3 scripts/icon_agent.py --backend llm
FITME_ICON_IMAGE=http://127.0.0.1:8080 python3 scripts/icon_agent.py --backend images
```

Env: `FITME_ICON_LLM` / `FITME_ICON_MODEL` / `FITME_ICON_LLM_KEY` for SVG
models, `FITME_ICON_IMAGE` / `FITME_ICON_IMAGE_MODEL` / `FITME_ICON_IMAGE_KEY`
for diffusion endpoints. Nothing to install: the rasteriser is the resvg copy
the repo already vendors. `--hard-ram 2048` pins the agent's own address space
to prove the 2 GB claim, and it reports peak RSS whether or not you ask.

Plates drawn by hand are protected — `--force` will not overwrite a `seed`
entry, only `--allow-seed` will.

The viewer runs the same worker lazily: a tile whose plate is not on disk shows
its bit glyph and calls `POST /api/icons/run` once for that key, then swaps the
drawing in when the agent reports it. `GET /api/icons` reports coverage, bytes
and which backends are configured.

**Names arrive on demand.** Hover or keyboard-focus any tile, button or gate
lamp and a letterpress plaque drops out underneath it with the name — below the
icon normally, flipped above when it sits low on the screen. Nothing is
lettered at rest, so the console stays wordless until you ask.

The chrome is deliberately retro and **icon only**: hard 3 px ink borders, a
`10 px 10 px` offset shadow, scanline paper, an inverted tile for the current
choice, and a lamp that runs `amber → green / red`. Every control carries
`aria-label` plus the plaque text, and the whole flow is keyboard-walkable
(`←` / `→`, `Enter`, `Esc`, `↑`/`↓` to page the grid), with an `aria-live`
announcer.

UI typeset is a local monospace stack (no webfonts, no CDN), so the page renders
offline. Everything lives in `patterns/index.html`, `app.css`, `icons.js` (the
16 × 16 bit-matrix glyph set) and `app.js`.

The JSON endpoints below are what the console talks to; the manifest-driven
`/api/sheets` feed still exists for scripts, but the UI no longer lists sheets.

Endpoints (only available through `serve.py`):

| | |
|---|---|
| `GET /api/health` | server alive |
| `GET /api/sheets` | `patterns/manifest.json` (sheets, pieces, bboxes) |
| `GET /api/targets` | what `/api/build` can create |
| `GET /api/catalog` | the garment catalog (audiences, categories, garments, size runs) |
| `POST /api/build` | body `{"target": "all" \| "shirt" \| "jeans" \| "hoodie"}` → `{ok, log, seconds, sheets}` |
| `POST /api/generate` | body `{"audience": "men", "category": "outerwear", "garment": "Jeans", "size": "32", "fabric": "Denim 12 oz"}` → strictly on-demand run: Step 2 master sheet must score ≥ 95, then Step 3 flats must score ≥ 95. Returns `{ok, state, stem, score, step2_score, step3_score, retries, log, detail_log, log_endpoint, pattern_report, flat_report}`; nothing is emitted for a rejected run |
| `GET /api/log/<stem>` | the full, copyable validation log of one garment creation (text + line count; 404 when the sheet has no reports) |
| `GET /api/flat/<stem>?view=front\|back` | 2D technical flat (SVG) of one sheet, front or back elevation |
| `DELETE /api/sheets/<stem>` | removes `<stem>.svg/.dxf/.meta.json`, rewrites the manifest |
| `DELETE /api/sheets` | removes **every** sheet (returns the deleted file list) |

Served by any plain static server the page still works read-only — Create and
Delete then explain the CLI command instead of running.

## Step-by-step: sheet + front/back flats

The exact call chain — spec → pieces → sheet → Step-2 gate → flats → Step-3 gate — with the file and function behind every step, the artifacts written at each one and the commands to reproduce and verify them, is in [`docs/2D-PIPELINE.md`](docs/2D-PIPELINE.md).

## Generation workflow — two hard gates, two engines each

Every sheet in the viewer is either a checked-in example or the result of an
explicit run. A run exists only because a user picked **garment + size + fabric**
and pressed *Generate sheet*: `POST /api/generate` →

1. **Step 2 — master 2D pattern** (`scripts/patterncad/agent/master.py`):
   the drafting node draws a fresh parametric sheet, then
   `agent/standards.lookup()` assembles the web-cited reference for that garment
   (piece list with cut quantities, construction, stitching, hardware, parity
   pairs, size baseline) and the deterministic rubric
   (`agent/pattern_validator.py`) scores the sheet 0–100 over
   **completeness 35 / conventions 20 / dimensions 30 / callouts 15**.
   Below 95 the defect report (missing piece, wrong cut qty, missing grainline or
   notch, seam-length mismatch, missing callout) is fed back:
   `agent/augment.py` drafts the missing trim from the same body chart, the
   validator's `patch()` fixes what is honestly fixable, and the sheet is
   re-scored — up to 3 attempts. Still under 95 → `FAILED VALIDATION`, no master
   sheet and no DXF is written, and **Step 3 never runs**.
2. **Step 3 — stitched flats**: only after Step 2 passes, the flat node reads the
   approved manifest (same stem, size, fabric, style id) and renders the front /
   back technical flats; `agent/flat_validator.py` re-audits **1:1 piece parity
   with Step 2** plus the web flat standards (silhouette, CF/CB, yokes, darts and
   pleats, topstitch schedule, bar tacks / rivets / buttons / buttonholes /
   zipper stops, size + fabric + style labels) on the same 95 mark, drawing any
   repair as real ink — a missing pocket as a pocket in the view it belongs to,
   hardware as glyphs on the garment, callouts captioned in the legend band.

### Dual-engine validation — deterministic math, then the designer brain

A gate verdict is `min()` over two independent engines: the deterministic maths
and the multimodal **brain** (`agent/brain.py`, `agent/snapshot.py`,
`agent/precheck.py`). Both must reach 95; the report keeps all three numbers, so
a sheet that scrapes through one engine and is rejected by the other is visible
rather than rounded away.

| engine | proves |
|---|---|
| deterministic pre-check (binary) | SVG well formed + viewBox + ink; DXF `ENTITIES` + geometry; piece count > 0 and named pieces present; 1.0 cm seam allowance on every closed cut path; grainline vector inside the piece; notch pairs matching the seams they mark; header/footer metadata in sync with the manifest (size, fabric, style id); family conventions (yokes, waistband button extension, sleeve cap ≈ armhole + ease, outseam/side naming) |
| deterministic rubric | completeness / conventions / dimensions / callouts (Step 2) and piece parity / silhouette / stitching / hardware / labels (Step 3) |
| brain critic | the rendered PNG **plus** the vector snapshot, the manifest and the web-cited standards, judged as a senior technical designer |

**What the brain is given.** Not SVG path soup — `agent/snapshot.py` renders the
sheet with resvg (`FITME_RESVG`, `scripts/rasterize.js`) to a PNG data URL and
summarises the vector side in JSON: path count, mesh/dense-chain flags relative
to the viewBox diagonal, notch / stitch / hardware counts, ink coverage by band,
front-vs-back silhouette scale parity, panel geometry, and the ink each report
line refers to. The payload is `{image, snapshot, manifest, standard, sources}`.

**The rubric** is strict JSON, four families of 25: `piece_completeness`,
`geometric_and_visual_accuracy`, `stitching_and_construction_fidelity`
(grainlines, folds, notches, seam allowance on the sheet; J-stitch, twin-needle
hem, double-row topstitch, bar tacks, rivets, buttonholes on the flat),
`clo3d_and_enterprise_compliance` (Step 2: this is the sole master cutting
sheet; Step 3: 1:1 parity with Step 2).

**The loop.** `{total_score, subscores, passed, defects[{severity,
piece_or_view, issue, fix_instruction}], web_sources_used}` comes back;
`brain.fixes()` maps each `fix_instruction` onto a concrete patch kind
(`add_piece`, `seam_allowance`, `grain`, `notch`, `seam_notch`, `callout`,
`hardware`, `stitch`, `label`, `missing_feature`), the deterministic patch layer
draws it, and the brain re-runs — up to three rounds. A defect with no honest
repair blocks the gate; nothing is scored up by writing a claim on the sheet.

```
FITME_LLM_ENDPOINT   OpenAI-compatible /chat/completions URL
FITME_LLM_API_KEY    bearer token for it
FITME_LLM_MODEL      model id (default gpt-4o)
FITME_RESVG          path to the node resvg rasteriser (optional)
```

Without an endpoint — or if the call fails — the brain falls back to the local
vision engine and marks itself `engine: "local-vision"`. It measures structure
(piece ink, view parity, panel scale, mesh detection, ink coverage, callouts),
not taste, and the report never presents it as an LLM verdict that did not
happen. `python3 scripts/check_brain.py` stands up a stub OpenAI-compatible
server and proves the contract end to end: vision payload, tool round-trip,
rubric clamp, pass/block gating, snapshot file, cited sources, the local-vision
fallback, and the precheck rejections.

Both steps leave an audit trail next to the sheet:

```
patterns/gen_<audience>_<category>_<garment>_<size>.pattern-validation-report.json
patterns/gen_<audience>_<category>_<garment>_<size>.flat-validation-report.json
patterns/gen_<audience>_<category>_<garment>_<size>.brain-step2.png
patterns/gen_<audience>_<category>_<garment>_<size>.brain-step3.png
```

Each report carries the web reference sources (title + URL, with a live
reachability probe when the network allows it), the per-engine scores
(`deterministic`, `precheck`, `brain`), the itemised pass/fail checks, every
attempt with the brain's defects, and the retry count. The viewer reads them
through `GET /api/brain/<stem>`; `POST /api/generate` returns the same numbers
plus the brain snapshot path. `python3 scripts/check_gates.py` proves the gates
bite (a doctored standards list is rejected, Step 3 is blocked when Step 2
fails, no master sheet is emitted for a rejected run) and that a normal run
passes honestly.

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
python3 scripts/icon_plates.py --check       # verify every pictogram is under 5 KB
python3 scripts/icon_agent.py --verify       # ... and that the icon cache agrees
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

## Node 0 — web reference & construction researcher

`scripts/patterncad/agent/research.py` runs before the parser. It asks one
question: *does the draft in hand already carry what we need to draw this
garment?* It looks the answer up in
`agent/default_material_profiles.json` — a local knowledge base of families
(`pant`, `top`, `dress`) and garment types (jeans, oxford shirt, hoodie, wrap
dress) with their pieces, construction, stitching, hardware, measurements and
grading.

**Trigger.** Research runs when the garment type is not in the local profiles
(`"Double-Breasted Blazer"`, `"Kurta"`, `"Furisode"`, `"Tuxedo Jacket"` …), when
a known type parses to fewer than three pieces or carries no seam / topstitch /
hardware cue at all, or when the target size has no baseline measurement.

**Permitted scope — structured apparel facts only**

| group | what is collected |
| --- | --- |
| `pieces` | standard piece list + cut quantities |
| `construction` | yokes, darts, pleats, pockets, fly, plackets, collars, cuffs, vents, linings |
| `stitching` | topstitch paths, two-row seams, twin needle, bar tacks, hem type |
| `hardware` | buttons, button columns + size, buttonholes, rivets, zipper stops |
| `measurements` / `grading` | baseline body sizes (`W32`, `L32`, `M`) and increments |

**Grounding rules, enforced in code**

* every fact is written with `"source": "web_research_baseline"` and the URL it
  came from; `research_grounded` fails the QA run if a filled fact has no URL;
* no images, drawings or traced artwork are stored or reused — fetched pages are
  reduced to text with image/figure tags stripped, and the gate asserts nothing
  image-shaped can reach a profile;
* researched numbers never overwrite something the drafter measured — they only
  fill what is missing, then feed `assembly` (which draws the buttons, lapels,
  pockets, yokes, darts, vents, slits, overlap parametrically from those
  millimetres) and the same SVG renderer. Nothing is redrawn from a picture;
* results are cached per garment type in `reference-research.json`, so the same
  type is never looked up twice (TTL `FITME_RESEARCH_TTL_DAYS`, default 30).

Providers run in order: live search (`FITME_RESEARCH_ENDPOINT` with `{q}`;
`FITME_RESEARCH_OFFLINE=1` disables the network entirely), then the versioned
cited corpus `agent/web_reference_corpus.json` (Minerva Patterns on tailored
blazers, Dreams & Designs on kurta yokes/plackets/slits, The Garment Atlas on
kimono panels, Sizeguide.net on jeans sizing), then nothing — and the gaps are
reported instead of invented.

```bash
python3 scripts/research_agent.py --garment "Double-Breasted Blazer" --size M
python3 scripts/research_agent.py --stem 02_mens_5pocket_jeans_W32
python3 scripts/research_agent.py --cache      # what is cached locally
python3 scripts/research_agent.py --check      # trigger + grounding gate
python3 scripts/research_agent.py --garment Kurta --online   # live provider
```

`--check` is the gate: known types must stay quiet, unfamiliar types must
trigger and be served by a cited profile, every filled fact must carry a URL, no
image data may appear, and the second run must come from cache.

The viewer exposes it three ways: `GET /api/research/<stem>[?force=1]` for the
document itself, the `research` block in `GET /api/agent/<stem>`, and a *node 0*
row at the top of the flat modal's audit drawer (with the source links) plus a
`RESEARCHED n FACTS · m SOURCES` line in the modal footer.

## The flat agent — six gates, closed loop, any pattern

`scripts/patterncad/agent/` turns a drafted sheet into production flats without
a human in the loop. It is a graph of nodes — a researcher, then four drafting/QA nodes —
run as a retrying loop by `pipeline.py`:

| node | module | job |
| --- | --- | --- |
| 1 | `manifest_node.py` | parse the sheet sidecar (`geometry`, piece specs, labels, stitch / hardware notes) into a strict **Garment Feature Manifest** — garment, category, size, fabric, every piece with its cut quantity and size, and the make-up cues (`2 ROWS 0.6`, `HEM 1.2 - TWIN NEEDLE`, `1 BH`, `CUT 7`, …) |
| 2 | `assembly.py` | map the manifest onto a **Front / Back layer graph** in real-world millimetres — silhouette, seams, topstitch, collar, placket, pockets, fly, hardware — each layer with an id, a kind and a documented z-order |
| 3 | `render.py` | draw the layer graph as orthographic SVG: silhouette / structural seam solid 1.45 px, topstitch dashed 0.7 px offset from the seam, vector glyphs for buttons, buttonholes, rivets and bar tacks; nothing is scaled, so every sub-component keeps its drafted proportion |
| 4 | `critic.py` | deterministic checklist against the manifest (`back_yoke_present`, `coin_pocket_size`, `belt_loop_count == 7`, `back_pockets_count`, `hem_twin_needle_present`, `metadata_matches_header`, …); defects come back as structured hints and the loop re-renders, 3–5 attempts |
| 4b | `verify.py` | **measures the drawing back against the facts** — see below; a run is only complete when this clears 95 % too |
| 5 | `pipeline.py` | on a verified run export `<stem>.flat-front-back.svg` plus `<stem>.qa-audit.json` — every piece, layer id, pass/fail, fact row and the attempt log |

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
| `GET /api/log/<stem>` | the full, copyable validation log of one garment creation (text + line count; 404 when the sheet has no reports) |
| `GET /api/flat/<stem>?view=front\|back` | the agent's elevation for the live preview card |
| `GET /api/agent/<stem>` | verdict, score, accuracy, `complete`, fact rows, retries, checklist, layers, metadata, research |
| `GET /api/audit/<stem>` | the full QA report |
| `GET /api/export/<stem>` | `flat-front-back.svg` — **409** unless the run is verified to 95 % (`?force=1` overrides) |

The flat modal shows a QA badge (score + pass/review) and a drawer listing every
check, green or red, straight from the audit.

## Nothing is "done" under 95 % — Node 4b, fact verification

`critic.py` asks *is the checklist satisfied*; `verify.py` asks the harder
question: **is every number we claim actually in the drawing, and is every
number we drew actually sourced?** It re-measures the finished layer graph in
millimetres and reconciles it against the manifest.

| family | what is checked | example rows |
| --- | --- | --- |
| `baseline` | the body measurements used to draft came from the size chart, not invented | `baseline_waist: body 840 == size chart 840 (mm)` |
| `piece` | every piece is named and carries a cut quantity; `piece_count` matches the list | `pieces_cut_qty 11/11` |
| `dimension` | a stated value equals the drawn bbox, ±6 % or 3 mm | `waistband_height 65.0 mm vs drawn 65.0 mm` · `yoke_drop 100.0 vs 103.0` · `back_pocket_w 150.0 vs 148.0` |
| `count` | counts drawn vs counts stated | `belt loop_count 7 vs 7` · `sleeves cut 2 vs 2 drawn` |
| `construction` | the layer a cue implies exists | `fly_drawn`, `yoke_drawn`, `hem_twin_needle_rows 2` |
| `provenance` | every researched fact is tagged and carries its URL | `source_back_yoke · local_profile` |

Facts with no measurable counterpart are listed as **unverifiable** and excluded
from the score — never counted as a pass — so a garment cannot buy its 95 % with
facts nothing can check. The run is complete only when

```
critic score >= 95 %   AND   fact accuracy >= 95 %   AND   >= 3 measurable facts
```

Anything else is reported as `INCOMPLETE`: `export()` writes no SVG and no audit,
`flat_agent.py` exits non-zero, and `GET /api/export/<stem>` answers **409** with
the unverified fact ids (`?force=1` downloads an unverified draft anyway).

```bash
python3 scripts/verify_gate.py --check                                   # the gate
python3 scripts/verify_gate.py --stem 02_mens_5pocket_jeans_W32          # 22 facts
python3 scripts/flat_agent.py --stem 02_mens_5pocket_jeans_W32 --verify  # same, via the agent
```

`verify_gate.py --check` proves the gate can bite: it corrupts a manifest
(waistband 9.5 cm, nine belt loops), asserts the accuracy drops under the mark
with those two rows failing, asserts `export()` then writes nothing, and asserts
a garment the drafter cannot satisfy (a space suit) comes out INCOMPLETE.

Current run, all six sheets:

```
01_mens_oxford_shirt_M            score 100%  facts 100%  (11/11)  PASS
02_mens_5pocket_jeans_W32         score 100%  facts 100%  (22/22)  PASS
03_mens_pullover_hoodie_M         score 100%  facts 100%  ( 9/9)   PASS
cat_men_outerwear_oxford-shirt_M  score 100%  facts 100%  (18/18)  PASS
cat_women_outerwear_furisode_M    score 100%  facts 100%  (11/11)  PASS
cat_women_outerwear_wrap-dress_M  score 100%  facts 100%  (10/10)  PASS
```

The badge in the viewer shows both marks (`QA 100% · VERIFIED 100% · COMPLETE`,
red `INCOMPLETE` when either mark is missed) and the drawer lists the fact rows
under a *node 4b* heading, unverified ones first.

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

The checkers, in the order the CI runs them:

```bash
python3 scripts/check_gates.py          # Step 2 -> Step 3 gates bite, and pass honestly
python3 scripts/check_brain.py          # dual-engine contract, against a stub model
python3 scripts/verify_gate.py --check  # every sheet complete, facts verified
python3 scripts/flat_agent.py --all     # every sheet's flat passes its own audit
python3 scripts/preview_flats.py --check  # all 2 293 catalog flats render and agree
python3 scripts/build_catalog.py --check  # all 2 293 catalog garments draft
```

`flat_agent.py --all` audits the checked-in and catalog sheets; on-demand `gen_*`
sheets are gated by the dual engine, so pass `--include-generated` to audit those
too.

No third-party dependencies — plain Python 3, standard library only. The brain
needs an OpenAI-compatible endpoint (or it falls back to local vision), and the
PNG snapshot needs `node` with `@resvg/resvg-js` (`scripts/rasterize.js`).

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
