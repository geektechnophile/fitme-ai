# FitMe AI — High Level Design (HLD)

Status: **as-built**, derived from the current repository code (branch
`arena/e0e3694e-fitme-ai`, HEAD `76eccea` and later). Requirements:
[BRD](../brd/BRD.md). Module-level design and operation flows: [LLD](../lld/LLD.md).
Reference inventory: [operations/complete-reference.md](../operations/complete-reference.md).

## 1. System context

One backend process (default) serves two UIs — the FitMe fitting app and the
Edna avatar — plus external MCP clients, over one canonical event stream.

```
┌──────────────────────────── one backend deployment ────────────────────────────┐
│ fitme process (Dockerfile.server; monolith default)                            │
│  ├─ HTTP API ........ :18080→8080  (/api/* legacy · static /app /avatar/ …)    │
│  ├─ /v1 gateway ..... GET /v1/events (SSE) · /v1/agent/runs* (graph runs/HITL) │
│  ├─ Job queue ....... FIFO queue + worker subprocesses (Blender/CUDA isolation)│
│  ├─ Agent engine .... GraphOrchestrator A/B/C (typed tools, slot leases,      │
│  │                     bounded self-repair, HITL checkpoints, episodic memory)│
│  ├─ Edna in-process . EdnaService: corpus RAG, 6 tool contracts, visuals       │
│  ├─ Avatar WS ....... loopback :8765, proxied at /v1/ws/avatar (gateway)      │
│  └─ MCP serving ..... loopback :8766, proxied at /mcp (FITME_EDNA_SERVE_MCP=1) │
│  External (host-side): Ollama :11434 · Supabase Postgres (corpus) · Edge TTS   │
└────────────────────────────────────────────────────────────────────────────────┘
        ▲ HTTP/WS/SSE                        ▲ HTTP                 ▲ subprocess jobs
┌──────────────────┐                ┌──────────────────┐   ┌──────────────────────┐
│ FitMe UIs        │                │ (same SPA shell)   │   │ fitme.worker/.video/ │
│ avatar-ui/ SPA  │                │ avatar-ui/       │   │ .photo/.body        │
│ Core · Studio (P │                │ /avatar/ Dock/   │   │ (1 job each, JSON    │
│ Brain/Upgrade/Pg)│                │ Watch + ?view=   │   │  spec in, telemetry/ │
│                  │                │ library…pipeline │   │  manifest + exit code│
└──────────────────┘                └──────────────────┘   └──────────────────────┘
```

## 2. Deployment topologies

| Topology | Shape | When |
|---|---|---|
| **Merged (default)** | One `fitme` container/process: API + queue + agent + avatar WS + static | Single shop PC; full agent runs |
| **Split (opt-in profiles)** | `web` (static+proxy) · `api` (light, `--no-queue`, queues to `jobs.db`) · `jobs` runner (`--jobs-only`) · `body`/`video`/`worker` images | Isolating heavy/secret-bearing parts; shared `fitme-data` volume; API tails `jobs.db` onto `/v1/events` via the event bridge |

Both topologies share the same stores and contracts; the split changes only
*where* processes run. Agent workflow stages remain in-process subprocesses,
so full agent runs need the monolith (or full-stack API image): in the light
API an agent submission ends with a clean "broke" report naming the missing
stage rather than hanging.

## 3. Component view

**Clients**
- `avatar-ui/` — THE single UI module (client/ retired 2026-12-30):
  `AppShell` nav rail over FitMe Core (lazy Workspace: Library/Builder/
  Fitting), FitMe Studio (lazy: Pipeline/Brain canvas port/Upgrade
  bundle iframe/Page embed) and Edna Dock/Watch; one Zustand store, one
  `/v1/events` stream, one gateway token. Three.js lives only in the
  Dock's lazy `Stage3D` chunk. Served built at `/avatar/`.
- `android/` — one-Activity WebView wrapper over the same SPA build
  (future PWA/Capacitor successor; never a separate codebase).
- `/page` — server-rendered gallery + enterprise pipeline (stages 1–12)
  projection with per-stage Edna validation status.

**Backend (`server/fitme/server/`)** — HTTP API + static serving, FIFO job
queue, storage (`app.db` catalogue tier + `jobs.db` jobs tier, WAL),
diagnostics, event bus + gateway (`/v1/events`, `/v1/agent/runs*`, optional
`FITME_GATEWAY_TOKEN`), jobs.db→bus bridge for split topology.

**Agent (`server/fitme/agent/`)** — graph orchestrator is the default engine
behind `machine.serve()`; legacy `Orchestrator` retained as validation helper
and rollback (`FITME_AGENT_ENGINE=machine`). Deterministic QC is the only
pass/fail authority; Edna validation may *hold* a pass; the advisor
(Edna→Ollama→Rules) only proposes clamped repairs. Slot gate 0–7 enforces the
8 GB budget; episodic memory (SQLite hybrid dense/token, optional pgvector)
records every terminal run.

