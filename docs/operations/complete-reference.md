# FitMe + Edna — Complete System Reference

One backend deployment (the `fitme` process) serving two UIs: the FitMe
fitting app and the Edna avatar. This document inventories **every
operation, both UIs, and the full backend** as built at HEAD
(`dfd5225` and later). Code is the source of truth; file paths are given
for each subsystem so anything here can be traced.

Companion docs: `docs/architecture/unified-architecture.md` (event gateway, graph
engine, memory, auth), `README.md` (quick start), `docs/operations/runbook.md`
(operations).

---

## 1. Topology at a glance

```
┌────────────────────────────── one backend deployment ──────────────────────────────┐
│                                                                                     │
│  fitme process (Dockerfile.server, monolith default)                                │
│  ├─ HTTP API ............ :18080  (fitme UI /, API /api/*, Edna contract, static)  │
│  ├─ Job queue ........... FIFO queue + worker subprocesses (Blender/CUDA isolation)│
│  ├─ /v1 gateway ......... GET /v1/events (canonical SSE) · /v1/agent/runs*         │
│  ├─ Agent engine ........ GraphOrchestrator A/B/C (typed tools, bounded repair,    │
│  │                         HITL checkpoints; legacy engine via FITME_AGENT_ENGINE) │
│  ├─ Edna in-process ..... EdnaService: RAG corpus, 6 tool contracts, visuals       │
│  ├─ Avatar WS server .... :8765 (FITME_AVATAR=1) Edna persona conversation         │
│  └─ MCP serving ......... :8766/mcp (FITME_EDNA_SERVE_MCP=1, optional)             │
│                                                                                     │
│  External (host-side): Ollama :11434 · Supabase Postgres (local :54322 / cloud)     │
└─────────────────────────────────────────────────────────────────────────────────────┘
        ▲ HTTP/WS                          ▲ HTTP                ▲ subprocess jobs
┌───────────────┐                  ┌───────────────┐     ┌──────────────────────────┐
│ FitMe UI      │                  │ Edna Avatar UI│     │ fitme.video / .photo /   │
│ avatar-ui/SPA │                  │ avatar-ui/    │     │ .body / .worker (1 job   │
│ shell routes  │                  │ /avatar/      │     │ each, exit-code protocol)│
└───────────────┘                  └───────────────┘     └──────────────────────────┘
```

Design invariants (kept through every refactor):

- **Fallback chain Edna → Ollama → Rules** for advice; deterministic
  judges (QC, fashion gate, clamps) bound every LLM decision.
- **Subprocess workers** for OS/CUDA isolation — GPU work never shares
  a process with the API/agent.
- **The LLM never sits on the GPU during GPU work**: `keep_alive=0` on
  every shared-gateway call + explicit `unload()` hand-off + slot gate.
- **Availability is optional everywhere**: Edna down → Ollama → Rules;
  validator down → deterministic verdict stands (recorded `unavailable`).
- **One event spine**: pipeline/conversation/HITL flow as canonical `/v1`
  envelopes (`fitme.contracts.events`); in split topology the API tails
  `jobs.db` onto the bus (event bridge) so `/v1/events` stays complete.

## 2. Repository map

| Path | What it is |
|---|---|
| `server/fitme/server/` | HTTP API, job queue, storage, diagnostics, static serving |
| `server/fitme/agent/` | Agentic orchestration (machine, advisors, QC, stage validation, fashion gate, contracts, LLM gateway) |
| `server/fitme/edna/` | Edna brain in-process: RAG service, MCP server, visuals pipeline, avatar WS server, structured logging |
| `server/fitme/{video,photo,body,garment,pattern_first,blender}/` | Media/garment pipeline workers and domain logic (subprocess-isolated) |
| `server/fitme/pipeline_docs/` | Enterprise pipeline documents/projections (stages 1–12) |
| `avatar-ui/` + `android/` | The single SPA shell (Core/Studio/Edna) at `/avatar/`; top-level `android/` WebView wrapper over the same build. The legacy `client/` tree retired 2026-12-30 (deep links redirect into the shell) |
| `avatar-ui/` | Edna avatar UI source (React/Vite/TS) — in-repo source of truth since §10 |
| `docker-compose.yml`, `Dockerfile.*` (6) | Deployment (monolith default; split profiles) |
| `docs/` | This reference + `unified-architecture.md`, install/runbook, measurements, pattern-lab boundary, quality gates and reference audits |

