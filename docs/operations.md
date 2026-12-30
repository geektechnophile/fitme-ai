# Operations

How the service behaves when something goes wrong: what it is made of, what it logs, what it
answers when probed, which environment variables it validates, and what it deliberately refuses.

This page covers the **planner service** (`server/`) and the **containers**. The page itself is a
static bundle: it has no server state, no database, no session, and nothing to fail over.

---

## 1. Shape

```
browser
  │  POST /planner/plan { brief }          (same origin, no key, no preflight)
  ▼
nginx  ── static bundle + reverse proxy ──  :8080, unprivileged
  │  X-Request-Id: $request_id
  ▼
planner ── server/planner.mjs ─────────────  :8787, unprivileged, read-only rootfs
  │  one POST /chat/completions per plan, timeout = LLM_TIMEOUT_MS
  ▼
ollama  ── OpenAI-compatible surface ──────  :11434
```

Within `server/`, one module one job:

| module | what it owns | testable without a process |
| --- | --- | --- |
| `config.mjs` | the environment schema: every variable, every bound, one frozen object | `tests/config.test.mjs` |
| `log.mjs` | log records: JSON or pretty, levels, redaction, child bindings | `tests/log.test.mjs` |
| `problem.mjs` | RFC 9457 error bodies and the headers every response carries | `tests/problem.test.mjs` |
| `metrics.mjs` | counters and gauges, rendered as Prometheus text | `tests/server.test.mjs` |
| `app.mjs` | the routes, the upstream call, the rate limiter, the CORS decision | `tests/server.test.mjs` |
| `planner.mjs` | startup, signals, shutdown — and nothing else | `npm run planner:check` |

The library modules (`src/lib/stitch.js`, `src/agents/llm.js`) are pure or injectable and tested in
`tests/stitch.test.mjs` and `tests/llm.test.mjs`.

---

## 2. Endpoints

| route | method | answers | notes |
| --- | --- | --- | --- |
| `/health` | GET | full build + upstream payload | kept for v0.1 clients; probes the model server (cached: 10 s up, 2 s down) |
| `/healthz` | GET | `{ ok, status: "live", version, uptimeMs }` | **liveness**: answers from memory, never touches the model |
| `/readyz` | GET | `200 { status: "ready" }` or `503` problem `not_ready` | **readiness**: a plan could actually be served |
| `/metrics` | GET | Prometheus text | bounded labels: route, method, status |
| `/plan` | POST | `{ text, usage, hash, model, provider, latency, requestId }` | brief-only; see below |
| `/` | GET/POST | same as `/health` / `/plan` | convenience for `curl` |

Use `/healthz` for a container `HEALTHCHECK` (a slow model must not make a good container look
dead) and `/readyz` for a deployment's readiness probe.

### What a plan request accepts

`POST /plan` takes exactly one thing:

```json
{ "brief": { "engine": "freesewing", "kind": "coat", "layer": "outer", "candidates": [ … ] }, "pass": 0 }
```

* `Content-Type: application/json` is required — anything else is `415`.
* `brief` must be a JSON object (not an array), at most 8 levels deep, 200 keys wide, 4 096
  characters per string, with no `__proto__` / `constructor` / `prototype` keys.
* The body is capped at `MAX_BRIEF_BYTES` (8 KiB). A larger one is `413` before it is parsed.
* `system` and `messages` are **ignored**: the system prompt is the service's own, and there is no
  way to send one. This is not a general-purpose model proxy.

---

## 3. Errors

Every non-2xx is [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) Problem Details, served as
`application/problem+json`, and keeps the two fields v0.1 clients already read (`code`, `error`):

```json
{
  "type": "https://loomspire.dev/problems/model_missing",
  "title": "Model not pulled",
  "status": 503,
  "detail": "model qwen2.5:1.5b-instruct is not pulled on the upstream server",
  "code": "model_missing",
  "error": "model qwen2.5:1.5b-instruct is not pulled on the upstream server",
  "hint": "ollama pull qwen2.5:1.5b-instruct — or set LLM_MODEL to one the server already has: …",
  "instance": "/plan",
  "requestId": "req_9f2c1ab4d7e0",
  "models": ["…"]
}
```

| code | status | meaning | what the page does |
| --- | --- | --- | --- |
| `bad_body` | 400 | not JSON, or a brief whose shape is refused | mock |
| `no_brief` | 400 | no `brief` object | mock |
| `too_large` | 413 | over `MAX_BRIEF_BYTES` | mock |
| `unsupported_media_type` | 415 | not `application/json` | mock |
| `rate` | 429 | over `RATE_LIMIT_MAX` per window, `Retry-After` set | mock |
| `not_json` | 502 | the model answered in prose | mock, one retry first |
| `upstream` | 502 | the model server errored | mock, one retry first |
| `model_missing` | 503 | the server is up, the tag is not pulled | mock, **no** retry |
| `timeout` | 504 | the model did not answer within `LLM_TIMEOUT_MS` | mock, no retry |
| `not_ready` | 503 | `/readyz` only | — |
| `not_found` / `method_not_allowed` | 404 / 405 | routing | — |
| `internal` | 500 | a bug | mock |

