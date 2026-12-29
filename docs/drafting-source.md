# Drafting sources

The blocks in `src/data/blocks.js` are only as good as their source. Today they are a
competent approximation: correct construction, plausible measurements, but no published
authority behind the individual steps. This file is the protocol for fixing that.

## The rule

Every construction step in a block cites the page it came from:

```js
// bodice front · Aldrich, Metric Pattern Cutting for Women's Wear (6th ed.) p. 24
const bustDepth = M.bust_cm / 4 + 1.5;
```

If a step is mine rather than the book's, it says so (`// local: eased by eye`). A block is
"done" when every step is either cited or marked local, and the seam audit below passes.

## Reading a book

Books live in `books/` and page renders in `.book/`; both are git-ignored. Nothing scanned is
committed — only the derived geometry and the page reference.

```bash
npm run book -- info  books/aldrich.pdf              # pages, text layer, contents
npm run book -- text  books/aldrich.pdf 24-29        # printed steps
npm run book -- page  books/aldrich.pdf 26 --dpi 220 # the figure, to look at
npm run book -- page  books/aldrich.pdf 26 --dpi 400 --clip 0.05,0.1,0.55,0.5
```

`text` gives the numbered instructions when the PDF has a text layer; `page` renders the
diagram at a readable dpi, and `--clip` zooms into a fraction of the page when the dimension
arrows are small. Text-only PDFs work; scans work through `page`.

## What to send, and in what order

One block at a time is enough — transcription plus verification is the slow part, not reading.

| Order | Block | Why first |
| --- | --- | --- |
| 1 | Bodice front + back (darts) | everything hangs off this block |
| 2 | Set-in sleeve + armhole | the cap/armhole relationship is the classic accuracy test |
| 3 | Skirt / trouser | the other half of the body; waist–hip arithmetic gets reused everywhere |
| 4 | Garment adaptations | shirt collar and cuff, hood, raglan, coat two-piece sleeve, jumpsuit |

For each: the page range, the book's own **size chart** (or the size you want drawn), and the
unit (metric books are easier — the app works in centimetres).

## The seam audit

Shape alone does not prove a pattern: the seams have to *meet*. Planned check, run per
garment like a test:

| Seam pair | Tolerance | What a failure means |
| --- | --- | --- |
| sleeve cap length vs armhole length | cap 2–4 cm longer (ease) | the sleeve will not set in |
| front side seam vs back side seam | equal within 0.3 cm | the side seam will not lie flat |
| collar length vs neckline | within 0.5 cm | the collar will not sit |
| waist dart intake vs (waist block − waist measurement) | equal within 0.5 cm | the waist will not close |
| front hem vs back hem (on-fold pieces) | equal within 0.3 cm | twisted hem |

That needs named edges on each piece (`armhole`, `side`, `neck`, `hem`). The audit is the part
that turns "looks like a bodice" into "is a bodice", so it lands together with block 1.

## Provenance table

Fill in as blocks are transcribed.

| Block | Source | Pages | Status |
| --- | --- | --- | --- |
| bodice | — | — | approximation |
| sleeve | — | — | approximation |
| skirt | — | — | approximation |
| trousers | — | — | approximation |
| shirt / collar / cuff | — | — | approximation |
| hood / raglan | — | — | approximation |
| coat / two-piece sleeve | — | — | approximation |

## The other four engines

The provenance above is about the atelier's own block room. The pattern screen also offers four
more drafting sources, and their provenance is different in kind — all four are documented in
[engines.md](engines.md):

| Engine | Where the geometry comes from | Status |
| --- | --- | --- |
| FreeSewing (`src/engines/freesewing.js`) | the **published** designs — `@freesewing/teagan`, `simon`, `bella`, `carlton`, `huey`, `sandy`, `titan`, `brian`, `aaron` 4.11.0 — instantiated with this body's measurements and this garment's fit, drafted and rendered by FreeSewing itself on every request | **authoritative**: FreeSewing's own construction, MIT, cited by package and version on the sheet |
| Seamly2D file (`src/engines/seamly.js`) | a `.val` in Valentina's schema 0.2.4 written for this garment (formulas over SeamlyMe measurements and `#increments`), then read back and evaluated by `src/engines/val.js` | the atelier's own sloper in Seamly's format: parametric, evaluated per draft, but not a published block |
| GarmentCode (`src/engines/garmentcode.js`) | **its own garment programs, ported**: `gc-body.js` (the 26 published body parameters + the design tree), `gc-panels.js` (tee, bodice, sleeves, skirt_paneled, circle_skirt, pants, bands, collars), assembled per garment class | **published arithmetic, ported**: the formulas are MIT upstream at `3b3c23c`, the sleeve cap and the dart *drawing* are this repository's (see [garmentcode.md](garmentcode.md)) |
| SewFormer (`src/engines/sewformer.js`) | **its pattern specification, read**: `sw-spec.js` decodes panels, relative curvature, stitch pairs and parameter influences, and `sw-templates.js` holds eight templates in that format drafted for this page; the parameters come from the garment's measurements | **a format, not a grant**: the upstream (`281202a`) publishes no licence, so no code, template JSON or weights are included — the schema is re-implemented from the paper and cited (see [sewformer.md](sewformer.md)) |

One row of that table now has a real authority behind it, so they are not interchangeable. The
atelier block room and the Seamly templates remain approximations of a construction method — they
follow the rules a block is cut by, without a book page behind each step — while the FreeSewing
source is somebody else's published pattern, run as published. The seam-audit tolerances are
asserted on the agent's audit (`auditPanels` in `src/agents/patternAgent.js`) for all four.
