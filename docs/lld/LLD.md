# FitMe AI — Low Level Design (LLD)

Status: **as-built**, derived from the current repository code (branch
`arena/e0e3694e-fitme-ai`, HEAD `76eccea` and later). Requirements: [BRD](../brd/BRD.md).
System design: [HLD](../hld/HLD.md). Route/process inventory:
[operations/complete-reference.md](../operations/complete-reference.md).

## 1. Module map (`server/fitme/`)

| Package | Contents | Key entrypoints |
|---|---|---|
| `server/` | HTTP API, static serving, job queue, storage, event bus/gateway, diagnostics | `python -m fitme.server [--probe\|--seed-gallery\|--jobs-only\|--no-queue\|--port]` |
| `agent/` | Graph orchestrator, legacy machine/orchestrator, QC, advisors, slot gate, episodic memory, stage validation, fashion gate | `machine.serve()`, `GraphOrchestrator`, CLI `python -m fitme.agent …` |
| `edna/` | EdnaService, RAG agent, registry, avatar WS server, MCP serving, visuals | `python -m fitme.edna.avatar_server` (standalone parity), MCP thread |
| `contracts/` | Canonical event envelope/adapters; typed tool specs/registry | `fitme.contracts.events`, `fitme.contracts.tools` |
| `video/ photo/ body/ garment/ blender/` | Media pipelines and Blender templates (worker subprocesses) | `python -m fitme.video`, `.photo`, `.body.service`, `fitme.worker job.json` |
| `pipeline_docs/` | Enterprise stage 1–12 documents/projections for `/page` | derived artifacts + evidence records |
| `pattern_first/` + garment pattern modules | **Quarantined lab** (test-enforced boundary, `tests/test_pattern_lab_boundary.py`) | registry raises for unimplemented blocks |

Clients: the single `avatar-ui/` SPA (AppShell over Core/Studio/Edna; the
legacy `client/` tree retired 2026-12-30 — `/app`/`/brain`/`/page` redirect
into the shell, the upgrade bundle moved to `avatar-ui/upgrade/`)
and `avatar-ui/` (React 19 + Vite + Three.js; Dock/Watch + PLM workspace).

## 2. Server process modes (`fitme/server/__main__.py`)

- **Merged (default)**: HTTP + FIFO queue + agent engine + (opt-in) avatar WS
  and MCP threads; boot wires the unified Edna registry connection onto
  `app.db` and migrates a legacy `registry.sqlite3` once (sha256,
  `INSERT OR IGNORE`).
- **`--probe`**: pre-flight bpy/eevee/ffmpeg/cuda/GPU-memory report.
- **`--jobs-only`**: queue consumer only (split runner); executes queued jobs
  from `jobs.db`.
- **`--no-queue`**: light API; submissions queue for the runner, and the
  **jobs.db event bridge auto-starts** (tail `job_events` → `/v1` bus).
  `FITME_EVENT_BRIDGE=0|1` overrides.
- **`--seed-gallery`**: (re)seed the 242-row catalogue.

## 3. HTTP layer (`server/fitme/server/api.py`, `static.py`)

`App.dispatch(method, path, query, body, host, headers)` → `_dispatch()`.
Header threading exists so the `/v1` gate can authenticate:
`_v1_authorized()` implements `FITME_GATEWAY_TOKEN` (unset = open;
`Authorization: Bearer` / `X-FitMe-Token` / `?token=` for SSE, constant-time
compare, 401 otherwise) in front of every `/v1/*` route.

