# Loomspire — a retro-fantasy garment atelier

One screen, four edges, everything animated with **Motion for React**. A rail of ten bodies down
the left; a bar of two dropdowns across the bottom — innerwear and outerwear, 25 catalogue names
each, so all **50 garments** for the chosen body (500 in all: 10 bodies × 2 layers × 25, read
straight out of `src/data/garment-catalogue.json`) are one press away; a bar across the top with
the four drafting sources and **generate**; and in the middle the two things the press produces —
the **2D pattern** the agents drafted, and the **garment itself, front and back**, sewn back up
out of those same drafted panels.

Pressing the pattern opens the **production sheet** in a popup: cut lines, seam lines, grain,
notches, a cut ticket, tolerances and a QC stamp. The brief is the rail plus the wardrobe: the
pressed garment's construction block and its measurements are what FreeSewing or Seamly Lite
actually draft, and the four agents — supervisor, drafting agent, validator, release — light up in
the top bar while it happens.

The original drafting board carries **no words and no chrome** beyond those three edges: no menu,
no captions under the studies, no labels on the bars. Two places on that board spell themselves
out, and only two. The wardrobe's dropdowns name the garments, because fifty names cannot be told
apart by eye alone. The rail names each body in two letters — `IB IG BO GI TB TG MA WO SM SW` —
because ten bodies have to be told apart at a glance in a column narrower than a thumb, and two
letters do that where a thumbnail of a person does not. Every other choice on the board is a
**graphite sketch** — a photo-real render reduced to pencil by `tools/sketch.py` — and every action
is a glyph. Text survives elsewhere only where it is data (the production sheet, the copied debug
bundle) or accessibility metadata (`aria-label`, `title`).

The separate, fully labelled **SewFormer studio** tab is an intentional exception: its RGB upload,
pattern previews, service status and approximation warnings are written labels, not icon-only
controls. After a failed reconstruction, its **Debug log** button retrieves bounded, request-scoped
planner and local-CLI diagnostics with photos, credentials, URLs and local paths redacted. The
drafting board itself remains wordless outside its sheet and dropdowns.

The skin is a **typewritten sheet**: aged paper, one mono face, hairline and dashed rules
holding the columns like a typed specification, and nothing painted behind anything — no
panels, no plates, no fills, no shadows. Motion is a carriage: the sheet arrives on the board
behind a clip reveal, the chain ticks forward one station at a time, and the flats settle a beat
after it. Accents are ribbon inks — red, violet, bottle green, carbon blue — one per body, and
the chosen body's accent is the whole page's accent.

Everything is sized from the viewport, and nothing inflates into a poster: the rail divides the
window's height between ten labels (`flex: 1 1 0`), so all ten are always visible without a
scroll; the board takes whatever is left between the bars. A **size bar** — a printer's rule at
the right end of the bottom bar — scales the page at once, in both directions.

Every garment, measurement and pattern panel on the original board is dummy data produced in the
browser from a fixed catalogue and a fixed seed, so the board runs offline and the same body +
layer always returns the same twenty-five garments. The optional **planner** is a small local model
service that proposes wearing ease, seam allowance and the checks to expect for a garment. It runs
on your own machine (in Docker, in `server/`), it never holds a key in the browser, and when it is
absent the page uses its deterministic mock instead. The optional SewFormer studio adapter is a
second, separately deployed service boundary; with no upstream configured it keeps its labelled
local approximation and does not send a photo. For a host-side adapter around the official local
CLI, run `npm run sewformer:local` after installing the upstream environment and set the planner's
`SEWFORMER_BASE_URL` to that adapter. See [docs/local-stack.md](docs/local-stack.md) and
[docs/sewformer.md](docs/sewformer.md).

```bash
# everything local, model included — one command, no account, no key
docker compose up --build     # http://localhost:8080 · pulls qwen2.5:1.5b-instruct once
npm run compose:check         # fails if the compose file could substitute an empty variable
npm run deploy:check          # fails if an image is unpinned, root, or has no healthcheck

# or by hand, with the model service on this machine
npm install                   # node >= 22; exact versions from package-lock.json
npm run planner      # server/planner.mjs on :8787 (needs an Ollama-compatible upstream)
npm run dev          # http://localhost:5173
npm run build        # static bundle in dist/
npm run preview      # serve the build on 0.0.0.0:4173

# before pushing
npm run verify       # lint · unit tests · smoke · flow · pattern · planner · compose · deploy · build
```

No `.env` is required: with `VITE_PLANNER_URL` empty the page answers itself from the
deterministic mock. `cp .env.example .env` to point it at a model, a port or a log format —
[.env.example](.env.example) documents every variable and [docs/operations.md](docs/operations.md)
says what each one does when it is wrong.

---

## The four edges