## 3. Backend processes & entrypoints

| Process | Entrypoint | Role |
|---|---|---|
| fitme server (monolith) | `python -m fitme.server` (`server/__main__.py`) | HTTP API + FIFO job queue + agent engine (graph default); optional in-process MCP (`FITME_EDNA_SERVE_MCP=1`) and avatar WS (`FITME_AVATAR=1`) threads; jobs.db event bridge auto-on in split `--no-queue` mode |
| Jobs-only runner | `python -m fitme.server --jobs-only` | Split topology: queue consumer only |
| Static web server | `python -m fitme.server.static` | Slim `Dockerfile.web`: serves static trees, proxies `/api/*` to `FITME_API_ORIGIN` |
| Headless worker | `python -m fitme.worker job.json` | One Blender job in → `telemetry.json` out; exit codes 0 pass / 1 broke / 2 refused / 3 needs-human; `--check`, `--probe` |
| Video intake | `python -m fitme.video` | Video → avatar body pipeline (pose, segmentation, fit) |
| Photo intake | `python -m fitme.photo` | Front photo → garment asset (classify, texture, validate) |
| Body service | `python -m fitme.body.service` | Body solve from measurements (torch/anny/warp, CPU) |
| Garment service | `fitme.garment.service` | Pattern→mesh garment build (pattern_first lab + drape/finish) |
| Avatar CLI | `fitme-avatar` (console script) / `fitme.avatar:main` | Avatar build tooling |
| Agent CLI | `python -m fitme.agent.edna [--check|--agent|--call TOOL JSON] [--remote --url …]` | Edna connector checks/chat; in-process default, `--remote` = external MCP adapter |
| Edna MCP serving | `fitme.edna.server` (in-process thread or standalone) | Streamable-HTTP MCP, Bearer via `EDNA_MCP_TOKEN`; port `FITME_EDNA_MCP_PORT` (8766) |
| Avatar server (standalone) | `python -m fitme.edna.avatar_server` | Dev parity mode: WS :8765 + audio :8766 (embedded mode needs no audio port) |
| Split images | `Dockerfile.api/.jobs/.body/.web/.video/.worker` | Compose profiles `api/jobs/body/web/video` (+`worker` image) for the split topology |

## 4. HTTP API reference (`server/fitme/server/api.py`, `static.py`)

All JSON; `X-Request-ID` echoed; CORS via `EDNA_UI_ORIGINS` (empty = allow-all).
Trust posture: trusted network only on `/api/*`; `/v1/*` additionally honours
`FITME_GATEWAY_TOKEN` (Bearer / `X-FitMe-Token` / `?token=` — 401 otherwise;
unset = open). MCP serving keeps its own Bearer.

**Health & meta**
| Route | Purpose |
|---|---|
| `GET /healthz` (`/api/health`) | Liveness: `{ok, app, schema, queued, running}` |
| `GET /readyz` (`/api/ready`) | Readiness incl. `edna: {mode, available, configured}` (booleans only — never secrets) |
| `GET /api/runtime` | Runtime probe (GPU, Blender, engines, weights, deps) |
| `GET /api/palette` | Colour palette data for the UIs |

**Jobs, avatars, walks, outputs**
| Route | Purpose |
|---|---|
| `POST /api/uploads` | Upload a photo/video (larger body limit); returns saved reference used by runs |
| `POST /api/jobs` | Submit a queue job (avatar build / fit / walk / agent kinds) |
| `GET /api/jobs/{id}` | Job record + status |
| `GET /api/jobs/{id}/events` | SSE live event stream for the job |
| `GET /api/jobs/{id}/artifacts/{file}` | Job artifacts (`fashion_check.json`, thumbnails, GLB/video outputs…) |
| `DELETE /api/jobs/{id}` (+ avatars/gallery/outputs entries) | Remove records/artifacts |
| `GET /api/avatars`, `GET/DELETE /api/avatars/{id}` | Avatar catalogue + detail |
| `GET /api/avatars/{id}/artifacts/{filename}` | Avatar files (`body.npz`, …) |
| `GET /api/walks`, `GET /api/stages`, `GET /api/outputs` | Walks / stage info / outputs listings |
| `GET /api/gallery`, `POST /api/gallery/cache/reset` | Gallery catalogue; cache reset |

