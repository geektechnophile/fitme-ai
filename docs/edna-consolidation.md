# Edna backend consolidation into fitme-ai — discovery & design

Phase 1 audit (2026-12-31) of `geektechnophile/Edna` (`main`) vs this repo,
and the resulting unified-backend design. Findings are grounded in the files
named below; anything that could not be executed in the sandbox is listed at
the end rather than claimed.

## 1. File classification — Edna repo

**UI — separate deployment, DO NOT merge into the backend:**
`avatar-ui/src/**` (React app), `avatar-ui/public/**`, `avatar-ui/index.html`,
`avatar-ui/vite.config.ts`, `avatar-ui/package.json` (+lock), `avatar-ui/nginx.conf`,
`avatar-ui/Dockerfile` (node build → nginx), `avatar-ui/tools/**` (character/voice/
motion build-time tools), `avatar-ui/docs/acceptance/**` (screenshots).

**Backend / agentic AI — merge target (now in `server/fitme/edna/`):**
- `rag/agent.py` (221 lines) — retrieval (BGE-M3 embed → Supabase pgvector,
  cross-language widening, pg_trgm fallback) + doc-09 persona prompt + Ollama
  chat. → `fitme/edna/rag_agent.py` (ported, deps injectable).
- `mcp_server/edna_mcp_server.py` (269 lines) — six tool functions:
  `ask_edna`, `search_corpus`, `analyze_image`, `ingest_drive_pending`,
  `ingestion_status`, `edna_health` + FastMCP wiring/bearer auth.
  → `fitme/edna/service.py` (tool logic) + `fitme/edna/server.py` (MCP serving).
- `ingestion/registry.py` (225 lines, SQLite stdlib) → vendored as
  `fitme/edna/registry.py` (backs `ingestion_status`).

**Backend staying with the Edna deployment (documented boundary):**
- `avatar-ui/server/edna_avatar_server.py` (550 lines) — the WebSocket voice
  brain the avatar UI speaks to (port 8765 behind nginx `/avatar-ws`: STT/TTS
  via edge-tts, visemes, emotion/gesture protocol in
  `avatar-ui/docs/BACKEND_CONTRACT.md`). The UI's `WebSocketBackend` targets
  `config.json`'s `url` (`ws://127.0.0.1:8765/avatar` in compose via the nginx
  proxy). fitme's server is plain HTTP; absorbing the voice pipeline is a
  separate project. `analyze_image` depends on this module (CLIP/OCR/vision),
  so in-process mode reports it unavailable and routes callers to remote mode.
- `ingestion/` pipeline (`ingest.py` CLI, `extract.py`, `parsers.py`,
  `visuals.py` CLIP/OCR, `indexer.py`, … ~3k lines) — offline corpus-building
  tooling that writes the same Supabase tables the merged service reads.
  `ingest_drive_pending` therefore stays a remote-mode/Edna-CLI operation.
- `garment-knowledge/**` — corpus source markdown (EN/TE). Already loaded into
  Supabase (`garment_knowledge_documents`/`chunks`, 184 chunks); the merged
  service only reads those tables. `rag/chunker.py|embedder.py|load_*.py` and
  `rag/schema.sql` remain the offline loading path in the Edna repo.

**Infra/config:** `avatar-ui/docker-compose.yml` (services `ui`, `server`,
`mcp` — `server`+`mcp` share `avatar-ui/server/Dockerfile`),
`BUILD_AND_RUN.md`, `DEPLOY.md`, `start-edna.sh`, `stop-edna.sh`.

## 2. fitme → Edna remote-call map (complete)

One client only: `server/fitme/agent/edna.py` (`EdnaConnector`, streamable-HTTP
MCP, `EDNA_MCP_URL` default `http://localhost:8766/mcp`, `EDNA_MCP_TOKEN` bearer,
per-call bounds: call 60s / chat 45s / ping+tools 10s, fresh-session retry).

