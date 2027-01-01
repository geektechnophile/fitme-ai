<p align="center">
  <img src="docs/images/readme-banner.svg" alt="FitMe AI — Measure · Fit · Strut" width="100%">
</p>

<p align="center">
  <a href="#-insert-coin--quick-start-docker-local"><img alt="Docker local deploy" src="https://img.shields.io/badge/DEPLOY-Docker%20Compose-ff2e88?style=for-the-badge&logo=docker&logoColor=white"></a>
  <a href="#-bare-metal-install-ubuntu"><img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-01cdfe?style=for-the-badge&logo=python&logoColor=white"></a>
  <a href="#-the-three-journeys--the-agents-encores"><img alt="Blender 4.5 via bpy" src="https://img.shields.io/badge/Blender-4.5%20via%20bpy-f5792a?style=for-the-badge&logo=blender&logoColor=white"></a>
  <a href="#-pages-hotline"><img alt="Single UI module" src="https://img.shields.io/badge/UI-One%20SPA%20%40%20.avatar-05cd99?style=for-the-badge&logo=react&logoColor=white"></a>
  <a href="#-pages-hotline--one-module-zero-legacy-numbers"><img alt="Single gateway port" src="https://img.shields.io/badge/Gateway-One%20Port%2018080-b967ff?style=for-the-badge&logo=fastapi&logoColor=white"></a>
</p>

<p align="center">
  <img alt="Three.js" src="https://img.shields.io/badge/Three.js-WebGL%20Stage-222222?style=flat-square&logo=three.js&logoColor=white">
  <img alt="SQLite WAL" src="https://img.shields.io/badge/SQLite-WAL%20%2B%20Local%20RAG-003b57?style=flat-square&logo=sqlite&logoColor=white">
  <img alt="Ollama" src="https://img.shields.io/badge/LLM-Ollama%20Q4_K_M-ffffff?style=flat-square&logo=ollama&logoColor=black">
  <img alt="VRAM broker" src="https://img.shields.io/badge/VRAM%20Broker-7400%20MB-8a2be2?style=flat-square">
  <img alt="Tests" src="https://img.shields.io/badge/Tests-pytest%20%2B%20vitest-2ea44f?style=flat-square&logo=pytest&logoColor=white">
</p>

<h3 align="center">📼 NOW SHOWING 📼</h3>
<p align="center"><b>A virtual fitting agent for one local PC.</b><br>
Type in your measurements (or film a 360° phone video) → get a life-size 3D avatar →<br>
watch it try on an outfit from a 160-garment library → strut out on a ramp-walk video. 🛼✨</p>

> **▶ PLAY STATUS — everything works today, end to end:** typed-size & video avatars, the
> garment library and fitting, ramp walks, garment-photo intake, and the agent's three
> workflows (video→avatar, photo→gallery asset, fit+walk) — all inside **one UI module**
> (`avatar-ui/`, served at `/avatar/`) on **one gateway port**, with the Edna talking-avatar
> dock riding the same origin. The agent runs on the graph orchestrator by default (typed
> tools, bounded self-repair ≤ 2, persisted HITL checkpoints); `FITME_AGENT_ENGINE=machine`
> rolls back to the legacy engine. Full story:
> [docs/architecture/unified-architecture.md](docs/architecture/unified-architecture.md) ·
> pattern experiments live in the quarantined lab ([docs/quality/pattern-lab.md](docs/quality/pattern-lab.md)).

<p align="center"><img src="docs/images/sample-avatars.jpg" alt="A woman of 160 cm and a man of 172 cm, front, side, back and mid-step" width="82%"></p>

---

## 🕹️ INSERT COIN — Quick Start (Docker, local)

One PC, one command, one port. The image builds the SPA in-stage (no host `npm` needed),
pins its bases by digest, and persists everything in the `fitme-data` volume.

```bash
git clone https://github.com/geektechnophile/fitme-ai.git
cd fitme-ai

cp .env.example .env        # optional — tweak FITME_PORT / FITME_GATEWAY_TOKEN here
docker compose up -d --build

docker compose ps            # fitme should show (healthy)
docker compose logs -f fitme # follow the server
```

**🎉 You're in:** <http://localhost:18080/avatar/> — hard-refresh once (Ctrl+Shift+R) if you
had an older build cached.

| You get | Where |
| --- | --- |
| FitMe Core (Library · Builder · Fitting) + Studio (Pipeline · Brain · Upgrade · Page) + Edna Dock/Watch | `/avatar/` |
| Canonical SSE event stream (always on) | `/v1/events` |
| Graph runs + HITL decisions (on by default in the monolith) | `/v1/agent/runs` |
| Avatar voice WebSocket (proxied, same port) | `/v1/ws/avatar` |
| Edna MCP tools (opt-in external surface, proxied same port) | `/mcp` |
| Health / readiness / runtime probes | `/api/health` · `/api/ready` · `/api/runtime` |

