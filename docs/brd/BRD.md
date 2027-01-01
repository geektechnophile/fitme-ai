# FitMe AI — Business Requirements Document (BRD)

Status: **as-built baseline**, derived from the current repository code
(HEAD of branch `arena/e0e3694e-fitme-ai`). Where the system intentionally
does not yet meet a requirement, the gap is stated explicitly — this BRD
describes the business the software actually serves today, not a roadmap.
Companions: [HLD](../hld/HLD.md) (system design), [LLD](../lld/LLD.md)
(module design and operation flows), [operations/complete-reference.md](../operations/complete-reference.md)
(route/process inventory).

## 1. Purpose and business context

FitMe AI is a virtual-fitting system for a single local shop, operates on one
Ubuntu PC: a shopper's sizes or a phone video become a rigged 3D avatar, the
avatar tries on catalogue or photo-created outfits, and the result is a
ramp-walk video. An autonomous agent (with deterministic quality checks and
optional garment-expert AI advice) drives the pipeline, and an in-process
garment-knowledge assistant ("Edna") answers staff/shopper questions about
fabrics, sewing and fit — by text, voice and photo — inside the same
deployment.

The business problem: physical try-ons don't scale (samples, travel, returns
from wrong sizes), and small garment businesses have no affordable way to
show a garment on *this* customer's body. FitMe closes that gap locally,
without cloud accounts or per-seat SaaS fees.

## 2. Stakeholders

| Stakeholder | Interest |
|---|---|
| Boutique/shop operator (primary user) | Build customer avatars, fit outfits, produce walk videos, manage the garment library; review agent holds/escalations |
| Shopper/customer | Provide sizes/video/photos from a phone; view fitted results and walk videos |
| Patternmaker/designer (reviewer) | Inspect pattern/fit evidence (`/page`, job artifacts); the experimental pattern lab is *not* production patternmaking (see §7) |
| External AI agents | Consume Edna's six garment tools over MCP (`FITME_EDNA_SERVE_MCP=1`) |
| Maintainer/host operator | Run, back up and troubleshoot one machine (runbook) |

## 3. Business objectives

1. **Fit without a fitting room** — end-to-end digital try-on on one local PC.
2. **No ML on the customer's device** — the phone is a thin client; all
   compute happens on the shop PC (works on low-end phones/browsers).
3. **Trustworthy automation** — an agent that retries bounded times, then
   escalates to a human with evidence; deterministic checks, never an LLM,
   decide pass/fail.
4. **Knowledge on tap** — grounded garment-construction answers (EN/TE) from
   the shop's corpus, in the avatar UI and over HTTP/MCP.
5. **Zero recurring service cost** — local Ollama/Supabase optional; the
   system runs fully deterministic-rules-only when they are absent.

## 4. Functional requirements (as built)

| ID | Requirement | Delivered as |
|---|---|---|
| FR-01 | Avatar from typed measurements (sex/age/height required; more sizes = closer body) | `fitme-avatar` CLI + `/api/avatars`; writes `avatar.glb`, `measurements.json`, `body.npz`; exit codes 0/3/2/1 (pass / review / refused / broke) |
| FR-02 | Avatar from a 360° phone video (Workflow A) with capture QC guidance (blurry/dark/cut-off → recapture advice, never blind retry) | `POST /api/agent/run` workflow A; `body.capture` tool (slots 1–3) |
| FR-03 | Garment catalogue library (160 garments / 242 sizes), each garment pattern-cut, cloth-settled, checked and photographed | `fitme.library` jobs; `/api/gallery`, `/page`; `outfit.json`/`thumbnail.jpg`/`pattern.svg` per outfit |
| FR-04 | Garment asset from a front (opt. back) photo (Workflow B → Output 4) | `photo.ingest` tool (slot 4); photo QC with guidance; idempotent rebuild by `photo_id` |
| FR-05 | Fitting in two modes — Auto Size-Tier (per-piece sizing) and Custom-Tailored (cut on the wearer, manual ease) — producing Output 2 (fitted `.glb`) + fit reconciliation report | `garment.fit` tool (slot 3); `/api/agent/run` workflow C stage 1 |
| FR-06 | Ramp-walk video (Output 3): guarded cloth bake then render, using the owner's walk categories and stage types | `video.bake` (slot 5) + `video.render`/`blender.render` (slots 6–7), approval-gated |
| FR-07 | Autonomous agent runs A/B/C: stage → deterministic QC → expert validation → bounded repair (≤2) → escalate with evidence | Graph orchestrator by default (`machine.serve()`); `FITME_AGENT_ENGINE=machine` = legacy rollback; ≤3 attempts/stage |
| FR-08 | Garment-knowledge Q&A grounded in the corpus, by text, voice and image attach, EN/TE auto-detected | Edna avatar UI (`/avatar/`) + `POST /api/edna/ask|search`; WS protocol (see LLD) |
| FR-09 | Human approval (HITL) before expensive/gated stages, resumable after restart | `POST /v1/agent/runs/<id>/decision`; persisted checkpoints; `/api/agent/run` submission counts as approval on the compat path |
| FR-10 | Shop-floor UIs in ONE shell: FitMe Core (Library/Builder/Fitting), FitMe Studio (Pipeline/Brain/Upgrade/Page), Edna Dock/Watch — lazy routes, one store/stream/token; legacy `/app`, `/brain`, `/page`, `/upgrade` deep links redirect in | `avatar-ui/` `AppShell` (client/ retired 2026-12-30) |
| FR-11 | Live progress & evidence for every job/run (SSE job events, canonical `/v1/events`, artifacts, `agent_log.json`, validation logs) | Job SSE + `/v1/events` (replay + live); universe: jobs.db bridge in split topology |
| FR-12 | Machine consumption of Edna tools (ask/search/image/status/health) | MCP serving inside the single gateway at `/mcp` (`FITME_EDNA_SERVE_MCP=1`, Bearer token; loopback upstream :8766) |
| FR-13 | Single-gateway deployment: one published port for REST + SSE + avatar WS + MCP; `/v1/*` canonical, `/api/*` compat alias | `_V1_ALIASES` + `/v1/ws/avatar` & `/mcp` proxies in `api.py`; compose publishes only `${FITME_PORT}:8080` |
| FR-14 | Hermetic/local-first operation: embedded SQLite corpus RAG by default (no host Supabase), optional Ollama profile (Q4_K_M, bounded ctx) and offline Piper TTS — no internet dependency | `fitme.edna.local_corpus` + `tools/ingest_corpus.py`; `FITME_RAG_STORE=supabase` = scale-out |
| FR-15 | 8 GB VRAM safety: central VRAM lease broker before any GPU subprocess (LLM eviction + free-VRAM wait under a 7,400 MB usable budget); deterministic/Rules fallback path unchanged | `GpuLeaseManager` in `agent/slots.py`; `num_ctx` cap in `llm_client` |
| FR-16 | Per-attempt quality evidence: geometric/QC checks + throughput telemetry (peak VRAM, wall-clock, retries, render profile) persisted per attempt and fed to episodic memory | `contracts/quality.py` in graph + legacy attempt records; `quality.jsonl` |