| Caller | Mechanism | Edna tool |
|---|---|---|
| `llm.pick()` → `EdnaAdvisor.diagnose()` | `chat_sync` | `ask_edna` |
| `stage_validation` (stage gate) | `chat_sync` | `ask_edna` |
| `fashion_advice` (fashion gate) | `chat_sync` (45s) | `ask_edna` |
| CLI `--agent` / `--call` | `chat_sync` / `call_sync` | `ask_edna` / any |
| CLI `--check`, pick() probe | `health_sync`/`tools_sync` | `edna_health`+tools list |

No other fitme code touches `:8766` (compose env plumbing + `scripts/start.sh`
health-wait only).

## 3. Dependency & runtime compatibility matrix

| Concern | fitme-ai | Edna backend | Unified decision |
|---|---|---|---|
| Python | `==3.11.*` (bpy hard pin) | 3.12-slim image, no bpy | **3.11**; Edna code is 3.10+-compatible (`str \| None`) |
| torch | `==2.16.0` (PyPI, CUDA wheels) | CPU-only wheel via pytorch CPU index | Keep fitme pin for monolith; embeddings are an **opt-in extra** (`edna-embed`) so light images stay light; trigram fallback when absent |
| pydantic | `==2.14.4` | via `mcp` SDK (v2) | Compatible; no change |
| MCP SDK | `mcp>=1.0` (extra) | `mcp>=1.2.0,<2.0`, `uvicorn>=0.30`, `starlette>=0.37` | Align: `mcp>=1.2,<2` + uvicorn/starlette in `edna` extra |
| DB driver | — | `psycopg2-binary>=2.9` | Add to `edna` extra |
| Embeddings | — | `sentence-transformers>=3.0` (bge-m3, ~2 GB) | New opt-in extra `edna-embed`; lazy import, keyword fallback |
| langchain | `langchain-mcp-adapters`, `langchain-ollama` in extra | examples only | **Unused in fitme code (grep-verified) → dropped** |
| HTTP | stdlib server + urllib | FastMCP/uvicorn for MCP; urllib for Ollama | Keep both; MCP serving optional (`FITME_EDNA_SERVE_MCP=1`) |
| Env | `EDNA_MCP_URL/TOKEN`, `FITME_EDNA_ENABLED`, `OLLAMA_*`/`FITME_LLM_*` | `SUPABASE_DB_URL`, `OLLAMA_HOST/MODEL`, `EDNA_MCP_TOKEN`, `EDNA_REGISTRY_DB`, `EDNA_MCP_STUB`, `EDNA_RAG_K` | New: `SUPABASE_DB_URL`, `FITME_EDNA_MODE=auto\|inprocess\|remote`, `FITME_EDNA_SERVE_MCP`, `EDNA_UI_ORIGINS`. No name collisions beyond the shared `EDNA_MCP_TOKEN` (same secret, same role) |
| Ports | 8080 (host 18080) | MCP 8766, WS brain 8765, UI 8090 | MCP serving optional on 8766 inside fitme |
| GPU | Slot-gated Blender/torch stages; LLM unloaded before GPU work | bge-m3 encode on CPU; Ollama host-side | Co-location safe: Edna calls happen between stages, outside slot holds (diagnose pattern) |

## 4. Build audit (before)

- All six fitme Dockerfiles: `python:3.11-slim` floating tag, **no
  `# syntax=` directive, no cache mounts**, and the fatal ordering
  `COPY server ./` **before** `pip install` — every code edit invalidates the
  dependency layer (torch/bpy re-install). Root user. `Dockerfile.server`
  installs the full monolith deps (`.[edna]`).
- `.dockerignore` existed but thin (no `.env*`, tests, `.github`, logs).
- **No CI at all** (no `.github/workflows`).
- Edna UI Dockerfile already uses an npm cache mount; brain Dockerfile uses uv
  + apt cache mounts (good patterns, mirrored here). Both float tags.
