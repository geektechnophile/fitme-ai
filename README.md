# Loomspire — a retro-fantasy garment atelier

One page, four steps, everything animated with **Motion for React**. Pick a body, pick a
layer, pick one of ten garments, then read the drafting sheet — with a pattern block and
front / back views that each open in their own popup, and a copy seal that puts the whole
UI *and* backend log on the clipboard.

The interface carries **no words and no chrome**: no header, no footer, no navigation menu.
One board fills the screen, every choice is a photo-real 3D render on a transparent
background, every action is a glyph, and going back is a single HUD arrow. Text survives only
where it is data (the copied debug bundle) or accessibility metadata (`aria-label`).

The skin is an arcade cabinet: a dark violet CRT with scanlines and a rolling flicker, panels
with hard pixel borders and corner brackets, halftone dithering behind each render, neon
accents per body, and motion eased in six visible steps so cards land like a cartridge game
instead of gliding. Everything is sized from the viewport — the four figures, the two layers,
the ten garments, the drafting sheet and the three plates all fit inside one screen with no
page scrolling.

There is no server. Every garment, measurement and pattern panel on the page is dummy data
produced in the browser from a fixed seed, so the app runs offline and the same body + layer
always returns the same ten garments.

```bash
npm install
npm run dev          # http://localhost:5173
npm run build        # static bundle in dist/
npm run preview      # serve the build on 0.0.0.0:4173
```

---

## What the four steps do

| Step | Screen | Behaviour |
| --- | --- | --- |
| 1 | **Body** | Four photo-real mannequin renders: man, woman, boy, girl, four across the screen. Choosing one clears the board and advances. |
| 2 | **Layer** | Inner vs outer, as a folded stack of base layers and a hooded mantle. The choice changes the block rules downstream. |
| 3 | **Garment** | Ten garments for that body + layer in a five-by-two board, one render each. A row of blinking cells covers the mocked fetch. |
| 4 | **Draft** | The blueprint pattern sheet beside three plates — pattern block, front view, back view — each opening its own popup, with the copy seal underneath. |

Going back is one arrow in the top-left corner (hidden on step 1); it walks the flow
backwards, so the whole app can be driven without a menu. Nothing in steps 1–4 is captioned.

## Requirements → where they live

| # | Requirement | Implementation |
| --- | --- | --- |
| 1 | Four figure icons, menu disappears on selection | `src/components/StepFigure.jsx` + `assets/icons/figure-*.png`; exit animation via `<AnimatePresence mode="wait">` in `App.jsx` |
| 2 | Inner / outer garment icons | `src/components/StepLayer.jsx` + `assets/icons/layer-*.png` |
| 3 | List of ten garments for the choice | `src/components/StepGarments.jsx` + `assets/icons/<kind>.png`; catalogue built by `garmentsFor()` in `src/data/catalog.js` |
| 4 | 2D pattern plus front/back views, each in its own popup | `src/components/StepPattern.jsx`, `art/PatternSheet.jsx`, `art/GarmentSketch.jsx`, `src/components/Modal.jsx` |
| 5 | Copy the complete debug log (UI + backend) | the copy seal in `StepPattern.jsx`; `buildDebugReport()` + `copyText()` in `src/lib/atelier.js` |
| 6 | Dummy data in steps 3 and 4, no backend | `src/data/catalog.js` + the mock resolver in `src/lib/atelier.js` |
| 7 | Retro-fantasy look and motion throughout | `src/theme.css` (parchment plates, gold rules, grain, embers) and Motion variants in every component |
| 8 | React JS with Motion | React 18 + `framer-motion` 11; no other animation library |

## The icons

Every icon is a rendered 3D object with a real alpha channel, matted from the model output:

- four wooden artist's mannequins — man, woman, boy, girl (`figure-*.png`)
- a folded stack of base layers and a hooded mantle (`layer-*.png`)
- eleven garments on an invisible ghost mannequin (`tee`, `robe`, `dress`, `vest`,
  `trousers`, `skirt`, `jumpsuit`, `shorts`, `hoodie`, `coat`, `cape`)

They live in `src/assets/icons/` and are imported through `src/data/icons.js`, so Vite bundles
them and nothing is fetched at runtime. `tools/matte.py` turns a render into an icon: it finds
the two grey tones of the model's painted checkerboard, takes the biggest non-checker blob as
the subject, fills its holes, repaints see-through patches from their nearest cloth pixel,
erodes and feathers the edge, crops, pads and writes a 640 × 640 RGBA PNG. Newer renders are
asked for on **solid black** instead, which the `--key=black` mode keys by luminance — that is
how `tee` came out pixel-clean.