**Edna (`server/fitme/edna/`)** — in-process corpus brain: `EdnaService`
(six MCP-shaped tools), BGE-M3→pgvector RAG with trigram fallback, visuals
pipeline (VLM/OCR/CLIP), avatar WebSocket server (v1 protocol, Edge TTS,
generation-counter cancellation), MCP serving. The garment registry runs on
the unified catalog DB (legacy `registry.sqlite3` migrated once; file mode
remains only for host ingestion).

**Workers (subprocess-isolated)** — `fitme.worker` (Blender job spec →
`telemetry.json` + `manifest.json`, exit codes 0/1/2/3), `fitme.video`,
`fitme.photo`, `fitme.body`, `fitme.garment`, `fitme.blender` templates,
`fitme.pipeline_docs` (enterprise stage documents). GPU/Blender work never
shares a process with the API/agent.

**Stores** — `app.db` (users, avatars, outfits, fit reports, telemetry,
Edna registry, meta), `jobs.db` (jobs, `job_events` append-only seq,
`orchestrator_checkpoints`, `episodes`+embeddings), filesystem trees
(`avatars/`, `gallery/`, `jobs/<id>/`), Supabase Postgres
(`garment_knowledge_*` corpus, populated host-side), Ollama models.

## 4. Key flows (detail in LLD §8)

- **Workflow A** video → avatar · **B** photo → gallery asset ·
  **C** fit → (gated) walk bake → (gated) walk render. Each stage: slot lease
  → worker subprocess → deterministic QC → Edna validation (on pass only) →
  ≤2 clamped repairs → pass/escalate; episode committed every terminal path.
- **Avatar build / fitting jobs** — queue → worker template → artifacts +
  telemetry/manifest → job SSE + `/v1` events.
- **Edna Q&A** — UI/HTTP/MCP → retrieval (embed+pgvector, widening, trigram
  fallback) → persona prompt → shared Ollama gateway → grounded reply
  (voice: sentence TTS + word timings; image: VLM+OCR+CLIP evidence first).
- **HITL runs** — gated tool pauses pre-attempt-1, checkpoint persists,
  `hitl.decision_requested` published; decision resumes the exact run,
  including after restart.

## 5. Design decisions / invariants

1. **Subprocess isolation for GPU work** — OS/CUDA crashes can't take the API down; one JSON job spec + exit-code protocol everywhere.
2. **Deterministic judges bound every LLM** — QC/fashion gates/clamps decide; models advise inside allowlists; `keep_alive=0` + slot gate hand the GPU over before stages.
3. **One canonical event spine** — versioned `/v1` envelopes for pipeline, conversation and HITL; producers can never fail on publish; bridge tails `jobs.db` in split topology (polling — SQLite has no LISTEN/NOTIFY).
4. **Graph engine default, legacy rollback** — parity-sealed cutover (`FITME_AGENT_ENGINE=machine` restores verbatim legacy path); `/api/agent/run` is the stable compat surface.
5. **Unified stores, retired sidecar files** — registry/checkpoints/episodes live on the app/jobs tiers; legacy files migrate once, idempotently.
6. **Availability is optional everywhere** — Edna→Ollama→Rules fallback chain; missing weights/models/corpus degrade honestly and say so.
7. **Fail-closed experimentation** — pattern lab quarantined behind a test-enforced boundary; unimplemented blocks raise, never infer.
8. **Trusted-network security, token-gated edges** — `/v1` token auth, MCP/avatar Bearer tokens, CORS allowlist; no user accounts in v1 posture.

## 6. Interfaces

| Surface | Contract |
|---|---|
| REST `/api/*` | Legacy-stable JSON (avatars, gallery, jobs+SSE, uploads, agent run, walks/stages/outputs, upgrade jobs, Edna ask/search, health/ready/runtime) |
| `/v1/*` | SSE `/v1/events` (replay+live, type/job/session filters); graph runs API (start/status/decision) behind `FITME_V1_AGENT=1`; optional gateway token |
| Avatar WS v1 | JSON envelope `{v,sessionId,seq,ts,type,payload}`; `hello/userText/userImage/userSpeech*/cancel/playback/clearData` ↔ `session/conversation/transcript/speech/replyEnd/emotion/gesture/posture/error` |
| MCP | Six Edna tools over streamable HTTP :8766, Bearer `EDNA_MCP_TOKEN` |
| Worker jobs | JSON spec (template + sections) → `telemetry.json` + `manifest.json`; exit 0 pass / 3 review / 2 refused / 1 broke |
