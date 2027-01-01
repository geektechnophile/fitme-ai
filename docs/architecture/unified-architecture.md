# Unified architecture: one control plane, one event stream

Status: **Phases 1–4 landed** (events gateway, typed tools, graph engine as
the default execution path, dense hybrid memory, gateway auth, split-topo
bus bridge, and the PLM workspace routes in `avatar-ui/`). "Remaining" is
explicit so nothing here overstates the system.

## Target picture

```
                        ┌─────────────────────────────────────────────┐
 avatar-ui (React SPA)  │  fitme backend (one process, merged topo)   │
  ├─ Dock / Watch (3D)  │                                             │
  ├─ PLM routes (lazy): │  HTTP API :8080 ── /api/* (legacy, stable)  │
  │  Library, Builder,  │                └─ /v1/events (SSE, canon.)  │
  │  Fitting, Pipeline  │  /v1/agent/runs ── GraphOrchestrator        │
  └─ unifiedStream.ts ──┼─► EventBus (canonical envelopes, in-proc)   │
        ▲               │     ▲ publish        ▲ publish              │
        └───────────────┘  avatar WS :8765   agent machine sink       │
                             (conversation.*) (pipeline.*, attempts)  │
                                        │
             GraphOrchestrator: Planner → ToolRouter → Validator
                                → SelfRepair (bounded) → MemoryCommit
                                HITL interrupt = checkpoint + event
                                        │
             tools (fitme.contracts.tools) ──► machine stage runners
             stores (jobs.db tier, WAL): checkpoints · episodes · edna_registry
             split topo: JobsDbBridge tails job_events onto the bus
```

## What landed

### Canonical event contract — `fitme.contracts.events`
One versioned envelope (`schema_version: "1.0"`) for both gateways:
adapters map avatar-WS messages (`conversation.*`), job-event rows
(`pipeline.job`/`pipeline.stage`), and `AttemptEvent` records
(`pipeline.attempt`) into it. Payloads are clipped copies; publishing is
observability-only and can never fail a producer.

### Event bus + gateway — `fitme.server.eventbus`, `GET /v1/events`
Thread-safe pub/sub with bounded history (replay on connect) and bounded
per-subscriber queues (drop-oldest; a slow client never blocks a
publisher). SSE endpoint accepts `?types=pipeline.*,hitl.*&job_id=&session_id=`.
**Split topology:** `fitme.server.eventbridge.JobsDbBridge` tails the
jobs tier's append-only `job_events` table (seq cursor from current max —
no replay storm; poll-based because SQLite has no LISTEN/NOTIFY) onto the
bus, auto-enabled for `--no-queue` (split) APIs; `FITME_EVENT_BRIDGE`
overrides. The merged topology publishes in-process and the bridge stays
off.

### Typed tools — `fitme.contracts.tools`
`ToolSpec{name, run, validate, repair, requires_approval, slots,
cost_class}`; `ToolRegistry.execute` never raises (handler exceptions →
`ERROR` result with diagnostic). Default registry binds the existing
machine stages, with slot counts matching the legacy `SlotManager` pools:

| Tool | Runner | Validator | Repair | Approval | Slots |
|---|---|---|---|---|---|
| `body.capture` | `run_video` | `qc_video` | — | — | (1,2,3) |
| `photo.ingest` | `run_photo` | `qc_photo` | `apply_sim` | — | (4) |
| `pattern.draft` | pattern-first block `build()` | document non-empty | — | — | — |
| `garment.fit` | `run_fit` | `qc_fit` | `apply_sim` | — | (3) |
| `video.bake` | `run_walk_bake_guarded` | `qc_walk_bake` | `apply_sim` | **yes** | (5) |
| `video.render` | `run_walk_render_guarded` | `qc_walk_render` | `apply_render_repair` | **yes** | (6,7) |
| `blender.render` | `run_walk(..., walk_render)` | `qc_walk_render` | `apply_render_repair` | **yes** | (6,7) |

`pattern.draft` is fail-closed: an unimplemented block yields an honest
`ERROR`, never an inferred pattern (same philosophy as the registry).