| Group | Routes |
|---|---|
| Meta | `GET /api/health` (alias `/healthz`), `/api/ready` (+`edna{mode,available,configured}` booleans), `/api/runtime`, `/api/palette` |
| Jobs/avatars/gallery | `POST /api/uploads`, `POST|GET /api/jobs`, `GET /api/jobs/{id}`, `GET …/events` (per-job SSE), `GET …/artifacts/{file}`, `DELETE …`; avatars CRUD+artifacts; `/api/walks|stages|outputs`; `/api/gallery`, cache reset |
| Agent (compat) | `POST /api/agent/run` → 202 `{job_id}` (graph-backed, see §5) |
| Upgrade | `POST /api/upgrade/avatar-job|fit-job`, `GET /api/upgrade/walk-styles|diagnostics` |
| Edna HTTP | `POST /api/edna/ask` (400 bad input / 503 unavailable), `POST /api/edna/search` |
| `/v1` gateway | `GET /v1/events` SSE (replay+live; `?types=&job_id=&session_id=`); runs API (§5) behind `FITME_V1_AGENT=1` or injected graph, else 503 |
| Static | `/`→302 `/app`; `/app/*`, `/brain`, `/upgrade/*`, `/page?embed=`, `/avatar/*` (+dynamic `/avatar/config.json`), `/audio/*`; `FITME_STATIC_ORIGIN` 302 mode |

CORS: `EDNA_UI_ORIGINS` allowlist (empty = allow-all). `X-Request-ID` echoed
and propagated into structured logs.

## 4. Storage (`fitme/server/db.py`)

Two SQLite DBs (WAL) under `--root`, split by ownership (legacy single-file
DBs migrate on open):

| Tier | Tables | Contents |
|---|---|---|
| `app.db` (catalogue) | `users`, `avatars`, `outfits`, `fit_reports`, `telemetry`, `meta`, `corpus_ingestion_registry` (unified Edna registry) | catalogue + identity + Edna ingestion state |
| `jobs.db` (jobs) | `jobs`, `job_events` (append-only, `seq` cursor), `orchestrator_checkpoints`, `episodes` (+`embedding` BLOB, `embedding_model`) | queue, event tails, HITL state, episodic memory |

Filesystem: `avatars/<id>/` (`body.npz`, `measurements.json`, `avatar.glb`),
`gallery/<outfit-id>/` (`outfit.json`, `thumbnail.jpg`, `pattern.svg/glb`),
`jobs/<id>/` (inputs, `agent_log.json`, `edna_validation_log.jsonl`,
`fashion_check.json`, outputs 1–4).

## 5. Agent execution

### 5.1 Engine dispatch — `machine.serve()` (the cutover)

Default engine is the **graph**; `FITME_AGENT_ENGINE=machine` restores legacy
`Orchestrator.run` verbatim. Under graph, `serve()`:

1. routes the request (`machine.route`: explicit `workflow` wins; else
   video-without-front/outfit → **A**, front/photo → **B**, else **C**);
2. binds each step's stage runner as a typed tool (`_workflow_tools`, seams
   preserved via `machine.run_video/run_photo/run_fit/run_walk*`);
3. executes via `GraphOrchestrator.run_chain()` — stage `inputs` thread into
   the next context; the walk stops at the first non-pass (fit-fail blocks
   the walk);
4. aggregates attempts into the **identical legacy report shape**
   (`stages/faults/escalations/check/outcome` severities, per-attempt records,
   held-pass records) so downstream consumers (gallery registration,
   torn→`needs_review`) are unchanged;
5. treats `POST /api/agent/run` submission as HITL approval
   (`pre_approved=True`); direct `/v1/agent/runs` keeps gates.

The legacy `Orchestrator` instance is reused inside `_serve_graph` only as
the Edna validation helper (`_validate_outcome`, held-pass semantics via
`stage_validation.blocks_pass` → `inputs.edna_stage_blocked`).

### 5.2 Graph orchestrator (`fitme/agent/graph.py`)

Deterministic graph, no framework dependency:
**Planner** (advisory episodic retrieval — hints are metadata, never injected
into tool context) → **ToolRouter** → **Validator** (existing deterministic QC
via `outcome_validator`; the only pass/fail authority) → **SelfRepair**
(tool repair hook, `max_repairs=2`) → **MemoryCommit** (episode on *every*
terminal path).