**Nothing internal is reflected.** Upstream URLs, upstream response bodies and stack traces go to
the log with the request id; the client gets a sentence, a stable code and a hint. The tests
assert this (`tests/server.test.mjs`).

The browser's transport (`src/agents/llm.js`) retries **once** on `502`/`504`/connection loss,
honours the remaining timeout budget, and then falls back to the deterministic mock — so a page
always renders, and the debug bundle says which provider answered and why it fell back.

---

## 4. Logging

One line per event. `LOG_FORMAT=json` (the default when `NODE_ENV=production`) for collectors:

```json
{"ts":"2026-01-04T10:22:31.004Z","level":"info","service":"loomspire-planner","version":"0.3.0",
 "msg":"plan served","ms":812,"promptTokens":180,"completionTokens":70,
 "requestId":"req_9f2c1ab4d7e0","route":"/plan"}
```

`LOG_FORMAT=pretty` (the default in a dev run) for a human:

```
2026-01-04T10:22:31.004Z  info  [loomspire-planner] plan served  {"ms":812,…}
```

* **Correlation.** Every request gets an `X-Request-Id` — taken from the caller if it is sane
  (8–64 chars of `[A-Za-z0-9._-]`), generated otherwise — and every line for that request carries
  `requestId`. nginx forwards its own `$request_id`, so a browser request, a planner line and a
  metrics bucket can be tied together.
* **Redaction.** Values under `apiKey`, `authorization`, `cookie`, `password`, `secret`, `token`
  are replaced with `[redacted]`, and so are key-shaped *values* (`Bearer …`, `sk-…`,
  `sb_secret_…`). `LLM_API_KEY` itself is never passed to the logger.
* **Levels.** `LOG_LEVEL=debug|info|warn|error`; `info` shows one line per plan and a startup
  summary, `debug` adds per-request timing.
* **IP addresses** are logged hashed (`ipHash`) — useful for "is this one caller?", useless for
  identifying a person.
* **Never logged:** the brief (it is the garment, not a secret, but it is also not needed), the
  API key, upstream request headers, upstream bodies (they are in the error object, redacted, at
  `debug` only).

---

## 5. Metrics

`GET /metrics`, Prometheus text format, no exporter and no dependency:

```
loomspire_planner_requests_total{route="/plan",method="POST",status="200"} 12
loomspire_planner_request_duration_seconds_sum{route="/plan"} 9.716
loomspire_planner_request_duration_seconds_count{route="/plan"} 12
loomspire_planner_rate_limited_total 1
loomspire_planner_upstream_up 1
loomspire_planner_model_present 1
loomspire_planner_info{version="0.3.0",model="qwen2.5:1.5b-instruct"} 1
```

Labels are a closed set (six routes × three methods × HTTP statuses), so cardinality cannot grow
with traffic. Two alerts worth having:

```yaml
- alert: PlannerNotReady        # readiness is what a plan needs
  expr: loomspire_planner_upstream_up == 0 or loomspire_planner_model_present == 0
  for: 5m
- alert: PlannerFallingBack     # the page is on its mock and nobody noticed
  expr: rate(loomspire_planner_requests_total{status=~"5.."}[5m]) > 0.1
```

---

## 6. Configuration

Every variable is declared in `server/config.mjs` with a type and a range, validated **once** at
startup, and frozen. A bad value stops the process with an exit code of `78` (`EX_CONFIG`) and a
message naming every problem at once:

```
[loomspire-planner] refusing to start — invalid configuration:
  - PORT="eighty" is not an integer
  - LLM_TIMEOUT_MS=45s is not an integer
[loomspire-planner] see .env.example and docs/operations.md
```

| variable | default | range / values |
| --- | --- | --- |
| `NODE_ENV` | `development` | `production` turns on JSON logs and strict CORS |
| `HOST` | `0.0.0.0` | — |
| `PORT` | `8787` | 1–65535 |
| `LLM_BASE_URL` | `http://ollama:11434/v1` | an http(s) URL |
| `LLM_MODEL` | `qwen2.5:1.5b-instruct` | 1–200 chars |
| `LLM_API_KEY` | *(empty)* | optional; never logged |
| `LLM_TIMEOUT_MS` | `45000` | 250–600 000 |
| `SEWFORMER_BASE_URL` | *(empty)* | optional http(s) upstream base; adapter adds `/reconstruct` and `/debug` |
| `SEWFORMER_API_KEY` | *(empty)* | optional Bearer token; never logged |
| `SEWFORMER_TIMEOUT_MS` | `120000` | 1 000–120 000 |
| `SEWFORMER_MAX_IMAGE_BYTES` | `8388608` | 1 024–16 777 216 |
| `MAX_BRIEF_BYTES` | `8192` | 512–1 048 576 |
| `WARMUP` | `1` | boolean (`0/1`, `true/false`, `yes/no`, `on/off`) |
| `RATE_LIMIT_MAX` | `20` | 1–100 000 |
| `RATE_LIMIT_WINDOW_MS` | `60000` | 1 000–3 600 000 |
| `SHUTDOWN_GRACE_MS` | `10000` | 100–60 000 |
| `ALLOWED_ORIGINS` | `*` (dev) / none (prod) | `*`, empty (same-origin only), or a list of origins |
| `LOG_LEVEL` | `info` | `debug`/`info`/`warn`/`error` |
| `LOG_FORMAT` | `json` in production, else `pretty` | `json`/`pretty` |

