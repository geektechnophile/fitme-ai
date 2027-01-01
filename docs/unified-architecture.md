# Unified architecture: one control plane, one event stream

Status: **Phases 1–3 foundations landed** (backend). Phase 4 (absorbing
`client/` into `avatar-ui/`) is scaffolded on the client side only.
Everything below describes the code as of this change; "Remaining" is
explicit so nothing here overstates the system.

## Target picture

```
                        ┌─────────────────────────────────────────────┐
 avatar-ui (React SPA)  │  fitme backend (one process, merged topo)   │
  ├─ Dock / Watch (3D)  │                                             │
  ├─ future routes:     │  HTTP API :8080 ── /api/* (legacy, stable)  │
  │   Library, Builder, │                └─ /v1/events (SSE, canon.)  │
  │   Fitting, PLM…     │  /v1/agent/runs ── GraphOrchestrator        │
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
                                        │        (subprocess per stage)
              stores (jobs.db tier, WAL): checkpoints · episodes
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
Always available (read-only, same trusted-network posture as the rest of
the API). **Limitation, documented not faked:** the bus is process-local.
Merged topology (default) shares one process, so the stream is complete;
in the split topology the jobs runner is another process — `jobs.db` +
per-job SSE remain authoritative there, and bus federation over the shared
DB is a follow-up.

### Typed tools — `fitme.contracts.tools`
`ToolSpec{name, run, validate, repair, requires_approval, cost_class}`;
`ToolRegistry.execute` never raises (handler exceptions → `ERROR` result
with diagnostic). Default registry binds the existing machine stages:

| Tool | Runner | Validator | Repair | Approval |
|---|---|---|---|---|
| `body.capture` | `run_video` | `qc_video` | — | — |
| `photo.ingest` | `run_photo` | `qc_photo` | `apply_sim` | — |
| `pattern.draft` | pattern-first block `build()` | document non-empty | — | — |
| `garment.fit` | `run_fit` | `qc_fit` | `apply_sim` | — |
| `video.bake` | `run_walk_bake_guarded` | `qc_walk_bake` | `apply_sim` | **yes** |
| `video.render` | `run_walk_render_guarded` | `qc_walk_render` | `apply_render_repair` | **yes** |
| `blender.render` | `run_walk(..., walk_render)` | `qc_walk_render` | `apply_render_repair` | **yes** |

`pattern.draft` is fail-closed: an unimplemented block yields an honest
`ERROR`, never an inferred pattern (same philosophy as the registry).

### Graph orchestrator — `fitme.agent.graph` (`/v1/agent/runs`)
Explicit deterministic graph, no new framework dependency:
Planner (advisory episodic retrieval; hints are metadata, never injected
into tool context) → ToolRouter → Validator (existing deterministic QC is
the only pass/fail authority) → SelfRepair (tool's repair hook, bounded by
`max_repairs=2` — the legacy machine's cap) → MemoryCommit (episode on
every terminal path: passed / escalated / rejected).
HITL: approval-gated tools pause before attempt 1; state persists in
`orchestrator_checkpoints` (jobs tier), `hitl.decision_requested` is
published, and `POST /v1/agent/runs/<id>/decision` resumes the exact run —
including after a process restart (checkpoint is the state).
Runs execute on worker threads; heavy stages remain machine subprocesses
(`machine._child`), so GPU/Blender work never sits on the HTTP/WS loops.
Gate: `FITME_V1_AGENT=1` (default **0** → `503`); the legacy
`/api/agent/run` path is untouched either way.

### Episodic memory — `fitme.agent.memory`
One `episodes` table on the jobs connection (no new store to operate):
tool, outcome, garment type, body key, faults, metrics, context.
Retrieval is dependency-free token-overlap scoring + metadata filters,
scores reported honestly. The dense-vector/pgvector adapter can slot
behind the same `EpisodicMemory` protocol later; Edna's corpus RAG is
unchanged and remains the semantic path.

### UI stream client — `avatar-ui/src/core/unifiedStream.ts`
Canonical-event parser, ring-buffer store, `EventSource` connector
(silent failure/retry by design), wired into `Dock` behind
`config.json: unifiedStream` (shipped `true`): terminal pipeline
transitions and `render.ready` surface as notices. This is the Phase 4
seam workspace routes will subscribe to instead of polling.

## Remaining (explicit)

1. **Phase 4 — absorb `client/`**: port PLM/Library/Builder/Fitting
   screens into `avatar-ui/` as lazy routes over the unified store, one
   build + one service worker, shared design tokens. Not started beyond
   the stream client.
2. **Retire `registry.sqlite3`**: Edna's garment registry still lives
   there; retiring it needs `EdnaService` rewired onto the jobs-tier
   store — deliberately not bundled into this change.
3. **Graph cutover**: make `/v1/agent/runs` the default agent path once
   parity with `/api/agent/run` workflows A/B/C is proven in staging.
4. **Dense retrieval adapter** (pgvector or local vectors) behind
   `EpisodicMemory`; hybrid BM25+dense when corpus-scale demands it.
5. **Bus federation** for split topology (publish via shared DB tail or
   Redis) so `/v1/events` is complete with separate api/jobs processes.
6. **Auth**: inherited trusted-network posture; gateway authN/Z is its
   own change when deployment exposure requires it.

## Verification

- `server/tests/test_unified_gateway.py` (19 tests): envelope/adapters,
  bus fan-out/backpressure/replay, tool execution semantics, graph
  happy-path / bounded-repair / escalation / HITL / checkpoint-reopen /
  planner-hints, HTTP lifecycle + disabled-by-default gate.
- `avatar-ui/tests/unified-stream.test.ts` (8 tests): parsing, store,
  notices, connector with fake source.
- Existing suites: `test_api_light`, `test_contracts_*`, `test_db_split`,
  `test_avatar_merge`, avatar-ui vitest — green. (Six `test_agent.py`
  failures pre-exist on `main` in GPU-less environments — missing `bpy`
  probe-dependent tests — verified identical before this change.)