### Graph orchestrator — `fitme.agent.graph` (`/v1/agent/runs`)
Explicit deterministic graph, no new framework dependency:
Planner (advisory episodic retrieval; hints are metadata, never injected
into tool context) → ToolRouter → Validator (existing deterministic QC is
the only pass/fail authority, via `stage_validation.blocks_pass`) →
SelfRepair (tool's repair hook, bounded by `max_repairs=2` — the legacy
machine's cap) → MemoryCommit (episode on every terminal path: passed /
escalated / rejected / cancelled).
HITL: approval-gated tools pause before attempt 1; state persists in
`orchestrator_checkpoints` (jobs tier), `hitl.decision_requested` is
published, and `POST /v1/agent/runs/<id>/decision` resumes the exact run —
including after a process restart (checkpoint is the state).
Execution is slot-leased (with heartbeat), cancellable, sink progress is
mirrored in legacy shape, and per-attempt records persist in run state.
Runs execute on worker threads; heavy stages remain machine subprocesses
(`machine._child`), so GPU/Blender work never sits on the HTTP/WS loops.
Gate: `/v1/agent/runs` needs `FITME_V1_AGENT=1` or an injected graph.

**Default engine:** `machine.serve()` now runs the graph
(`_serve_graph`): custom `Workflow` stage runners bind as tools (host
monkeypatch seams preserved), legacy `Orchestrator` is reused as the Edna
validation helper, holds aggregate into the identical legacy report shape
(gallery registration + torn→needs_review applied downstream in serve()),
and `POST /api/agent/run` submission counts as HITL approval for the
pre-approved walk stages. Rollback switch: `FITME_AGENT_ENGINE=machine`
restores the legacy `Orchestrator.run` path verbatim. `/api/agent/run`
remains the compatibility surface.

### Episodic memory — `fitme.agent.memory`
One `episodes` table on the jobs connection (no new store to operate):
tool, outcome, garment type, body key, faults, metrics, context — plus a
deterministic 128-dim hashed embedding per episode (word + char n-gram +
numeric measurement features, md5-based → stable across processes).
`retrieve()` scores hybrid: token overlap (0.45) × dense cosine (0.55),
reporting `score_token`/`score_dense` per hit, so morphological variants
("seams tearing" vs "seam tear") and similar measurement vectors rank
without exact keywords. Old tables migrate in place (legacy rows score
dense 0 honestly). `PgVectorEpisodicMemory` implements the same protocol
on Postgres+pgvector (`FITME_MEMORY_STORE=pgvector` + `SUPABASE_DB_URL`,
else loud fallback to SQLite) with cosine ranking in SQL.
Edna's corpus RAG is unchanged and remains the semantic path there.

### Edna registry — `fitme.edna.registry`
`registry.sqlite3` retired from the runtime path: the registry now runs on
the unified catalog DB (`Registry(conn=...)` or the boot-wired default,
`set_default_connection` in `__main__`); a legacy file is migrated once by
sha256 (idempotent `INSERT OR IGNORE`). Explicit `db_path` /
`EDNA_REGISTRY_DB` keeps file mode for host-side ingestion; the Supabase
mirror is retained.

### Gateway auth — `FITME_GATEWAY_TOKEN`
Unset = trusted-network posture (unchanged). When set, every `/v1` call
requires `Authorization: Bearer …`, `X-FitMe-Token`, or `?token=` (SSE
cannot set headers) — constant-time compare, `401` otherwise. The
avatar-ui presents `config.token` on the stream URL.

### UI stream client — `avatar-ui/src/core/unifiedStream.ts`
Canonical-event parser, ring-buffer store, `EventSource` connector
(silent failure/retry by design). The store is now a **singleton**
(`ensureUnifiedStream`) shared by the Dock (notices) and the Workspace
(live ticker) — one stream, one session, never two connections.
Wired behind `config.json: unifiedStream` (shipped `true`).