`.env.example` documents all of them, and `npm run test` fails if a variable is added to the schema
without being documented there.

### Two deliberate tightenings

1. **`ALLOWED_ORIGINS=*` is refused in production.** The shipped stack is same-origin (nginx
   proxies `/planner/`), so compose sets it empty and the service emits no CORS headers at all. If
   you really do serve the page from another origin, list that origin.
2. **A number outside its range is a startup error.** `LLM_TIMEOUT_MS=45s` used to become
   `setTimeout(NaN)` — a request that aborts instantly — and `PORT=80x` used to become a stack
   trace. Both are now one line, before the port is bound.

Both are documented breaking changes relative to `0.2.0`; the API contract itself is unchanged.

---

## 7. Lifecycle

* **Startup**: validate config → build the app → listen → probe the upstream → warm the model
  (unless `WARMUP=0`). A missing model is a warning, not a failure: the page's mock is a valid
  answer, and `/readyz` says exactly what is missing.
* **Stopping**: `SIGTERM`/`SIGINT` stop accepting, close idle connections, let in-flight plans
  finish, and exit `0` — or with `1` if `SHUTDOWN_GRACE_MS` expires (remaining connections are
  closed). A second signal exits immediately. `docker stop` is given 15 s by compose.
* **Socket bounds**: `headersTimeout=10s`, `requestTimeout = max(LLM_TIMEOUT_MS, configured
  SEWFORMER_TIMEOUT_MS) + 5s` (the SewFormer term is zero when the adapter is absent),
  `keepAliveTimeout=15s`, `maxRequestsPerSocket=1000` — a half-open request cannot pin a
  connection for the kernel default of two minutes. The reconstruction route also has its own
  body, rate and upstream timeouts.
* **Rate limiting** is a sliding window per address, capped at 10 000 tracked addresses (oldest
  evicted), swept every 500 requests. It is per-process: two replicas give two budgets, which is
  the ordinary trade for not adding Redis to a single-user local stack.

---

## 8. Containers

| image | base | user | listens | healthcheck |
| --- | --- | --- | --- | --- |
| `loomspire-app` | `node:22.13.0-alpine3.21` → `nginxinc/nginx-unprivileged:1.27.4-alpine` | 101 | 8080 | `GET /healthz` (nginx) |
| `loomspire-planner` | `node:22.13.0-bookworm-slim` | `node:node` | 8787 | `GET /healthz` (node) |

Both are multi-stage, pin their base images, declare `STOPSIGNAL`, and run with
`no-new-privileges`. The planner and the app run with a **read-only root filesystem** (only `/tmp`
and nginx's runtime paths are writable). `npm run deploy:check` asserts each of those properties
from the files themselves, and the CI `containers` job builds both images, checks the runtime user
is not root, probes `/healthz`/`/readyz` inside the running container, and stops it on `SIGTERM`.

### COPY paths are context-relative

The planner builds from the `server/` directory (`build.context: ./server` in
`docker-compose.yml`, and `context: ./server` in the CI job), *not* from the repository root. A
`COPY server/app.mjs ./` in that Dockerfile therefore resolves to `server/server/app.mjs` and fails
the build — so `server/Dockerfile` names its six modules plainly (`COPY app.mjs config.mjs …`).
`server/.dockerignore` keeps the context to what the image copies.

`npm run deploy:check` now reads this the way a builder does: it resolves each service's build
context out of the compose file, checks that every `COPY`/`ADD` source exists **in that context**
and is not excluded by that context's `.dockerignore`, and then — because a complete file list can
still fail to start — copies exactly what the planner image would contain into a temporary
directory and boots it, requiring `/healthz` 200 and, with no model configured, `/readyz` 503.
A missing module now fails `npm run verify`, not the first `docker compose up --build`.

The page's nginx adds a strict CSP (`default-src 'self'`; no inline script, no eval, no third
party), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, and `server_tokens off`.

Known limitation: the compose file pins `ollama/ollama:0.5.4` but no Docker daemon was available
where this was written, so the *pull* is the one step that has only been verified by CI.

---

## 9. What this stack does not have (on purpose)

* **No authentication on `/plan`.** It is a local, single-user service; the Docker stack serves it
  behind nginx on the same origin, unexposed. If you publish it, put it behind a proxy that
  authenticates — the service itself will not pretend to.
* **No database, no queue, no cache tier.** A plan is a pure function of a brief; a missing model
  degrades to the deterministic mock.
* **No tracing SDK.** Correlation ids, structured logs and metrics cover what a single-process
  service needs; an OpenTelemetry exporter would be the first thing to add if this ever becomes
  more than one process.
* **No PII stored anywhere.** There is no user, no account and no session; the brief is a garment
  and a set of measurements that never leave the request.