**Agent & upgrade**
| Route | Purpose |
|---|---|
| `POST /api/agent/run` → 202 `{job_id}` | Start an autonomous agent run (workflows A/B/C, §5) |
| `GET /v1/events` | Canonical SSE stream: replay + live (`?types=pipeline.*&job_id=&session_id=`); token via header or `?token=` |
| `POST /v1/agent/runs`, `GET /v1/agent/runs/{id}`, `POST …/decision` | Graph runs + persisted HITL resume (503 unless `FITME_V1_AGENT=1`) |
| `POST /api/upgrade/avatar-job`, `POST /api/upgrade/fit-job` | Standalone upgrade-prototype job submissions |
| `GET /api/upgrade/walk-styles` | Available walk styles |
| `GET /api/upgrade/diagnostics` | Diagnostics bundle (job/agent/Edna state) |

**Edna contract endpoints (the shared voice/backend API)**
| Route | Purpose |
|---|---|
| `POST /api/edna/ask` `{question, lang?}` | Full RAG answer (`ask_edna`): persona reply + sources + retrieved chunks. 400 bad input, 503 unavailable |
| `POST /api/edna/search` `{query, top_k?, lang?}` | Retrieval only (`search_corpus`), no LLM call |

**Pages & static** (`static.py` route table)
| Route | Purpose |
|---|---|
| `GET /` | 302 → `/app` |
| `GET /app`, `/app/{file}` | FitMe thin client (whitelisted files only) |
| `GET /brain` | "Brain Cells" experiment page |
| `GET /upgrade`, `/upgrade/assets/{f}`, `/upgrade/models.json`, `/upgrade/assets-obj/{f}.obj` | Upgrade prototype bundle + models |
| `GET /page?embed=` | Gallery + enterprise pipeline projection (stages 1–12, Edna validation per stage) |
| `GET /avatar/`, `/avatar/{file}` | Edna avatar UI dist (`FITME_AVATAR_UI`) |
| `GET /avatar/config.json` | **Dynamic**: `{backend:"websocket", url:"ws://<host>:<EDNA_AVATAR_PORT>/avatar", …}` |
| `GET /audio/{file}.mp3` | Avatar reply audio (when `FITME_AVATAR=1`) |
| `FITME_STATIC_ORIGIN` set | Static GETs 302 to that origin instead (CDN mode) |
| Standalone web server | Same static trees; `/api/*`+`/page` proxied to `FITME_API_ORIGIN` |

## 5. Agent orchestration (`server/fitme/agent/`)

**Entry:** `POST /api/agent/run` → `machine.serve()` runs the
**GraphOrchestrator by default** on worker threads (slot-leased tool execution,
≤3 attempts per stage = initial + ≤2 bounded repairs, HITL checkpoints +
episodic-memory commits persisted on the jobs tier, cancelled as a terminal
state). `FITME_AGENT_ENGINE=machine` restores the legacy `Orchestrator.run`
path verbatim (rollback); `/api/agent/run` stays the compatibility surface —
submission counts as HITL approval for the gated walk stages. Direct HITL
surface: `/v1/agent/runs*` (§4).

**Workflow routing** (`machine.route`): explicit `workflow` wins;
else video-without-front/outfit → **A**, front/photo → **B**, else **C**.

| Workflow | Stages (slot gate) | Input → output |
|---|---|---|
| A | `video_to_avatar` (slots 1,2,3) | walking video → avatar (`body.npz`, measurements) |
| B | `photo_to_asset` (slot 4) | front garment photo → reusable garment asset (+sim params) |
| C | `fit_outfit` (3) → `walk_bake` (5, guarded) → `walk_render` (6,7, guarded) | existing avatar + outfit → fitted GLB → cloth bake cache → runway walk video |

Template strings in requests (e.g. `agent_C`) map to these jobs.

**Per-attempt pipeline** (`machine.py`):
1. Stage runs in a **worker subprocess** under the **slot gate**
   (VRAM budget 8192 MB; LLM unloaded first — `keep_alive=0` hand-off).
