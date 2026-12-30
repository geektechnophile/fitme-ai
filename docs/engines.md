# Drafting sources: the engines, the studio and the planner

Step 3 shows **four** rendered tiles at thumbnail size, and the choice is real: pressing one sends
the body and the layer to the studio, whose agents draft through that engine, validate the
cutting shapes and stamp the sheet with the source that produced it (`BLOCK COAT · FS-CORE`).

No tile shows a word. The name of each engine lives in its `aria-label`/`title` and in the
copied debug bundle.

```
 A · FreeSewing                  B · Seamly Lite                  C · GarmentCode
 the published designs,          a .val written for this          its own garment programs,
 drafted live: teagan, simon,    garment and evaluated by         ported: body parameters,
 carlton, bella, sandy, titan,   formula — points, splines,       design tree, panel arithmetic
 huey, brian, aaron              details, increments

 D · SewFormer
 its pattern spec read: a template, the parameter influences
 that resize it, and the decoder from spec to cut pieces
```

A fifth engine still exists and is not offered on screen: the **atelier block room**
(`src/data/blocks.js`, twelve hand-built constructions). It drafts the catalogue the supervisor
chooses from, and it is the reference the others are measured against in the tests — which is why
the verification below speaks of five in the registry and four on screen.

**Nothing on this sheet is pre-generated.** Every offered source computes its geometry at the
moment the studio asks for it, from the garment's own measurements and fit, and the sheet prints
which design — or which `.val`, or which composition of garment programs — did it
(`DRAFTED LIVE · FREESEWING 4.11.0 · CARLTON`, `drafted live · garmentcode 3b3c23c (port) ·
upper:FittedShirt + bottom:Skirt2`, `sewformer 281202a (spec) · template jacket`). There are no pattern assets in this repository: no SVG, no PNG,
no coordinates table of finished pieces. The only drawings checked in are the icon sprite, and the
patterns in `docs/*.png` are renders of what the engines produced when the documentation was made.

## 1. Atelier block room (default)

`src/data/blocks.js` — eleven constructions, one per garment type, drafted in centimetres from
the body measurements. This is the cut the atelier has always produced, and the default the page
opens with. See [drafting-source.md](drafting-source.md) for provenance and the seam-audit
tolerances it is built to.

## 2. FreeSewing — the published designs, drafted live

`src/engines/freesewing.js` no longer imitates FreeSewing: it runs it. A garment class maps to the
design FreeSewing actually publishes for it, and that package drafts the sheet:

| garment | design | | garment | design |
| --- | --- | --- | --- | --- |
| tee | `@freesewing/teagan` (a tank with no sleeve → `aaron`) | | skirt | `@freesewing/sandy` |
| shirt | `@freesewing/simon` | | trousers, shorts | `@freesewing/titan` |
| vest | `@freesewing/brian` (sleeve dropped) | | hoodie | `@freesewing/huey` |
| dress | `@freesewing/bella` | | coat, robe, cape | `@freesewing/carlton` (sleeve dropped for the cape) |
| jumpsuit | `@freesewing/teagan` + `@freesewing/titan` | | | |

The path, per draft:

1. `src/engines/fs-body.js` turns the garment's nine numbers into FreeSewing's thirty-eight
   *body* measurements — height from chest, nape-to-waist from height, cross-seam from seat, and
   so on. This is anthropometry, not patternmaking: a tee and a shirt on the same figure get the
   same shoulders.
2. The same file derives the design's own **options** from the garment's *ratios* — 6 cm of ease
   on a 104 cm chest is `chestEase: 0.06`, a 66 cm tee on a 44 cm back is `lengthBonus: 0.5`,
   sleeve length is a fraction of shoulder-to-wrist — clamped to the ranges the design declares,
   so no plan can throw inside a draft.
3. `new Design({ measurements, options }).draft()` runs FreeSewing's own pipeline
   (`preDraft` → `draftPartForSet` → `postDraft`), with its stores, logs and plugins.
4. `pattern.render()` returns **FreeSewing's SVG**: its layout, its grainlines, its notch
   snippets, its cut-on-fold marks. `readStacks()` parses that SVG back into the atelier's panel
   model (one panel per part, curves sampled to polygons), so the sheet draws FreeSewing's
   geometry in the atelier's ink instead of FreeSewing's stylesheet.