### PLM workspace — `avatar-ui/src/ui/Workspace.tsx`
The PLM screens (Library, Avatar Builder, Fitting) ported as lazy React
routes (`?view=core&tab=…`; legacy `?view=library|builder|fitting|pipeline`
still resolves, `resolveShell` in `core/viewRouting.ts`). The Workspace
chunk carries **zero Three.js** (verified in the build output; `Stage3D`
stays its own lazy chunk behind the Dock). Panels use `workspaceApi.ts`
(same-origin `/v1`: gallery + thumbnails, avatars, uploads, agent run,
jobs, health; one gateway-token header) with honest error states.

## Consolidation update (2026-12-30): three seams closed

Implemented and tested in the same change set as this note:

1. **Single UI module** — `client/` is retired as a served frontend.
   `avatar-ui/src/ui/AppShell.tsx` is a persistent nav rail over FitMe
   Core (`Workspace`, lazy), FitMe Studio (`StudioView`, lazy: Pipeline,
   Brain, Upgrade, Page) and the Edna Dock/Watch. One Zustand store
   (`core/store.ts`: route, gateway token, event tail), one
   `/v1/events` SSE connection. `/brain` is a React canvas port
   (`BrainCanvas.tsx`, no Three.js); `/upgrade` embeds the prebuilt
   bundle from `avatar-ui/upgrade/` served at `/upgrade/`; `/page`
   redirects to Studio/Page and `?embed=1` still renders the gallery
   document. `/app`, `/brain`, `/upgrade` (exact) 302 into the shell;
   `/` fronts `/avatar/`. `android/` (top level) is the thin WebView
   wrapper over the same build — a future PWA/Capacitor wrapper replaces
   it without forking the frontend.
2. **Single gateway + local-first RAG** — one published port (`:8080`
   container / `${FITME_PORT:-18080}` host) serves `/v1/*`, `/v1/events`,
   `/v1/ws/avatar` (raw WS proxy to the loopback avatar server).
   `/v1/*` aliases mirror the legacy `/api/*` surface (`_V1_ALIASES` in
   `api.py`); `/api/*` remains a compat alias. Browser-facing `:8765` is
   retired; Edna is in-process only (no MCP transport in either direction).
   Default Internal RAG is the embedded SQLite corpus
   (`fitme.edna.local_corpus`, `/data/edna/corpus.db`, hybrid token+dense
   `hash128-v1` behind the existing `EdnaService` protocol); populate via
   `server/tools/ingest_corpus.py`. Supabase/pgvector stays an optional
   scale-out adapter (`FITME_RAG_STORE=supabase`). Compose profiles make
   the stack hermetic: `llm` (Ollama Q4_K_M pull-once, bounded
   `num_ctx=4096`, `keep_alive=0`) and offline Piper TTS
   (`EDNA_TTS=piper`, voice models on the data volume).
3. **VRAM Lease Manager + Quality & Telemetry Contract** —
   `GpuLeaseManager` (`fitme.agent.slots`) brokers VRAM before any GPU
   slot lease: evicts the LLM first, polls free VRAM (`nvidia-smi`)
   against per-slot estimates under the 7,400 MB usable budget
   (`FITME_VRAM_BUDGET_MB`), records honest warnings. `fitme.contracts.
   quality.QualityRecord` rides every attempt record in both engines
   (QC/stage/fault/evidence checks; peak VRAM MB, wall-clock s, retries;
   preview-vs-final profile) — feeding episodic memory metrics,
   `quality.jsonl` evidence in the job folder, and bounded downshift
   (`samples` cap) of repairs when a stage nearly fills the card.

## Engineering standards (2026-12-30)