- `RunStatus`: `running`, `awaiting_hitl`, `passed`, `escalated`, `rejected`,
  `cancelled`. Approval-gated tools pause before attempt 1; state persists in
  `orchestrator_checkpoints`; `hitl.decision_requested` is published;
  `POST /v1/agent/runs/<id>/decision` resumes the exact run (restart-safe).
- `_execute_tool` wraps runs in a **slot lease** with 30 s heartbeat, mirrors
  legacy sink progress (`stage <name> attempt …` lines), honours cancellation,
  and persists `attempt_records` in run state.
- HTTP lifecycle: `prepare()` persists the checkpoint *synchronously* before
  the 202 (no start race); `execute()` runs on a worker thread. Heavy stages
  remain `machine._child` subprocesses.

### 5.3 Typed tools (`fitme/contracts/tools.py`)

`ToolSpec{name, run, validate, repair, requires_approval, slots, cost_class}`;
`ToolRegistry.execute` never raises (handler exceptions → `ERROR` result).

| Tool | Runner | Validator | Repair | Approval | Slots |
|---|---|---|---|---|---|
| `body.capture` | `run_video` | `qc_video` | — | — | (1,2,3) |
| `photo.ingest` | `run_photo` | `qc_photo` | `apply_sim` | — | (4) |
| `pattern.draft` | pattern-first `build()` | document non-empty | — | — | — |
| `garment.fit` | `run_fit` | `qc_fit` | `apply_sim` | — | (3) |
| `video.bake` | `run_walk_bake_guarded` | `qc_walk_bake` | `apply_sim` | **yes** | (5) |
| `video.render` | `run_walk_render_guarded` | `qc_walk_render` | `apply_render_repair` | **yes** | (6,7) |
| `blender.render` | `run_walk(…, walk_render)` | `qc_walk_render` | `apply_render_repair` | **yes** | (6,7) |

### 5.4 Legacy per-attempt pipeline (validation helper semantics)

1. Stage runs in a worker subprocess under the **slot gate** (VRAM ceiling
   8192 MB; LLM unloaded first — `keep_alive=0` hand-off).
2. **Deterministic QC** passes/fails with faults + repairable?
3. **Edna stage validation only on QC pass**: deterministic enterprise checks
   + Edna verdict (`validated/concerns/rejected`) may *hold* a pass
   (`passed=False, repairable=False` → needs-review); on QC fail the validator
   is skipped (`edna.verdict=skipped`). Every attempt appends
   `edna_validation_log.jsonl` + a canonical `AttemptEvent`; `unavailable`
   never blocks. Gate: `FITME_STAGE_VALIDATION`.
4. **Advisor only when repairable**: exactly one of Edna → Ollama → Rules
   (`llm.pick()`), answers bounded by `decide()`/`clamp_fix()` allowlists
   (cloth_substeps 4–40, collision_margin 0.001–0.02, distance_scale 0.6–1.5,
   exposure_ev −2..2, frame_span, samples 1–64). A model may never turn
   failing QC into a pass.
5. Retry with clamped fix (≤2) or escalate to `NEEDS_REVIEW` with evidence.

Fashion publish gate (`fashion_designer.py`) decides publish/hold (409-held)
deterministically; Edna advice advisory-only (`FITME_EDNA_ADVISORY=1`).

### 5.5 Slots, leases, memory

- **Slots 0–7** (`slots.py`): 0 orchestrator LLM, 1 pose QC, 2 segmentation,
  3 body fit, 4 photo build, 5 walk bake, 6 walk render, 7 video assembly.
  One GPU stage at a time; `SlotLease`/`LeaseHandle` over in-process gate or
  file backend (`FITME_SLOT_BACKEND=file` + `FITME_SLOT_LEASE_DIR`) for split.
- **Episodic memory** (`agent/memory.py`): `record()` stores tool/outcome/
  garment/faults/metrics/context plus a deterministic 128-dim hashed
  embedding (`hash128-v1`: word + char 3–5-gram + numeric features, md5,
  L2-normalised). `retrieve()` blends token score (0.45) + dense cosine
  (0.55), reporting `score_token`/`score_dense`/`score`. `PgVectorEpisodicMemory`
  (SQL `<=>` on `episodes_vec`) behind `FITME_MEMORY_STORE=pgvector` +
  `SUPABASE_DB_URL`, loud SQLite fallback (`episodic_memory_for_env`).

