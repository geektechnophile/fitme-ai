# fitme-ai

A virtual fitting agent for one local server. A phone video or typed-in sizes become a 3D avatar, the avatar tries on an outfit, and the result is a ramp-walk video.

**What works today:** all of it, end to end — typed-size and video avatars, the garment library and fitting, ramp walks, garment-photo intake, and the agent's three workflows (video→avatar, photo→gallery asset, fit+walk), with the mobile client, the PLM dashboard, the upgrade prototype and the Edna avatar UI (`/avatar/`, source in `avatar-ui/`) on top — one backend process serving both UIs. The agent runs on the graph orchestrator by default (typed tools, bounded self-repair, persisted HITL checkpoints; `/api/agent/run` is the compatibility surface and `FITME_AGENT_ENGINE=machine` rolls back to the legacy engine — see [docs/architecture/unified-architecture.md](docs/architecture/unified-architecture.md)). The codebase is partway through a service decomposition: split images for the API, jobs runner, body builder, video intake and static web exist as opt-in Docker profiles, while the monolith remains the default (see [docs/operations/complete-reference.md](docs/operations/complete-reference.md)). Pattern experiments live in the quarantined pattern lab ([docs/quality/pattern-lab.md](docs/quality/pattern-lab.md)).

![A woman of 160 cm and a man of 172 cm, seen from the front, the side and the back, and in mid-step](docs/images/sample-avatars.jpg)

## Install on Ubuntu

It needs Python 3.11, because Blender 4.5 loads in no other version, and about 10 GB of disk.

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.11 python3.11-venv libgl1 libice6 libsm6 libxfixes3 libxi6 libxrender1 libxkbcommon0