| Edge | What it is |
| --- | --- |
| **Left rail** | Ten bodies, five age bands × two genders, small enough that all ten fit the window at once and none of them scroll. Each is a **two-letter label** — `IB`, `IG`, `BO`, `GI`, `TB`, `TG`, `MA`, `WO`, `SM`, `SW` — so the rail is read rather than recognised: no picture of a person is drawn anywhere. The chosen body is marked by a ribbon tick as well as by its letters going to full ink. |
| **Bottom bar** | Two dropdowns and nothing else: **innerwear** and **outerwear**, each listing its **twenty-five** catalogue names verbatim, in file order. 25 + 25 = **50 garments per body**, 500 in all. Choosing one releases the other — one garment is cut at a time — and the right end of the bar holds the ledger: save the Seamly files, copy the debug bundle, and the size rule. |
| **Top bar** | The four drafting sources as studies (FreeSewing's compass, Seamly Lite's rolled pattern, GarmentCode's pattern pieces and punched tape, SewFormer's pattern and plate camera) behaving as a radio group, the **generate** press, and the four agents' stations lighting up from left to right while they work. |
| **The board** | Before the press: a hatched plate with a compass on it — a garment cannot be sewn from a pattern that has not been drafted. After it: the **2D pattern** the agents drafted — cut lines, seam lines, grain, notches, dimensions — and beside it the **garment front and back**, assembled from that draft's own panels by `src/lib/stitch.js`: halves mirrored where the engine cut two, a tailcoat's tail stacked under its back, trouser legs side by side, sleeve caps tucked into the armholes, a fold where the cloth folds and a seam with stitch ticks where it closes. Neither view is drawn by hand. Pressing the pattern opens the production sheet. |

Changing the body or the garment clears the sheet, because a draft belongs to what it was made
for; changing the source clears it too, and generate has to be pressed again. The wardrobe's
dropdowns are the only words on the board, and the pattern sheet speaks in numbers, because a
measurement is data.

## Requirements → where they live

| # | Requirement | Implementation |
| --- | --- | --- |
| 1 | Ten bodies (infant → senior, two genders) in a left rail, small enough to fit the window | `src/components/AvatarRail.jsx` + `code` on each figure in `src/data/catalog.js`; the rail divides the height ten ways |
| 2 | Innerwear and outerwear dropdowns in the bottom bar, no icons | `src/components/WardrobeBar.jsx`; the names come from `racksFor(body)` (`src/data/catalog.js`) |
| 2b | 500 fixed garments — 10 bodies × 2 layers × 25 — classified, drafted and (when pressed) drawn | the catalogue in `src/data/garment-catalogue.json`, `classify()`/`glyphFor()` in `src/data/garments.js`, `GarmentGlyph.jsx` reading `src/assets/garment-sprite.svg` (traced by `tools/garment-sprite.py`) |
| 3 | Body + garment produce the 2D pattern, via FreeSewing or Seamly Lite, on a generate press | `src/components/TopBar.jsx` + `assets/icons/sketch-engine-*.png`, `OFFERED_ENGINES` in `src/engines/index.js`; the pressed garment is passed to `runStudio({ garment })` and drafted by `draftWith(engine, garment)` |
| 3b | The garment itself, front and back, as it sews up | `src/lib/stitch.js` (`stitchViews(panels, { kind })`) rendered by `src/components/art/StitchView.jsx` in `src/components/Board.jsx` — every outline is a path out of `draft.panels` |
| 3c | Dedicated labelled SewFormer RGB workspace, with pattern previews and clearly separated external 3D/editing limits | `src/components/SewformerWorkspace.jsx`, `src/lib/sewformer-preview.js`, `server/sewformer.mjs`; optional planner adapter plus host-side CLI adapter in `server/sewformer-local.mjs` and `scripts/sewformer-local-adapter.mjs`; setup documented in `docs/sewformer.md` |
| 4 | Multi-agent brain, per-engine agents, cut validator | `src/agents/orchestra.js` (supervisor → drafter → validator → release) and `src/agents/cutValidator.js` |
| 5 | Production sheet in a popup, opened by the pattern on the board | `src/components/Board.jsx` + `src/components/art/PatternSheet.jsx` (`production`), `src/components/Modal.jsx` |
| 6 | Copy the complete debug log (UI + backend + agents) | the copy seal in `WardrobeBar.jsx`; `buildDebugReport()` + `copyText()` in `src/lib/atelier.js` |
| 6 | Dummy data on the board, no backend | `src/data/catalog.js` + the mock resolver in `src/lib/atelier.js` |
| 7 | Retro look and motion throughout | `src/theme.css` (paper, ink rules, ribbon accents, typed-on clip reveal) and Motion variants in every component |
| 9 | Typewriter skin, nothing behind anything | `src/theme.css` — one paper ground, `background: none` on every element, structure from rules only |
| 10 | Size bar that rescales the renders | `src/components/SizeBar.jsx` drives a single `--zoom` variable on `.atelier` |
| 11 | Real back poses, not a mirrored front | `assets/icons/back-*.png` via `BACK_ICONS` / `garmentBackIcon()` in `src/data/icons.js` |
| 12 | CLO3D-standard 2D pattern with measurements | `src/data/blocks.js` drafts the pieces in centimetres from the body block; `art/PatternSheet.jsx` draws them at one shared scale with cut line, inset seam line, grain arrows, notches, drill holes, fold marks, per-piece dimensions, a cm spec block and a 10 cm scale rule |
| 13 | The size bar really resizes the renders | `src/components/useFitTiles.js` measures the board, hands each tile an explicit pixel size, and multiplies it by `--zoom` |
| 8 | React JS with Motion | React 18 + `framer-motion` 11; no other animation library |

## The icons

Every icon is a rendered 3D object with a real alpha channel, matted from the model output:

- four wooden artist's mannequins — man, woman, boy, girl (`figure-*.png`)
- a folded stack of base layers and a hooded mantle (`layer-*.png`)
- twelve garments on an invisible ghost mannequin, front pose (`tee`, `shirt`, `robe`, `dress`,
  `vest`, `trousers`, `skirt`, `jumpsuit`, `shorts`, `hoodie`, `coat`, `cape`)
