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

## The other two engines

The provenance above is about the atelier's own block room. The pattern screen also offers two
more drafting sources, and their provenance is different in kind — both are documented in
[engines.md](engines.md):

| Engine | Where the geometry comes from | Status |
| --- | --- | --- |
| FreeSewing core (`src/engines/freesewing.js`) | our construction, drafted through `@freesewing/core` 4.10.2 with FreeSewing-proportional block rules (armhole `bust/8+9`, neck `bust/12+1.5`, cap `(bust+ease)/8+2.6`) | approximation — **not** the published FreeSewing designs |
| Seamly2D file (`src/engines/seamly.js`) | the atelier block, written as a Seamly `.val` 0.2.2 + `.smis` and read back through our parser | same cut as the atelier, different production pipeline |

Neither engine lifts the provenance rules in this document: nothing is transcribed from a book by
either route, so every row above still reads *approximation*, and the seam-audit tolerances are
asserted on the agent's audit (see `auditPanels` in `src/agents/patternAgent.js`) rather than on
measured patterns.
