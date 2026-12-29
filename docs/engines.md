# Drafting sources: the three engines and the planner

The pattern screen has a rail with three rendered tiles. Each tile is a different way of getting
a cut onto the table, and the choice is real: the sheet is redrawn by an agent that plans, drafts
and audits, then prints which source produced the piece list (`BLOCK COAT · FS-CORE`).

No tile shows a word. The name of each engine lives in its `aria-label`/`title` and in the
copied debug bundle.

```
 A · atelier block room      B · FreeSewing core        C · Seamly2D pattern file
 src/data/blocks.js          @freesewing/core 4.10.2    .val 0.2.2 + .smis
 11 hand-built               proportional block         the block goes out as a
 constructions, the          rules drafted through      Seamly file and comes back
 house's own cut             FreeSewing Parts/Paths     through our own parser
```

`docs/engines.png` is the same coat and the same trousers (bust 106, ease +12) drafted by all
three, left to right in that order. They are *not* the same drawing: the atelier cuts from its
own block room, FreeSewing drafts from its proportional rules, and the Seamly sheet is drawn
from the `.val` file after a round trip through the writer and the parser.

## 1. Atelier block room (default)

`src/data/blocks.js` — eleven constructions, one per garment type, drafted in centimetres from
the body measurements. This is the cut the atelier has always produced, and the default the page
opens with. See [drafting-source.md](drafting-source.md) for provenance and the seam-audit
tolerances it is built to.

## 2. FreeSewing core

`src/engines/freesewing.js` runs a **real** `@freesewing/core` 4.10.2 draft:

- a `Design` per garment type, built from `Part` definitions and configured through FreeSewing
  measurements and options;
- `pattern.draft()` runs FreeSewing's own pipeline (`preDraft` → `draftPartForSet` → `postDraft`)
  with its own store and log;
- outlines are FreeSewing `Path` objects — necklines, armholes, sleeve caps, crotch curves and
  hems are `curve()` segments that core stores as Bézier control points, and the sheet is drawn
  from **our sampling of those paths**, not from a second copy of the numbers;
- body measurements arrive as measurements (`bust`, `waist`, `hips`, `shoulder`, `neck`,
  `length`, `sleeve`, `hpsToWaistFront`, `inseam`), fit knobs as options (`ease`, `sa`).

Block rules are FreeSewing-proportional rather than the atelier's: armhole depth `bust/8 + 9`,
neck `bust/12 + 1.5`, shoulder drop scaled by bust, sleeve cap `(bust+ease)/8 + 2.6`. That is
why the cuts differ from the atelier's at identical measurements — the point of the picker.

**What is not claimed.** These are not the published FreeSewing designs (Brian, Simon, Carlton,
…). Those are separate `@freesewing/*` packages with their own large option sets, and the atelier
needs one construction per garment *type* in one offline bundle. The block rules here are ours,
drafted through core's machinery. The README of this repo says the same thing.

The FreeSewing chunk (191 kB, 59 kB gzipped) is loaded by dynamic `import()` the first time that
tile is pressed, so the first paint and the default draft never pay for it.

One dependency note: `@freesewing/core` 4.10.2 pulls `@freesewing/core-plugins`, whose member
packages import `@freesewing/config` and `@freesewing/plugin-transform` without declaring them.
Both are pinned in `package.json` alongside core at `^4.10.2`; without them the import fails at
module resolution, not at runtime, which is why the four packages are listed together.

## 3. Seamly2D pattern file

The honest boundary: **Seamly2D is a desktop Qt/C++ application.** It has no browser runtime, no
wasm build and no JS API, so nothing in this page "runs Seamly". What a browser can honestly do
is speak its file format, and that is what `src/engines/seamly.js` does:

1. `toVal()` writes a Seamly2D pattern file — `.val`, format `0.2.2`, the schema the real
   application ships in its own test suite: `<version>`, `<unit>cm</unit>`, one `<draw>` per
   piece, geometry as `<calculation>` points and lines, the piece outline as ordered
   `<modeling>` nodes, cut data in `<details>` (`supplement` = cut count, `width` = seam
   allowance), and fit numbers as `<increments>` (`#ease`, `#sa`, `#hem`). Cut-on-fold edges are
   written as `typeLine="foldLine"`.