- all twelve shot again **from behind** (`back-tee`, `back-shirt`, …) with the construction
  the back actually has: centre-back seams, yokes, half-belts, vents, hoods

and — the wardrobe — **one SVG sprite of 100 traced garment glyphs** (`assets/garment-sprite.svg`):
twenty-five innerwear and twenty-five outerwear studies at two body proportions, referenced by the
wardrobe through `<use href="#g-inner-undervest-adult">` the moment a garment is pressed. No
per-garment image files.

They live in `src/assets/icons/` and are imported through `src/data/icons.js`, so Vite bundles
them and nothing is fetched at runtime. `tools/matte.py` turns a render into an icon: it finds
the two grey tones of the model's painted checkerboard, takes the biggest non-checker blob as
the subject, fills its holes, repaints see-through patches from their nearest cloth pixel,
erodes and feathers the edge, crops, pads and writes a 640 × 640 RGBA PNG. Newer renders are
asked for on **solid black** instead, which the `--key=black` mode keys by luminance — that is
how `tee` came out pixel-clean.

> The wardrobe's glyphs are fifty *base studies* traced into paths: a garment is a block plus
> numbers, so the greatcoat, the storm coat and the carrick — one coat block at three lengths — are
> the same study cropped at that length. `tools/garment-sprite.py` composes, traces and writes the
> sprite in about a minute; `docs/glyphs.md` documents every source, prompt and recipe.
>
> Every kind now has both poses: 18 front icons (four figures, two layers, twelve garments) and
> 12 backs. `npm run smoke` prints a `NOTE` naming any kind that is ever added without a render,
> and falls back to the vector drawing for that plate instead of failing.

Patterns are the exception, and deliberately so: the drafting sheet and the small front/back
construction drawings stay as vector geometry (`art/PatternSheet.jsx`, `art/StitchView.jsx`)
because they are measurements, not photographs.

## The 2D pattern

`src/data/blocks.js` is the block room: every piece is **drafted in centimetres** from the body
measurements, with the arithmetic a cutter actually uses — bust/4 plus ease for the torso width,
a neck drop of neck/6 + 18 mm, an armhole depth derived from the bust, a sleeve cap built on
that same armhole depth, darts marked from the seam to their apex, the fly and crotch curve on
trousers, the half-belt and vent on the coat. Curves are sampled Béziers, so a bodice has a real
armhole rather than four corners.

**Every garment type has its own cut.** They are not one body block at twelve lengths — the
construction differs, and so do the pieces:

| Garment | Signature construction |
| --- | --- |
| Tee | relaxed body, dropped shoulder, deep armhole, banded crew neck, short set-in sleeve |
| Shirt | placket front cut 2 with a 1.8 cm button stand, separate back yoke, box pleat, knife-edge leaf collar + stand, cuffed sleeve, chest patch pocket |
| Robe | kimono wrap front with a long diagonal front edge, shawl band, kimono sleeve, flared skirt panel, sash |
| Dress | fitted bodice with a side bust dart **and** a waist dart, gathered skirt front/back, cap sleeve |
| Vest | deep V neckline, pointed hem, cut-away armhole, back strap marks, armhole facing |
| Trousers | fly extension + pleat + slanted pocket on the front leg, deeper back rise with waist darts, waistband, fly shield, pocket bag, belt loops |
| Skirt | darted panel (one dart front, two back), curved waistband |
| Jumpsuit | bodice block joined to trouser legs at a waist seam, with sleeve and waistband |
| Shorts | short leg with fly, patch pockets, drawcord waistband |
| Hoodie | **raglan** sleeve (no shoulder seam), two-piece hood (side + centre on fold), kangaroo pocket, rib cuffs and hem band |
| Coat | lapel front, centre-back seam with an inverted vent, **two-piece sleeve** (upper + under), collar, pocket flap, belt, front facing |
| Cape | shaped quarter panel with a shoulder dart, hood side + centre, clasp tab |

A smoke check enforces this: it fingerprints each kind's piece list and fails if two kinds are
ever cut the same way.

`art/PatternSheet.jsx` then lays those pieces out at **one shared scale** — chosen by search so
the sheet fills its board without overflowing — and annotates them the way a CAD system prints
its 2D window, because that is the standard a cutter reads:

Every piece also carries an **A/B/C code**, its cut count and its allowance, because that is how
a cutting ticket refers to them.

| Mark | Meaning |
| --- | --- |
| solid outline | **cut line** — the edge that goes under the shears, allowance included |
| dashed line inside it | **seam line**, inset by the block's allowance (1.0 cm inner, 1.5 cm outer) |
| double-headed arrow, `GRAIN` | **straight grain**, always along the piece's longest axis |
| ticks at the side seams | **notches**, so front and back line up when sewn |
| circle with a cross | **drill hole** at the dart / bust point |
| dashed rule at the edge, `ON FOLD` | the piece is **cut on the fold**, so the edge is the centre line |
| dimension lines | the piece's **cut width and height in centimetres**, taken from the geometry |
| bottom-left rule | a scale bar, so you can measure the sheet with a ruler |
| right-hand block | the **size spec**: bust, waist, hip, ease, length, sleeve, shoulder, hem, plus pieces, cut parts, fabric weight and allowance |

Because the pieces are drafted from the same numbers the spec block prints, the sheet is
internally consistent: a 106 cm bust gives a 28 cm quarter panel, the sleeve cap is as deep as
the armhole it has to set into, and the printed dimensions are the geometry's own bounding box.
The garment data is still dummy — deterministic from the fixed seed in `catalog.js` — but it is
dummy *measurements*, not dummy shapes.