## 5. Non-functional requirements (as built)

| ID | Requirement | How the system meets it |
|---|---|---|
| NFR-01 | **8 GB VRAM ceiling** — one GPU stage at a time, machine-wide | Slot gate 0–7 (`fitme/agent/slots.py`), `CEILING_MB=8192`; LLM evicted (`keep_alive=0`) before GPU stages; `fitme.agent profile` reports per-slot peaks |
| NFR-02 | **Local-first, thin clients** — single Ubuntu PC; phone does zero ML/3D compute | REST + static serving; Android shell is one WebView loading `/app` |
| NFR-03 | **Deterministic authority** — QC/gates decide; LLMs only advise within clamped allowlists | `llm.pick()` Edna→Ollama→Rules; `decide()`/`clamp_fix()` bounds; a model can never turn failing QC into a pass |
| NFR-04 | **Graceful degradation** — every optional dependency may be absent | Corpus/LLM/TTS/weights absent → honest `unavailable`/fallback states (503s name the missing piece; nothing is fabricated) |
| NFR-05 | **Operability** — health/readiness/runtime probes, per-job telemetry + manifests, structured logs | `/api/health|ready|runtime`, worker `telemetry.json`/`manifest.json`, `X-Request-ID` tracing |
| NFR-06 | **Trusted-network security posture** — no accounts/cloud; tokens where exposed | LAN-trusted by default; `/v1/*` optional `FITME_GATEWAY_TOKEN`; MCP/avatar Bearer tokens; CORS origin allowlist (`EDNA_UI_ORIGINS`) |

## 6. Constraints and assumptions

- **Runtime**: Python 3.11 (Blender 4.5 `bpy` loads nowhere else), ~10 GB
  disk, Ubuntu PC; GPU strongly recommended (CPU fallback exists, slower).
- **Optional provisioning**: YOLO/SAM weights (`infra/weights.lock`), Ollama
  model, Supabase corpus — each improves results; absence degrades honestly
  (e.g. classical video QC replaces pose QC).
- **Single data root**: server started with a fixed `--root` owns `app.db`,
  `jobs.db`, `avatars/`, `gallery/`, `jobs/` (backup = copy of both DBs +
  `avatars/` + `gallery/` — see runbook §5).
- **Corpus loading is a host step**: Supabase chunks are populated by the
  offline Edna ingestion loaders (kept in the Edna repo), not by this repo.
- **Split topology is opt-in**: Docker profiles (`api/jobs/web/body/video/
  worker`) over a shared volume; the monolith is the default and full agent
  runs need it (agent stages are in-process subprocesses — see HLD).

## 7. Explicit limits (not requirements today)

- The **pattern lab is quarantined research**, not production patternmaking:
  no validated editable patterns, no sewability guarantee (quality gates in
  [quality/](../quality/autonomous_garment_quality_plan.md) are explicitly
  *not passed*). `pattern.draft` fails closed until blocks are implemented.
- Enterprise pipeline stages **7–8 report `NOT RECORDED`** (no autonomous
  producer yet) on `/page`.
- The legacy `client/` frontend retired 2026-12-30 into the single
  `avatar-ui` shell (FR-10); `/app`/`brain`/`upgrade`/`page` deep links
  redirect, the upgrade bundle is embedded, and `android/` is a thin
  wrapper over the same build (PWA/Capacitor successor planned).
- `/v1` auth is a **single shared token** (no per-user roles/accounts).

## 8. Acceptance criteria

A release is accepted when the runbook v1 sign-off passes on the target PC
([operations/runbook.md](../operations/runbook.md) §7): probe green,
slot profile within budget, workflows A/B/C produce Outputs 1–4, failure
drills escalate correctly after 2 repairs, backup/restore verified, plus the
optional avatar/gateway smoke checks. Automated evidence: server pytest
suites and avatar-ui vitest (see LLD §11).

## 9. Traceability

Each FR maps to HLD components and LLD modules/flows: FR-01/02 → body/video
pipelines (LLD §8 flows F1–F2); FR-03/04 → library/photo (F3, F5); FR-05/06 →
fitting/walk (F4); FR-07/09 → graph orchestrator + HITL (LLD §5, F6);
FR-08/12 → Edna service/avatar/MCP (LLD §6, F7–F8); FR-10/11 → clients +
event spine (LLD §4, §7).