## 6. Edna subsystem (`fitme/edna/`)

- **`EdnaService`** six MCP-shaped tools: `ask_edna` (persona + retrieved
  context → shared Ollama gateway), `search_corpus` (embed → pgvector,
  cross-language widening, `word_similarity` trigram fallback),
  `analyze_image` (VLM+OCR+CLIP grounding), `ingestion_status` (unified
  registry), `edna_health` (capability booleans, never secrets),
  `ingest_drive_pending` (not vendored — honest unavailable + routing
  guidance; offline loaders stay in the Edna repo).
- **RAG core** (`rag_agent.py`): BGE-M3 lazy embeddings (`edna-embed` extra;
  absent → keyword path, reported), bounded connect (`connect_timeout=5`),
  en/te detection. Fallback chain Edna → Ollama → Rules everywhere.
- **Registry** (`registry.py`): unified connection by default
  (`set_default_connection` at boot), sha256 one-time migration from a legacy
  file, explicit `db_path`/`EDNA_REGISTRY_DB` = host-ingestion file mode;
  `close()` never closes caller-owned connections; Supabase mirror retained.
- **Avatar server** (`avatar_server.py`): WS v1 protocol — in:
  `hello{token,lastSeq}`, `userText`, `userImage{image,text}`,
  `userSpeechStart/End`, `cancel`, `playback`, `clearData`; out: `session`,
  `conversation{state}`, `transcript`, `speech` (sentence segments + timings),
  `replyEnd`, `emotion/gesture/posture`, `error`. Generation-counter
  cancellation; Edge TTS per sentence (`EDNA_TTS=off` → captions-only);
  standalone audio :8766 or embedded `/audio/`.
- **MCP serving** (`edna/server.py`): streamable HTTP, Bearer
  `EDNA_MCP_TOKEN`, lazy `mcp` import so the light API stays importable.
- **Visuals** (`visuals.py`): VLM describe (visible-only + uncertainty),
  OCR, CLIP neighbours with scores; each step degrades independently.

## 7. Events (`contracts/events.py`, `server/eventbus.py`, `eventbridge.py`)

Canonical envelope (`schema_version "1.0"`: id/ts/type/source/session_id/
job_id/stage/payload) with adapters from avatar-WS (`conversation.*`),
job rows (`pipeline.job`/`pipeline.stage`), attempts (`pipeline.attempt`).
`EventBus`: thread-safe pub/sub, bounded history (replay on connect),
drop-oldest per-subscriber queues (slow clients never block publishers);
publishing can never fail a producer. `JobsDbBridge` (split topology) polls
`job_events` by `seq` cursor from current max (no replay storm) and
re-publishes with stage parsed from sink details. Client:
`avatar-ui/src/core/unifiedStream.ts` — singleton store
(`ensureUnifiedStream`), 200-ring, `?token=` when configured; Dock notices +
Workspace live ticker share the one connection.

## 8. Operation flows (complete)

**F1 — Typed-size avatar (FR-01).** UI/CLI sizes → `POST /api/avatars` or
`fitme-avatar` → body solve (CPU; exit 0/3/2/1) → `avatars/<id>/` artifacts
+ `avatars` row → Output 1 viewers.

**F2 — Video avatar, Workflow A (FR-02).** Upload 360° video → capture QC
(blur/dark/framing guidance; reject = stop, no retry) → pose/segmentation →
silhouette body fit (slots 1–3, `body.capture`) → QC → avatar registered →
Output 1.

**F3 — Catalogue garment build (FR-03).** `fitme.library <id>|--wave` →
pattern→mesh→drape on mannequin (slot 4) → checks (clipping/details) →
`gallery/<outfit-id>/` (`outfit.json`, thumbnail, `pattern.svg`) +
`library.json` index; unchanged builds skipped; faults → review (exit 3).