Rendered samples: a stamped production sheet drafted by **FreeSewing's Carlton** in
`docs/production-sheet.png`, the same garment drafted from the **Seamly `.val`** in
`docs/production-sheet-seamly.png`; the atelier's whole set of twelve in `docs/pattern-set.png`;
the wardrobe's 100 glyphs in `docs/garment-drawer.png` (drawn from the traced paths); and single
sheets from the block room in
`docs/pattern-coat.png`, `docs/pattern-shirt.png`, `docs/pattern-skirt.png`,
`docs/pattern-hoodie.png`. All the icons, fronts above and backs below, are in
`docs/icon-sheet.png`.

## Four drafting sources, four agents, one production sheet

The top bar offers four source studies — no words, only `aria-label`s — each backed by a real
drafting engine and its own agent:

| tile | engine | what actually runs |
| --- | --- | --- |
| brass compass | **FreeSewing** | the published designs, drafted live: `@freesewing/teagan` for a tee, `simon` for a shirt, `bella` a dress, `carlton` a coat, `huey`, `sandy`, `titan`, `brian`, `aaron` — instantiated with this body's measurements and this garment's fit, drafted and rendered by FreeSewing 4.11.0 on every request |
| rolled pattern tied with twine | **Seamly Lite** | a Seamly `.val` (schema 0.2.4) written for this garment with its fit as `#increments`, then evaluated by our own Valentina reader and formula engine — the sheet is the file's output, and the save seal hands you the `.val` + `.smis` pair |
| pattern pieces and punched tape | **GarmentCode** | the garment programs of GarmentCode (MIT, upstream `3b3c23c`) — its body parameters, its design tree and the panel arithmetic of `tee`, `bodice`, `sleeves`, `skirt_paneled`, `circle_skirt`, `pants`, `bands` and `collars`, ported to JavaScript and composed per garment class. The Python package needs numpy, a body mesh and a cloth solver; what runs here is its construction, not its simulator, and the trace says exactly that ([docs/garmentcode.md](docs/garmentcode.md)) |
| pattern piece and plate camera | **SewFormer** | the pattern **specification** that SewFormer predicts from a photograph (SIGGRAPH Asia 2023, upstream `281202a`) — panels as closed vertex loops, one relative control point per curved edge, a stitch list of `(panel, edge)` pairs, and the parameter influences that resize it. Eight templates in that format cover the twelve garment kinds; the model itself (PyTorch + checkpoint + SMPL + a Maya simulator) is cited, not bundled, and the upstream publishes no licence, so nothing of it is copied ([docs/sewformer.md](docs/sewformer.md)) |

Pressing one starts the **studio** (`src/agents/orchestra.js`): four agents, each with its own
mandate and its own log lines.

| agent | responsibility |
| --- | --- |
| **supervisor** | writes the brief (body, layer, fabric, measurements, the ten-garment shortlist), asks the planner for fit intents, and **chooses the garment** — but only one that is on the rack; an invented kind is refused |
| **drafting agent** | one per engine, isolated: it can only call its own `draftWith()` |
| **validator** | runs the production audit *and* `validateCut()` — 17 geometry checks on the cutting shapes themselves (closed pieces, piece codes, allowance, fold edges, notches, grain, front/back balance, hem swing, darts). Its verdict is arithmetic, not opinion, and no other agent can overrule it |
| **release** | stamps the sheet: `RELEASED` only when both the cut checks and the audit pass, otherwise `NOT RELEASED` with the findings still printed |

The validator is also the only agent allowed to send work back: a miss a *fit number* can move
(balance, hem swing, allowance, ease floor) becomes a new ease/allowance for the drafting agent,
bounded at three passes. Geometry it cannot fix is reported, never nudged into passing.
Details, contracts and the full check table: [docs/agents.md](docs/agents.md).

The atelier block room (`src/data/blocks.js`, eleven hand-built constructions) is still the
house's own cut — it drafts the catalogue and is the reference both engines are measured
against — but it is no longer a choice on screen.

### The planner runs on your machine

The agent's one question — *what ease, what allowance, which checks?* — goes to a model you host
yourself. `docker compose up --build` is the whole setup: nginx serves the page and proxies
`/planner/` to `server/planner.mjs`, which talks to Ollama on the same Docker network. Same
origin, no CORS, no key anywhere in the client.

**Exactly one model is deployed:** `qwen2.5:1.5b-instruct`, ~1 GB, on CPU, swappable with
`LLM_MODEL` (`qwen2.5:7b-instruct`, `llama3.2:3b`, …). Its only job is the plan JSON —
`adjust.ease_cm`, `adjust.sa_cm`, `expect[]`, `rationale`, `confidence`. It is never asked for
geometry: the block room, FreeSewing, Seamly, the audit and the repair loop are all deterministic
code. Full inventory, ports and knobs: [docs/local-stack.md](docs/local-stack.md).

Behind one contract (`src/agents/llm.js`) there are three providers:

| provider | when | what it is |
| --- | --- | --- |
| `local-planner` | `VITE_PLANNER_URL` points at `/planner/plan` (the Docker image, or `npm run planner` behind the Vite proxy) | `server/planner.mjs`: brief-only, forces JSON, extracts the first balanced object, rate-limits 20/min, returns `{text, usage, hash, model, provider, latency, requestId}`; `/healthz`, `/readyz`, `/metrics`, RFC 9457 errors — see [docs/operations.md](docs/operations.md) |
| `edge` | the URL is absolute and a publishable key is set | `supabase/functions/loomspire-planner`, the same contract on a Deno edge function, kept as the hosted alternative |
| `mock` | default, and the floor for every failure | deterministic arithmetic in the browser — unreachable, slow, unkeyed (`503 missing_key`) or prose answers degrade to it, and the reason lands in the agent log and the copied bundle |

A key is optional: the local planner needs none, the hosted function wants the project's
*publishable* key. The local planner also **warms the model at boot** and the browser's ceiling is
a build knob (`VITE_PLANNER_TIMEOUT_MS`, 4 s by default, 20 s in the Docker image), because a
model on CPU is slower to first token than an API.

The bundle prints which one answered (`planner : local · …`, `planner : edge · …`,
`planner : mock · …`), the host it reached and why it fell back, so there is never any doubt about
whether a call left the browser.

Neither source ships a pattern. There are no 2D pattern assets in this repository: both engines
**compute** the sheet when it is asked for, from the garment's measurements and fit, and the sheet
prints which design — or which `.val` — drafted it (`DRAFTED LIVE · FREESEWING 4.11.0 · CARLTON`).

Seamly2D is a desktop application (Qt/C++, GPL-3.0) and cannot run in a browser, so that agent is
honest about the boundary: it writes the `.val` + `.smis` pair (the save seal appears when the
draft carries files) and drafts the sheet by **evaluating the file** — points, splines, detail
nodes, `Line_A_B` variables, formulas over SeamlyMe measurements. Change the ease or the body and
the same file drafts different pieces. Details, the design map and the exact claims, are in
[docs/engines.md](docs/engines.md). `docs/engines.png` shows the same coat and trousers drafted by
the first three engines, left to right.

A fifth path — the atelier's own block room — still cuts the start sheet and every catalogue
thumbnail; it is not a choice on the drafting screen. The four offered sources are four different
kinds of integration: FreeSewing is code we run, Seamly is a file we write and read, GarmentCode is
a port of published arithmetic, and SewFormer is a *format* we read. All four end in the same panel
model, so the sheet draws them and `src/lib/stitch.js` sews them identically.

The FreeSewing package is code-split per design: pressing the tile fetches core plus *one* design
(176 kB core + 20–80 kB design, gzipped), not all nine. A Seamly run never pays for it.

## The mock backend and the debug bundle

`src/lib/atelier.js` keeps one ring buffer (600 entries) with five channels:

- `ui` — clicks, selections, popups, copy attempts, written by the React app
- `state` — board transitions (body chosen, garment chosen, generate pressed, source armed)
- `api` — request / response lines from the in-page resolver
  (`GET /api/garments?figure=…&layer=…`, `GET /api/patterns/<id>`) with id, payload size and
  measured latency
- `agent` — the studio: the brief, the plan, the drafting pass, the validator's findings, the stamp
- `pattern` — **how the 2D sheet was generated**, step by step, and whether it was generated at all

The copy button serialises a bundle with a header (session id, version, timestamp, user agent,
viewport, URL), the state at copy time — including the draft's engine, geometry hash, input hash
and verdict — then a **2D PATTERN LOG** section, the UI log, the agent log, the backend log and a
merged timeline.

The pattern log is the answer to *"is this sheet generated every time, or is it loaded?"* Every
draft prints each engine phase with its own timing (`import carlton · 87 ms · fetched now`, `render
carlton · 27 ms · 85 510 bytes of SVG`, `eval front · 2 ms · 8 points · 2 splines · 10 formulas`),
every piece with its size and area, and then a fingerprint of the geometry. A second draft of the
same garment with the same numbers must reproduce that fingerprint (`REPEAT · identical inputs →
identical geometry · drafted again from scratch`), and a draft with different numbers must not
(`DYNAMIC ✓ inputs changed (ease_cm 12→20) → new geometry 6ec469fe (was 7b4db1b1)`). A changed
input that does *not* move the geometry is reported as `CLAMPED ⚠` — a fit knob the design threw
away — and identical inputs that *do* move it as `NON-DETERMINISTIC ⚠`. The bundle ends the
section with a table of every draft in the session and the verdict in words, so the whole
question is answered without reading any other part of the log.
Clipboard access goes through `navigator.clipboard.writeText()` with a `document.execCommand`
fallback, and the method used is itself logged. With the chrome gone the buffer is no longer
displayed — the seal is the way to get it — which is exactly the requirement: the *complete*
log lands on the clipboard in one press.

## Verification

Three harnesses run without a browser:

```bash
npm run verify         # everything below, in order; exits non-zero on the first failure
npm run lint           # layering, cycles, one logging door, no secrets, no console in src/ (10 checks)
npm run test           # node:test — config, logging, errors, routes, stitching, transport, GarmentCode, SewFormer (110)
npm run smoke          # every edge of the board, every studio run, every engine (88 checks)
npm run pattern:check  # 2 000 drafts: every garment, four sources, validator + audit + re-draft
npm run flow           # mounts the real app in jsdom and clicks it through (115 checks)
npm run planner:check  # the HTTP chain end to end: fake model → planner → client (26 checks)
npm run compose:check  # docker-compose.yml read the way compose reads it (defaults, one model tag)
npm run deploy:check   # Dockerfiles + compose + nginx: pinned, non-root, healthchecked (31 checks)
npm run art            # rasterises the vector drawings to .smoke/svg/*.png
```