- No lockfile in fitme (`uv.lock` absent; pyproject ranges partly floating).

## 5. Unified design (implemented)

- `fitme/edna/rag_agent.py` — faithful port of `rag/agent.py` (persona prompt
  verbatim, same SQL, same widening/trigram policy) with injectable
  connect/embed/chat seams and lazy heavy imports.
- `fitme/edna/service.py` — the six MCP tool contracts as typed service
  methods. `analyze_image`/`ingest_drive_pending` raise an explicit
  unavailable error in-process (see boundary above).
- `fitme/agent/edna.py` — `FITME_EDNA_MODE`: `auto` (in-process when
  `SUPABASE_DB_URL` is set, else remote MCP), `inprocess`, `remote`. Same
  public interface (`call/chat/tools/health/available/wait_healthy`), same
  bounds (bounded executor), `EdnaUnavailable` on failure. Remote path
  unchanged.
- `fitme/edna/server.py` — optional in-process MCP serving (FastMCP +
  uvicorn thread, bearer middleware identical to Edna's), started from
  `fitme.server` when `FITME_EDNA_SERVE_MCP=1`.
- Routes: `/healthz` (alias of `/api/health`), `/readyz` (alias of `/api/ready`
  + `edna` subsystem block). CORS: `EDNA_UI_ORIGINS` allowlist echoed per
  request + OPTIONS preflight; empty ⇒ legacy `*`.
- Compose (fitme): pass through `SUPABASE_DB_URL`, `FITME_EDNA_MODE`,
  `FITME_EDNA_SERVE_MCP`, `EDNA_UI_ORIGINS` on `fitme` + `fitme-api`.

### Single env change for the separate Edna UI deployment

None needed for the avatar UI itself (it speaks WebSocket to the brain service,
which stays in the Edna deployment). For MCP clients that previously pointed
at Edna's `:8766`, point them at the unified backend instead:
`EDNA_MCP_URL=http://<fitme-host>:8766/mcp` (when `FITME_EDNA_SERVE_MCP=1`) —
same path, same bearer token. If the WS brain is later merged, the UI change
is the one-line `public/config.json` `url` → `ws://<fitme-host>:8080/avatar`
(already documented in Edna's `BACKEND_CONTRACT.md`).

### Changes to apply in the Edna repo (not executable from here)

- `avatar-ui/docker-compose.yml`: the `mcp` service can be dropped once
  `FITME_EDNA_SERVE_MCP=1` on fitme (keep `server`+`ui` for the voice avatar).
- Load/refresh corpus chunks with the existing `rag/` pipeline (unchanged);
  the merged service reads the same Supabase tables.

## 6. Verification close-out (2026-12-31, second pass)

Executed in the sandbox after the initial consolidation:

- **Structured logging + correlation** (Phase 2 remainder): `fitme/edna/log.py`
  emits one JSON line per event on stderr with `component` (`edna` |
  `fitme-ai`), `event`, `ts`, `request_id`. The HTTP handler sets the
  request id (incoming `X-Request-ID` honored, else generated) and echoes
  it on every response; Edna tool calls log `tool.call` with tool/ms/ok.
  Proven live: a `/readyz` call's id appears on the `connector.mode` line
  it triggered. Tests: `test_request_id_correlation_in_edna_logs`,
  `test_http_request_id_echoed_and_generated`.
- **Boot gate caught a real bug**: with `FITME_EDNA_SERVE_MCP=1` on an
  image without the MCP SDK, startup crashed — the lazy import inside
  `create_mcp()` escaped the guard that only wrapped the import in
  `__main__`. Fixed (the guard now covers the serve call; `server.py`
  raises a clear ImportError). `test_subprocess_boot_smoke_unified_backend`
  boots the real `python -m fitme.server` and asserts /healthz + /readyz
  + the graceful warning.
- **Edna's own MCP tests ported**: empty-question rejection, stub-mode
  shapes for all six tools (analyze/ingest stub parity added to the
  service), ingestion_status-from-registry — now in
  `test_edna_inprocess.py` against `EdnaService`. The live
  analyze/ingest paths remain the documented divergence.
- **Edna UI isolation build**: in a pristine Edna clone,
  `npm ci && npm run build` succeeds (vite, 66 modules); source grep
  confirms zero imports outside `avatar-ui/src`; the backend URL comes
  from runtime-fetched `public/config.json` (`loadConfig()` in
  `src/backend/index.ts`) — the documented one-field change, no rebuild.
- **Lockfile**: `server/uv.lock` generated (`uv lock`, 140 packages,
  `uv lock --check` OK — includes mcp/psycopg2-binary/
  sentence-transformers/torch/bpy). Dockerfiles still install via pip
  cache mounts from pyproject; switching them to `uv sync --locked` is
  a one-line-per-image follow-up once host builds confirm parity.
- **Full suite zero-delta**: sandbox `pytest server/tests` = 99 failed —
  identical count to the pre-consolidation baseline, all in heavy-engine
  modules (torch/bpy/mediapipe absent here), none in edna/api/health
  areas. The host baseline remains the accepted 9.
- **Live Supabase schema check** (meridian-poc, read-only): documents
  (20 rows) and chunks (0 rows) match the ported SQL exactly
  (slug/lang/heading/content/embedding; `vector` + `pg_trgm` installed).
  **Chunks are not loaded yet** — retrieval stays unavailable (honest
  EdnaUnavailable -> Rules fallback) until Edna's offline
  chunker -> embedder -> loader pipeline runs. That is an Edna-repo/host
  step; nothing in fitme can substitute for it.

Still host-only (no Docker daemon, registry or service credentials in
the sandbox — unchanged from the first pass):

- Docker image builds + cold/warm timings + image sizes. Host:
  `time docker compose build fitme`, edit one source line,
  `time docker compose build fitme` again (dependency layer cached),
  `docker images fitme-ai-fitme`.
- Compose boot with `/healthz` + `/readyz` (the subprocess boot test
  covers the same routes/handlers here instead).
- Live MCP serving test (`FITME_EDNA_SERVE_MCP=1` with the SDK
  installed) — the registration test skips without the SDK.
- Corpus chunk load (above) + live `--check` in in-process mode.
- CI workflow executions (triggered by pushing this branch).
- Base-image digest pinning (needs registry access; tags pinned to
  `3.11-slim-bookworm` meanwhile).

## 7. Duplication-consolidation refactor (2026-12-31, second pass)

Follow-up refactor eliminating the duplicated stacks from the first
audit's wake-up list. Dispositions by item:

- **P0 — wasted validator calls**: the stage validator now runs only on
  deterministic QC passes (Orchestrator in `machine.py`). On QC failure
  the attempt is recorded as skipped (`edna.verdict: "skipped"`) and the
  loop goes straight to the advisor — the validator could only downgrade
  passes, so the call never changed anything. A failed stage previously
  cost up to 2 serial RAG+LLM round-trips (validator + advisor, ≤45s
  each, with GPU<->LLM thrash between); now at most one (the advisor),
  and the LLM loads once per attempt.
- **P1 — one Ollama gateway**: `fitme/agent/llm_client.py` is the single
  client (endpoint/model resolution, keep_alive=0, injected-transport
  seam, structured JSON, telemetry) behind a shared circuit breaker
  (3 failures -> 30s open -> half-open probe). `llm.py`'s advisor and
  `rag_agent.ollama_chat` both delegate to it; Edna-with-RAG and plain-LLM
  now differ only in injected context. `pick()` and
  `EdnaAdvisor.available()` consult the breaker per call — Ollama-down
  fails straight to Rules in milliseconds (connector heartbeat cadence
  is 30s and failure-driven, not per-run).
- **P1 — one transport**: remote MCP removed from internal paths. The
  slim `fitme.agent.edna.EdnaConnector` is in-process only (same public
  interface); the remote machinery survives as the optional adapter
  `fitme.agent.edna_remote` (CLI `--remote`) for external interop. MCP
  *serving* (`fitme.edna.server`, FITME_EDNA_SERVE_MCP=1) remains for
  external consumers. `FITME_EDNA_MODE` is no longer consulted.
- **P1 — voice/RAG dedup**: `POST /api/edna/ask` on the unified backend
  is the single versioned contract the Edna voice deployment should call
  (persona/RAG/retrieval live once, in `fitme.edna`). The Edna-repo-side
  change (swap the avatar server's local copy for this endpoint) is a
  separate-deployment patch, documented here, not executed from fitme.
- **P1 — one JSON contract layer**: `fitme/agent/contracts.py` —
  `AdvisorDecision`/`StageVerdict` pydantic schemas (Ollama `format=`
  structured output on direct model calls), one `extract_json_obj`
  parser behind both `decide()` and `_parse_edna()` (lenient
  synonyms/word-scan remain as fallbacks), one clamp layer (`_bounded`).
- **P2 — canonical AttemptEvent**: every stage attempt emits one
  `AttemptEvent` (request_id/job_id/stage/attempt/qc_passed/verdict/
  edna_verdict/latency_ms/faults) fanned out from `_emit_attempt_event`
  to the structured log (always) and `edna_validation_log.jsonl` (event
  embedded on the validation record); job-event SSE unchanged.
- **P2 — one gate vocabulary**: `GateVerdict` enum shared by the stage
  gate (`blocks_pass`) and the fashion publish gate (`gate_verdict`
  field on fashion_check.json; `validated` = published, `concerns` =
  held). Persisted stage-gate strings unchanged.

Verification: targeted suites green (agent LLM hand-off tests, connector
adapter tests, in-process service tests incl. new breaker/contract/
held-event/ask-endpoint tests, stage-validation incl. the updated P0
test, fashion designer, api light, avatar paths); full sandbox suite
still at the 99-failure baseline with zero new failures. CLI smokes:
in-process `--check` ok with 6 tools; `--remote --check` clean
`ok: false` when the SDK/service is absent. Docker/live gates remain
host-only as listed in §6.

## 8. Verification addendum (gap closure before sign-off)

The §7 refactor (`95dbeb8`) plus the follow-up hardening commit were
verified against the four sign-off gaps:

1. **Regression set equality (not count equality).** Baseline worktree at
   pre-refactor `6430ea8` vs current tree, same sandbox venv:
   `pytest server/tests -q --tb=no` FAILED node-IDs were normalized to
   `tests/...` (path prefixes differ across worktrees), sorted, and
   diffed. Result: **identical 99-ID sets** — zero new failures, zero
   fixed. (Artifacts: `/tmp/baseline_norm.txt` == `/tmp/current_norm.txt`
   in the verification sandbox; reproduce with
   `git worktree add /tmp/base-wt 6430ea8`, run both suites, strip
   everything before `tests/`, `sort`, `diff`.)
2. **P0/P1 evidence.**
   - P0: `test_p0_qc_failure_calls_edna_once_advisor_only` — on QC
     failure the shared connector sees exactly **one** chat call (the
     advisor's); the validator is never invoked and the attempt records
     `edna.verdict=skipped`.
   - One Ollama client: `rg "urllib|urlopen" server/fitme` hits only
     `agent/llm_client.py` for Ollama (`fitme/server/static.py`'s
     `http.client` is the static-server API proxy, not an LLM stack;
     `edna_remote.py`'s httpx is the optional MCP adapter). `llm.LLM`
     and `rag_agent.ollama_chat` both delegate to `SharedLLMClient`
     (per-instance client objects, one process-wide `_BREAKER`, one
     transport implementation, `keep_alive=0` on every payload —
     asserted by `test_edna_and_llm_share_one_breaker_and_keep_alive_zero`,
     which trips the breaker via the LLM advisor and watches the Edna
     persona chat fail fast with zero transport calls on the same
     breaker).
   - Structured output, precisely: direct Ollama advisor calls send
     `format=<AdvisorDecision schema>` (`generate_json`;
     `test_llm_diagnose_sends_structured_format_schema`). The Edna paths
     (`decide()` for the advisor, `_parse_edna()` for the validator)
     arrive as persona text via `ask_edna`, so they validate into the
     **same** pydantic contracts through the **one** `extract_json_obj`
     + shared `_bounded` clamp — they cannot use Ollama `format=`
     without abandoning the RAG persona turn. `chat_json` exists on the
     gateway but currently has no caller.
   - Voice/avatar drift: **not yet consumed.** The Edna deployment's
     `avatar-ui/server/edna_avatar_server.py` still imports its own
     `rag/agent.py` (`answer_question` l.217, `retrieve_rows` l.384)
     and reads `SUPABASE_DB_URL` itself (l.324/352). The fitme side of
     the shared contract is complete (`POST /api/edna/ask` +
     `POST /api/edna/search`); swapping the avatar server's two local
     calls for those endpoints is the remaining Edna-repo patch.
3. **SUPABASE_DB_URL failure mode + secret hygiene.**
   - Dead/unreachable DB: `psycopg2.connect(..., connect_timeout=5)`
     bounds connects; the first failed tool call clears cached
     connector health immediately and the heartbeat retries every 5s
     while down (30s when up), so `pick()`/advisors/validator fail fast
     to Ollama/Rules instead of paying a ≤45s chat per stage
     (`test_db_outage_clears_health_and_advisor_fails_fast_after_first_failure`,
     `test_validator_stops_calling_when_connector_health_drops`,
     `test_slow_db_fails_fast_and_logs_stay_clean`). Residual bounded
     costs: one ≤3s `wait_healthy` probe per `pick()`/validator refresh
     and one 5s connect on the first failing attempt.
   - Hygiene: health/diagnostics expose only `supabase_configured:
     true|false` (bool of presence); `default_connect` errors carry
     only the exception type; tool-call error logs redact URL userinfo
     (`://***@`) via `_safe_error`. No code path logs the URL.
   - `--remote` without URL: CLI exits 2 with an explicit error, never
     silently falling back to in-process
     (`test_remote_cli_requires_explicit_url`); a missing bearer token
     warns loudly on stderr.
4. **Host-only gates (pending on the RTX 4070/8GB host — no Docker
   daemon or GPU in the sandbox).** Run, in order:
   - `docker compose build fitme` (cold), then edit one source line and
     `docker compose build fitme` again — second build must be
     dramatically faster (BuildKit cache mounts hit); record both times
     and `docker images fitme-ai-fitme`.
   - Boot with `SUPABASE_DB_URL` set and unset: `GET /readyz` → 200 with
     both `fitme-ai`/`edna` fields (`edna.configured` true/false
     respectively, never the URL).
   - One real GPU workflow (e.g. a fit stage): confirm the LLM unloads
     (`keep_alive=0` in the shared-client payloads / Ollama ps empty)
     before the worker subprocess starts, and no OOM within 8GB VRAM
     (`nvidia-smi` during the run).
   - `FITME_EDNA_SERVE_MCP=1` boot + one external MCP `tools/list`
     (SDK-bearing image) if MCP serving will be used.

## 9. Avatar merge: two UIs, one backend deployment (2026-12-31, third pass)

The Edna avatar brain is no longer a separate deployment. The avatar
WebSocket/TTS server is ported into fitme (`fitme/edna/avatar_server.py`,
protocol-faithful to Edna's `avatar-ui/server/edna_avatar_server.py`)
with its brain calls replaced by the in-process `EdnaService`, and the
image pipeline (vision describe -> OCR -> CLIP neighbours -> corpus ->
grounded persona answer) is ported to `fitme/edna/visuals.py` (the
ingestion/extraction half of Edna's `ingestion/visuals.py` stays in the
Edna repo; only live-upload analysis moved). `analyze_image` is now a
real in-process tool instead of a stub.

Merged topology (monolith `fitme` service, one process):

- fitme UI at `/` (unchanged) and the Edna avatar UI at `/avatar/`
  (dist tree from `FITME_AVATAR_UI`, default `/app/avatar-ui` in Docker;
  Vite `base: './'` makes the subpath work). `GET /avatar/config.json`
  is generated dynamically — `ws://<request-host>:<EDNA_AVATAR_PORT>/avatar`
  — so no rebuild is needed per host.
- Avatar WebSocket on `EDNA_AVATAR_PORT` (default 8765) in-process via
  env gate `FITME_AVATAR=1` (mirrors `FITME_EDNA_SERVE_MCP` in
  `__main__`: lazy `websockets` import + pre-bound socket, failures
  logged, HTTP still boots).
- Reply audio: segments carry `/audio/<file>.mp3`; the main handler
  serves the same directory (no proxy, no second port needed). The
  standalone `:8766` audio server exists only in CLI/dev mode
  (`python -m fitme.edna.avatar_server`), keeping Vite-dev parity.
- Deps: `websockets` + `edge-tts` added to the `[edna]` extra;
  `tesseract-ocr` apt-installed in `Dockerfile.server` (OCR degrades
  to "" without it, CLIP degrades off without transformers — both
  logged, corpus answer still runs).

Compose: the `fitme` service publishes the avatar WS port
(`EDNA_AVATAR_HOST_PORT`, default 8765), passes `FITME_AVATAR` /
`FITME_AVATAR_UI` / `EDNA_TTS`, and mounts the avatar dist read-only
(`${EDNA_AVATAR_DIST:-../Edna/avatar-ui/dist}:/app/avatar-ui:ro` —
sibling-checkout default). Host flow: build the UI in the Edna repo
(`cd avatar-ui && npm install && npm run build`), then
`FITME_AVATAR=1 SUPABASE_DB_URL=... docker compose up -d fitme` and
open `http://<host>:18080/avatar/`.

What stays separate: the Edna repo still owns the avatar UI source,
the offline ingestion pipeline, and the standalone dev servers
(Vite :5173 -> this backend's :8765 works unchanged). The fitme agent
orchestration (`machine.py`) is untouched — the avatar is a second
frontend on the same backend, not a new agent.

Verified: `test_avatar_merge.py` (protocol helpers, Connection state
machine against a fake service, visuals degradation paths, real
loopback WebSocket round-trip through `serve_avatar_thread`, static
/avatar/ + dynamic config + /audio/ routing); full-suite failure set
still identical to the `6430ea8` baseline (99 = 99 node IDs).

## 10. Avatar UI source moved into fitme (2026-12-31, fourth pass)

`avatar-ui/` now lives in this repository as the single source of
truth for the Edna avatar frontend (src, public incl. the 18 MB of
model assets, tools, tests, docs, configs — copied from the Edna repo,
excluding `node_modules/` and `dist/` build artifacts and the
superseded `avatar-ui/server/`, whose backend truth is
`server/fitme/edna/avatar_server.py` since §9). Build from this repo:
`cd avatar-ui && npm ci && npm run build` (verified: deterministic
output, same asset hashes as the Edna-repo build; 42 vitest tests
pass). `avatar-ui/node_modules/` and `avatar-ui/dist/` are gitignored.

Deployment deltas: docker-compose's dist mount default is now
`./avatar-ui/dist` (in-repo) instead of `../Edna/avatar-ui/dist`
(`EDNA_AVATAR_DIST` still overrides). The copied `Dockerfile` /
`nginx.conf` are the legacy standalone alternative only (see the note
at the top of `avatar-ui/README.md`). The Edna repo keeps owning the
offline ingestion pipeline and corpus loaders, which remain
host-side steps against the shared Supabase DB.