**F4 — Fit + walk, Workflow C (FR-05/06).** Avatar+outfit (+mode/ease) →
`garment.fit` (slot 3; `auto_size_tier` per-piece or `custom_tailored` cut on
wearer) → fit QC + fashion gate (409-held possible) → Output 2 GLB →
[HITL gate] `video.bake` (slot 5, cloth cache) → [HITL gate]
`video.render` (slots 6–7, stitch) → Output 3 MP4. Fit fail blocks the walk;
torn results remap to `needs_review` downstream.

**F5 — Photo garment, Workflow B (FR-04).** Front (+opt. back) photo upload →
`photo.ingest` (slot 4): classify/texture/validate → clipping repaired via
`apply_sim` (margin/substeps) ≤2 → gallery asset (Output 4), idempotent by
`photo_id`.

**F6 — Agent run with HITL (FR-07/09).** `POST /api/agent/run` (compat,
pre-approved) or `POST /v1/agent/runs` (gated; `FITME_V1_AGENT=1`) →
checkpoint persisted → per-stage attempt pipeline (§5.4) with slot leases →
gated stages pause (`awaiting_hitl`, event published) → decision resumes →
terminal episode committed (passed/escalated/rejected/cancelled) → report in
legacy shape + job SSE + `/v1` stream + `/page` projection.

**F7 — Edna Q&A (FR-08).** Text/voice/image in Dock or `POST /api/edna/ask` →
detect lang → embed+retrieve (widening, trigram fallback when embeddings
absent) → persona prompt → shared Ollama gateway (circuit breaker 3→30 s) →
grounded reply; voice adds per-sentence Edge TTS + word timings; image path
runs VLM/OCR/CLIP evidence first (§6). Corpus/LLM down → honest 503/fallback.

**F8 — MCP/external agents (FR-12).** External client → `/mcp` (gateway-proxied to loopback :8766) (Bearer) →
same `EdnaService` tools in-process; remote adapter (`--remote`) is opt-in
only, never a silent fallback.

**F9 — Split-topology job (deployment).** Web → API (`--no-queue`) submits →
`jobs.db` row → jobs runner executes (slot file leases) → `job_events`
appended → API bridge tails seq → `/v1/events` complete; per-job SSE reads
the same rows. Merged topology skips the bridge (in-process publishes).

**F10 — Offline avatar demo.** `config.backend=hardcoded` → canned replies,
no server (dev/tests); production config is websocket via merged serving.

### F11 — Single-gateway proxies (WS + MCP on one port)

Browser surfaces collapse onto the API port: `GET /v1/ws/avatar` (WebSocket
upgrade) is relayed byte-for-byte to the loopback avatar server
(`127.0.0.1:$EDNA_AVATAR_PORT`, path `/avatar`); `/mcp/*` is forwarded to
the loopback MCP server (`127.0.0.1:$FITME_EDNA_MCP_PORT`, its Bearer check
still applies end-to-end). Both intercepts run in the API handler before
any body read (`_ws_proxy`/`_mcp_proxy` in `api.py`). `/v1/*` aliases
(`_V1_ALIASES`) rewrite to the legacy `/api/*` handlers after the gateway
token gate; `/api/*` keeps working as a compat alias. Compose publishes
only `${FITME_PORT:-18080}:8080`.

### F12 — Local-first RAG (embedded corpus)

`fitme.edna.rag_agent.rag_store()` selects `local` (default, embedded
SQLite `LocalCorpusStore` at `EDNA_LOCAL_CORPUS_DB`, default
`/data/edna/corpus.db` in Docker) or `supabase` (pgvector scale-out;
auto when `SUPABASE_DB_URL` set, force with `FITME_RAG_STORE`). Local
retrieval blends token overlap (0.45) with dense cosine over `hash128-v1`
embeddings (0.55) with the same cross-language widening policy; empty
store raises `EdnaBackendUnavailable` naming the ingest tool
(`server/tools/ingest_corpus.py <corpus-dir>`). `EdnaService.configured()`
reflects either store. Hermetic extras: Ollama compose profile pins
`Q4_K_M` + bounded context; `EDNA_TTS=piper` uses local Piper voices
(`EDNA_PIPER_VOICE_EN/TE`) instead of internet Edge TTS.