`.github/workflows/ci.yml` runs exactly that list, then builds both container images, asserts the
runtimes are not root, probes `/healthz` and `/readyz` inside the running planner container, and
stops it on `SIGTERM` — the one thing this authoring machine (no Docker) could not do.

`npm run planner:check` spawns `server/fake-llm.mjs` (an OpenAI-compatible stand-in, not a model)
and `server/planner.mjs`, then drives the real transport in `src/agents/llm.js` over HTTP against
them — health, a valid plan, a forged system prompt ignored, the 8 kB cap, the rate limit, and
prose / `500` / timeout each surfacing as `502`/`504` then as a mock fallback carrying its reason,
plus the case that actually bit: a model tag nobody pulled, which now answers `503 model_missing`
and names the command that fixes it instead of a generic upstream 502.

`npm run lint` is deliberately small and dependency-free — the rules this codebase needs are about
layering (`src/` never imports `server/`), one logging door (`src/lib/log.js`), no key-shaped
strings and no `dangerouslySetInnerHTML`; ESLint would only be a longer way to say the same thing.
`npm run test` uses `node:test`, mounts the planner's handler on an ephemeral port without spawning
a process, and injects the upstream, so the error paths (415/413/429/400, model missing, prose
answers, timeouts) are exercised in ~0.5 s.

`npm run compose:check` is the same idea one level up: it reads `docker-compose.yml` textually and
fails on a `${VAR}` with no default (compose substitutes the blank string and only warns once), on
a model tag that is not defined in exactly one place, and on a pull that would interpolate its tag
at parse time instead of at run time. The Docker image has not been built in this environment (no
daemon here); the compose file and both Dockerfiles are validated by that check, by parsing the
YAML, and by running the same server and proxy directly.

