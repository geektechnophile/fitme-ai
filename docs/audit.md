# Production audit — findings and disposition

Written before the refactor, kept as the record of what was found and what happened to it.
Severity is about blast radius in production, not effort. Three commits carry the fixes:
`4f140b8` (config, security, errors, observability, containers), `1ac1685` (client transport,
logging, sprite), `54c0d6b` (pins, lint, CI, docs).

## Critical

| # | area | finding | disposition |
| --- | --- | --- | --- |
| C1 | security | The planner accepted **any** `messages`/`system` array from the caller and forwarded it. It was a general-purpose model proxy on someone else's GPU, with no authentication, reachable from any origin via `Access-Control-Allow-Origin: *` in every environment. | Fixed. Only `brief` and `pass` are read; the system prompt is the service's own (`4f140b8`, tests assert 2 messages, ours first). |
| C2 | security | `ALLOWED_ORIGINS=*` was honoured in production, so any web page could spend the model. | Fixed. `*` is refused when `NODE_ENV=production`; the shipped stack is same-origin and emits no CORS headers at all. **Breaking**, documented in `docs/operations.md` §6. |
| C3 | config | No validation: `PORT=80x` produced a stack trace, `LLM_TIMEOUT_MS=45s` became `setTimeout(NaN)` (instant abort), `RATE_LIMIT_MAX=abc` silently disabled the limiter. | Fixed. One schema, all errors at once, exit `78`. **Breaking** for out-of-range values only. |
| C4 | observability | One unstructured `console.log` per event, no correlation id, no health split, no metrics: "is it the model or the service?" could only be answered by reading code. | Fixed. `config/log/problem/metrics/app` split, JSON logs with `requestId`, `/healthz`, `/readyz`, `/metrics`. |
| C5 | errors | Client-visible errors were a flat `{error, code}` and some paths leaked upstream text (`upstream`, `not_json` echoed the model's prose). | Fixed. RFC 9457 with the v0.1 fields kept; upstream bodies stay in logs. |

## High

| # | area | finding | disposition |
| --- | --- | --- | --- |
| H1 | security | No `Content-Type` check, no `__proto__` guard, no depth/width cap: a 20 MB body was parsed, and a brief with `__proto__` walked into the prompt builder. | Fixed. 415 / 413 / depth-8, width-200, string-4096, prototype keys refused — 400 before the model is called. |
| H2 | reliability | No request timeout on the upstream fetch, no socket timeouts on the server, no graceful shutdown: `docker stop` killed in-flight plans and a hung model pinned a connection until the kernel timed out. | Fixed. `LLM_TIMEOUT_MS` (AbortController), `headersTimeout`/`requestTimeout`/`keepAliveTimeout`, SIGTERM drain with a forced exit after `SHUTDOWN_GRACE_MS`. |
| H3 | architecture | `server/planner.mjs` was a 700-line god module: config, routing, CORS, rate limiting, logging, upstream transport and `listen()` in one file, testable only by spawning a process. | Fixed. `app.mjs` has no process side effects; the entrypoint is startup, signals and shutdown. 17 route tests run in ~0.4 s without spawning anything. |
| H4 | performance | The page inlined a 650 kB `<svg>` sprite into the DOM at boot and shipped an 850 kB chunk for drawings that are no longer displayed. | Fixed. `src/data/sprite.js` is imported only by the checks and the QA sheet; the sprite chunk is gone from the build. |
| H5 | supply chain | Every dependency floated (`^`), and nothing ran on push: no tests, no lint, no image build. | Fixed. Exact pins, `npm ci`, `.github/workflows/ci.yml` with the full check list plus a real `docker build` of both images. |
| H6 | container | Images ran as **root**, used floating base tags, had no `HEALTHCHECK`, no `STOPSIGNAL`, and nginx advertised its version with no CSP. | Fixed. Pinned multi-stage bases, non-root, read-only rootfs, healthchecks on liveness, CSP, `server_tokens off`; `npm run deploy:check` asserts 31 properties. |
| H7 | client | The transport had no retry, no request id, and a key that could end up in a query string; failures surfaced only as a silent fallback with no reason. | Fixed. One retry on 502/504/connection loss inside the timeout budget, `x-request-id`, key in a header, reason recorded by `src/lib/log.js`. |

## Medium

| # | area | finding | disposition |
| --- | --- | --- | --- |
| M1 | config | `.env.example` was three variables and did not match what the code read; the Docker knobs existed only in `docker-compose.yml`. | Fixed. All 16 variables, four sections, and a test that fails if `CONFIG_KEYS` and the file disagree. |
| M2 | growth | The rate limiter's map grew without bound (one entry per address, forever). | Fixed. Capped at 10 000 entries, oldest evicted, swept every 500 requests. |
| M3 | logging | The page had 14 direct `console.*` call sites, including a `console.error` in the clipboard failure path that shipped to production. | Fixed. One door (`src/lib/log.js`), `debug()` gated on `DEV || VITE_DEBUG_LOG`, lint-enforced. |
| M4 | testing | Zero tests for the service; the only check was an end-to-end script that spawned three processes. | Fixed. 70 `node:test` cases: config 12, log 10, problem 5, routes 17, stitching 11, transport 10, env contract 5. |
| M5 | safety | `dangerouslySetInnerHTML` was one refactor away from an XSS with no test guarding it. | Guarded by lint (currently zero uses) and the CSP on the page. |
| M6 | ops | No runbook: no statement of which probe means what, what the error codes mean, or which alert to write. | Fixed. `docs/operations.md`. |

## Low

| # | area | finding | disposition |
| --- | --- | --- | --- |
| L1 | quality | No linter at all; dozens of ad-hoc shell invocations in the README instead of scripts. | `scripts/lint.mjs` (10 rules, no dependency), `npm test/lint/verify`. |
| L2 | docs | README described files that no longer exist (`GarmentSprite`) and omitted whole trees (`server/`, `tests/`). | README layout, architecture table, quickstart and verification sections refreshed. |
| L3 | style | Magic numbers (`20`, `60000`, `8 * 1024`) repeated between the planner, the client and the compose file. | Defaults live in `CONFIG_DEFAULTS`; the client's ceiling is one constant (`VITE_PLANNER_TIMEOUT_MS`). |
| L4 | quality | `scripts/smoke.jsx` is 1 057 lines. | Warning only. Splitting it is a mechanical change with no production effect; left as a named candidate rather than a churn diff. |

## Deliberately not changed

* **`supabase/functions/loomspire-planner/index.ts`** (the optional hosted planner, Deno) still has
  the pre-audit shape: wildcard CORS by default, no structured logs, no `/healthz`. It is not in
  the shipped path (`VITE_PLANNER_URL` is empty by default and compose never sets it), Deno is not
  installed here, and a change I cannot run would be worse than a recorded gap. To bring it in line
  it needs the same three things in TypeScript: an allow-list default, a JSON logger, and a health
  route. Tracked here rather than half-done.
* **The Supabase project's own secrets** — nothing to audit from this repository.
* **Authentication on `/plan`** — out of scope by design (local, single-user, unexposed). Documented
  as an assumption in `docs/operations.md` §9 with the remedy: authenticate at the proxy.