The cross-cutting standards this codebase is held to, and where each is
enforced. (Consolidation items 1–3 above are the implementation of the
first three rows' foundations.)

| Standard | Enforcement |
|---|---|
| Route/bundle isolation (zero three.js in PLM chunks) | Lazy `Workspace`/`StudioView`; `tools/check-chunks.mjs` build guard (markers + 100 KB ceiling) |
| One store, one SSE + one WS, single origin | Zustand `core/store.ts`; `unifiedStream` singleton; `/v1/ws/avatar` gateway relay |
| GLB tiers + FPS degradation | `jinx-{low,medium,full}.glb`; `Stage3D` drops a tier after >5 s sustained <30 fps; DPR/shadow tiers follow |
| Upload bandwidth | Client downscale ≤2048 px (`prepareUpload`); server SHA-256 content-addressed idempotent uploads |
| Aggressive static caching | Hashed `/avatar/assets/*` immutable 1y; SW precache (`make-sw.mjs`) covers GLB tiers |
| Graceful degradation | Panel loading/empty/error states; captions survive TTS/WebGL failure (session fallbacks, Stage guard) |
| 7,400 MB VRAM ceiling, one heavy resident | `GpuLeaseManager` + slot serialization; LLM eviction (`keep_alive=0`) before GPU slots; CPU embedder/TTS/SQLite-WAL |
| Deterministic control plane, bounded repair, HITL | `GraphOrchestrator`; QC authority; ≤2 repairs; `requires_approval` on bake/render tools (durable checkpoints) |
| Local-first LLM gateway | Single `SharedLLMClient` via `FITME_LLM_URL` (env-only; code default loopback) |
| Two-tier RAG (`EpisodicMemory`) | SQLite WAL + hash128 default; `FITME_MEMORY_STORE=pgvector` scale-out; corpus mirror in `local_corpus` |
| Numerics discipline | `server/tools/gpu_smoke.py` (fp32 reductions, eps-safe norms, sqrt-LR, step schedulers, bf16 scaler-free); inference-only fp32 heavy models today |
| Typed tool boundaries, fail-closed | `ToolRegistry.execute` never raises; pattern lab unimplemented blocks → explicit ERROR verdicts, no fabricated geometry |
| Env-only config/secrets | `*_URL`/`FITME_*` env; gateway token constant-time; tokens redacted from access logs |
| Schema versioning | Event envelope + quality records + job manifests carry `schema_version` |
| Test pyramid | pytest + vitest + `gpu_smoke.py` GPU tier (exit 2 = skipped on CPU boxes) |
| Observability | Quality records (`run_id`, `peak_vram_mb`, `duration_ms`, `retries`); structured Edna logs; redacted access log |
| Compose: healthchecks, pinning, multi-stage | Digest-pinned bases; node ui-builder stages bake the SPA; no prod bind mounts for UI; `depends_on: service_healthy` web→api |
| Scale-to-zero readiness | All durable state on `/data`; GPU work is bounded subprocesses/jobs, control plane is CPU-light |

## Four-pillar governance (2026-12-30)

The orchestrator is governed by four pillars; each maps to concrete,
testable mechanisms (primitives in `fitme/contracts/`, wired in the graph):

| Pillar | Mechanism | Where |
|---|---|---|
| 1. Architecture & complexity | Simplest pattern that works: deterministic stage tools (`ToolSpec`) run by the fixed graph; Edna advises, deterministic QC decides. State separation: workflow state in transactional SQLite checkpoints; retrieved evidence attached per answer with source/version/`retrieved_at`; long-term memory is opt-in (`FITME_MEMORY_ENABLED=0` disables it) and planner recall only surfaces **validated** episodes. Retrieved text is data: chunks are PII-redacted and fenced as `<evidence>` blocks, and budgets refuse work rather than improvising around missing evidence. | `agent/graph.py`, `agent/memory.py`, `edna/rag_agent.py`, `edna/local_corpus.py`, `contracts/ingress.py` |
| 2. Defense in depth (4 gates) | **Gate 1** ingress screening (`screen_text`: injection patterns + PII redaction) on questions and corpus evidence. **Gate 2** per-agent identity `fitme:<tool>` + `ToolSpec.access` tiers (`read`/`write`/`destructive`) + named sponsor `FITME_AGENT_OWNER`; `FITME_AGENT_READONLY=1` denies non-read tools before execution. **Gate 3** policy-as-code (`Policy`) enforced by the graph on every run — never by the model: mode (`live`/`shadow`, unknown values fail safe to shadow), per-run budgets (`FITME_AGENT_MAX_TOOL_CALLS`, `FITME_AGENT_MAX_RUN_SECONDS`, `FITME_AGENT_MAX_REPAIRS`). **Gate 4** hash-chained append-only audit JSONL (`FITME_AUDIT_LOG`, default `<jobs-dir>/agent-audit.jsonl`) with `run_id/agent_id/tool/owner/status/duration_ms/cost`; `AuditLog.verify()` detects tampering. Kill switch: `FITME_AGENT_KILL=1` or the `FITME_AGENT_KILL_FILE` sentinel, re-read live on every attempt. | `contracts/governance.py`, `contracts/audit.py`, `contracts/ingress.py` |
| 3. HITL & reversibility | Durable approval gates for `requires_approval` tools (unchanged); expensive GPU renders (`video.bake`) stay gated. **System rollback**: every run records a versioned bundle manifest — tool schemas + policy + RAG corpus fingerprint + model (`contracts/bundle.py`) — so the exact system that produced a result can be identified and restored. **Business rollback**: `POST /v1/agent/runs/<id>/cancel` checkpoints an unfinished run as cancelled (terminal runs are facts; reverse the underlying job instead). Fail-closed with the exact failure vector on kill/budget/denial. No `eval`/`exec` on agent-controlled code anywhere in `fitme/`. | `agent/graph.py`, `contracts/bundle.py`, `server/api.py` |
| 4. Evaluation & deployment | Versioned golden eval set (`server/tests/evals/golden_cases.json`) run in CI on every change (`test_evals.py`), with pass thresholds fixed in the test before results. Progressive rollout: offline evals → **shadow mode** (`FITME_AGENT_MODE=shadow` logs proposals, executes nothing) → supervised live slice → expand one dimension at a time. Continuous monitoring: `/api/runtime` gains an `agent_metrics` block aggregated from `quality.jsonl` (pass rate, refusal/tool-failure rates, latency, cost per completed task, drift) via the pure `summarize_quality`. | `tests/test_evals.py`, `server/monitoring.py`, `contracts/quality.py` |

Quality records now carry `agent_id` and a `cost` proxy
(`{seconds, peak_vram_mb}`) alongside `run_id`/`duration_ms`.

## Remaining (explicit)

1. **Workspace depth**: the Brain canvas and panel parity landed; the
   retired `plm-dashboard.js` timers/widgets are represented by the
   Studio/Pipeline panel (health + jobs + live tail) rather than a
   line-for-line port — revisit only if operators miss a specific widget.
2. **Bus federation beyond one shared volume**: the bridge covers the
   split-topology compose deployments (shared `jobs.db`); a multi-host
   deployment would need a real broker (Redis/NATS) or Postgres
   LISTEN/NOTIFY — not built.
3. **AuthZ granularity**: gateway token is a single shared secret; per-user
   roles/scopes are a later change if exposure demands it.
4. **GPU unload watch + host deploy of these commits** remain unconfirmed
   from this sandbox (Blender host env required).

## Verification

- `server/tests/test_unified_gateway.py` (22 tests): envelope/adapters,
  bus fan-out/backpressure/replay, tool execution semantics, graph
  happy-path / bounded-repair / escalation / HITL / checkpoint-reopen /
  planner-hints, HTTP lifecycle + disabled-by-default gate, gateway-token
  auth matrix, jobs.db bridge tailing.
- `server/tests/test_evals.py` + `test_governance.py`: golden evals (retrieval/screening/advisor), policy fail-safes, kill switch, audit tamper-evidence, fencing, budgets, shadow mode, validated memory, bundle determinism, cancel rollback, metrics aggregation.
- `server/tests/test_memory_dense.py` (7 tests): embedding determinism,
  morphological/numeric similarity beyond keywords, schema migration,
  pgvector SQL contract (fake DB-API), factory behaviour.
- `server/tests/test_registry_unified.py` (5 tests): unified-conn CRUD,
  default connection, idempotent legacy migration, service status.
- `avatar-ui/tests/unified-stream.test.ts` (9) + `tests/workspace.test.ts`
  (8): parsing/store/notices, view resolution, singleton store, API client.
- Existing suites (`test_api_light`, `test_contracts_*`, `test_db_split`,
  `test_avatar_merge`, avatar-ui vitest 59/59, production build) — green.
  (Six `test_agent.py` failures pre-exist on `main` in GPU-less
  environments — missing `bpy` probe-dependent tests — verified identical
  before this change; several `test_server.py` string/env assertions are
  likewise pre-existing.)