Consequences worth naming: the pieces are named by the design (`COLLAR STAND`, `TAIL`,
`SLEEVE PLACKET OVERLAP`, `BODICE FRONT`), not by the atelier's block room; a coat has fourteen
pieces because Carlton drafts fourteen; a vest has two because Brian's sleeve is dropped. Two
garment classes legitimately share one design (a coat and a robe are both Carlton) and draft
different cuts, because the fit numbers differ.

Length is the one place where a published design's own ceiling shows: `lengthBonus` tops out at
60 % of nape-to-waist by design, so a floor-length coat drafts at Carlton's longest and the sheet
prints the option it used. That is FreeSewing's range, honoured, not an atelier guess.

The designs are loaded with one dynamic `import()` per class (`FS_LOADERS` in `fs-body.js`), so
pressing FreeSewing fetches core plus *one* design package — not nine. Steady-state bundle: 356 kB
of app + 176 kB of core, and the smallest design chunk is 20 kB.

## 3. Seamly2D — a `.val` that is a program

The honest boundary: **Seamly2D is a desktop Qt/C++ application** (GPL-3.0,
[FashionFreedom/Seamly2D](https://github.com/FashionFreedom/Seamly2D)). It has no browser runtime,
no wasm build and no JS API, so nothing in this page "runs Seamly". What a browser *can* share
with it is the thing that actually encodes a pattern: the `.val` file and its companion `.smis`
measurement file.

So the engine does not draw a look-alike. It writes a `.val` and then **executes it**:

1. `src/engines/seamly-patterns.js` holds three template families in Valentina's schema —
   `bodice` (front, back, and a sleeve when the garment has one), `skirt` (front, back,
   waistband), `trouser` (front, back, waistband). Every coordinate is a formula over SeamlyMe
   measurements and increments:
   `<point type="endLine" name="D" basePoint="C" angle="0" length="chest_circ/4+#ease/2"/>`,
   `<spline>` nodes with tangent angles and factors, `<notch>` nodes on named points,
   `<detail>` nodes in cut order, `onFold` on the fold pieces.
2. `src/engines/seamly.js` fills the increments from the garment — `#ease`, `#length`, `#sleeve`,
   `#hem` (flare), `#sa`, `#inseam` — and writes the `.smis` the formulas resolve against.
3. `src/engines/val.js` reads the file back and **evaluates it**: `single`, `endLine`,
   `alongLine`, `midpoint`, `pointOfIntersection` points; `line` and `spline` objects; `Line_A_B`
   and `AngleLine_A_B` variables; the detail's node order as the outline; the formula language in
   `src/engines/formula.js` (measurements, `#increments`, arithmetic, powers, degrees trig, `pi`).
   Unsupported node types are reported by name, never guessed.

The sheet is therefore the *evaluation* of a Seamly file: change the ease, the length or the body
and the same file drafts different pieces — which is exactly what the application does when you
open it with the `.smis` beside it. Both files are offered for download through the save seal, so
the hand-off works in the other direction too.

One consequence, stated plainly: the collection of `.val` files shipped with Seamly forks
(≈40 patterns in `OpnTec/fashionmaker`) is mostly **hard-coded** — `<measurements/>` empty,
literal millimetres in every point — so those files draft the same pieces for every body. This
reader could evaluate them (they use the node types above), but they would not be parametric, so
the atelier ships formula-driven templates instead and keeps the application's vocabulary,
schema and evaluation model.

## 4. GarmentCode — its garment programs, ported

The boundary here is different again, and worth stating precisely because it is the one most easily
overclaimed: **GarmentCode is a Python research codebase** (MIT,
[maria-korosteleva/GarmentCode](https://github.com/maria-korosteleva/GarmentCode), pinned at
`3b3c23c`). It needs `numpy`, `scipy`, `shapely`, a SMPL body mesh and a cloth simulation, so it
cannot run in a browser — but the part that *decides* a pattern is not the solver, it is a body
parameter file, a design tree, and the arithmetic of eight component programs.

Those three are ported:

| file | ports | what it does |
| --- | --- | --- |
| `src/engines/gc-body.js` | `assets/bodies/body_params.py` + `assets/design_params/*.yaml` | the 26 published body keys plus the six `_derived` ones (`_waist_level`, `_leg_length`, `_bust_line`, `_hip_inclination`, `_armscye_depth`, `_base_sleeve_balance`), and the design tree as `{v}` leaves that a garment class patches |
| `src/engines/gc-panels.js` | `tee.py`, `bodice.py`, `sleeves.py`, `skirt_paneled.py`, `circle_skirt.py`, `pants.py`, `bands.py`, `collars.py` | one function per program: the same vertices, the same `tan(shoulder_incl)` on the shoulder edge, the same hip inclination shift, the same crotch extension, the same circle-skirt radius, the same seven neckline shapes |
| `src/engines/garmentcode.js` | `meta_garment.py` | composes a garment class from the programs, flips GarmentCode's y-up centimetres into this page's y-down panel model, and narrates the draft |

Three things are deliberately not literal, and `docs/garmentcode.md` lists them with the reasons:
darts are drawn rather than cut out of the outline, the sleeve cap is built from the armhole's chord
rather than by projecting the armhole onto a cylinder (that needs the mesh), and nothing is
simulated. Every draft's trace ends with that sentence, so the sheet never claims more than it did.

## 5. SewFormer — its pattern spec, read

The boundary here is the most easily overclaimed of the four, so it is stated first: **SewFormer is
a PyTorch model** ([sail-sg/sewformer](https://github.com/sail-sg/sewformer), pinned at `281202a`)
that looks at a garment photograph and predicts a sewing pattern. It needs a checkpoint, SMPL body
predictions and — for its dataset — Autodesk Maya. None of that is in this repository, and none of it
can run in a browser.

What *is* portable is the thing the model outputs: a small declarative **pattern specification**.

| file | reads | what it does |
| --- | --- | --- |
| `src/engines/sw-spec.js` | the spec schema of `Sewformer/`'s output | panels as closed vertex loops, one **relative** control point per curved edge, `(panel, edge)` stitch pairs, and the parameter mechanism (`length`, `additive_length`, `curve`) with meta edges, `parameter_order` and reported range clamps |
| `src/engines/sw-pieces.js` | — | the pieces the templates are built from (`bodiceHalf`, `sleeve`, `skirtHalf`, `trouserQuarter`, `jumpsuitQuarter`, `hoodHalf`, `band`) and the influence helpers that say how a parameter moves them |
| `src/engines/sw-templates.js` | the dataset's panel and parameter vocabulary | eight templates — `tee`, `jacket`, `hoodie`, `dress`, `skirt`, `pants`, `jumpsuit`, `cape` — covering all twelve garment kinds |
| `src/engines/sewformer.js` | — | measurements → parameter values → `applyParameters` → `decodeSpec` → the page's panel model, with its trace and stamp |

The upstream publishes **no licence**, so no code, no template JSON and no weights are included:
the format is re-implemented from the paper and the templates are drafted for this page on a
92 cm bust reference body. That is the one row in the attribution table below that is a citation
rather than a grant. Three departures are deliberate and are listed in
[docs/sewformer.md](sewformer.md) §4: no photograph is involved, each sleeve and the waistband are
one piece rather than the front/back halves a cloth simulator wants, and the templates are ours.

## Attribution and the four upstreams

| upstream | licence | what we use | how |
| --- | --- | --- | --- |
| [FreeSewing](https://codeberg.org/freesewing/freesewing) 4.11.0 | MIT | `@freesewing/core`, `config`, `library`, eight published designs (`aaron`, `bella`, `brian`, `carlton`, `huey`, `sandy`, `simon`, `teagan`, `titan`) | npm dependencies, pinned exactly, imported at runtime; no code copied into this repository |
| [Seamly2D](https://github.com/FashionFreedom/Seamly2D) (`develop`) | GPL-3.0 | the `.val` pattern schema, the SeamlyMe `.smis` measurement schema, the formula vocabulary (`#increments`, `Line_A_B`, degrees trig) | re-implemented from the published format; **no Seamly code, binary or asset is included** — it is a desktop application we exchange files with, not a library we link |
| [GarmentCode](https://github.com/maria-korosteleva/GarmentCode) `3b3c23c` | MIT | the body parameters, the design parameter tree, and the panel arithmetic of eight garment programs | **ported** to JavaScript (source files named above), with the MIT notice reproduced in [`NOTICE`](../NOTICE); no Python, mesh or simulator is included, and the port's three departures from the published code are documented in [docs/garmentcode.md](garmentcode.md) |

| [SewFormer](https://github.com/sail-sg/sewformer) `281202a` | **none published** | the pattern specification format (vertex loops, relative curvature, stitch pairs, parameter influences) and the dataset's panel/parameter vocabulary | re-implemented from the paper and the published schema; **nothing copied** — no code, no template JSON, no weights, and no licence claimed. The model itself is cited, not bundled; see [docs/sewformer.md](sewformer.md) |

The `.val` templates in `src/engines/seamly-patterns.js` are the atelier's own work, written to
Seamly's schema. The GarmentCode port is a derivative work of MIT-licensed code, so its notice is
reproduced rather than merely cited — that is the one upstream whose *source* this repository
carries in modified form. Nothing GPL-licensed is vendored, which is why this repository's licence is not
affected by the Seamly2D side of the table; the FreeSewing packages carry their MIT notice in
`node_modules` and are credited on every sheet that they draft.

## The studio

`src/agents/orchestra.js` is the department that answers a press on a source tile — four agents,
each with its own mandate and tools. The full contract, the validator's 17 checks and the repair
rules are in [agents.md](agents.md); in one table:

| stage | agent | what happens |
| --- | --- | --- |
| brief | supervisor | the chosen body, layer, fabric, measurements, the ten-garment shortlist and the engine become one JSON brief |
| think | supervisor | the model answers with a *plan*: the kind to cut, style, wearing ease, seam allowance, expected checks, confidence |
| choose | supervisor | the plan's `kind` is honoured only if that garment is on the rack; otherwise the layer's default is used and the refusal is logged |
| validate plan | supervisor | schema-checked and clamped; a non-object answer is rejected and asked again once |
| act | drafting agent | `draftWith(engine, garment)` runs the plan's numbers through that agent's own engine, and nothing else's |
| observe | validator | the production audit **and** `validateCut()` — 17 checks on the cutting geometry itself |
| repair | validator → drafter | if an `error` check can be moved by a fit number, ease/allowance change and the engine drafts again (max three passes); anything a number cannot fix is reported |
| release | release | stamps the sheet `RELEASED`, or `NOT RELEASED` with the findings still printed |

Everything lands in the session log under the `agent:` channel, and the planner call itself is
logged like any other backend call (`POST /api/agent/plan`, token counts, response hash). The
debug bundle has a dedicated **AGENT LOG** section beside the UI and backend logs.

### The 2D generation log

The sheet is drawn at render time, so the log can prove it. Each engine returns a *detail record*
(`src/engines/detail.js`): a stopwatch and one entry per phase, with the note the phase wants a
reader to have. `draftWith()` (`src/engines/index.js`) replays that record into the `pattern:`
channel — one line per phase, one per piece, one for the geometry — and then fingerprints it.

| what is logged | FreeSewing | Seamly |
| --- | --- | --- |
| the source | `import carlton · 87 ms · cold · fetched now (dynamic import)` | `template · 1 ms · bodice.val written for this garment · 3 draw(s) · 21 points · 5 321 bytes` |
| how the numbers become geometry | `options carlton`, `draft carlton · 26 parts`, `render carlton · 85 510 bytes`, `parse carlton · 14 panels / 377 points` | `increments`, then one `eval` phase per draw (`8 points · 2 splines · 10 formulas → 28 points`) |
| the files | — | `files written · …val (5 321 B) + ….smis (2 105 B)` |
| the result | `geometry · 14 panels · 377 points · 26 notches · 27 942 cm² · hash 7b4db1b1` | `geometry · 3 panels · 75 points · 6 notches · 13 399 cm² · hash dec60c3e` |

The fingerprint is two FNV-1a passes over every piece's points (geometry) and over the garment's
measurements and options (inputs). Comparing this draft against the previous draft of the same
garment with the same source classifies it in one line:

| inputs | geometry | verdict | what it means |
| --- | --- | --- | --- |
| changed | changed | `DYNAMIC ✓` | the options really drive the cut — this is what the app is supposed to do |
| identical | identical | `REPEAT` | deterministic: the same numbers reproduce the same sheet, and every phase re-ran (nothing was read from a cache) |
| changed | identical | `CLAMPED ⚠` | an option is outside the design's range and is being thrown away |
| identical | changed | `NON-DETERMINISTIC ⚠` | the draft is not reproducible here — a bug, named as one |

The copied bundle gets a **2D PATTERN LOG** section before the UI log: every phase line with its
timestamp, a table of every draft in the session (source, panels, points, notches, area, both
hashes, milliseconds, verdict), the current draft's phase table, and a `VERDICT` block that ends
with the sentence the question was asking for.

**Three providers, one contract.** `src/agents/llm.js` puts a transport behind the loop:

| provider | when | what it is |
| --- | --- | --- |
| `local-planner` | the default in the Docker image and in dev: `VITE_PLANNER_URL=/planner/plan`, no key | `server/planner.mjs`, forwarding to a model on your machine (Ollama by default) |
| `edge` | the URL is absolute and a publishable key is set | `supabase/functions/loomspire-planner`, the same contract on a Deno edge function |
| `mock` | default, and as the floor for every failure | `complete()` in `patternAgent.js`: deterministic arithmetic over the brief, same brief → same JSON, hash + token counts, no network |

The live provider is tried first; if it is unreachable, slow (`VITE_PLANNER_TIMEOUT_MS`, 4 s by
default, 20 s in the Docker build), out of credits, unkeyed (`503 missing_key`) or answers in
prose, the request **degrades to the mock** and the reason is written into the agent log and the
copied bundle. A missing service can never break a screen — that is the rule the whole app is
built on. The harnesses inject the mock explicitly (or a relative URL with no key for the local
case), so they never depend on ambient `.env`.

A key is optional now: the local planner needs none, the hosted function wants the project's
*publishable* key. See [local-stack.md](local-stack.md) for the containers, ports and model
inventory.

### The local planner service

`server/planner.mjs` — one file, plain `node:http`, no dependencies, so its container is a few
megabytes of runtime. It is the same contract as the edge function below:

- `GET /health` → `{ ok, service, version, mode: "local", model, upstream, upstreamUp, modelsSeen, timeoutMs, rateLimit }`, costs no tokens.
- `POST /plan { brief, pass }` → `{ text, usage, hash, model, provider: "local-planner", latency }`.
- **Brief only.** A `system` or `messages` field in the body is ignored; there is no way to make
  it a general model proxy. Bodies over 8 kB are `413`, more than 20 plans a minute per address is
  `429`.
- JSON is forced with `response_format: json_object` (retried once without it if the server
  rejects the field) and the first balanced object is extracted from the reply anyway — small
  local models wander.
- Failures are `502 upstream` / `502 not_json` / `504`, and the browser turns each into a mock
  fallback with the reason recorded.
- At boot it probes the upstream and makes a one-token warm-up call, so the first real plan does
  not pay for the weight load.

Any OpenAI-compatible server works — Ollama (the compose default), llama.cpp, LM Studio, vLLM —
via `LLM_BASE_URL`, with an optional `LLM_API_KEY` for gateways that want a bearer token.

### The edge function (the optional hosted variant)

`supabase/functions/loomspire-planner/index.ts` (deployed, `verify_jwt: false`):

- `GET` → `{ ok, function, version, model, hasKey }` — deploy/health check, costs no tokens.
- `POST { brief, pass }` → `{ text, usage, hash, model, provider, latency }`.
- The caller **cannot send a system prompt**, only a structured brief, so the endpoint cannot be
  used as a general-purpose model proxy on your account.
- The model is called with `temperature: 0`, `max_tokens: 400`, `response_format: json_object`,
  and the first balanced JSON object is extracted defensively anyway.
- CORS echoes the origin (`ALLOWED_ORIGINS`, default `*`), an `apikey` header is required (it is
  the project's *publishable* key — public by design), and a best-effort rate limit of 20 calls a
  minute per client address keeps a stray tab from running up a bill.

```bash
# deploy / update
supabase functions deploy loomspire-planner --project-ref <ref>

# the only secret that matters — add it in the dashboard
#   Project → Edge Functions → Secrets → LLM_API_KEY
# or:
supabase secrets set LLM_API_KEY=<provider key> LLM_MODEL=gpt-4o-mini   --project-ref <ref>

# verify: hasKey should flip to true and POST should return a plan
curl -s https://<ref>.supabase.co/functions/v1/loomspire-planner   -H "apikey: <publishable key>"
```

This path is not used by the local stack: nothing in `docker-compose.yml` references the hosted
function, and the Docker image is built with a relative `/planner/plan`. To choose it, copy
`.env.example` to `.env.local` (git-ignored) and set an absolute `VITE_PLANNER_URL` plus
`VITE_PLANNER_KEY` (the *publishable* key). Leave both empty and the app is fully offline: no
network at all, mock planner.

> The browser, not the server, makes the call — so a preview embedded in a network-restricted
> iframe will fall back to the mock. The bundle says which one answered: `planner : mock · …`,
> `planner : local · …` or `planner : edge · …`, plus `planner route` with the host it reached.

## Verification

```bash
npm run smoke          # 88 checks: the engines, the studio, the 2D generation log, the .val
npm run test           # 95 unit cases, including the GarmentCode port's and SewFormer spec's own claims
npm run pattern:check  # 2 000 drafts: every garment, four sources, validator + audit + re-draft
npm run flow           # 115 checks, including all four sources: arm one, watch the sheet change
npm run planner:check  # 26 checks over real HTTP: fake model → planner → the client transport
```

What they assert, concretely:

- all four engines draft all twelve kinds: ≥2 pieces (a vest is two, a cape is two), ≥3 points
  per piece, finite coordinates, positive area, piece codes `A, B, C…` in order;
- every engine keeps twelve *distinct* cuts, and no two sources ever produce the same cut — the
  picker changes the geometry, or it is decoration;
- the 2D generation log: every engine phase is reported with a finite duration and a note, the
  import and the parse are named apart, identical inputs reproduce the identical geometry hash
  (labelled a deterministic repeat), an 8 cm ease change moves it (labelled dynamic), the Seamly
  engine narrates `.val → eval → panels` and its written files, and the copied bundle carries the
  section with its per-draft table and verdict;
- the FreeSewing sheet names the package that drafted it (`@freesewing/simon@4.11.0`), carries
  FreeSewing's own part names (`COLLAR`, `SLEEVE`, `YOKE`), and re-drafts when the ease or the
  length changes — measured, not asserted;
- the body model fills FreeSewing's measurement vocabulary from the garment's nine numbers, and
  every garment kind names a published design (no silent fallback to the atelier);
- FreeSewing's rendered SVG reads back as panels (stack groups → fabric paths → polygons);
- the `.val` carries a Seamly calculation/details tree, and ≥8 of its formulas read measurements
  or increments — the file is parametric, and the test says so;
- the sheet *is* the file: re-reading the `.val` reproduces the same panels, a wider chest in the
  `.smis` widens them, and a longer garment moves the hem — three separate assertions;
- an unsupported Seamly node (`type="nonsenseNode"`) is reported by name rather than drafted;
- `endLine` points walk through the formula engine, precedence/powers/unary minus evaluate
  correctly, and the trigonometry Seamly patterns use (`sqrt`, `sin`, `cos`, `pi`) is there;
- `npm run pattern:check` walks 2 000 drafts (500 garments × four sources) and requires every one
  to pass the validator and the production audit, to name its source, and to re-draft when the
  body changes;
- the planner is deterministic (same brief → same answer → same hash), a prose answer is
  rejected, out-of-range numbers are clamped rather than trusted, a thin plan is defaulted and
  reported, and the audit passes a clean draft while catching a 2 cm ease on a coat;
- the validator as an instrument: a two-point piece, a NaN coordinate and duplicate piece codes
  are all refused, and a clean cut passes;
- the planner transport: an unconfigured build never leaves the page; a keyless, relative
  `/planner/plan` (the Docker shape) is live and gets labelled `local`; a live function supplies
  the plan and only a brief is posted, never a system prompt (the publishable key travels as
  `apikey`); `503 missing_key`, a throwing fetch and a prose answer all fall back to the mock
  with the reason recorded; the mock's own answer passes the agent's schema;
- `npm run planner:check`, over real sockets: `/health` reports the upstream, a valid host and a
  valid model tag; a plan round-trips and validates; a forged `system` is ignored; 8 kB is
  `413`, the 21st plan in a minute is `429`, prose is `502 not_json`, a `500` upstream is `502`
  and a hung one is `504`; the client transport consumes the real service and the mock catches
  each failure;
- in jsdom: two source tiles, icon-only, named only for assistive tech; pressing one starts the
  studio; all four stations finish; the output icon holds the sheet and prints the source that
  drafted it; the Seamly run adds the save seal and saving writes a `.val` and a `.smis`;
- the studio, 16 times over (body × layer × offered engine): every run releases, the chain
  finishes, the chosen garment is on the rack, and piece codes stay sequential;
- the copied bundle contains the agent log, the planner line, `POST /api/agent/plan` and the
  drafting source.