### F13 — VRAM lease + quality record per attempt

`SlotGate.hold()` first acquires from `GpuLeaseManager`
(`fitme/agent/slots.py`): for GPU slots it evicts the LLM (`keep_alive=0`)
via the injected callback, then polls free VRAM (`nvidia-smi
memory.free`) until the slot estimate (`SLOT_ESTIMATES_MB`) fits or
`FITME_VRAM_WAIT_S` expires — recording `free_before/after`, `waited_s`
and an honest `warning` on the lease; budget is 7,400 MB usable
(`FITME_VRAM_BUDGET_MB`). LLM calls cap `num_ctx`
(`FITME_LLM_NUM_CTX`, default 4096). Every graph/legacy attempt appends a
`QualityRecord` (`contracts/quality.py`, schema 1.0) to its attempt
record: QC/stage/fault/evidence checks, peak VRAM from the lease entry,
wall-clock seconds, retry count, and `final`/`preview` profile — at
≥90% of budget the next repair is downshifted (`samples` capped at 8,
inside the existing clamp allowlist). Legacy engine also appends one
JSON line per attempt to the job folder's `quality.jsonl`; both engines'
metrics flow into episodic memory via `_commit_memory`.

## 9. Workers (`fitme/worker.py`, `fitme/blender/`)

One JSON job spec (template + identifiers/geometry/fit/sim/render/outputs
sections) → validate → headless Blender template → `telemetry.json` +
`manifest.json` (outputs with size+sha256). Templates: `avatar_build`,
`garment_validate`, `photo_garment`, `outfit_fit`, `walk_bake`,
`walk_render`, `studio_render`. Exit codes: 0 pass / 3 needs-human /
2 refused / 1 broke. Engine resolution by probe: EEVEE (`FITME_EEVEE=1` and
probe-ok) → Cycles-OptiX → Cycles-CPU; choice recorded in telemetry.

Media packages: `video` (frames, YOLO/MediaPipe pose, segmentation, fit, QC —
degrades to classical QC without weights), `photo` (classify/texture/validate),
`body` (solve/measure/pose/gait/sizes), `garment` (spec→pattern2d→mesh→drape
→finish), `pipeline_docs` (stage 1–12 documents; stages 7–8 `NOT RECORDED`).

## 10. Configuration (grouped; full annotated list in `.env.example`)

| Group | Variables (defaults) |
|---|---|
| Gateway/engine | `FITME_AGENT_ENGINE=graph` · `FITME_V1_AGENT=0` · `FITME_GATEWAY_TOKEN` (unset) · `FITME_EVENT_BRIDGE` (auto) · `FITME_MEMORY_STORE=sqlite` |
| Edna core | `SUPABASE_DB_URL` · `FITME_EDNA_ENABLED=0` · `FITME_EDNA_ADVISORY` · `FITME_STAGE_VALIDATION=1` · `EDNA_RAG_K=6` |
| LLM | `FITME_LLM_URL`/`OLLAMA_HOST` · `FITME_LLM_MODEL`/`OLLAMA_MODEL` · `FITME_LLM_CIRCUIT_*` |
| MCP/avatar | `FITME_EDNA_SERVE_MCP=0` · `FITME_EDNA_MCP_PORT=8766` · `EDNA_MCP_TOKEN` · `FITME_AVATAR=0` · `FITME_AVATAR_UI` · `EDNA_AVATAR_PORT=8765` · `EDNA_TTS=edge` · `EDNA_VISION_MODEL=llava` |
| Server/slots/weights | `FITME_PORT/API_PORT/WEB_PORT` · `EDNA_UI_ORIGINS` · `FITME_STATIC_ORIGIN` · `FITME_API_ORIGIN` · `FITME_SLOT_BACKEND`/`FITME_SLOT_LEASE_DIR` · `FITME_EEVEE/CYCLES`, `FITME_YOLO_POSE_WEIGHTS`, `FITME_SAM_WEIGHTS` |
| Registry | `EDNA_REGISTRY_DB`/`FITME_EDNA_REGISTRY_DB` = legacy host-ingestion file mode only; default unified `app.db` |