Local defaults baked into `docker-compose.yml` (override any in `.env`):
`FITME_AVATAR=1` · `FITME_V1_AGENT=1` · VRAM budget `7400` MB · LLM context `4096`.
Edna MCP serving (`FITME_EDNA_SERVE_MCP`) stays **off** by default — internal RAG/advisor
calls are direct in-process; enable it only for external MCP clients. Host port block `18080/18081/18082` so fitme never collides with your
other apps — override with `FITME_PORT` / `FITME_API_PORT` / `FITME_WEB_PORT`.

### 🧪 Post-deploy smoke test (30 seconds)

```bash
curl -s http://localhost:18080/api/health | head -c 200; echo
curl -sN -m 3 http://localhost:18080/v1/events | head -n 3   # SSE frames stream
docker compose exec fitme python -m fitme.worker --probe     # render engine verdict
```

### 🧑‍💻 Side quests

**Local LLM advisor** (the agent also runs fine on its deterministic Rules backend):

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:7b-instruct
# then in .env:  FITME_LLM_URL=http://ollama:11434
docker compose up -d --force-recreate fitme
```

**Split topology** (opt-in profiles over the same data volume):

```bash
docker compose --profile web --profile api --profile jobs up -d --build
# web  http://localhost:18082/avatar/   api  http://localhost:18081   jobs  (FIFO runner)
./scripts/start.sh            # whole-machine parade: ComfyUI (if found) → Edna → Ollama check → fitme
./scripts/stop.sh             # reverse order  (--down also removes containers; volumes kept)
```

| Profile | Service | What it runs |
| --- | --- | --- |
| — (default) | `fitme` (18080) | **The monolith:** API + queue + agent + SPA + avatar WS + MCP, one port |
| `api` | `fitme-api` (18081) | Light API (no bpy/torch); queues jobs for the runner |
| `jobs` | `fitme-jobs` | `fitme.server --jobs-only` FIFO worker |
| `web` | `fitme-web` (18082) | Static SPA server; proxies `/api`, `/v1`, `/mcp`, `/audio` to the gateway |
| `worker` | `fitme-worker` | Blender worker image (`fitme.worker --probe`) |
| `body` | `fitme-body` | CPU body-builder image (no Blender) |
| `video` | `fitme-video` | Video-intake image with ML extras |
| `llm` | `ollama` (127.0.0.1:11434) | Slot-0 advisor LLM, `keep_alive=0`, bounded ctx |

> ⚠️ **Honest fine print:** full agent runs need the monolith (or a full-stack API image) —
> the light API queues work and answers agent runs with a clean "broke" report naming the
> missing stage. In split mode the API tails `jobs.db` onto `/v1/events` (event bridge,
> auto-on under `--no-queue`), so the stream stays complete. Set `FITME_GATEWAY_TOKEN`
> before exposing `/v1` beyond your LAN. Updating a local deploy is just
> `git pull && docker compose up -d --build` — BuildKit reuses the dependency layers.

---

## 🎬 The three journeys (+ the agent's encores)

| Track | Flow | Output |
| --- | --- | --- |
| **A · Video → Avatar** | 360° phone capture → pose/silhouette measure → body fit | `avatar.glb` + `measurements.json` |
| **B · Photo → Asset** | Flat-lay garment photo → settle on a mannequin → QC | gallery outfit w/ `thumbnail.jpg` + `pattern.svg` |
| **C · Fit + Walk** | Avatar × outfit (`auto_size_tier` or `custom_tailored` + ease) → cloth simulation → ramp walk | dressed `output2.glb`, optional 60 s `.mp4` |
| **Agent** | Graph orchestrator: typed `ToolSpec` stages, per-stage QC, ≤ 2 bounded repairs, HITL before `video.bake` / `video.render` | quality records w/ `run_id`, `duration_ms`, `peak_vram_mb` |

---

## 📻 Pages hotline — one module, zero legacy numbers

| Path | What |
| --- | --- |
| `/` | Front door → redirects to `/avatar/` |
| `/avatar/` | **The single UI module:** AppShell nav rail over FitMe Core, FitMe Studio and the Edna Dock/Watch — one Zustand store, one `/v1/events` stream, one gateway token |
| `/app` · `/brain` · `/upgrade` · `/page` | Legacy surfaces → redirect into the SPA (`/upgrade/` still serves the particle bundle itself; `/page?embed=1` renders the gallery document the SPA iframes) |
| `/v1/events` | Canonical SSE stream (pipeline, conversation, HITL) |
| `/v1/agent/runs` | Graph runs + HITL decision API (`FITME_V1_AGENT=1`) |
| `/v1/ws/avatar` · `/mcp` | Avatar WS (always proxied) + MCP (opt-in serving), one gateway port (internal upstreams stay loopback `:8765` / `:8766`) |
| `/api/*` | REST API (`/api/avatars`, `/api/gallery`, `/api/jobs`, `/api/agent/run`, `/api/uploads`, …) — `/v1/*` aliases mirror it |

```
 phone / browser ──►  http://<pc>:18080  ONE ORIGIN
                        ├─ /avatar/        the SPA (Core · Studio · Edna Dock)
                        ├─ /v1/events      SSE · /v1/agent/runs · /v1/ws/avatar · /mcp
                        ├─ /api/*          REST + uploads (SHA-256 dedupe)
                        └─ workers         Blender (bpy) · body · video · photo · agent
                                           VRAM broker: one heavyweight at a time (7400 MB)
```

---

## ⌨️ CLI mixtapes

### Make an avatar (typed sizes, cm/kg)

```bash
fitme-avatar --sex female --age 28 --height 160 --weight 56 --chest 88 --waist 72 --hip 96 --id sample
```

Writes `avatars/sample/` → `avatar.glb` (life-size, skeleton), `measurements.json` (typed vs
estimated, fit verdict), `body.npz` (exact body for later stages). 10–30 s on two cores; the
first run caches ~0.8 GB of `anny` models. Exit codes: `0` match · `3` made, sizes argue ·
`2` refused (nothing written) · `1` broke. [How to measure](docs/guides/measurements.md) lists
every tape. Preview: `python server/tools/preview.py avatars/sample/avatar.glb --out preview.png`.

### Build & fit the garment library

```bash
cd server
python -m fitme.library --list                    # 242 sizes across 160 garments
python -m fitme.library --wave 1 --workers 2      # build a whole wave (unchanged = skipped)
python -m fitme.fitting --avatar avatars/sample --outfit young-adults-male-polo-shirt
python -m fitme.fitting --body my-body.npz --sex female --age 30 \
    --outfit young-adults-female-formal-shirt --mode custom_tailored --ease chest=2
```

Each outfit lands in `gallery/<id>/` with `outfit.json`, front/back `thumbnail.jpg` and a
real-size `pattern.svg`; fits write `output2.glb` + `fit_reconciliation_report.json`
(stretch/clearance/tension per zone). Same exit codes as the avatar CLI.

### Blender as a service

```bash
cd server
python -m fitme.worker job.json          # one JSON job spec → telemetry.json + manifest.json
python -m fitme.worker --check job.json  # validate only
python -m fitme.worker --probe           # which render engine this machine can use
```

Templates: `avatar_build · garment_validate · outfit_fit · walk_bake · walk_render ·
studio_render`. Engine resolves per machine (EEVEE if `FITME_EEVEE=1` probes clean, else
Cycles/OptiX, else Cycles/CPU) and lands in the telemetry.

---

## 🔌 Plug board — key environment knobs

| Knob | Dial it to |
| --- | --- |
| `FITME_PORT` / `FITME_API_PORT` / `FITME_WEB_PORT` | Host ports (default 18080/18081/18082) |
| `FITME_AVATAR` · `FITME_V1_AGENT` | Monolith local defaults **1** (SPA+WS · agent runs API) |
| `FITME_EDNA_SERVE_MCP` | **0** default — external MCP clients only; internal Edna RAG/advisor is direct in-process, no MCP hop |
| `FITME_GATEWAY_TOKEN` | Require Bearer/`X-FitMe-Token`/`?token=` on `/v1/*` (empty = trusted-network) |
| `FITME_LLM_URL` / `FITME_LLM_MODEL` | Advisor endpoint/model (Ollama default; `OLLAMA_*` honoured; Rules fallback) |
| `FITME_LLM_NUM_CTX` · `FITME_VRAM_BUDGET_MB` | Bounded LLM ctx (4096) · VRAM broker cap (7400 MB) |
| `FITME_AGENT_ENGINE` | `graph` default · `machine` = legacy rollback |
| `FITME_RAG_STORE` / `SUPABASE_DB_URL` | `local` embedded SQLite corpus (default) · `supabase` pgvector scale-out |
| `FITME_MEMORY_STORE` | `sqlite` default · `pgvector` episodic memory |
| `EDNA_TTS` | `edge` default · `piper` offline · `off` captions-only |
| `EDNA_MCP_URL` / `EDNA_MCP_TOKEN` · `FITME_EDNA_ENABLED` | External Edna advisor interop |
| `FITME_SLOT_BACKEND=file` + `FITME_SLOT_LEASE_DIR` | Cross-process GPU leases (split profiles) |
| `FITME_ACCESS_LOG=1` | Redacted access log (`?token=` stripped) |

Full inventory: [docs/operations/complete-reference.md](docs/operations/complete-reference.md) ·
copy-paste starter: [.env.example](.env.example).

---

## 🗂️ Repo map

```
server/fitme/        Python package — server (API, queue, DB, static), agent (graph
                     orchestrator, VRAM broker, memory), edna (local RAG, avatar, MCP),
                     contracts (events/quality/tools), body, garment, blender,
                     photo, video; pattern_first/ + pattern modules = quarantined pattern lab
avatar-ui/           The single React SPA (Core/Studio/Edna Dock); upgrade/ = particle
                     bundle served at /upgrade/ · android/ wrapper lives at repo root
android/             Thin WebView shell over the same SPA (server URL in gradle.properties)
server/tests/        53 pytest files · server/tools/  previews & dev utilities (incl. gpu_smoke.py)
docs/                BRD/HLD/LLD spine + architecture, operations, guides, quality, specs
infra/weights.lock   Pinned ML weight files + provisioning status
Dockerfile.*         Monolith (server) + split images (api · worker · body · video · web)
docker-compose.yml   One declarative stack: healthchecks + depends_on everywhere it matters
```

## 🧰 Bare-metal install (Ubuntu)

Python **3.11** is non-negotiable (Blender 4.5 via `bpy` loads in no other version);
budget ~10 GB disk. Then:

```bash
sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt update
sudo apt install python3.11 python3.11-venv libgl1 libice6 libsm6 libxfixes3 libxi6 libxrender1 libxkbcommon0

cd server && python3.11 -m venv .venv && . .venv/bin/activate
pip install -e ".[test,edna,video]"     # video extra = MediaPipe/YOLO pose QC (honest silhouette fallback without it)
python -m fitme.server --probe          # bpy / ffmpeg / GPU verdict

(cd avatar-ui && npm ci && npm run build)   # build the SPA once (Docker does this in-image)
FITME_AVATAR=1 FITME_V1_AGENT=1 FITME_AVATAR_UI=../avatar-ui/dist \
    python -m fitme.server --root . --port 8080
# → http://localhost:8080/avatar/
```

Walk the full ceremony (weights, firewall, Android APK, smoke checklist) in
[docs/guides/INSTALL.md](docs/guides/INSTALL.md). Two classic traps, pre-solved:

- **`No module named 'scipy'` / `'warp'` mid-job?** Install into the *same* venv that runs the
  server: `pip install -e .` in `server/` (targeted repairs: `scipy==1.17.1`,
  `warp-lang==1.20.1` — import name `warp`, package `warp-lang`). Old failed jobs don't auto-restart.
- **Upgrade frontend changed?** Node 20.19+/22.12+: `npm ci && npm run build` in `avatar-ui/upgrade/`
  and commit the refreshed `built/` files (OBJ models are read from `avatar-ui/upgrade/assets-obj/`, not bundled).

## ✅ Test deck

```bash
cd server && pytest            # full suite needs bpy + torch (~5 min, builds real avatars)
cd avatar-ui && npm test       # vitest (bundle-isolation + downscale guards included in npm run build)
python server/tools/gpu_smoke.py --device cuda   # numerics smoke: finite loss/grads, peak VRAM, exit 0/1/2
```

Light suites (contracts, gateway, memory, registry, leases) run anywhere — no GPU/Blender needed.

## 📚 Liner notes (docs)

| Need | Doc |
| --- | --- |
| Business requirements (as built) | [docs/brd/BRD.md](docs/brd/BRD.md) |
| System + module design | [docs/hld/HLD.md](docs/hld/HLD.md) · [docs/lld/LLD.md](docs/lld/LLD.md) |
| Unified architecture & standards map | [docs/architecture/unified-architecture.md](docs/architecture/unified-architecture.md) |
| Every route/process/knob (inventory) | [docs/operations/complete-reference.md](docs/operations/complete-reference.md) |
| Install · runbook · measurements | [docs/guides/INSTALL.md](docs/guides/INSTALL.md) · [docs/operations/runbook.md](docs/operations/runbook.md) · [docs/guides/measurements.md](docs/guides/measurements.md) |
| Everything, categorized | [docs/README.md](docs/README.md) |

<p align="center">★ ★ ★<br><b>FITME·AI — measure · fit · strut</b><br><i>Rewind responsibly. 📼</i></p>
