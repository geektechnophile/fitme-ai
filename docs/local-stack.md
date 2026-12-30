# Running the whole thing on your own machine

Nothing in Loomspire needs an account, a cloud project or a provider key. The page is a static
build; the original drafting board's only learned service is the **pattern planner** — the step that
decides *wearing ease, seam allowance and which production checks to expect* for the garment you
picked. This document runs that model locally, in Docker, and says exactly what is and is not a
model. The optional SewFormer studio has a separate, explicitly documented reconstruction-service
boundary; it is not bundled or started by this compose stack.

```bash
docker compose up --build     # first run also pulls the model (~1 GB)
open http://localhost:8080
```

That is the whole setup. Four containers start, the model is pulled once into a volume, and the
page is served on `:8080` with the planner reachable **on the same origin** — no CORS, no key in
the browser, nothing leaving the machine.

---

## 1. The services

| container | image | port | what it is |
| --- | --- | --- | --- |
| `loomspire-app` | built from `./Dockerfile` (node build → nginx) | `8080` on the host | the static page; nginx also proxies `/planner/` |
| `loomspire-planner` | built from `./server` (plain node, no deps) | `8787`, internal | `server/planner.mjs` — brief in, JSON plan out |
| `loomspire-ollama` | `ollama/ollama` | `11434`, internal | the model server (OpenAI-compatible surface on `/v1`) |
| `loomspire-model-pull` | `ollama/ollama` | — | one-shot: waits for ollama healthy, then `ollama pull` of the configured tag, three tries, then exits |

```
browser ──GET /──────────────► nginx ──► dist/            (the page)
        └─POST /planner/plan──► nginx ──► planner:8787 ──► ollama:11434/v1
```

The request path is deliberately boring: the client posts a **brief** (body, layer, garment,
fabric, engine) to a relative URL, nginx forwards it to the planner container, and the planner is
the only thing that ever holds a model connection. The planner in turn accepts *only* a brief —
there is no way to send it a system prompt, so it is not a general-purpose model proxy.

The browser's own ceiling is a build knob, because a model on your CPU is slower to first token
than an API: `VITE_PLANNER_TIMEOUT_MS`, `4000` by default (right for a hosted function) and
`20000` in the Docker build. The planner waits up to `LLM_TIMEOUT_MS` (45 s) and warms the model
at boot so the first click does not pay for the weight load.

## 2. What is actually a model

Short answer for the original drafting board: **one**. Everything else on that board — the block
geometry, the FreeSewing and Seamly drafts, the audit, the packing — is deterministic code. The
optional SewFormer studio is a separate external service boundary, not another bundled model.

| model | where it runs | its purpose |
| --- | --- | --- |
| `qwen2.5:1.5b-instruct` (default) | `ollama` container | the only learned model. Given the brief (body, layer, fabric, measurements and the ten-garment shortlist) it answers with `{engine, kind, style, adjust:{ease_cm, sa_cm}, expect[], rationale, confidence}`: which garment the supervisor should cut, and the fit numbers the drafting agent should use. Roughly 1 GB on disk, fine on CPU |
| `fake-planner-1` | `server/fake-llm.mjs` | **not a model.** A deterministic OpenAI-compatible stand-in with fault modes (`prose`, `slow`, `500`) so the HTTP chain can be tested without weights |
| mock planner | the browser, `src/agents/patternAgent.js` | **not a model.** Arithmetic over the brief. The offline floor, the test baseline, and what answers when nothing else can |
| `gpt-4o-mini` | Supabase edge function, only if you set it up | **optional.** Same JSON contract, same brief-only rule. See §6 |

Swap the model with one variable — any Ollama tag with a chat template works:

```bash
LLM_MODEL=qwen2.5:7b-instruct docker compose up --build   # slower, better prose
LLM_MODEL=llama3.2:3b      docker compose up --build
```

`LLM_MODEL` is defined **once**, as the `x-model` anchor at the top of `docker-compose.yml`, and
read from there by both the `model-pull` job and the planner — so the two cannot disagree. It is
also given a default (`qwen2.5:1.5b-instruct`), because a variable with no default is not an error
to compose: it is the blank string, announced as one `WARN` line that scrolls away, after which the
puller politely asks Ollama for a model named `""`. `npm run compose:check` fails the build if a
bare `${VAR}` ever comes back.

The weights live in the `ollama-models` volume; `docker compose down -v` removes them, and the
next `up` pulls them again.

Any other OpenAI-compatible server can be used instead of Ollama — llama.cpp's `server`, LM
Studio, vLLM — by pointing the planner at it:

```bash
docker compose up app planner            # no ollama at all
# then, for a server already running on the host:
LLM_BASE_URL=http://host.docker.internal:1234/v1 LLM_MODEL=local-model npm run planner
```

## 3. Ports and knobs

| variable | service | default | meaning |
| --- | --- | --- | --- |
| `APP_PORT` | app | `8080` | host port for the page |
| `LLM_MODEL` | pull + planner | `qwen2.5:1.5b-instruct` | the model tag |
| `LLM_TIMEOUT_MS` | planner | `45000` | upstream ceiling per plan |
| `VITE_PLANNER_TIMEOUT_MS` | app (build arg) | `20000` | browser ceiling per plan |
| `WARMUP` | planner | `1` | `0` skips the boot-time warm-up call |
| `LLM_BASE_URL` | planner | `http://ollama:11434/v1` | any OpenAI-compatible endpoint |
| `LLM_API_KEY` | planner | unset | only for gateways that want a bearer token |
| `SEWFORMER_BASE_URL` | planner | unset | optional separately deployed RGB reconstruction service |
| `SEWFORMER_API_KEY` | planner | unset | optional bearer token for that service |
| `SEWFORMER_TIMEOUT_MS` | planner + nginx | `120000` | reconstruction upstream ceiling |
| `SEWFORMER_MAX_IMAGE_BYTES` | planner | `8388608` | decoded photo ceiling |