`npm run smoke` fails on a thrown component, a catalogue that has drifted (25 garments per
body + layer, 500 distinct names, unique ids and cuts, a symbol for every one and no glyph twice in a
row, a sprite of 100 with no missing id, real geometry, every garment above its layer's ease floor), any
**visible word** outside the sheet, a sheet that has lost its legend, cut ticket, tolerances or
QC stamp, a shell without the size bar, or any `<header>`, `<footer>` or `<nav>`.

`npm run smoke` also runs the **studio** for every body × layer × offered engine (16 runs): each
one must release, finish all four stations, cut the garment that was **pressed** (not one of its
own choosing), and keep piece codes sequential. The validator is tested as an instrument:
two-point pieces, NaN coordinates and duplicate codes are refused, a clean cut passes. The
supervisor is driven with a stubbed plan that names a *different* garment, to prove the press
wins and the plan's fit numbers are still used; and without a press, to prove the replay path
still follows the plan. A plan naming an invented garment is refused.

`npm run flow` mounts `App` in jsdom and drives the whole board: ten two-letter labels → a body (which
fills both dropdowns with 50 names) → a garment from the outerwear dropdown → generate → the
chain runs → the 2D pattern appears next to the garment's two sewn views → the pattern opens the
production popup, whose title block must name the garment that was pressed → a second run on
Seamly Lite → save → copy. It asserts that generate is inert until a garment is chosen, that
choosing in one dropdown releases the other, that both views are sewn from the draft's panels and differ, that a new
body clears the sheet, that nothing but the dropdowns and the sheet carries a word, that the
sheet prints `FS-CORE` or `SEAMLY` with its stamp and cut ticket, and that the copy seal puts a
bundle with the UI log, the agent log and `POST /api/agent/plan` on the clipboard.

`npm run smoke` also drafts every garment class with all four engines, asserts that no engine
repeats a cut or produces a non-finite coordinate, that no offered source drafts the
atelier's cut, that the FreeSewing sheet names its package (`@freesewing/simon@4.11.0`) and
re-drafts when ease or length changes, that the body model fills FreeSewing's measurement
vocabulary, that the `.val` is parametric (≥8 formulas over measurements/increments), that
re-reading it reproduces the panels and that a wider chest or a longer garment re-drafts them,
that `endLine` points resolve through the formula engine, that the planner is deterministic,
schema-checked and clamped, and that the live-planner transport posts only a brief (never a
system prompt), works with **no key at all** against a relative `/planner/plan`, and falls back to
the mock on `503 missing_key`, a dead fetch or a prose answer. `npm run flow` drives the rail itself: ten two-letter labels and no
picture, one `aria-pressed`, the two sewn views appearing only with the draft, the printed source changing, the cut changing, the save seal appearing on the
Seamly tile and writing a `.val` + `.smis`, and the agent log reaching the clipboard bundle.

`npm run art` exists because this environment has no browser: the drawings are reviewed as
PNGs, and `instant` props on the art components render their finished state for it.

## Architecture

Four layers, one direction. Nothing below imports anything above it, and `npm run lint` fails the
build if that stops being true.

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ src/components/            the board: rail · top bar · board · wardrobe bar   │
│ src/App.jsx                state, the generate press, popups, the copy seal    │
├───────────────────────────────────────────────────────────────────────────────┤
│ src/agents/                orchestra (4 stations) · patternAgent · cutValidator│
│                            llm.js — the one planner transport + mock fallback  │
├───────────────────────────────────────────────────────────────────────────────┤
│ src/engines/               freesewing · seamly (.val) · val · formula · detail │
│ src/lib/stitch.js          drafted panels → the garment you can look at        │
│ src/lib/atelier.js         session ledger + the in-browser mock backend        │
├───────────────────────────────────────────────────────────────────────────────┤
│ src/data/                  catalogue (500 garments) · blocks · measurements   │
└───────────────────────────────────────────────────────────────────────────────┘

server/  ── the only process ──  config → log → problem → app → planner (entry)
```

| concern | where it lives | what enforces it |
| --- | --- | --- |
| configuration | `server/config.mjs` (one schema, validated at boot) | `tests/config.test.mjs` |
| logging | `server/log.mjs` (JSON/pretty, correlation ids, redaction) | `tests/log.test.mjs` |
| errors | `server/problem.mjs` (RFC 9457 + the v0.1 fields) | `tests/problem.test.mjs` |
| routes, upstream, rate limit | `server/app.mjs` (no process, no `listen`) | `tests/server.test.mjs` |
| lifecycle | `server/planner.mjs` (startup, signals, shutdown only) | `npm run planner:check` |
| the page's logging | `src/lib/log.js` (the only door to `console`) | `npm run lint` |

Operational detail — endpoints, error codes, log fields, metrics, env-var ranges, container
hardening — is in **[docs/operations.md](docs/operations.md)**. What was wrong before this was
production-shaped, and what was deliberately left alone, is in **[docs/audit.md](docs/audit.md)**.

## Layout

```
index.html
src/main.jsx            fonts (self-hosted) + root
src/App.jsx             the board: rail, bars, generate, popups, copy
src/theme.css           the whole look
src/data/catalog.js     figures, layers, the rack builder (25 per body × layer), names, fabrics
src/data/garments.js    the classifier and the fifty glyph studies — 25 innerwear, 25 outerwear —
                        plus classify(), glyphFor() and garmentMeasure()
src/data/garment-catalogue.json   the fixed wardrobe: 500 names, five age bands × two genders
                        × two layers × 25, verbatim, in the order the wardrobe lists them
src/lib/atelier.js      session ledger, mock resolver, debug bundle, clipboard
src/components/         AvatarRail · WardrobeBar · TopBar · Board · Modal · SizeBar ·
                        art/PatternSheet · art/StitchView
src/lib/log.js          the page's one logging door (dev-only console mirror)

src/engines/index.js     engine registry: atelier · freesewing · seamly · garmentcode · sewformer, one model
src/engines/freesewing.js  the published designs, drafted + rendered live (one chunk per design)
src/engines/fs-body.js   nine garment numbers → FreeSewing's 38 measurements, and the option map
src/engines/seamly.js    the garment's .val + .smis, and the draft that reads them back
src/engines/seamly-patterns.js  the .val templates: bodice, skirt, trouser (formulas, not numbers)
src/engines/gc-body.js    GarmentCode's body parameters + design tree (with its proportions)
src/engines/gc-panels.js  GarmentCode's component programs, ported panel by panel
src/engines/garmentcode.js  the port's assembly: design → panels → the page's panel model
src/engines/sw-spec.js   SewFormer's pattern spec: relative curvature, stitches, parameter influences
src/engines/sw-pieces.js   the pieces its templates are built from, and how a parameter moves them
src/engines/sw-templates.js  eight templates in that format, one per garment family
src/engines/sewformer.js  the engine: measurements → parameters → spec → the page's panel model
src/engines/val.js       Valentina reader + evaluator: points, splines, details, Line_A_B
src/engines/formula.js   Seamly-style expression evaluator
src/agents/patternAgent.js  brief, plan schema, production audit (the shared instruments)
src/agents/orchestra.js    the studio: supervisor → drafting agent → validator → release
src/agents/cutValidator.js the validator's instrument: 17 checks on cut geometry
src/agents/llm.js        planner transport: local service, edge function, mock, fallback
server/planner.mjs       the planner service entrypoint: startup, signals, shutdown
server/config.mjs        the environment schema — every variable, every bound, validated once
server/log.mjs           structured logs: JSON/pretty, correlation ids, secret redaction
server/problem.mjs       RFC 9457 error bodies + the headers every response carries
server/metrics.mjs       Prometheus counters and gauges, bounded labels
server/app.mjs           the routes, the upstream call, the rate limiter, CORS (no process)
server/fake-llm.mjs      OpenAI-compatible stand-in used by `npm run planner:check`
server/Dockerfile        the planner image: pinned, non-root, /healthz, SIGTERM drain
tests/                   node:test — config · log · problem · server · stitch · llm · env-example ·
                        garmentcode
Dockerfile               the app: node build → nginx, planner proxied same-origin
deploy/nginx.conf        static page + /planner/ hop to the planner container
docker-compose.yml       app · planner · ollama · model-pull (pinned, read-only, healthchecked)
supabase/functions/loomspire-planner/  the hosted planner (Deno), the optional alternative
.env.example             every variable, with its range and its default (copy to .env)
docs/local-stack.md      one-command local stack: services, ports, the model, the limits
docs/operations.md       endpoints, error codes, log fields, metrics, env ranges, containers
docs/garmentcode.md      the third source: what was ported, what was not, and why
NOTICE                   upstream attributions (GarmentCode MIT; SewFormer cited, unlicensed)
docs/audit.md            the production audit: findings by severity, and their disposition
src/components/Icons.jsx  the only glyphs in the app: back, copy, check, close, zoom, save
src/assets/icons/       the matted renders (layers, engines, garment backs)
src/components/art/     StitchView · PatternSheet (vector drawings)
src/lib/stitch.js       the panels sewn back up: front and back views
tools/matte.py          render → transparent RGBA icon
tools/sketch.py         colour render → graphite sketch icon (the chooser medium)
tools/garment_studies.py  the wardrobe's 50 recipes: study → crop → mirror → body proportion
tools/garment-sprite.py   those studies → src/assets/garment-sprite.svg (100 traced symbols,
                        the QA sheet's source — no longer shipped to the page)
scripts/sprite-sheet.mjs  the sprite → docs/garment-drawer.png, the QA contact sheet
src/data/icons.js       icon registry (layer / engine)
src/data/sprite.js      the traced garment sprite: tests and the QA sheet only
src/components/Icons.jsx  interface glyphs (back, reset, copy, check, close, zoom)
scripts/smoke.jsx       headless render checks
scripts/flow.jsx        jsdom click-through of the whole flow
scripts/planner-check.mjs  real HTTP chain test against the local planner
scripts/lint.mjs        layering, cycles, console, secrets (no dependency, no config)
scripts/deploy-check.mjs  the container files read the way a platform reads them
.github/workflows/ci.yml  the whole list above, plus a real docker build
scripts/flow.mjs        jsdom bootstrap for the flow test
scripts/preview.jsx     exports artwork SVGs
scripts/raster.mjs      SVG → PNG contact sheets
```

## Notes and limits

- Measurements are illustrative, not graded: the sheet is a sketch, and no block is solved.
- The garment on the board is **placed, not draped**: `src/lib/stitch.js` seats each drafted panel
  where a cutter would sew it — halves mirrored, extensions stacked, sleeves tucked into the
  armholes — but it is a flat lay, not a simulation. Collars and collar stands are left off on
  purpose: drawn flat they say nothing the neckline does not, and a curved stand dropped above
  the shoulders reads as a flag. Facings, cuffs, pockets and welts go with them.
- The twenty-five garments per layer are fixed, so the wardrobe never reshuffles. They are a
  ledger, not a wardrobe: twelve construction blocks (`src/data/blocks.js`) dressed by the
  catalogue's names into length, sleeve, sweep and room. Two garments share a block when they
  really are one block at two lengths (the greatcoat and the carrick), and `npm run smoke` fails
  if two of them ever draft the same panels.
- The dropdowns and the rail's two-letter labels are the only words in the interface, and they
  have to be: fifty garments cannot be told apart by eye at 300 px, and a name is the one thing
  that distinguishes "Womens Tailored High-Waist Wide-Leg Trousers" from "Womens Wide-Leg Linen
  Culotte Pants"; ten bodies cannot be told apart by a thumbnail at 60 px, and `IB`/`IG` can.
  Everything else — the layers, the sources — is still a graphite study with a name only for
  assistive tech.
- The wardrobe's glyphs are traced studies of garments, not of the exact numbers behind them: the
  length variants are the same photograph cropped at that length, and ten bodies share two
  proportions (adult, child) — `tools/garment-sprite.py`. They are vector paths, so they stay crisp
  at every size the rule offers; the drafted sheet is still the precise artefact.
- The sprite is inlined into the page rather than fetched: `<use href="#id">` does not resolve
  across documents, so `sprite.svg#id` would draw nothing. One file, 830 kB, one parsing cost.
- The chooser icons are derived, not drawn: `tools/sketch.py` maps each colour render's
  luminance and contour onto one warm black and multiplies its alpha by the ink density, so the
  photo-real form survives as pencil and the background stays genuinely transparent. Re-run it
  after any new render.
- The validator judges geometry, not taste: a cut can be released and still be an ugly garment.
  That is the honest split — the model proposes fit, the code proves the shape.
- Without labels the page leans on hover (solid rule, ribbon underline, blinking caret) and the
  single carriage lever; screen readers get names through `aria-label` on every control.
- The board fits the viewport down to about 900 × 560; below that it deliberately starts to
  scroll rather than shrink the renders past legibility.
- `raw-icons/` holds the untouched 1536 px renders and is git-ignored; only the matted
  640 px icons are committed.
- The FreeSewing tile runs the published designs, which means their vocabulary comes with them: a
  coat has the pieces Carlton drafts (front facing, tail, two-part sleeve, belt, welt pockets), and
  a garment class with no published counterpart borrows the closest construction and says so
  (a cape is a sleeveless Carlton; a jumpsuit is Teagan + Titan). Designs are pinned at 4.11.0.
- A design's own range is honoured, not overridden: `lengthBonus` stops at 60 % of nape-to-waist,
  so a floor-length coat drafts at Carlton's longest and the sheet prints the option it used.
- The Seamly2D tile writes, reads and **evaluates** Seamly's file format; it does not run Seamly.
  A `.val` that uses a point type the reader does not implement fails with the node's name rather
  than drawing half a piece. The formula-driven templates are the atelier's; the hard-coded
  patterns shipped with Seamly forks would evaluate but would not be parametric, which is why
  they are not what the engine drafts.
- The planner is a real loop (brief → plan → validate → draft → audit → repair) with a real model
  when one is running: `qwen2.5:1.5b-instruct` on your machine, brief-only, JSON-forced, and
  validated before its numbers are used. With no model it degrades to deterministic arithmetic in
  the browser, so the same garment and engine always produce the same plan offline.
- A 1.5B model is small on purpose: it fits in CPU and memory and its answers are checked anyway.
  It keeps writing the rationale, not the geometry.
- Docker is not installed in the environment this was written in, so the image build is the one
  step that has not been executed here; everything the containers run is exercised outside them.
