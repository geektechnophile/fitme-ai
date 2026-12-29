# Drafting sources: the engines, the studio and the planner

Step 3 shows **two** rendered tiles at thumbnail size, and the choice is real: pressing one sends
the body and the layer to the studio, whose agents draft through that engine, validate the
cutting shapes and stamp the sheet with the source that produced it (`BLOCK COAT · FS-CORE`).

No tile shows a word. The name of each engine lives in its `aria-label`/`title` and in the
copied debug bundle.

```
 A · FreeSewing               B · Seamly Lite
 @freesewing/core 4.10.2      .val 0.2.2 + .smis
 proportional block rules     the block goes out as a
 drafted through Parts/Paths  Seamly file and comes back
                              through our own parser
```

A third engine still exists and is not offered on screen: the **atelier block room**
(`src/data/blocks.js`, eleven hand-built constructions). It drafts the catalogue the supervisor
chooses from, and it is the reference the other two are measured against in the tests — which is
why `docs/engines.png` and the verification below still speak of three.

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
npm run smoke          # 54 checks, including the three engines, the studio and the Seamly round trip
npm run flow           # 74 checks, including the sources: pick one, watch the sheet change
npm run planner:check  # 20 checks over real HTTP: fake model → planner → the client transport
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