The SewFormer routes are same-origin at `/planner/sewformer/reconstruct` and
`/planner/sewformer/debug?requestId=…`; the latter powers the studio's sanitized **Debug log** button
and never receives the photo. Their upstream contract, redaction limits and prerequisites are in
[sewformer.md](sewformer.md). The optional host-side CLI adapter can be started
with `npm run sewformer:local` after installing the official upstream environment; the document gives
its repository/Python settings and planner URL guidance, including container networking. With no URL
it reports `sewformer_not_configured` and the labelled local approximation remains available.

Two different absences, deliberately reported differently:

- **no model server** (`docker compose up app planner`, or Ollama still booting) — the planner
  reports `upstreamUp: false`, every plan attempt returns `502`, and the page falls back to its
  deterministic mock planner;
- **server up, weights missing** (the `model-pull` job failed, or `LLM_MODEL` names a tag nobody
  pulled) — the planner reports `upstreamUp: true, modelPresent: false` and answers
  `503 model_missing` with the exact command that fixes it: `ollama pull <tag>`.

Both are supported states — the page never breaks — but the bundle prints which one answered,
`planner : local · …` versus `planner : mock · model_missing`, so it is visible, not silent.

Health checks:

```bash
curl -s localhost:8080/planner/health   # { ok, model, upstreamUp, modelPresent, modelsSeen, … }
docker compose ps                       # app healthy, planner healthy, model-pull exited 0
docker compose logs model-pull          # "pulling <tag>" … "success", or the failure, three times
docker compose logs -f planner          # warm-up line, then one line per plan
npm run compose:check                   # the compose file, read the way compose reads it
```

If `model-pull` exited non-zero, the pull itself is the problem, not the app: a typo in
`LLM_MODEL`, a tag that does not exist, or a registry that was unreachable. `docker compose up
model-pull` re-runs just that job — and the planner starts answering once the weights land, no
restart needed: it re-probes `/v1/models` (cached for ten seconds) on every health read and every
plan.

## 4. Without Docker

The same two processes, run directly — this is also how the harnesses run:

```bash
npm install
npm run planner        # server/planner.mjs on :8787  (needs an OpenAI-compatible upstream)
npm run planner:fake   # optional: a stand-in upstream on :8799
npm run dev            # :5173, Vite proxies /planner → 127.0.0.1:8787
```

With no Ollama on the machine, point the planner at the stand-in to exercise the real HTTP path:

```bash
npm run planner:fake &
LLM_BASE_URL=http://127.0.0.1:8799/v1 LLM_MODEL=fake-planner-1 npm run planner
```

The stand-in is honest about what it is: it logs `not a model` and derives the plan from the
brief's `layer`/`kind`, so it proves the transport, not the intelligence.

## 5. What the tests cover

```bash
npm run smoke          # 88 checks: every screen, the 80 studio runs, every engine, the planner's fallbacks
npm run pattern:check  # 2 000 drafts: every garment, four sources, no DOM needed
npm run flow           # 115 checks: the real app in jsdom, clicked through end to end
npm run planner:check  # 26 checks: the HTTP chain — fake model → planner → the client transport
```

`npm run planner:check` spawns `server/fake-llm.mjs` and `server/planner.mjs` on spare ports and
drives the **real client code** (`src/agents/llm.js`) against them over HTTP:

- health, and the boot-time warm-up line;
- a plan round-trips and validates, and the outer-layer ease floor holds;
- brief-only enforcement: a forged `system` prompt is ignored;
- the 8 kB cap (`413`) and the 20/min rate limit (the 21st plan in a minute is `429`);
- each fault — prose, `500`, a hung upstream, nothing listening — landing as `502`/`504` and then
  as a mock fallback carrying the reason;
- the whole agent loop consuming a live plan end to end (draft → audit → repair).

Nothing about the loop is simulated at the boundary: it is two node processes and real sockets.

## 6. The hosted variant (optional, kept)

`supabase/functions/loomspire-planner` is the same contract on a Deno edge function: it holds the
provider key server-side, requires the project's *publishable* key as `apikey`, and answers from
`gpt-4o-mini` (or whatever `LLM_MODEL` is set to there). It is versioned here for anyone who would
rather not run a model locally, and `.env.example` shows the two `VITE_` lines that select it.
The local stack does not use it, does not need it, and does not depend on it.

## 7. Limits, stated plainly

- The Docker image in this repository has **not** been built in the environment it was written in
  (no Docker daemon there). The compose file, the nginx config and both Dockerfiles are validated
  by inspection and by running the same server and proxy outside Docker; the first `up --build` on
  your machine is the first real build.
- A 1.5B model writes short, occasionally odd rationales. The schema validation, clamping, audit
  and repair loop are what make its numbers usable; the model is never trusted with geometry.
- CPU inference means hundreds of milliseconds to a few seconds per plan, one plan per draft and
  at most three passes. That is why the mock exists as a floor.
- The planner rate-limits to 20 plans per minute per address and caps a brief at 8 kB. It is a
  local service, not a public one; `ALLOWED_ORIGINS` defaults to `*` because the compose stack is
  a single origin already.