2. **Deterministic QC** (`qc.py` + per-stage checks) — passes/fails, faults, repairable?
3. **Edna stage validation only on QC pass** (`stage_validation.py`, P0):
   deterministic enterprise checks + Edna fashion-designer verdict
   (`validated/concerns/rejected`) may *hold* a pass
   (`passed=False, repairable=False` → needs_review). On QC fail the
   validator is **skipped** (record `edna.verdict=skipped`) — one
   RAG+LLM round-trip per failed attempt, not two. Every attempt
   appends to `edna_validation_log.jsonl` (+ canonical `AttemptEvent`
   in structured logs); `unavailable` never blocks.
4. **Advisor** (only when repairable): exactly one of Edna → Ollama →
   Rules (`llm.pick()`), answers bounded by `decide()`/`clamp_fix()`
   allowlists (cloth_substeps 4–40, collision_margin 0.001–0.02,
   distance_scale 0.6–1.5, exposure_ev −2..2, frame_span, samples 1–64).
   A model may never turn failing QC into a pass (that escalates).
5. Retry with clamped fix (≤2) or escalate.

Graph parity plumbing (serve flip): custom `Workflow` stage runners bind as
typed tools (host monkeypatch seams preserved via `machine.run_*`); the legacy
`Orchestrator` is reused as the Edna validation helper; outcomes aggregate
into the identical legacy report shape (gallery registration and
torn→`needs_review` applied downstream in `serve()`).

**Fashion publish gate** (`fashion_designer.py`): deterministic lab
checks (pattern `validate()` composition — grain/notch/allowance/
cut_qty, measurement accuracy, pose, grader) decide publish/hold
(409-held when unpublished); Edna advice is advisory-only when
`FITME_EDNA_ADVISORY=1`; report carries shared `gate_verdict`
(`validated`/`concerns`) incl. cache-hit backfill.

**Stage→enterprise mapping** (`STAGE_PIPELINE_MAP`): video_to_avatar→1;
photo_to_asset→2,3,4,5; fit_outfit→6,9,10,11; walk_bake→6,12;
walk_render→10,12. Stages 7–8 report `NOT RECORDED` (no autonomous
producer yet). Surfaced at `/page` via `pipeline_docs`.

**Shared contracts** (`contracts.py`): `AdvisorDecision`, `StageVerdict`
(pydantic; Ollama `format=` on direct calls, validated text parsing on
Edna paths), one `extract_json_obj`, one clamp layer, `GateVerdict`
vocabulary, `AttemptEvent` (ts/request_id/job_id/stage/attempt/
qc_passed/verdict pass|fail|held/edna_verdict/latency/faults).

**One Ollama gateway** (`llm_client.py`): single resolver
(`FITME_LLM_URL`/`OLLAMA_HOST`, `FITME_LLM_MODEL`/`OLLAMA_MODEL`),
single transport, `keep_alive=0` everywhere, process-wide circuit
breaker (3 failures → 30 s open → half-open probe; tunes via
`FITME_LLM_CIRCUIT_*`), structured JSON + telemetry. `pick()` and
`EdnaAdvisor.available()` consult it — Ollama-down fails to Rules in ms.

## 6. Edna subsystem (`server/fitme/edna/`)

