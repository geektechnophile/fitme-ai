# The studio: four agents, one production sheet

Pressing a drafting-source icon on step 3 starts a **department**, not a function. Four
agents, each with its own mandate, its own tools and its own lines in the log, take the body
and the layer and hand back a stamped pattern:

```
brief ─► supervisor ─► drafting agent ─► validator ──┬─► release ─► the sheet
             │             (one per engine)   │        │
             │                                └────────┘
             │                          sends work back (max 3 passes)
             └── asks the planner model for fit intents, and chooses the garment
```

Code: `src/agents/orchestra.js` (the graph), `src/agents/cutValidator.js` (the QC
instrument), `src/agents/patternAgent.js` (brief, plan schema, production audit, the
deterministic planner) and `src/agents/llm.js` (the transport to the model service).

## 1 · Supervisor — the brain

| | |
| --- | --- |
| input | the chosen body, the chosen layer, the source the user pressed |
| tools | `buildPrompt()`, the catalogue (`garmentsFor()`), the planner transport (`request`) |
| output | a validated plan, and **the garment** that will be cut |

It writes a brief — body, layer, fabric, gsm, stretch, five body measurements, the shortlist
of ten candidate garments and the engine — and asks the model for:

```json
{ "engine": "freesewing", "kind": "coat", "style": "relaxed",
  "adjust": { "ease_cm": 12, "sa_cm": 1.5 },
  "expect": ["closed", "min-size", "notches", "balance"],
  "rationale": "one short sentence", "confidence": 0.82 }
```

`kind` is where the brain actually decides something. The supervisor will only cut a garment
that is **on the rack**: if the answer names something the catalogue does not carry, it is
refused and the layer's default is used, with a line saying so. The same rule protects the
`engine` field — the source the user pressed always wins.

Plan numbers are never trusted raw: out-of-range values are clamped and logged
(`validatePlan()`), a non-JSON or malformed answer is rejected and asked again once, and if
the model is unreachable the deterministic in-browser planner answers instead (see
[local-stack.md](local-stack.md) for the model inventory — it is one small model, and it is
only ever asked for fit intents).

## 2 · Drafting agents — one per engine, isolated

| agent | tool | what it produces |
| --- | --- | --- |
| FreeSewing agent | `draftWith("freesewing", garment)` | a `@freesewing/core` draft: Design → Part → Path → sampled panels, 190 kB of code loaded by dynamic `import()` on first use |
| Seamly agent | `draftWith("seamly", garment)` | the block written out as a Seamly `.val` (0.2.2) + SeamlyMe `.smis`, then read back through our own parser and formula engine; the file pair is what the save seal hands you |

Each agent sees only its own engine. Neither can read the other's panels, and the sheet prints
which one drafted it (`FS-CORE` / `SEAMLY`) so the two are never confused. The atelier block
room still exists (`src/data/blocks.js`) as the house's own cut — it drafts the catalogue
thumbnails and is the engine both agents are measured against — but it is not an option on
screen any more.

## 3 · Validator — cut authenticity, and the only agent that may send work back

It owns two instruments and runs both on every pass:

**The production audit** (`auditPanels`, in `patternAgent.js`) — closed pieces, minimum sizes,
cut counts, notch coverage, darts, front/back balance, ease floor per layer, hem sweep.

**The cut-validity check** (`validateCut`, in `cutValidator.js`) — 17 checks on the geometry
itself, each tagged `error` or `warn`:

| check | question | severity |
| --- | --- | --- |
| `pieces` | are there enough pieces to be a garment? | error |
| `finite` | is every point a real number inside 400 cm? | error |
| `points` | is every piece at least a polygon? | error |
| `area` | is any piece too small to cut? (≥ 20 cm²) | error |
| `codes` | are piece codes A, B, C… unique and in order? | error |
| `counts` | does every piece have an integer cut count? | error |
| `allowance` | is the seam allowance a sane 0.5–3 cm? | error |
| `fold` | does every cut-on-fold piece have a centre-line edge? | error |
| `notches` | do pieces carry matching ticks? | error |
| `grain` | does every piece have a long axis for the grain arrow? | error |
| `balance` | do front + back cover half the body (±25 %)? | error (paired kinds) |
| `points-dense`, `notch-coverage`, `grain-full`, `allowance-consistent`, `darts`, `swing` | curve sampling, notch and grain coverage, darts, hem swing | warn |

The verdict is `{ pass, ok, checked, score, checks, findings, stamp }`. A `error` miss fails the
cut; a `warn` miss is printed on the sheet and does not. **No other agent can overrule it** —
the model does not vote on geometry, because a language model asked "does this look like a
coat" will always say yes and a closed-polygon test cannot be argued with.

When a check fails and a fit number can move it (`balance`, `swing`, `allowance`, and the
audit's `ease-floor`/`sweep`/`notches`/`min-size`), the validator sends the work back to the
drafting agent with the new ease or allowance, bounded at three passes. A geometry miss that
no number can fix is reported, never nudged into passing.

## 4 · Release — the stamp

Release takes the validator's verdict, the panels, the files and the sheet, and stamps the
pattern. **Released** requires the cut checks *and* the production audit to pass; otherwise the
sheet prints `NOT RELEASED` with the findings still on it — a rejected draft is still a
document, and hiding it would be the one dishonest move available here.

## What the screen shows

The studio screen (`src/components/StepStudio.jsx`) is the department: four stations that
light in order (supervisor → drafting agent → validator → release) and the **output icon** —
a live miniature of the drafted sheet. Until the validator has finished, the icon is twelve
scanning cells and cannot be pressed. Pressing it opens the production sheet
(`components/art/PatternSheet.jsx`) at full size: legend, cut line, seam line inset by the
allowance, grain arrows, notches, drill holes, fold edges, per-piece dimensions, a measurement
spec column, a **cut ticket** with codes/labels/cut counts, the scale rule, and a title block
with the source, scale, tolerance and the QC stamp.

No words appear outside those two places — the sheet and the copied bundle — so the whole
department is still driven by icons and `aria-label`s.

## The record

Every agent line goes to the session log on the `agent:` channel and into the copied debug
bundle's **AGENT LOG** section, tagged with the agent that said it:

```
supervisor · brief · woman/outer · 10 candidates · engine freesewing
supervisor · plan answered · local · qwen2.5:1.5b-instruct · 412→96 tok · hash 2471411078
supervisor · garment chosen · Ember Greatcoat [coat] · named by the plan
drafter    · FreeSewing · pass 1 · 9 pieces · 21ms
validator  · cut authentic · 16/17 · audit 7/7
release    · released · 9 pieces · ease 12 cm · sa 1.5 cm · 1 pass(es)
```

## Verification

`npm run smoke` runs the studio for **every body × layer × offered engine** (16 runs) and
asserts that each one releases, that the chain finished, that the chosen garment is on the
rack, and that piece codes are sequential. It also proves the validator is an instrument, not
a rubber stamp: a piece with two points, a NaN coordinate and duplicate codes are all refused,
while a clean cut passes. `npm run flow` clicks the real app through body → layer → source →
studio → sheet and checks the stamps, the cut ticket, the save seal and the bundle.
