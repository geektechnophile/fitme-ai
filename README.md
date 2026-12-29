# Loomspire — a retro-fantasy garment atelier

One page, four steps, everything animated with **Motion for React**. Pick a body, pick a
layer, pick one of ten garments, then read the drafting sheet — with a pattern block and
front / back views that each open in their own popup, and a **Copy debug log** button that
puts the whole UI *and* backend log on the clipboard.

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
| 1 | **Body** | Four figure studies: man, woman, boy, girl. Choosing one animates the menu out and advances. |
| 2 | **Layer** | Inner vs outer garment, as two engraved stack/cloak icons. The choice also changes the block rules used downstream. |
| 3 | **Garment** | Ten garments for that body + layer, each with its own sketch, house, cloth and difficulty. A loading shroud covers the mocked fetch. |
| 4 | **Draft** | The 2D pattern sheet (1:10, panels with allowance, grain lines, notches, fold marks), plus Pattern / Front view / Back view tiles — each opens a separate popup. |

Step 4 also carries the **Copy debug log** button, the spec table (house, cloth, ease,
bust/waist/hip, length, cut parts) and the construction notes. Going back is allowed at any
point: the breadcrumb (Body → Layer → Garment → Draft) re-opens any completed step.

## Requirements → where they live

| # | Requirement | Implementation |
| --- | --- | --- |
| 1 | Four figure icons, menu disappears on selection | `src/components/StepFigure.jsx` + `art/FigureSketch.jsx`; exit animation via `<AnimatePresence mode="wait">` in `App.jsx` |
| 2 | Inner / outer garment icons | `src/components/StepLayer.jsx` + `art/LayerSketch.jsx` |
| 3 | List of ten garments for the choice | `src/components/StepGarments.jsx`; catalogue built by `garmentsFor()` in `src/data/catalog.js` |
| 4 | 2D pattern plus front/back views, each in its own popup | `src/components/StepPattern.jsx`, `art/PatternSheet.jsx`, `art/GarmentSketch.jsx`, `src/components/Modal.jsx` |
| 5 | Copy the complete debug log (UI + backend) | `buildDebugReport()` + `copyText()` in `src/lib/atelier.js`, wired in `App.jsx` |
| 6 | Dummy data in steps 3 and 4, no backend | `src/data/catalog.js` + the mock resolver in `src/lib/atelier.js` |
| 7 | Retro-fantasy look and motion throughout | `src/theme.css` (parchment plates, gold rules, grain, embers) and Motion variants in every component |
| 8 | React JS with Motion | React 18 + `framer-motion` 11; no other animation library |

## The artwork

“Realistic sketch 3D icons” are drawn, not rendered: every figure, garment and pattern is
inline SVG in `src/components/art/`, so there is nothing to download and every stroke can
animate. The depth cues are the ones an illustrator uses on paper — a cast shadow on the
plinth, one warm rim light, a graded fill across the form, cross-hatching on the shadow
side. No 3D engine, no meshes, no cloth simulation.

- `FigureSketch.jsx` — one croquis per body block, proportions in a small spec table at the top.
- `GarmentSketch.jsx` — twelve silhouettes (tee, shirt, robe, dress, vest, trousers, skirt,
  jumpsuit, shorts, hoodie, coat, cape), each with a front and a back construction.
- `LayerSketch.jsx` — the inner stack and the outer mantle.
- `PatternSheet.jsx` — packs panels into a 1:10 sheet, offsets the seam allowance, draws grain
  lines, notches and fold marks, and closes with a title block.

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
fallback, and the method used is itself logged. The same buffer is visible live in the
**ledger** drawer behind the footer button.

## Verification

Two harnesses run without a browser:

```bash
npm run smoke   # renders every screen of every figure × layer × garment (108 checks)
npm run flow    # mounts the real app in jsdom and clicks through it (27 checks)
npm run art     # rasterises the artwork to .smoke/svg/*.png with @resvg/resvg-js
```

`npm run smoke` fails on a thrown component, a missing garment (`10` per body + layer), a
duplicate id, degenerate panel geometry, or a debug bundle missing its UI/backend sections.
`npm run flow` mounts `App` in jsdom, clicks a figure, a layer and a garment, opens all
three popups, presses the copy button (with a stubbed clipboard) and asserts that the bundle
really contains the UI log, the backend log and both mock routes — then opens the ledger
drawer and checks it lists the same events.

`npm run art` exists because this environment has no browser: the drawings are reviewed as
PNGs, and `instant` props on the art components render their finished state for it.

## Layout

```
index.html
src/main.jsx            fonts (self-hosted) + root
src/App.jsx             state machine, popups, ledger, copy
src/theme.css           the whole look
src/data/catalog.js     figures, layers, 12 kinds, 10-per-set catalogue, panel geometry
src/lib/atelier.js      session ledger, mock resolver, debug bundle, clipboard
src/components/         StepFigure · StepLayer · StepGarments · StepPattern · Modal · Ledger · Chrome
src/components/art/     FigureSketch · GarmentSketch · LayerSketch · PatternSheet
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
- Fonts are bundled from `@fontsource` rather than a CDN so the page renders inside a
  sandboxed, network-less iframe.