> One garment render is still queued: `shirt` came back with the checkerboard bleeding through
> the cloth, so it is being re-rendered on black. Until it lands the shirt falls back to the
> vector drawing.

Patterns are the exception, and deliberately so: a pattern block, a drafting sheet and the
front/back construction drawings stay as vector geometry (`art/PatternSheet.jsx`,
`art/GarmentSketch.jsx`) because they are measurements, not photographs — and the sheet has no
labels either.

> Nine garment renders are still queued (the image tool allows ten per turn). Until they land,
> those kinds fall back to the vector drawing; the app is otherwise complete.

## The mock backend and the debug bundle

`src/lib/atelier.js` keeps one ring buffer (600 entries) with three channels:

- `ui` — clicks, selections, popups, copy attempts, written by the React app
- `state` — step transitions
- `api` — request / response lines from the in-page resolver
  (`GET /api/garments?figure=…&layer=…`, `GET /api/patterns/<id>`) with id, payload size and
  measured latency

The copy button serialises a bundle with a header (session id, version, timestamp, user agent,
viewport, URL), the state at copy time, the UI log, the backend log and a merged timeline.
Clipboard access goes through `navigator.clipboard.writeText()` with a `document.execCommand`
fallback, and the method used is itself logged. With the chrome gone the buffer is no longer
displayed — the seal is the way to get it — which is exactly the requirement: the *complete*
log lands on the clipboard in one press.

## Verification

Two harnesses run without a browser:

```bash
npm run smoke   # renders every screen of every figure × layer × garment (27 checks)
npm run flow    # mounts the real app in jsdom and clicks through it (33 checks)
npm run art     # rasterises the vector drawings to .smoke/svg/*.png
```

`npm run smoke` fails on a thrown component, a missing garment (`10` per body + layer), a
duplicate id, degenerate panel geometry, a debug bundle missing its UI/backend sections, any
**visible word** in a rendered step / the app shell / the pattern sheet, or any `<header>`,
`<footer>` or `<nav>` element.

`npm run flow` additionally asserts that each of the four steps and each of the three popups
renders wordless once mounted, that the figure, layer and garment tiles all resolve to image
elements, that the HUD arrow is absent on step 1 and walks the flow back afterwards, and that
the copy seal puts a complete bundle on the clipboard.
`npm run flow` mounts `App` in jsdom, clicks a figure, a layer and a garment, opens all
three popups, presses the copy button (with a stubbed clipboard) and asserts that the bundle
really contains the UI log, the backend log and both mock routes.

`npm run art` exists because this environment has no browser: the drawings are reviewed as
PNGs, and `instant` props on the art components render their finished state for it.

## Layout

```
index.html
src/main.jsx            fonts (self-hosted) + root
src/App.jsx             state machine, popups, copy, HUD back
src/theme.css           the whole look
src/data/catalog.js     figures, layers, 12 kinds, 10-per-set catalogue, panel geometry
src/lib/atelier.js      session ledger, mock resolver, debug bundle, clipboard
src/components/         StepFigure · StepLayer · StepGarments · StepPattern · Modal · motion
src/components/Icons.jsx  the only glyphs in the app: back, copy, check, close, zoom
src/assets/icons/       the matted renders (figures, layers, garments)
src/components/art/     GarmentSketch · PatternSheet (vector drawings)
tools/matte.py          render → transparent RGBA icon
src/data/icons.js       icon registry (figure / layer / garment)
src/components/Icons.jsx  interface glyphs (back, reset, copy, check, close, zoom)
scripts/smoke.jsx       headless render checks
scripts/flow.jsx        jsdom click-through of the whole flow
scripts/flow.mjs        jsdom bootstrap for the flow test
scripts/preview.jsx     exports artwork SVGs
scripts/raster.mjs      SVG → PNG contact sheets
```

## Notes and limits

- Measurements are illustrative, not graded: the sheet is a sketch, and no block is solved.
- The ten garments per set are deterministic, so the catalogue is small on purpose — it is
  test data, not a wardrobe.
- Without labels the page leans on hover (brackets, glow, blinking chevrons) and the single
  HUD arrow; screen readers get names through `aria-label` on every control.
- The board fits the viewport down to about 900 × 560; below that it deliberately starts to
  scroll rather than shrink the renders past legibility.
- `raw-icons/` holds the untouched 1536 px renders and is git-ignored; only the matted
  640 px icons are committed.