## 11. Failure behaviour & verification

Optional-dependency failures are *states*, not crashes: corpus down → Rules
with `configured:false`; validator unreachable → `unavailable` record,
deterministic verdict stands; embeddings absent → keyword retrieval reported
in `edna_health`; TTS down → captions-only; weights absent → classical QC;
stage faults → ≤2 clamped repairs → escalate `NEEDS_REVIEW` (nothing loops).

Verification mapping: `tests/test_unified_gateway.py` (envelope/bus/graph/
HITL/auth/bridge), `test_memory_dense.py` (hybrid retrieval, pgvector
contract), `test_registry_unified.py`, `test_contracts_*`, `test_db_split.py`,
`test_avatar_merge.py`, `test_pattern_lab_boundary.py`, `test_api_light.py`;
avatar-ui vitest (unified-stream, workspace, routing). Six `test_agent.py`
failures pre-exist in GPU-less environments (missing `bpy` probe) — verified
identical on pristine code; host GPU verification is a runbook checklist item.

## 12. Engineering-standards implementation notes (2026-12-30)

- **Bundle isolation enforced at build**: `avatar-ui/tools/check-chunks.mjs`
  runs last in `npm run build` and fails if a `Workspace-*`/`StudioView-*`
  chunk contains Three.js markers or exceeds 100 KB (the real three
  payload is ~600 KB+). `Stage3D` remains the only WebGL chunk.
- **Upload discipline**: the SPA downscales picked images to ≤2048 px on
  the long edge before upload (`prepareUpload`, best-effort canvas pass);
  the server stores uploads content-addressed by SHA-256
  (`<sha[:16]>-name`, `deduped:true` on identical re-upload).
- **Static caching**: Vite-hashed `/avatar/assets/*` serve
  `immutable, max-age=31536000`; `index.html`/`sw.js`/`config.json`
  `no-cache`; stable GLB tiers rely on the service-worker precache.
- **Numerics**: no training loops exist in-tree (heavy models are
  inference-only, fp32, `no_grad` — e.g. `fitme.body.model`). The policy
  for any future training code lives in `server/tools/gpu_smoke.py`:
  fp32 geometric reductions, eps-safe norms, sqrt LR scaling
  (`scaled_lr`), step-based schedulers, bf16 autocast **without**
  GradScaler on Ada, `zero_grad(set_to_none=True)`. `gpu_smoke.py`
  emits `{schema_version,status,device,final_loss,grad_norm,
  peak_vram_mb,duration_ms}` and exits 0/1/2 (pass/fail/skipped).
- **Observability**: opt-in access logging (`FITME_ACCESS_LOG=1`) always
  redacts `?token=`/`access_token`/`api_key` params
  (`contracts.events.redact_token_params`, stdlib-mirrored in
  `static.py`). Quality records carry `run_id` + `duration_ms` beside
  `peak_vram_mb`/`retries`/`wall_s`.
- **Deployment**: base images pinned by version+digest
  (`python:3.11.13-slim-bookworm@sha256:86adf8…`,
  `ollama/ollama:0.40.11@sha256:dea72d…`, `node:22-alpine` builder);
  `Dockerfile.server`/`Dockerfile.web` are multi-stage (node builds the
  SPA in-image; compose needs no UI bind mounts). Healthchecks:
  `/api/health` probe on `fitme`/`fitme-api`, `/avatar/` on `fitme-web`
  (which `depends_on: fitme-api: service_healthy`), `ollama ps` on the
  LLM profile. All durable state stays on `/data` (scale-to-zero ready:
  CPU control plane + burst GPU jobs).
