# How a 2D pattern sheet and its front/back flats are made

This is the exact path the current code walks, from *"I picked a garment"* to
*two files on disk*:

```
patterns/<stem>.svg                   the master 2D pattern sheet (cutting)
patterns/<stem>.flat-front-back.svg   the 2D front + back technical flats
patterns/<stem>.dxf                   the same pieces as DXF (CLO / CAD)
+ sidecars: .meta.json  .qa-audit.json  .pattern-validation-report.json
            .flat-validation-report.json  .brain-step2.png  .brain-step3.png
```

Nothing is cached, nothing is generated on boot, and nothing is written until a
gate says ≥ 95. A run exists only because someone asked for one garment, one
size, one fabric.

---

## 0. Choose an entry point

All four entry points call the same two functions (`master.build_step2` →
`master.build_step3`), so the output is identical.

**HTTP (what the viewer uses)**

```bash
python3 scripts/serve.py --port 8000 --host 0.0.0.0
curl -X POST localhost:8000/api/generate \
     -H 'Content-Type: application/json' \
     -d '{"garment":"Graphic T-Shirt","audience":"men","category":"outerwear","size":"M"}'
```

**Python**

```python
import sys; sys.path.insert(0, "scripts")
from patterncad.agent import master
r = master.generate("men", "outerwear", "Graphic T-Shirt", "M")
print(r["state"], r["pattern_report"]["score"], r["flat_report"]["score"])
```

**CLI — one sheet only (builds the pattern sheet, writes the sidecar)**

```bash
python3 scripts/build_catalog.py --garment "Graphic T-Shirt" \
        --audience men --category outerwear --size M
```

**CLI — audit a whole catalog without writing anything**

```bash
python3 scripts/build_catalog.py --check              # 2293 garments, sheets
python3 scripts/preview_flats.py --check              # 2293 garments, flats
```

`POST /api/generate` returns `{state, step, stem, step2_score, step3_score, ...}`;
`state` is `PASSED (>=95%)` only when **both** gates passed.

---

## 1. Step 1 — the garment becomes a spec

`patterncad/garments.py :: resolve(garment, audience, category, size)`

1. The name is looked up in the catalog (`catalog.garments(aud, cat)`) so case
   and spacing drift from a URL still resolve.
2. `measure.chart(aud, size)` gives the body chart in mm (chest, waist, hip, back
   length, sleeve, neck, rise, inseam, outseam…). `measure.nearest_size` pins the
   size label that is actually used.
3. `_resolve_parts()` turns the garment *name* into construction:

   ```
   parts   = [{"family": "top", "opts": {...}, "prefix": ""}]
   opts    = collar, sleeve, closure, hem, pocket, ease, hem_scale, slit, …
   family  = parts[0]["family"]          # top / pant / dress / bra / poncho / …
   fabric  = fabric_for(name, family)    # "Cotton jersey 180 g/m²"
   closure = closure_for(name)           # "none" / "button" / "zip" / "wrap"
   notes   = _notes(name, family, parts)
   ```

   The rules are construction libraries, not a lookup table: `_outerwear_parts`,
   `_innerwear_parts`, `_oriental_outer` (hanbok / kimono), `_oriental_inner`,
   plus helpers such as `_top_collar`, `_top_sleeve`, `_hem_for`, `_fit_ease`
   and `_is_tee`. Example — **Graphic T-Shirt**:

   ```
   collar band · sleeve short · closure none · hem plain · pocket none
   ease 60 · fabric Cotton jersey 180 g/m² · family top
   ```

   That single object is what every later step reads. A knit tee can never be
   drafted as a woven shirt, because the spec it produced says *band collar, no
   closure, plain hem, jersey*.

---

## 2. Step 2 — draft the pieces (the real geometry)

`patterncad/blocks.py :: build_part(part, body, fabric)` → `list[Piece]`

`build_part` dispatches on `part["family"]` to a block builder:

| family | builder | pieces |
|---|---|---|
| top | `build_top` | FRONT, BACK, SLEEVE, NECK BAND / COLLAR + STAND, CUFF, PLACKET, POCKETS, HOOD |
| pant | `build_pant` | FRONT LEG, BACK LEG, WAISTBAND, POCKET BAG, BACK POCKET, FLY, BELT LOOP |
| dress | `build_dress` | BODICE FRONT/BACK/SLEEVE, SKIRT FRONT/BACK, WAISTBAND |
| skirt / jumpsuit / overalls | `build_skirt`, `build_jumpsuit` | panel + band pieces |
| jacket / coat / vest | `build_jacket`, `build_vest` | + FACING, LINING, COLLAR |
| bra | `build_bra` | CUP, UNDERBAND, STRAP, WING (sports → FRONT+BACK) |
| slip / inner_top / inner_bottom | `build_slip`, `build_inner_*` | cups/gusset/elastic variants |

Every `Piece` is built from named edges (`waist`, `side`, `armhole`, `inseam`,
`cap_f`, …) as true cubics, and then `_finish()` adds what a cutting sheet needs:

* **seam allowance** — a computed offset curve around the cut line (default 10 mm,
  per-piece `sa`), drawn dashed;
* **grainline** — `p.grain()` along the long axis (WARP);
* **notches** — `p.notch(edge, frac, code)` on both sides of every seam, printed
  in the notch ink so a match pair can be read off the paper;
* **stitch runs** — `p.stitch_path([...], dist)` for hems, topstitching, underband
  elastic;
* **fold / place-on-fold** markers and the piece label block (name, cut quantity,
  material, seam allowance);
* **DXF entities** — the same outline so the DXF can never disagree with the SVG.

`fitcheck` (used by `build_catalog --check`) then measures the *cut* pieces
against each other — sleeve cap vs armhole, waist vs band — and the sheet-level
check reports 0 fit warnings over all 2293 catalog garments.

---

## 3. Step 3 — compose the master sheet

`build_catalog.py :: build_sheet(spec, pieces)` (called from `master._sheet_face`)

A 2000 mm-wide blueprint, in this order:

1. `pack(pieces)` → nesting positions, `place_all()` puts each piece in place;
2. `add_dims()` draws every dimension arrow **from the same draft** (never typed);
3. right column: line-convention legend, **seam schedule** (which edge meets
   which, how many notches), body + garment measurement table, fabric & cutting,
   notes / construction;
4. **CUT LIST** table — every piece with cut quantity, S/A, width, height, cut
   length, material (all cut-line, cm/in);
5. **STITCH ORDER** panel, fabric panel;
6. title block — garment, audience, category, size, block, piece count.

`sheet.svg(title)` is the exact SVG the validator reads, so scoring and drawing
can never diverge.

---

## 4. Step 4 — the standards the sheet is judged against

`patterncad/agent/standards.py :: lookup(spec, garment, online=…)`

* **The profile**: an authored garment profile when one exists (`wrap dress`,
  `oxford shirt`, `jeans`, `pullover hoodie`), otherwise a **family baseline**
  derived from the spec's own construction — `_baseline_pieces(family, spec)`
  reads sleeve / collar / closure / pockets / style, so a crew-neck tee is asked
  for `FRONT, BACK, SLEEVE, NECK BAND` and a bralette for
  `CUP, UNDERBAND, STRAP, WING`. A cut quantity of `0` means *must be cut,
  count not pinned*.
* **Callouts** are structural (`FAMILY_CALLOUTS` + `_family_callouts`), and the
  hardware/stitching callouts (rivet, button, buttonhole, zip) are emitted only
  when the garment actually declares that closure/hardware.
* **Parity pairs** (`PARITY[family]`) name the seams that must agree: side seam
  front↔back, inseam, armhole↔cap, neckline↔collar.
