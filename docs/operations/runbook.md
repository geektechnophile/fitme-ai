# FitMe AI — operations runbook (v1 baseline)

Everything runs on one machine — the shopper's Ubuntu PC. No cloud, no accounts. The
phone (or any browser) talks only to the local server.

## 1. Install and start

```bash
cd server
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[test,video]"
python tools/make_stubs.py          # only on machines without X11/GL (CI, sandboxes)
export LD_LIBRARY_PATH=stubs        # only when using the stubs
python -m fitme.server --probe      # pre-flight: bpy, eevee, ffmpeg, cuda, gpu memory
python -m fitme.server --port 8080  # serve; the thin client is at http://<host>:8080/app
```

`/` redirects to `/app`. Thin mobile client: `/app`. Edna avatar UI: `/avatar/`
(built `avatar-ui/dist` + `FITME_AVATAR=1`; PLM workspace at
`/avatar/?view=library|builder|fitting|pipeline`). REST contract: the docstring
at the top of `fitme/server/api.py`; system inventory: `docs/operations/complete-reference.md`.

## 2. Model weights and the local LLM

| What | Where | Needed for |
|---|---|---|
| `yolo11n-pose.pt` | `server/` (or `--pose-weights`) | video pose QC (falls back to classical QC without it) |
| SAM 2 / RVM weights | their standard cache | video segmentation refinements |
| Ollama + `qwen2.5:3b-instruct-q4_K_M` (or 7B) | `http://127.0.0.1:11434` | the agent's repair advisor (Slot 0) |

The agent runs fully with deterministic rules when Ollama is absent — the model only
advises. **`keep_alive=0` is enforced on every call**: the LLM is evicted before any GPU
stage starts (the slot gate in `fitme/agent/slots.py` fires the hand-off). Never run the
LLM resident while workers are on the card; the 8 GB budget assumes Slot 0 is empty.

## 3. The slot budget (NFR-01)

Slots 0–7: 0 orchestrator LLM, 1 pose QC, 2 segmentation, 3 body fit, 4 photo build,
5 walk bake, 6 walk render, 7 video assembly. **One GPU stage at a time** — the job queue
and the agent share one gate. Profile the machine any time:

```bash
python -m fitme.agent profile --root . --slots 3,4      # add 5,6 for the walk stages
```

The report (`<root>/jobs/profile-report.json`) gives peak VRAM/RAM per slot against the
8192 MB ceiling. GPU numbers come from `nvidia-smi` (it sees the worker subprocesses).
Re-run on the target PC after any driver or Blender change.

## 4. What the agent does (graph engine, default)

`python -m fitme.agent run --workflow A|B|C …` (or `POST /api/agent/run` from the client).
Runs execute on the graph orchestrator (typed tools, slot leases, bounded
self-repair, episodic memory); `POST /api/agent/run` submission counts as the
HITL approval for gated walk stages. `FITME_AGENT_ENGINE=machine` restores the
legacy `Orchestrator` path verbatim (rollback switch). For direct HITL control,
set `FITME_V1_AGENT=1` and use `POST /v1/agent/runs` +
`POST /v1/agent/runs/<id>/decision`.

- **A** — 360° video → avatar (Slots 1–3). A rejected capture (blurry, dark, cut off)
  stops gracefully with recapture guidance — the same clip never retries.
- **B** — outfit photo → gallery asset (Slot 4). Photo QC rejects bad shots with guidance;
  clipping/manifold faults re-bake with a bumped collision margin and cloth substeps.
- **C** — avatar + outfit → Output 2, then Output 3 (`--walk`): fit (Slot 3), walk bake
  (Slot 5), walk render + stitch (Slots 6–7). Blanks/framing/exposure problems re-render
  only the affected cut with adjusted camera distance and exposure.

**Hard cap: 2 automated repairs per failing stage** (attempts = repairs + 1;
`--max-retries` on the legacy engine). After that the
stage escalates into `agent_log.json` and the job ends `NEEDS_REVIEW` — a person looks,
nothing loops, nothing crashes.

## 5. Data, backup and retention

One data root (`<root>` = `server/` in development):

| Folder | Contents | Backup | Retention |
|---|---|---|---|
| `avatars/` | `body.npz`, `measurements.json`, `avatar.glb` | yes — irreplaceable user data | keep forever; delete only at the user's request (GDPR-style erasure: delete the folder + the `avatars` row) |
| `gallery/` | catalogue + photo-built outfits (`outfit.json`, `outfit.glb`, `thumbnail.jpg`) | yes for `photo-*` folders; catalogue is regenerable | keep; a re-uploaded photo rebuilds in place (idempotent `photo_id`) |
| `jobs/` | `job.json`, telemetry, outputs 1–4, `agent_log.json` | optional (logs) | retain 30 days, then prune folders whose jobs are terminal; keep `telemetry.json`/`agent_log.json` rows in `app.db` |
| `uploads/` | staged capture videos and photos | no | prune to 7 days — they are inputs, already folded into the outputs |
| `app.db` | users, avatars, outfits, catalogue, Edna registry (unified store) | yes — small | keep forever |
| `jobs.db` | job queue + events, HITL checkpoints, episodic memory | yes — with `app.db` | keep forever |