2. `toSmis()` writes the companion SeamlyMe measurement file (`.smis`, cm, custom `pm_system`
   998) that those formulas resolve against.
3. `parseVal()` reads the file back: `single` points, `endLine` points walked from a resolved
   base point through our own formula engine (`src/engines/formula.js`), `modeling` order,
   `detail` widths. The sheet on screen is drawn from **that read-back**, and the piece headers
   print the seam allowance that came out of `<detail width>`.

The save seal (a dashed circle, bottom right of the plate column) only appears while the Seamly
source is selected: it writes both files to disk through a `Blob` URL. Nothing is uploaded.

The block itself is the atelier's construction. Seamly is the delivery and hand-off path — which
is exactly what a browser can offer for a desktop application — and the round trip is verified:
same outlines, same labels, same fold flags, same cut counts.

## The agent

`src/agents/patternAgent.js` is the LLM leg. It is an agentic loop, not a single prompt:

| stage | what happens |
| --- | --- |
| brief | the chosen body, layer, garment, fabric and engine become one JSON brief |
| think | the model answers with a *plan*: style, wearing ease, seam allowance, expected checks, confidence |
| validate | the plan is checked against a schema; out-of-range numbers are clamped and logged, a non-object answer is rejected and repaired once |
| act | `draftWith(engine, garment)` runs the plan's numbers through the chosen engine |
| observe | a production audit: closed pieces, minimum sizes, cut counts, notch coverage, darts where the kind needs them, front/back balance, ease floor per layer, hem sweep vs waist |
| repair | if a *repairable* check fails, ease/allowance move within the plan's clamps and the engine drafts again (max three passes); a geometry imbalance is reported, not papered over |

Everything lands in the session log under the `agent:` channel, and the planner call itself is
logged like any other backend call (`POST /api/agent/plan`, token counts, response hash). The
debug bundle has a dedicated **AGENT LOG** section beside the UI and backend logs.

**The model is a mock.** `complete()` is a deterministic, in-browser function over the prompt: the
same brief always yields the same JSON, with a hash and token counts. There is no network call,
no key in the client, and no data leaving the page — the rule the whole app runs on. Swapping
`complete` for a `fetch()` to a server-side model changes nothing else in the loop: the schema,
the audit, the repair path and the logging all stay.

## Verification

```bash
npm run smoke   # 45 checks, including the three engines and the Seamly round trip
npm run flow    # 60 checks, including the rail: pick a source, watch the cut change
```

What they assert, concretely:

- all three engines draft all twelve (kind × layer) combos: ≥3 pieces, ≥3 points per piece,
  finite coordinates, positive area, piece codes `A, B, C…` in order;
- every engine keeps twelve *distinct* constructions (no engine silently collapses two kinds);
- the FreeSewing cut is never byte-identical to the atelier cut, and the Seamly round trip
  reproduces the atelier cut exactly (same outlines, labels, fold flags, dart counts);
- the `.val` has one `<draw>` and one `<detail>` per piece, `#ease`/`#sa`/`#hem` increments, the
  garment's real allowance in every detail width, and `foldLine` edges on fold pieces;
- the `.smis` lists every measurement the formulas use;
- `endLine` points walk through the formula engine (`angle="90"` +
  `length="chest_circ/4 + #ease/2"` lands 26 cm out from its base point), and precedence,
  powers and unary minus evaluate correctly;
- the planner is deterministic (same brief → same answer → same hash), a prose answer is
  rejected, out-of-range numbers are clamped rather than trusted, a thin plan is defaulted and
  reported, and the audit passes a clean draft while catching a 2 cm ease on a coat;
- in jsdom: three tiles, icon-only, exactly one `aria-pressed`, the sheet's printed source
  changes when a tile is pressed, the FreeSewing outline differs from the atelier's, the Seamly
  tile adds the save seal, saving writes a `.val` and a `.smis`, and switching back restores the
  atelier cut;
- the copied bundle contains the agent log, the planner line, `POST /api/agent/plan` and the
  drafting source.