* `provider`, `sources` and `web_validated` are recorded, so the log always cites
  the baseline it really used (`top:family`, `bra:family`, `oxford shirt`, …).

---

## 5. Step 5 — the Step-2 gate (three engines, all must pass)

`master.build_step2()` loops `for attempt in 1..3`:

| engine | file | what it reads | weights / rubric |
|---|---|---|---|
| deterministic | `agent/pattern_validator.py` | the drafted `Piece` objects + standards | completeness 35 · conventions 20 · dimensions 30 · callouts 15 |
| pre-check | `agent/precheck.py` | **the actual SVG + DXF ink** | structure 20 · pieces 20 · conventions 20 · seams 25 · metadata 15 |
| brain critic | `agent/brain.py` | a 1400 px snapshot of the sheet (`snapshot.py`) | 4 × 25: piece completeness · geometric accuracy · stitching fidelity · CLO3D compliance |

`score = min(deterministic, precheck, brain)`; the step passes at **≥ 95 with no
blocking defect**. Rules that do not apply to a garment are marked
`not applicable` and neither earn nor lose points (a one-piece ruana has no seam
to notch; innerwear has no published stitching schedule).

**On failure** the defects are structured and fed back through one repair
channel — `augment.apply()` (add a missing piece, grainline, notch, callout),
`pattern_validator.patch()` (cut quantity, seam allowance, label) and
`flat_validator.patch()` on the flat side. Then the sheet is **re-drafted from
scratch** and re-scored. Retries are capped at 3; a step that never reaches 95
stops the run (`FAILED VALIDATION`, no master sheet written).

**On pass** (`master._sheet`):

* `kit.emit()` writes `<stem>.svg`, `<stem>.dxf`, `<stem>.meta.json`
  (piece list, bbox, geometry, size, fabric, style id, `validated: true`);
* `manifest.write()` refreshes `patterns/manifest.json`;
* `<stem>.pattern-validation-report.json` holds every check, every attempt and
  the cited sources.

`stem = gen_<audience>_<category>_<garment>_<size>` (e.g.
`gen_men_outerwear_graphic-t-shirt_m`). Any earlier artefact with that stem is
deleted first (`master._fresh`), so a run can never show a stale sheet.

---

## 6. Step 6 — the front / back flats (Step 3)

`master.build_step3()` reads the **approved** Step-2 sidecar
(`<stem>.meta.json`) and renders through `agent/pipeline.py::run()`:

```
meta.json
  → manifest_node.build(meta, stem)        piece list, cues, metadata line
  → research.research(...)                 Node 0: missing construction facts (cited)
  → flat.spec_for_meta(meta)               the spec again, same size/fabric/style id
  → assembly.build(spec, man, "front")     ─┐ one layer graph per elevation
    assembly.build(spec, man, "back")      ─┘
  → verify.check(graphs, man, spec)        facts vs drawn geometry (silhouette parity)
  → render.view_svg() + render.document()  the mm-true page: FRONT | BACK side by side
  → critic.validate(graphs, man, doc)      closed-loop checklist
```

`assembly.build()` picks the renderer that fits the garment:

* `_sheet_view` — trousers: the drafted legs + band + yoke, sewn;
* `_top_view` — a body panel mirrored about its centre line, with sleeves set
  into the armhole, collar on the neckline, placket, pockets, hem/waist
  stitching, hood behind;
* `_catalog_view` — generic panel stack;
* `_family_figure` — when a garment has no front-and-back panel to stack (bra
  cups, a sash, a poncho) the family elevation is drawn from the body chart.
  This is why Step 3 no longer dies with `no draftable panel`.

Every drawn element goes into a **layer** with an `id`, a `kind`, a documented
`z` and a bbox (`front.silhouette`, `front.sleeve`, `front.hem_stitch`,
`back.yoke`, …), and `render.document()` composes the page: header (garment,
size, fabric, style id, QA), the two elevations under `FRONT` / `BACK`
captions, and the footer. All geometry is in **millimetres** — the viewport is
padded, never scaled.