**`EdnaService` — six tool contracts** (`service.py`; same names/shapes
as Edna's MCP tools, also served over MCP):

| Tool | Operation | Notes |
|---|---|---|
| `ask_edna` | Full RAG answer {answer, lang, sources, retrieved} | Persona system prompt (verbatim from Edna) + retrieved context → Ollama via shared gateway |
| `search_corpus` | Retrieval only {results[]} | Embed + pgvector, cross-language widening, trigram/word-similarity fallback |
| `analyze_image` | Image → grounded answer | VLM describe + OCR + CLIP neighbours + corpus (§7 visuals) |
| `ingestion_status` | Registry counts + failed files | Unified catalog DB (`app.db`); a legacy `registry.sqlite3` is migrated once by sha256 — file mode only via explicit `EDNA_REGISTRY_DB` (host ingestion) |
| `edna_health` | Capability booleans (no secrets) | `supabase_configured`, embeddings, token_required… |
| `ingest_drive_pending` | — | **Not vendored**: raises `EdnaBackendUnavailable` with routing guidance (offline CLI stays in Edna repo); use remote adapter |

**RAG core** (`rag_agent.py`): BGE-M3 lazy embeddings (`edna-embed`
extra; absent → keyword path, honestly reported), pgvector +
`word_similarity` trigram fallback (fixed §8 addendum: classic `%`
Jaccard never matched short-vs-long), language detect en/te,
connect bounded `connect_timeout=5` with credential-free errors.

**Transports** (`agent/edna.py`, `agent/edna_remote.py`):
`EdnaConnector` is in-process only (own loop thread, heartbeat ping
30 s up / 5 s retry down, cached health); remote MCP machinery is the
optional `RemoteEdnaConnector` (CLI `--remote`, requires explicit URL —
exit 2 without one, never silent fallback). MCP *serving*
(`edna/server.py`, `FITME_EDNA_SERVE_MCP=1`) mirrors Edna's standalone
service incl. Bearer auth.

**Avatar backend** (`avatar_server.py`, merged topology): WebSocket v1 protocol —
in: `hello/token, userText, userImage{image,text}, userSpeechStart,
userSpeechEnd, cancel, clearData, playback`; out: `session,
conversation{state}, transcript, speech{segments+timings}, replyEnd,
error`. Generation-counter cancellation; sentence TTS via Edge
(`EDNA_TTS=off` → captions-only); standalone audio server :8766 or
main-handler `/audio/` when embedded. Brain = in-process EdnaService.

## 7. Media pipelines (worker subprocesses)

| Package | Operation |
|---|---|
| `fitme.video` | Video intake: frames, pose (YOLO/MediaPipe), segmentation, avatar fit, QC |
| `fitme.photo` | Photo intake: classify garment, extract texture, validate |
| `fitme.body` | Body model: solve/measure/pose/gait/sizes from video or photo |
| `fitme.pattern_first` | 2D pattern lab: shirt/drafting, registry, `validate()` enterprise checks, export |
| `fitme.garment` | Garment build: spec/catalogue/fabrics → pattern2d → mesh → drape → finish/trims |
| `fitme.blender` | Blender templates: cloth sim (`cloth_substeps`, collision margin), fitting, dress, studio/walk render, Eevee probe |
| `fitme.worker` | Generic headless Blender job runner (schema-validated JSON job → telemetry + exit code) |
| `fitme.pipeline_docs` | Enterprise documents per stage 1–12 (pattern docs, BOMs, evidence records, projections for `/page`) |

## 8. FitMe UI — single shell (`avatar-ui/`, served at `/avatar/`)

| Surface | Operation |
|---|---|
| AppShell nav rail: FitMe Core (`Workspace`, lazy) | Library / Avatar Builder / Fitting over `/v1/*` (gallery, avatars, uploads, agent runs) with the shared live ticker |
| FitMe Studio (`StudioView`, lazy) | Pipeline (health/jobs/live tail), Brain (canvas port of the retired `brain.html`), Upgrade (prebuilt bundle embedded from `/upgrade/`), Page (`/page?embed=1` gallery document) |
| Legacy deep links | `/app` → Core, `/brain` → Studio/Brain, `/upgrade` → Studio/Upgrade, `/page` → Studio/Page (302s in `static.py`/`api.py`) |
| Edna Dock/Watch | 3D avatar stage + conversation (see §9); Three.js only in the lazy `Stage3D` chunk |
| `android/` | One-Activity WebView wrapper over the same SPA build (host/LAN server URL baked in; PWA/Capacitor successor planned) |

## 9. Edna Avatar UI (`avatar-ui/`, served at `/avatar/`)

React + Vite + TypeScript; 3D stage (Three.js GLB rigs `jinx-{low,medium,full}.glb`,
face sprites), lip-sync, gestures/postures/motion library, PWA service worker.

| Capability | How |
|---|---|
| Text conversation | Dock input → `userText` → WS backend (§6) → captioned/voiced reply segments |
| Voice conversation | Microphone (`platform/Microphone`, WebSpeech STT) → `userText`; Edge-TTS or browser TTS playback; barge-in via `cancel` |
| Image conversation | Attach image (+question) → `userImage` → visuals pipeline answer (OCR/CLIP/VLM evidence + grounding) |
| Settings | `SettingsDialog`: assistant name, voice/TTS, motion, quality (low/med/full GLB), privacy/clear-data (`clearData`) |
| PLM workspace | `?view=library|builder|fitting|pipeline` lazy routes (zero Three.js in that chunk): gallery search, avatar builder + upload, fitting submit, pipeline/jobs — over same-origin `/api` + the shared `/v1` stream |
| Pipeline notices | Dock subscribes to `/v1/events` (`config.unifiedStream`) → notices on terminal pipeline transitions and `render.ready` |
| Rotation | Click-drag only on the 3D stage (hold the button; hover never rotates) |
| Backends | `websocket` (this backend via `config.json`) or `hardcoded` offline canned replies (dev/demo, no server) |
| Dev panel | `VITE_DEV_PANEL=1` build flag: protocol/state inspector |
| Dev loop | `npm run dev` (:5173) proxies `/avatar-ws`→ws :8765, `/audio`→:8766, `/v1`+`/api`→:8080 against any merged/standalone backend |

## 10. End-to-end operations (user-visible)

1. **Build avatar from video** — upload walk video (Workflow A) → body solve → avatar saved (`body.npz`) → gallery.
2. **Create garment from photo** — upload front photo (Workflow B) → classified garment asset + sim parameters.
3. **Fit outfit** — pick avatar + outfit (Workflow C/fit job) → pattern→mesh→drape→fit QC → fitted GLB; fashion gate may hold it (409) for review.
4. **Walk video** — bake cloth cache then render runway video (guarded stages; skipped honestly if fit produced nothing).
5. **Agent run** — `POST /api/agent/run` autonomous: stages above with QC → validation → bounded advisor retries; progress via job SSE; evidence in `edna_validation_log.jsonl` + `/page`.
6. **Browse & inspect** — gallery, `/page` pipeline projection, job artifacts, diagnostics bundle.
7. **Ask Edna (HTTP)** — `POST /api/edna/ask` (answer+sources) and `/api/edna/search` (raw chunks) for any client.
8. **Talk to the avatar** — text/voice chat at `/avatar/`; spoken replies with word timings; image attach for garment/pattern questions with grounded answers.
9. **MCP clients** — the six Edna tools over MCP (in-process serving or remote adapter) for external agents.
10. **Offline avatar demo** — hardcoded backend replies with no server (dev/tests).

## 11. Configuration (environment)

| Group | Variables (defaults) |
|---|---|
| Edna core | `SUPABASE_DB_URL` (unset = corpus unavailable→Rules) · `FITME_EDNA_ENABLED=0` · `FITME_EDNA_ADVISORY` · `FITME_STAGE_VALIDATION=1` · `EDNA_RAG_K=6` · `EDNA_MCP_STUB` |
| LLM | `FITME_LLM_URL`/`OLLAMA_HOST` · `FITME_LLM_MODEL`/`OLLAMA_MODEL` · `FITME_LLM_CIRCUIT_THRESHOLD=3` · `FITME_LLM_CIRCUIT_COOLDOWN_S=30` |
| MCP serving/remote | `FITME_EDNA_SERVE_MCP=0` · `FITME_EDNA_MCP_PORT=8766` · `EDNA_MCP_TOKEN` · `EDNA_MCP_URL`/`FITME_EDNA_URL` |
| Avatar merged | `FITME_AVATAR=0` · `FITME_AVATAR_UI=/app/avatar-ui` · `EDNA_AVATAR_PORT=8765` · `EDNA_AVATAR_HOST` · `EDNA_AVATAR_TOKEN` · `EDNA_TTS=edge` · `EDNA_TTS_VOICE_EN/TE` · `EDNA_VISION_MODEL=llava` · `FITME_AVATAR_NAME` · `FITME_AVATAR_PUBLIC_HOST` · `FITME_AUDIO_DIR`/`EDNA_AUDIO_DIR` |
| Vision/CLIP | `CORPUS_VISION_MODEL=openai/clip-vit-base-patch32` · `CORPUS_EMBED_DEVICE=cpu` |
| Gateway/engine | `FITME_AGENT_ENGINE=graph` (or `machine` rollback) · `FITME_V1_AGENT=0` · `FITME_GATEWAY_TOKEN` (unset) · `FITME_EVENT_BRIDGE` (auto) · `FITME_MEMORY_STORE=sqlite` (or `pgvector`) |
| Server | `FITME_PORT=18080` · `FITME_API_PORT=18081` · `FITME_WEB_PORT=18082` · `EDNA_AVATAR_HOST_PORT=8765` · `FITME_STATIC_ORIGIN` · `FITME_API_ORIGIN` · `FITME_CLIENT_ROOT` · `EDNA_UI_ORIGINS` · `FITME_RUNTIME_CACHE_TTL` |
| Slots/weights | `FITME_SLOT_BACKEND` · `FITME_SLOT_LEASE_DIR` · `FITME_EEVEE` · `FITME_CYCLES` · `FITME_NO_PREVIEW` · `FITME_YOLO_POSE_WEIGHTS` · `FITME_SAM_WEIGHTS` |
| Registry | `EDNA_REGISTRY_DB` / `FITME_EDNA_REGISTRY_DB` — legacy host-ingestion file mode only; the runtime default is the unified catalog DB (boot-migrated once) |

Full annotated list: `.env.example` (root) + `avatar-ui/.env.example`.

## 12. Storage & data layout

| Location | Contents |
|---|---|
| `fitme-data` volume → `/data` | `app.db` (+`jobs.db` split topology), `avatars/<id>/` (incl. `body.npz`), `jobs/<id>/` (inputs, outputs, `agent_log.json`, `edna_validation_log.jsonl`, `fashion_check.json`, events), gallery/catalogue state, Edna registry tables (unified `app.db`), `orchestrator_checkpoints` + `episodes` (jobs tier) |
| `ollama-data` volume | Pulled LLM/vision models |
| Supabase Postgres | `garment_knowledge_documents` + `garment_knowledge_chunks` (vector+trgm), `garment_knowledge_visual_assets` (CLIP) — populated by the Edna *offline* loader (host step, not in this repo) |
| Container tmp | Avatar TTS audio (`edna-tts/`, pruned to last 300) |

## 13. Ports & networking

| Port | Service | Notes |
|---|---|---|
| 18080→8080 | fitme app+API+avatar UI | `FITME_PORT` |
| 8765 | Avatar WS (merged) | `EDNA_AVATAR_HOST_PORT`; in-container `EDNA_AVATAR_PORT` |
| 8766 | MCP serving (`FITME_EDNA_MCP_PORT`) **or** standalone avatar audio (`EDNA_AUDIO_PORT`) | Embedded avatar doesn't need it (main handler serves `/audio/`) |
| 18081→8080 | fitme-api (profile `api`) | Light API image |
| 18082→8080 | fitme-web (profile `web`) | Static + proxy image |
| 11434 | Ollama (host or `ollama` service, loopback-bound) | Shared gateway endpoint |

## 14. Failure modes & fallbacks (by design)

- **Supabase unset/down/slow**: connect bounded 5 s; first failure clears
  cached health (heartbeat retry 5 s); advisors/validator fail fast to
  Ollama/Rules; diagnostics expose only `configured: true|false`.
- **Ollama down**: shared circuit breaker → instant Rules.
- **Edna validator unreachable/garbled**: record `unavailable`, deterministic verdict stands.
- **No embeddings**: keyword (`word_similarity`) retrieval; reported in `edna_health`.
- **Vision backends absent**: OCR/CLIP/VLM steps skip individually; answer grounds on remaining evidence or says so.
- **TTS down**: captions-only segments (text never breaks).
- **Corpus not loaded** (0 chunks): honest 503/"no corpus chunks found" — loader is a host step.
- **GPU OOM guard**: slot gate budget + LLM unload before every GPU stage.

## 15. Verification status

- Sandbox suites: targeted suites green; full-suite failure set
  **identical to the pre-refactor baseline** (99 = 99 node IDs, all
  missing-heavy-dep environment failures; normalized sorted diff empty).
- Host-proven (RTX 4070/8 GB): cold build 10m40s / warm build ~15 s
  (BuildKit deps layer CACHED), `/readyz` in all DB modes, dead-DB
  fail-fast (0.1 s), search+ask against local Supabase (31 docs /
  4,356 chunks), avatar UI live at `/avatar/` on the merged backend.
- Unified programme (Phases 1–4): `test_unified_gateway.py` (22 tests),
  `test_memory_dense.py` (7), `test_registry_unified.py` (5) green; avatar-ui
  vitest 59/59 (incl. unified-stream + workspace suites); production build clean.
- Still open: one observed GPU workflow stage under the
  `nvidia-smi`/`ollama ps` watch (unload + no-OOM) — the last Gap-4
  checklist item; cloud-corpus chunk loading (local DB already loaded).