A backup is a copy of `app.db`, `jobs.db`, `avatars/` and `gallery/`:

```bash
tar czf fitme-backup-$(date +%F).tar.gz server/app.db server/jobs.db server/avatars server/gallery
```

## 6. The thin client

`/app` is a mobile-first web client — one HTML file, one JS file, one CSS file. Screens:
base confirmation, 360° capture upload, outfit photo upload (front + optional back),
fit mode (Auto Size-Tier / Custom-Tailored + ease), gallery browser, job progress (SSE),
and the four output viewers (Output 1 `.glb` + measurements, Output 2 `.glb`, Output 3
`.mp4`, Output 4 `.glb`). **Zero ML/3D compute runs on the device** — every mesh, frame
and number is produced on this machine; the client only fetches and renders results.

The Expo-vs-Capacitor decision stays open; this web client is the shared core either
shell would wrap (a WebView pointing at `http://<host>:8080/app`). Runs on iOS Safari
and Android Chrome as-is; add to home screen for a full-screen app feel.

## 7. v1 sign-off checklist

Run these on the target PC before calling v1 done:

- [ ] `python -m fitme.server --probe` — bpy/eevee/ffmpeg/cuda all green; GPU model recorded
- [ ] `python -m fitme.agent profile --root . --slots 3,4,5,6` — `within_budget: true` with
      real VRAM numbers (≤ 8192 MB peak)
- [ ] Workflow A on a real phone capture → Output 1, accuracy vs tape measured
- [ ] Workflow B on a real garment photo (front-only and front+back) → Output 4 in gallery
- [ ] Workflow C with `--walk` → Outputs 2 and 3, watched start to finish
- [ ] All four journeys repeated from the phone client on **iOS** and **Android**
      (§6) against this server
- [ ] Induced failure drill: blurry clip → guidance; clipping garment → healed re-bake;
      bad framing → healed re-render; confirm `agent_log.json` escalation when a fault
      survives two retries
- [ ] Backup script (§5) run once and restored on a second machine
- [ ] (Optional) Avatar UI at `/avatar/` answers (text + voice); workspace
      `?view=pipeline` lists jobs; `/v1/events` streams pipeline events
- [ ] (Optional) With `FITME_V1_AGENT=1`: start a gated run via
      `POST /v1/agent/runs`, approve it via `/decision`, confirm the episode lands
- [ ] Open decisions closed: body-fitting stack, walk source, GPU model, catalogue age
      range (children), carry-over drapes (abaya, kaftan, patiala), real brand size
      charts, Expo vs Capacitor

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `bpy` import fails | `python tools/make_stubs.py`, export `LD_LIBRARY_PATH=<stubs>` (dev only) |
| Jobs stuck `QUEUED` | one job at a time is by design (NFR-01); check `RUNNING` job + `agent_log.json` |
| Agent escalates immediately | read `<job>/agent_log.json`; the faults list names the stage and attempt history |
| Video intake rejected | follow the guidance codes (`BLURRY`, `UNDEREXPOSED`, `NO_PERSON`, …) and recapture |
| OOM on the card | run the profile (§3); if a single stage peaks above budget, lower `render_samples`/`pixels` or `cloth_substeps` in the request |
| EEVEE exits 134 | driver issue; `auto` falls back to Cycles — check `--probe` (`FITME_CYCLES=1` forces Cycles, `FITME_EEVEE=1` forces EEVEE) |
| EEVEE renders but the job is slow | check `--probe`'s `eevee_renderer`: llvmpipe/softpipe means EEVEE runs on the processor — `auto` rejects it and takes Cycles on OptiX/CUDA when the card offers one; `chosen` in the probe is what jobs will use |
| `/v1/*` returns 401 | `FITME_GATEWAY_TOKEN` is set on the server — send `Authorization: Bearer <token>` / `X-FitMe-Token`, or `?token=` for SSE; unset the env to restore the trusted-network posture |
| Split API: `/v1/events` misses pipeline events | the jobs.db bridge is off — it auto-enables under `--no-queue`; force with `FITME_EVENT_BRIDGE=1` and check the boot log line "jobs.db event bridge tailing …" |
| Agent behaviour changed after upgrade | the graph engine is now default; `FITME_AGENT_ENGINE=machine` restores the legacy engine verbatim |
| Walk render takes minutes per frame | `auto` should pick `cycles_cuda`/`cycles_optix`; if `chosen` is `cycles` the card is hidden from Blender — check `nvidia-smi`, and that nothing sets `CUDA_VISIBLE_DEVICES=-1` |