### The flat gate

| engine | file | weights |
|---|---|---|
| deterministic | `agent/flat_validator.py` | parity 35 · structure 25 · stitching 25 · hardware 10 · labels 5 |
| pre-check | `agent/precheck.py` | ink-level: group ids, piece presence, stitch runs, labels |
| brain critic | `agent/brain.py` | 4 × 25, same rubric as Step 2 |

*parity* re-measures the Step-2 pieces: front↔back side seam, inseam,
armhole↔sleeve cap, neckline↔collar — a flat cannot agree with itself while the
pattern disagrees with itself. Failures are patched with real ink (a missing
stitch run, a missing label, a missing feature drawn where it belongs) and the
flat is re-validated; nothing is scored as passed by assertion.

**On pass**: `<stem>.flat-front-back.svg`, `<stem>.qa-audit.json`,
`<stem>.flat-validation-report.json`, `<stem>.brain-step3.png`.

---

## 7. What you should see on disk

```
patterns/
  gen_men_outerwear_graphic-t-shirt_m.svg                       master sheet   ✅
  gen_men_outerwear_graphic-t-shirt_m.dxf                                        ✅
  gen_men_outerwear_graphic-t-shirt_m.meta.json                 sidecar        ✅
  gen_men_outerwear_graphic-t-shirt_m.flat-front-back.svg       front+back     ✅
  gen_men_outerwear_graphic-t-shirt_m.qa-audit.json                              ✅
  gen_men_outerwear_graphic-t-shirt_m.pattern-validation-report.json             ✅
  gen_men_outerwear_graphic-t-shirt_m.flat-validation-report.json                ✅
  gen_men_outerwear_graphic-t-shirt_m.brain-step2.png / .brain-step3.png         ✅
```

Verified on this branch:

```
Graphic T-Shirt  PASSED (>=95%)  S2=100.0  S3=100.0  pieces: FRONT BACK SLEEVE NECK BAND
Bralette         PASSED (>=95%)  S2=100.0  S3=100.0  pieces: CUP UNDERBAND STRAP WING
Balconette Bra   PASSED (>=95%)  S2=100.0  S3=100.0  pieces: CUP UNDERBAND STRAP WING
```

---

## 8. See them

* **In the viewer** — `http://localhost:8000/` is a single icon-only console:
  gender → category → garment → size, then **▶**. The run comes back on one
  screen as the **pattern sheet** with the **front and back flats** underneath
  (both elevations in one pane pair, zoomable), each pane carrying its gate
  lamp. The **copy** glyph writes the whole validation log to the clipboard
  (`GET /api/log/<stem>` is still there for scripts, and the generate response
  already carries the text), and the **circular-arrow** glyph starts a new run
  with new parameters. Nothing is stored between runs.
* **The pictograms** — `patterns/icons/*.webp` (25 ink plates, 1.9–4.9 KB each)
  plus `_cache.json`. Missing keys are drawn by `scripts/icon_agent.py`, which
  plans, prompts a local model (or its built-in sketch fallback), gates the
  result and caches it; `--verify` cross-checks `icons.js`, the cache and the
  files. The viewer calls the same worker through `POST /api/icons/run` when a
  tile's plate is absent, so a new garment family fills itself in.
* **The two images on their own**:

  ```bash
  curl -s "localhost:8000/api/flat/gen_men_outerwear_graphic-t-shirt_m?view=front" > front.svg
  curl -s "localhost:8000/api/flat/gen_men_outerwear_graphic-t-shirt_m?view=back"  > back.svg
  ```