cd server
python3.11 -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
```

That installs the full stack (Blender via `bpy`, the CPU body builder, SciPy/Warp). For the video-intake ML models (MediaPipe pose, YOLO) add the `video` extra: `pip install -e ".[test,video]"` — without it, video QC degrades honestly to silhouette checks and says so in its report. YOLO/SAM weight files are not downloaded automatically; see `infra/weights.lock` for what to provision.

## Run with Docker

The default service is the monolith — API, job queue, agent and static files in one container, data in the `fitme-data` volume:

```bash
docker compose up -d            # http://localhost:18080/app
docker compose logs -f fitme    # follow the server
```

Host ports are a unique block (18080/18081/18082) so fitme never collides with other apps on the same machine; override per service with `FITME_PORT` / `FITME_API_PORT` / `FITME_WEB_PORT` in the root `.env` (see `.env.example`).

Split services are opt-in profiles over the same data volume:

```bash
docker compose --profile web --profile api --profile jobs up -d
# web  http://localhost:18082/app  (static files, proxies /api to the API service)
# api  http://localhost:18081      (light API: no bpy/torch; jobs are queued for the runner)
# jobs                          (FIFO worker runner: avatar builds, fits, renders)
```

One-command start/stop for the whole machine setup (ComfyUI if found, the Edna stack in `~/ai-space/Edna`, and fitme — each health-checked in turn):

```bash
./scripts/start.sh              # monolith; --split for api+jobs+web, --ollama for the llm profile
./scripts/stop.sh               # reverse order; --down also removes containers/networks (volumes kept)
```

| Profile | Service | What it runs |
| --- | --- | --- |
| `api` | `fitme-api` (18081) | REST API + static fallback, no in-process queue |
| `jobs` | `fitme-jobs` | `fitme.server --jobs-only`: executes queued jobs from `jobs.db` |
| `worker` | `fitme-worker` | Blender worker image (`fitme.worker --probe`) |
| `body` | `fitme-body` | CPU body builder image (`fitme.body.service --probe`, no Blender) |
| `video` | `fitme-video` | Video-intake image with the ML extras (`fitme.video.service --probe`) |
| `web` | `fitme-web` (18082) | Static web server; proxies `/api/*` to `FITME_API_ORIGIN` |
| `llm` | `ollama` (127.0.0.1:11434) | Local LLM for the agent's advisor role; without it the deterministic rules backend runs the same state machine |

Honest limits of the split: the agent's workflow stages (video fit, photo settle, walk render) still run as subprocesses inside the API process, so full agent runs need the monolith (or a full-stack API image). The light API serves the catalogue, avatars, jobs and pages, and queues work for the jobs runner; an agent run submitted there ends with a clean "broke" report naming the missing stage rather than hanging. The canonical event stream stays complete in the split topology: the API tails `jobs.db` onto `/v1/events` (event bridge, auto-on under `--no-queue`; `FITME_EVENT_BRIDGE` overrides).

## Upgrade page

The particle-based prototype is integrated as a separate page at **`/upgrade`** on the FitMe server. Its browser files are included in the project, so there is no separate client build or server to start. Run FitMe as usual:

```bash
cd server
python -m fitme.server --root . --port 8080
```

Then visit `http://localhost:8080/upgrade`. The existing app remains at `/app`. The build icon submits an avatar job; choose one catalogue outfit and submit a fitting job, optionally with a 10-second ramp walk. The notifications panel tracks jobs submitted from the current browser. Fitting and video generation require the configured Blender/FFmpeg runtime; a submitted job is not a guarantee that it will succeed.

### Missing Python modules during avatar creation

SciPy and Warp are required server dependencies, not browser dependencies. If an avatar job reports `No module named 'scipy'` or `No module named 'warp'`, stop the server and install the server package into **the same Python environment** used to run it:

```bash
cd server
# Activate the same virtual environment used to start the server, if applicable.
python -m pip install -e .
python -c "import sys, scipy, warp; print(sys.executable, scipy.__version__, warp.__version__)"
python -m fitme.server --root . --port 8080
```

Then submit a new avatar job; old failed jobs do not restart automatically. If only Warp is missing and the other dependencies are already installed, `python -m pip install warp-lang==1.20.1` is a targeted repair (the import name is `warp`, but the package is `warp-lang`). The equivalent targeted SciPy repair is `python -m pip install scipy==1.17.1`. The upgrade notifications panel has a pipeline-log view with a dependency-presence check; presence alone does not verify binary compatibility. A package installed into a different Python or virtual environment will not fix the server.

For developers changing the upgrade frontend, Node.js 20.19+ or 22.12+ is needed to regenerate the checked-in browser files: run `npm ci && npm run build` in `avatar-ui/upgrade`, and include the updated `built/` files with the source changes. OBJ files are read directly from `avatar-ui/upgrade/assets-obj/` by the Python server; they are not duplicated in the bundle.

## Pages and layout

| Path | What |
| --- | --- |
| `/` | Front door: redirects to `/avatar/` (the one SPA) |
| `/app` | Redirects to FitMe Core (`/avatar/?view=core&tab=library`); the legacy thin client retired 2026-12-30 |
| `/brain` | Redirects to Studio/Brain (`/avatar/?view=studio&tab=brain`, canvas port) |
| `/page` | Redirects to Studio/Page; `/page?embed=1` still renders the DB-backed gallery document that route iframes |
| `/upgrade` | Redirects to Studio/Upgrade; the bundle itself is served at `/upgrade/` (OBJ models under `/upgrade/assets-obj/`) |
| `/avatar/` | The single UI module (built `avatar-ui/dist` when `FITME_AVATAR=1`): AppShell nav rail over FitMe Core (Library/Builder/Fitting), FitMe Studio (Pipeline/Brain/Upgrade/Page) and the Edna Dock/Watch — one Zustand store, one `/v1/events` stream, one gateway token |
| `/v1/events` | Canonical SSE event stream (pipeline, conversation, HITL decisions) |
| `/v1/agent/runs` | Graph runs + HITL decision API (requires `FITME_V1_AGENT=1`) |
| `/api/health`, `/api/ready`, `/api/runtime` | Liveness, readiness and runtime probes |
| `/api/avatars`, `/api/gallery`, `/api/jobs`, `/api/agent/run`, `/api/uploads` | The REST API |

```
server/fitme/     Python package — server (API, queue, DB, static), agent (orchestrator),
                  body, garment, blender (worker templates), photo, video,
                  pipeline_docs, contracts; pattern_first/ + garment pattern modules
                  are the quarantined pattern lab
avatar-ui/        The single React SPA (AppShell: Core + Studio + Edna Dock/Watch); built dist served at /avatar/.
                  avatar-ui/upgrade/ holds the upgrade bundle + OBJ models served at /upgrade/
android/          Thin WebView wrapper over the same SPA build (host/LAN server URL in gradle.properties)
server/tests/     pytest suite
server/tools/     Previews and shop/dev utilities (run from server/)
tools/pattern-reference/  Offline FreeSewing reference generator (pattern lab)
docs/             Categorized documentation (BRD/HLD/LLD spine + architecture, operations, guides, quality, specs, references) — index: docs/README.md
infra/            weights.lock — pinned ML weight files and their provisioning status
Dockerfile.*      Monolith (Dockerfile.server) plus split images: api, worker, body, video, web
docker-compose.yml  Services and profiles
```

Selected environment variables: `FITME_LLM_URL`/`FITME_LLM_MODEL` (agent advisor endpoint; `OLLAMA_HOST`/`OLLAMA_MODEL` honoured as fallbacks; Ollama by default, rules fallback), `EDNA_MCP_URL`/`EDNA_MCP_TOKEN` + `FITME_EDNA_ENABLED=1` (consult the Edna garment MCP service as the agent advisor — persistent session with heartbeat/reconnect; see `.env.example`), `FITME_EDNA_ADVISORY=1` (attach Edna stitching advice to `fashion_check.json`; never changes the publish verdict), `SUPABASE_DB_URL` (Edna's corpus brain runs in-process inside fitme when set — `FITME_EDNA_MODE` is no longer consulted; the remote MCP adapter remains for external interop; see `docs/architecture/unified-architecture.md`), `FITME_AGENT_ENGINE` (`graph` default, `machine` = legacy rollback), `FITME_V1_AGENT=1` (enables `/v1/agent/runs`; `/v1/events` is always on), `FITME_GATEWAY_TOKEN` (when set, `/v1/*` requires Bearer/`X-FitMe-Token`/`?token=`; empty = trusted-network posture), `FITME_EVENT_BRIDGE` (split-topology `jobs.db` → `/v1` bus bridge; empty = auto), `FITME_MEMORY_STORE` (`sqlite` default | `pgvector` episodic memory), `FITME_EDNA_SERVE_MCP=1` (serve Edna's MCP tools from fitme on :8766, replacing Edna's standalone `mcp` container), `EDNA_UI_ORIGINS` (comma-separated browser origin allowlist for the Edna UI; empty = allow all), `FITME_SLOT_BACKEND=file` + `FITME_SLOT_LEASE_DIR` (cross-process GPU slot leases on a shared volume, used by the split profiles), `FITME_STATIC_ORIGIN` (the API 302s static GETs to an external static host), `FITME_API_ORIGIN` (the web server's `/api` proxy upstream), `FITME_YOLO_POSE_WEIGHTS`/`FITME_SAM_WEIGHTS` (local video-ML weights).

## Documentation

| Need | Doc |
|---|---|
| Business requirements (as built) | [docs/brd/BRD.md](docs/brd/BRD.md) |
| System design (HLD) | [docs/hld/HLD.md](docs/hld/HLD.md) |
| Module design + complete operation flows (LLD) | [docs/lld/LLD.md](docs/lld/LLD.md) |
| Every route/process/config (inventory) | [docs/operations/complete-reference.md](docs/operations/complete-reference.md) |
| Install and day-to-day operations | [docs/guides/INSTALL.md](docs/guides/INSTALL.md) · [docs/operations/runbook.md](docs/operations/runbook.md) |
| All docs, categorized | [docs/README.md](docs/README.md) |

## Make an avatar

Lengths are in centimetres and weight is in kilograms. Sex, age and height are required, and every other size you add makes the body closer to the person. [How to measure](docs/guides/measurements.md) lists all of them.

```bash
fitme-avatar --sex female --age 28 --height 160 --weight 56 --chest 88 --waist 72 --hip 96 --id sample
```

This writes three files to `avatars/sample/`:

| File | What it is |
| --- | --- |
| `avatar.glb` | Life-size avatar with a skeleton. Opens in any glTF viewer |
| `measurements.json` | Every size on the avatar, which ones were typed or estimated, how well they match, and the check of the finished file |
| `body.npz` | The exact body, used by later stages |

It takes 10 to 30 seconds on a two-core machine. The first run takes about a minute longer and stores 0.8 GB in `~/.cache/anny`.

The body is fitted on the CPU, so `gpu_memory_mb` in `measurements.json` should be 0 on a PC with an NVIDIA card. It is `null` where the driver can't be asked.

The command ends with code 0 when the avatar matches the sizes, 3 when it was made but some sizes can't be true together, 2 when the input is refused (nothing is written), and 1 if something broke.

To see avatars as a picture:

```bash
python server/tools/preview.py avatars/sample/avatar.glb --out preview.png
```

`avatars/` holds people's bodies, so Git ignores it.

## Make the garment library

```bash
cd server
python -m fitme.library --list                 # 242 sizes across 160 garments
python -m fitme.library young-adults-male-polo-shirt
python -m fitme.library --wave 1 --workers 2   # a whole wave
```

Every garment is cut from our own patterns, settled on its mannequin through
cloth simulation, checked (nothing clipped, no missing details) and
photographed. Each outfit lands in `gallery/<outfit-id>/`:

* `outfit.json` — the template file: status, faults, fit numbers, fingerprint.
* `thumbnail.jpg` — front and back, with plain underwear drawn where the
  garment would otherwise show bare skin.
* `pattern.svg` — the real-size sewing pattern in millimetres.

`gallery/library.json` indexes them all. A build whose code and size chart
haven't changed is skipped, so a second run is instant. The command ends with
code 0 when everything passed, 3 when some outfits need review (their `faults`
say why), 2 when the input is refused, and 1 if something broke.

`gallery/` is generated output, so Git ignores it. One garment takes about a
minute; a wave of 141 sizes takes hours.

## Fit an outfit on a person

```bash
cd server
python -m fitme.fitting --avatar avatars/sample --outfit young-adults-male-polo-shirt
python -m fitme.fitting --body my-body.npz --sex female --age 30 \
    --outfit young-adults-female-formal-shirt --mode custom_tailored --ease chest=2
```

Two fit modes, as the catalogue declares. `auto_size_tier` (the default) sizes every piece
separately, so a small shirt with medium trousers is fine; `custom_tailored` cuts on the wearer,
with `--ease PART=CM` setting the ease by hand (chest, waist, hip, thigh, arm, calf). Each
fitting writes into `fits/`:

* `output2.glb` — the dressed avatar for 360° viewing, textures packed in.
* `fit_reconciliation_report.json` — what was asked for, what was cut and how the cloth sits:
  stretch, clearance and tension/clearance zones per body zone.
* `thumbnail.jpg` and `pattern.svg`, as the library writes them.

The same exit codes as `fitme.library`: 0 passed, 3 a person should look, 2 bad input, 1 broke.
A fitting takes one to two minutes.

## Run Blender as a service

Everything Blender does goes through one JSON job specification and one worker:

```bash
cd server
python -m fitme.worker job.json          # run one job, write telemetry.json
python -m fitme.worker --check job.json  # validate the job and stop
python -m fitme.worker --probe           # which render engine this machine can use
```

A job names its template (`avatar_build`, `garment_validate`, `outfit_fit`, `walk_bake`,
`walk_render`, `studio_render`) and fills in the sections it needs: identifiers, geometry
inputs, fit controls, simulation controls, render controls, and outputs and telemetry. An
`avatar_build` job may instead carry a `person` directly; then the body is fitted on the CPU
first (the `fitme.avatar_job` template) and registered as an avatar when the job finishes.
The worker validates it, runs the template in headless Blender and writes `telemetry.json` —
status, clipping vertex count, a bounding-box check, keyframe samples and the render settings
used — plus a `manifest.json` listing every output file with its size and hash. Exit codes:
0 passed, 3 a person should look, 2 the job was refused, 1 it broke.

`studio_render` uses the canonical studio scene (1 unit = 1 m, neutral ramp backdrop,
three-point light). The render engine resolves per machine: EEVEE when `FITME_EEVEE=1` says it
runs here (`--probe` tests that for you), otherwise Cycles on an OptiX card, otherwise Cycles
on the processor — and the choice lands in the telemetry.

## Test

```bash
cd server
pytest
```

This builds real avatars and settles real garments, and takes about five minutes; it needs the full install above (Blender + torch). Tests that only touch contracts, static serving, leases, the DB split, the unified gateway, dense memory or the Edna registry run anywhere (no GPU/Blender needed), as does the avatar-ui vitest suite (`cd avatar-ui && npm test`).