* **Headless twin** (no server, one elevation per file, rendered by
  `flat.svg_for` — the same code the `/api/flat` endpoint calls):

  ```bash
  python3 scripts/preview_flats.py --garment "Graphic T-Shirt" \
        --audience men --category outerwear --size M --view back --out /tmp/back.svg
  python3 scripts/preview_flats.py --stem gen_men_outerwear_graphic-t-shirt_m \
        --view both --out /tmp/b.svg      # -> /tmp/b.front.svg + /tmp/b.back.svg
  python3 scripts/preview_flats.py --garment "Graphic T-Shirt"   # SVG on stdout
  ```

  Note the difference: this CLI prints *one elevation per file* from the spec,
  while the Step-3 gate writes `<stem>.flat-front-back.svg` — a single mm-true
  page with the header, both elevations under `FRONT` / `BACK` and the footer
  (`render.document`).

* **Other endpoints**: `/api/sheets` (list, merged with sidecars on disk),
  `/api/audit/<stem>`, `/api/brain/<stem>`, `/api/export/<stem>`,
  `/api/catalog` (garment + size menu), `DELETE /api/sheets/<stem>`.

---

## 9. Reading a failure

| check id | engine | meaning | fixed by |
|---|---|---|---|
| `piece_list_known` | deterministic | the standard has no piece to compare against | `standards._baseline_pieces` (construction-aware) |
| `piece_<name>` | deterministic / pre-check | a piece the standard requires is missing from the draft | `augment.apply` → `add_piece` |
| `grain_*`, `notch_*` | deterministic | no grainline / no match notch on that piece | `augment.apply` → grain / seam_notch |
| `callout_*` | deterministic | a callout the garment's construction implies is absent | `augment.apply` → callout |
| `parity_inseam`, `parity_outseam`, `seam_parity_complete` | deterministic | two pieces that get sewn together do not measure the same | fix the block that drafts them (not the tolerance) |
| `notch_pairs` | pre-check | seam pairs exist but do not carry a shared code | `augment.apply` → seam_notch |
| `not applicable` | any | the rule has no meaning for this garment — it scores nothing | — |
| `no draftable panel` | Step 3 | the renderer found no panel to stack | `assembly._family_figure` fallback |

Open on this branch, and honestly failing the gate: **Chino / Cargo / Running
Shorts** (`parity_outseam`, back leg's side seam drafted from different control
points, −2.3 … −3.1 %) and **Bokja-Hanbok** (`seam_parity_complete`, 2 of 3
pairs). Both are drafting defects in `blocks.build_pant` / the hanbok block, not
validator bugs — the gate is right to refuse the sheet.

---

## 10. Regression gates to run after touching any of this

```bash
python3 scripts/check_gates.py        # the two gates bite, and pass honestly
python3 scripts/check_brain.py        # dual-engine gate (deterministic + brain)
python3 scripts/build_catalog.py --check     # 2293 garments draft + fit
python3 scripts/preview_flats.py --check     # 2293 garments render flats
```

Expected: `OK — gates bite and pass honestly`, `OK — dual-engine gate verified`,
`checked 2293 garments · 0 failed · 0 fit warnings`,
`flats checked 2293 garments · 0 failed`.

---

## 11. Environment switches

| variable | effect |
|---|---|
| `FITME_LLM_ENDPOINT` / `FITME_LLM_API_KEY` / `FITME_LLM_MODEL` | gives the brain critic a real model; without them it falls back to the local deterministic critic (`local-vision`) |
| `FITME_RESEARCH_ENDPOINT` | Node 0's research service; `FITME_RESEARCH_OFFLINE=1` forces the offline, cited-baseline path |
| `FITME_WEB_PROBE=0` | disables network probing of the standards sources (what the regression checks use) |
| `FITME_RESVG` | path to `resvg` for png snapshots; otherwise `scripts/rasterize.js` (Playwright) is used |

A sandbox with no network therefore still drafts, scores and emits — the
profile facts are cited as `local baseline` instead of pretending to be
web-verified (`web_validated: false`, `provider: family_baseline`).
