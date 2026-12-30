# FitMe AI — Delivery Log

What changed, why the business needs it, and which sprint delivered it. Updated before every
push. Requirements trace to `../ai_virtual_fitting_requirements.md` (FR = functional
requirement, NFR = non-functional) and `fitme_ai_plan.md` (tasks 1.x–10.x). DoD = definition
of done, the business-level acceptance test for the sprint.

---

## Sprint 1 — Avatar + Garment Build (11–12 Dec 2026)

**Business requirement** (FR-01…FR-04, NFR-01): the shopper enters measurements and gets a
lookalike body; a 2D pattern is drafted and worn by that body.

**Delivered**
- `fitme/body` — measurements from images, age/sex/growth morphs, 104-bone rig, gait.
- `fitme/garment` — pattern drafting (80% rules library), pieces, cuts, trims.
- `fitme/data` + `data/garment_catalog.json` — 160 catalogue entries (93 women, 49 men,
  18 kids) with reference images, 242 build definitions across four tier waves.
- `fitme/blender/cloth.py` — garment cut → quad mesh → cloth sim pinned on the body (Slot 2).
- Unit + integration tests, one-shot build runner.

**Evidence**: 31 measurements reproduce 80 ANSUR II adults to 0.3 cm / 0.5 kg; 8 photographed
measurements average 0.8–2.1 cm error. First garment (kids kurta) built and fitted live.

## Sprint 2 — Virtual Try-On, Batch 1 (12–13 Dec 2026)

**Business requirement** (FR-03, FR-05): every catalogue garment must build and fit correctly
— geometry, prints, seams, pockets — with automatic quality gates.

**Delivered**
- Pattern QA (outline / folds / measure checks), 16× coverage cutters, seam bindings.
- Surface and paint pipeline (prints, placement art, denim wash, metallic leathers),
  linings, finishes, edge trims.
- `seen.py` look() + studio rendering, `library.py` batch builds with fingerprint caching.
- Job spec schema + first telemetry reports (Sprint 2 data generation, `fitme/data/jobs.py`).

**Evidence**: 141-garment Wave 1 (dresses, shirts, tops, trousers, shorts, outerwear,
ethnic wear, kids, co-ords, swimwear) built 141/141 and visually reviewed on contact sheets
22 Dec 2026 — every garment correct (footie feet, co-ord sets, wrap dresses, prints, zips,
pockets, lapels). Eye check 141/141 with 0 flagged.

## Sprint 3 — Fit Accuracy + Sizes (22 Dec 2026)

**Business requirement** (FR-06, NFR-02): the right size picked automatically (S–XL or
age-based), with custom garments tailored to the shopper's measurements.

**Delivered**
- `fitme/garment/outfit.py` assemble() with per-piece fitting cut-for (crossed torso ease
  keeps all eight silhouette measurements exact).
- `fitme/garment/sizes.py` Pick decision (tier, inside measurement, margin, runner-up).
- `fitme/fitting.py` ZONES-based reconciliation: wear sim → measure → compare → heal
  (relax grid, pull pieces to target, re-simulate, verify) → `fit_reconciliation_report.json`.
- `fitme/blender/fitting.py` direct body-fit path (ease grid, bleed, weave allowance).

**Evidence** (DoD): demo woman 1.62 m / 88-72-96 — formal shirt auto size S, chest cut 91.4 cm;
custom mode chest exactly 89.0 cm = measurement + 1 cm ease. Zero faults, report schema 1.0.
Suite: 93 passed, 1 xfailed. Commit `8b90ceb`.

## Sprint 4 — Outputs 1–2 + Service Layer (22 Dec 2026)

**Business requirement** (FR-07…FR-09, NFR-03, NFR-06, Slots 1/3/4): Output 1 = garment on
the avatar, Output 2 = the shopper's own photo with the garment pasted on, delivered through
a job service the app can call.

**Delivered**
- `fitme/job.py` job spec (versioned schema, templates avatar_build / garment_validate /
  outfit_fit / studio_render, body and outfit splits).
- `fitme/worker.py` service: runs jobs headless, telemetry report (clipping, bounding-box
  sanity, keyframe samples, faults, render path), exit codes 0 pass / 3 review / 2 refused /
  1 broke. GPU probe (`--probe` — EEVEE and cycle-device detection) for the client machine.
- `fitme/blender/render.py` studio render with camera-frame fitting (no clipped garments),
  resolved engine (GPU OptiX when present, CPU here), ACES colour management.
- `fitme/blender/studio.py` — Output-3-ready scene template (grey cyclorama, three-point
  lighting).

**Evidence** (DoD): demo woman in the formal shirt → Output 1 at 1920×1080; job-service
render at 1200×1200 with all telemetry gates green. Suite: 99 passed, 1 xfailed. Commit
`5b4df3d`.

## Sprint 6 — Server, Storage, Job Queue & Outfit Gallery (22 Dec 2026)

**Business requirement** (HLD §1/§2/§7, NFR-01, FR-07/FR-09): the local server that every
later feature plugs into — one data layout, one metadata database, one FIFO job queue with a
single active GPU job, and a gallery the mobile client can browse.

**Delivered** (`fitme/server/` package, standard library only — no new runtime dependencies)
- `storage.py` — the data root: `/avatars/<id>/`, `/gallery/<id>/`, `/jobs/<id>/`, with
  name-checked paths and artifact downloads that cannot escape their folder.
- `db.py` — SQLite `app.db` (WAL): users, avatars, outfits (the gallery), jobs, job_events
  (the QUEUED → RUNNING → DONE log), fit_reports, telemetry.
- `queue.py` — FIFO queue, one runner thread = the NFR-01 single-active-job gate; jobs run
  through `fitme.worker`, so every Sprint 4 template (and the Sprint 5 walk pair) works;
  the worker's exit code becomes the job status; telemetry and fit reports are filed to the
  database alongside the artifacts.
- `api.py` — REST contract: `GET /api/health`, `GET /api/runtime`, avatars (POST builds one
  from typed measurements), jobs (POST a Sprint 4 job spec, poll, SSE at `/events`,
  artifact download), gallery (browse/filter/select/preview download), plus a small HTML
  browse page at `/` as the test client.
- `gallery.py` — seeding: every catalogue build registered (metadata + spec, `built=0`),
  every finished gallery folder read back with real assets (thumbnail, outfit.glb preview,
  pattern source, view_coverage).
- `runtime.py` — task 1.1: `python -m fitme.server --probe` (also `GET /api/runtime`)
  reports Python, CPU/RAM/disk, bpy+Blender version, EEVEE/Cycles device detection, the
  bundled FFmpeg and CUDA/nvidia-smi. Confirmed here: bpy 4.5.18 LTS, Cycles CPU, bundled
  FFmpeg, no GPU (the client-machine GPU check remains open).
- `__main__.py` — CLI: serve (`--host --port`), `--probe`, `--seed-gallery`, `--root`.
- `tests/test_server.py` — 9 tests: storage guards, job lifecycle logging, FIFO + one-at-
  a-time + crash survival, gallery seeding/filters, REST end-to-end over HTTP, avatar
  uploads, the HTML page, and the DoD dummy job through the real worker.

**Evidence** (DoD): a real studio_render job travels QUEUED → RUNNING → DONE through the
queue with its events logged and `frame.png` + `telemetry.json` filed under
`/jobs/<job_id>/` (test passes against the real worker); the seeded gallery (whole
catalogue + real Wave 1 garment previews) browses and filters on the HTML page and the
API. Suites: 117 passed, 1 xfailed.

---

## Sprint 5 — Output 3: The Ramp-Walk Video (22 Dec 2026)

**Business requirement** (FR-12–FR-14, NFR-05, Slots 5–7): after a fitting, the shopper gets a
60-second video of their own avatar walking a ramp in the garment — 1080p, four camera cuts,
the same folds and motion from every angle.

**Delivered**
- `fitme/blender/walk.py` — the walk pipeline: `cloth.bake()` cache streaming (Slot 5, one
  simulation reused by every angle), the four sequential camera cuts Front → 45° three-quarter
  → Side profile → Rear walk-away (Slot 6; the first three travel with the walker, the rear is
  static so she recedes), FFmpeg stitching into `output3.mp4` (Slot 7, bundled ffmpeg via
  `imageio-ffmpeg`), a blank/corrupted-frame gate over every frame, and per-cut telemetry.
- `tools/walk_video.py` — one-command delivery: build avatar + outfit → settle → bake the
  walk cache → render cuts → stitch. `--render-only` re-cuts from a cache without simulating.
- Job-service templates `walk_bake` / `walk_render` (fitme/job.py, fitme/worker.py) with
  video outputs and keyframe series in telemetry (NFR-06).
- `tests/test_walk.py` — 9 tests: cut plan, cache mapping, metadata, blank gate, stitching,
  job schema, worker status.

**Evidence** (DoD): demo woman 1.62 m, formal shirt auto-size — 14.5 s four-cut video at
854×480/8 fps with `blank_frames: []`, from ONE cached simulation (350 frames baked in 187 s,
reused for all cuts — folds identical across angles by construction). Suites 108 passed,
1 xfailed. The full deliverable is the same pipeline at full length:
`tools/walk_video.py --seconds 60 --every 2 --pixels 1920x1080` (processor-only rendering
takes hours; GPU minutes). RIFE interpolation (8.5) stays optional and unbundled — the
render targets 12–24 fps and any interpolator can raise it.

---

## Sprint 7 — 360° Video Intake, Segmentation & Body Fit from Video (22 Dec 2026)

**Business requirement** (FR-01…FR-04, Slots 1–3): a shopper records one short turn video on
any phone and gets a lookalike body — no tape measure, no typed measurements beyond height.
Bad videos must be refused early with instructions a non-technical person can follow.

**Delivered**
- `server/fitme/video/` — the whole intake chain: `contract.py` (one MP4/MOV + height in
  cm/in + male/female body base, validated before any pixel is touched), `qc.py` (Stage 1:
  blur, exposure, head-to-toe framing, single person, full-turn coverage), `messages.py`
  (12 fault codes → problem + what to do next), `segment.py` (Stage 2: four view masks —
  front/45°/side/rear — from the constant-speed turn; SAM 2 Tiny / Robust Video Matting plug
  in behind `segmenter()`), `fit.py` (silhouettes → tape-style girths at the heights the tape
  actually goes, arms erased via the pose skeleton, fit on Anny locked to the shopper's
  height), `pipeline.py` + `__main__.py` (CLI: `python -m fitme.video capture.json --out …
  [--expected tape.json]`, exit 0 fitted / 3 rejected / 1 broke).
- `memory.py` — VRAM/RAM snapshot + gate per stage (task 2.5): every report carries
  `slot1_pose_qc` and `slot2_segmentation` deltas and a released flag.
- `server/tools/make_turn_video.py` — the synthetic test harness (task 3.4): renders male and
  female turntable captures in Blender (constant-speed turn, front-facing at the start) with
  the generating body's own measurements written beside them as tape ground truth, plus a
  `--poor` degrader (blur, dark, head cut off).
- `server/tests/test_video.py` — 11 tests incl. a rotating-ellipse phantom whose true girths
  are known exactly (segmentation, view sampling, arm stripping, full pipeline fit + reject).
- `pyproject.toml` gains a `video` extra (mediapipe 0.10.21 with bundled pose models,
  protobuf <5, headless OpenCV, matplotlib, ultralytics).

**Evidence** (DoD): two good captures and one poor one through the CLI —
- female 1.62 m and male 1.78 m turntable renders → QC passed, four masks saved, both memory
  gates released, rigged `.glb` + `measurements.json` built at the exact stated height,
  `accuracy_vs_typed` within 0–3.6 cm (solver fidelity), **exit 0**;
- degraded capture (blurry + dark + head cut off) → rejected at Stage 1 with
  `BLURRY, UNDEREXPOSED, NO_PERSON, COVERAGE_INCOMPLETE` and four guidance messages, **exit 3**.
- Accuracy vs the generating body's tape (`accuracy_vs_expected`): shoulder breadth
  1.0–4.0 cm, hip 3.5–5.3 cm, chest 9.2–12.2 cm, waist 7.8–12.1 cm.

**Known limits (honest)** — the ±1–2 cm clause of task 3.4 is **open**: the ellipse-girth model
under-reads the squarish ribcage and over-reads the waist where the side view carries forearm
  overlap. The validation harness grades any calibration against tape JSONs today; the
  calibration itself needs videos of real people measured by tape. Suite 127 passed, 1 xfailed.
  MediaPipe Pose runs offline (bundled models); `YOLO11n-pose` weights must be dropped on the
  target machine (their CDN is not reachable from the build sandbox); SAM 2 / RVM weights
  likewise.

---

## Recovery Note — 22 Dec 2026

A sandbox snapshot reset wiped the virtual environment, stubs and generated outputs
(`gallery/`, `fits/`, lab scratch). Git history and all tracked work were intact upstream.
Restored: venv rebuilt (Python 3.11.2), git sync to `5b4df3d`, and the display-library
stand-ins rebuilt as a permanent tool — `server/tools/make_stubs.py` (was an undocumented
scratch script; it now refuses GPU-looking names and self-heals missing symbols). Run
`python tools/make_stubs.py` then `LD_LIBRARY_PATH=<folder> python …` on any machine that
lacks X11/GL. The 141-garment gallery is regenerable with `python -m fitme.library --wave 1`
(another ~6 hours of simulation) whenever the rendered files are needed again.

---

## Sprint 8 — Outfit Image → 3D Asset (Output 4) — delivered 22 Dec 2026

*Workflow B, Slot 4; FR-08, FR-09; needs Sprints 2/4/6 (all ✅).*

The full path from an outfit **photo** to a persisted, selectable 3D **`.glb`** outfit asset.
A worn photo is not a pattern, so the photo path is a *separate* pipeline from the
catalogue/typed-size path — it reads the garment from pixels, projects the photo as the
texture, and builds a fresh `Outfit` from the resulting `GarmentSpec`.

**New (additive, no engine changes):**

- `server/fitme/photo/qc.py` — image QC (task 6.1). Eight fault codes with numeric scores and
  a `recapture()` guidance map: `LOW_RESOLUTION` (min side 512), `BLURRY` (rel ≥ 0.08 & strength
  ≥ 2.5), `UNDEREXPOSED`/`OVEREXPOSED`, `NO_GARMENT`, `GARMENT_UNCLEAR` (contrast ≥ 25, area
  0.1–0.92), `OCCLUDED` (internal holes ≤ 0.12), plus `GUIDANCE`. `garment_mask()` wraps the
  Sprint 7 classical segmenter.
- `server/fitme/photo/classify.py` — photo→pattern synthesis (task 6.2). `read()` returns a
  valid `GarmentSpec` + an analysis dict: kind via rules (two-run legs → trousers, flare > 1.25
  & lower > 0.8·span → skirt, else top), colours, `solid|stripe|check` pattern, sleeve, neck
  depth, and **view coverage** (`front_only` vs `front_back`); front-only infers a symmetric
  default back panel + default fabric, front+back reads the real back silhouette and texture.
- `server/fitme/photo/texture.py` — texture projection (task 6.3). `project()` paints the photo
  onto the panel `Layout` via `Finished.picture`, preserving painted seams (a dark stitch stays
  darker) and falling back to the front photo for the back panels when no back shot is supplied.
- `server/fitme/photo/validate.py` — manifold/geometry report (task 6.4): `mesh_report()` on
  vertices + quads → manifold flag, boundary/non-manifold edge counts, degenerate faces.
- `server/fitme/photo/pipeline.py` — orchestrates the run (tasks 6.1–6.5): QC (early reject, no
  half-built artifact left behind) → `classify.read` → neutral `mannequin` → `build_job()` shells
  into headless Blender (`sys.executable -m fitme.blender.photo_garment`) → renames the workdir
  to `<gallery>/<outfit_id>/` with `outfit.json` (status, faults, size, spec, check, template,
  blender) → `library.index()` registers it → emits `photo_report.json`. `photo_id()` is an
  idempotent (re-upload-safe) hash of the name, sex, spec JSON and photo bytes.
- `server/fitme/blender/photo_garment.py` — the headless Cycles build (task 6.4): assembles the
  spec on the neutral mannequin, bakes the projected cloth, validates topology, renders a
  neutral thumbnail and exports **Output 4 (`outfit.glb`)**; returns the build report.
- `server/fitme/photo/__main__.py` — CLI: `python -m fitme.photo front.jpg [--back b.jpg]
  --out GALLERY [--sex --group --tier --kind --fabric --name]`, exit **0** (fitted) / **3**
  (rejected, guidance on stderr) / **1** (broke).
- `server/fitme/photo/__init__.py` — public `run()`.
- `server/tests/test_photo.py` — 10 tests (9 fast + 1 end-to-end Blender build).

**Evidence** (DoD): CLI on four honest flat-lay stand-ins (garment on a neutral wall, padded so
it never touches the frame) —

| Input | Outcome | kind / coverage | colour | pattern | glb / thumb | secs | exit |
|---|---|---|---|---|---|---|---|
| navy top (front) | fitted | top / front_only | #303070 | solid | ✅ / ✅ | 42.1 | 0 |
| striped top (front+back) | fitted | top / front_back | #303070 | stripe (back) | ✅ / ✅ | 41.8 | 0 |
| brown trousers (front) | fitted | trousers / front_only | #503030 | solid | ✅ / ✅ | 32.1 | 0 |
| plum skirt (front) | fitted | skirt / front_only | #703050 | solid | ✅ / ✅ | 25.6 | 0 |

Each outcome writes `outfit.json` + `pattern.svg`, re-assembles via
`assemble(spec, frame_for(mannequin(...))…)`, and `scan_built(db, root)` shows the row
`built=1, preview="outfit.glb"` — i.e. the asset is selectable for fitting. The end-to-end test
(`test_the_full_chain_makes_a_selectable_gallery_asset`) asserts exactly this.

**Known limits (honest):**
- The reader is rule-based (`read: "rules"`); a trained attribute model can replace it.
- White/very-light garments on a white or near-white backdrop sit in a known seam: contrast
  < 25 → `GARMENT_UNCLEAR`, and the segmenter opens holes at collar/placket gaps → `OCCLUDED`.
  The guidance tells the user to shoot on a contrasting background. This is correct QC behaviour,
  not a bug — a 3-D *render* of a white shirt is an adversarial input, not a real photo.
- `photo_id`/`fingerprint` are deterministic, so re-running the same photo is a no-op re-index.

Suite: **137 passed, 1 xfailed** (was 127 + 1 at Sprint 7; +10 Sprint 8).

---

## Sprint 9 — Local LLM Agent & Self-Healing QC — delivered 22 Dec 2026

*FR-15, FR-16, NFR-01, NFR-06; HLD §4/§6; Slot 0. Needs Sprints 3–8 (all ✅).*

Every worker now runs inside a bounded autonomous agent: a state machine that routes the
three workflows, holds the 8 GB VRAM slots one at a time, diagnoses failures (local LLM or
deterministic rules), repairs what it can within hard caps, and escalates the rest to a log
a person can read.

**New (additive):**

- `server/fitme/agent/llm.py` — the local quantized orchestrator client (task 9.1):
  `Qwen 2.5 3B/7B Q4_K_M` behind Ollama with **`keep_alive=0` on every call** — the model is
  evicted the moment it answers and `unload()` is fired by the slot gate before any GPU
  stage (Slot 0 hands off to Slots 1–7). `diagnose()` returns one decision from a fixed
  allowlist (`pass|retry|repair|escalate`) and every suggested repair value is clamped to
  the job schema — the model advises, it can never invent an action or vote a failing QC
  into a pass. A deterministic `Rules` advisor replaces it whenever no model is up.
- `server/fitme/agent/slots.py` — sequential slot locking (tasks 9.2, NFR-01): Slots 0–7
  (LLM, pose QC, segmentation, body fit, photo build, walk bake, walk render, video
  assembly), one GPU stage at a time, shared by the job queue and the agent, with per-slot
  peak VRAM/RAM tracking and the 8192 MB ceiling verdict.
- `server/fitme/agent/qc.py` — the self-healing QC policy: **pre-render fit QC** (9.3,
  penetration / exploding cloth / manifold faults → bounded re-bake: `cloth_substeps` ×1.5
  cap 40, `collision_margin` ×1.3 cap 0.02) and **post-render video QC** (9.4, head/feet
  framing, exposure and black/corrupted frames per camera cut → re-render just the affected
  frame span with `distance_scale` 1.15/0.87 and `exposure_ev` ±0.75).
- `server/fitme/agent/machine.py` — the state machine (9.2, 9.5): **Workflow A** video→avatar
  (Slots 1–3), **Workflow B** photo→asset (Slot 4), **Workflow C** fit→walk video (Slots
  3, 5, 6, 7); routing, status events, error containment, a **hard cap of 2 automated
  retries per stage**, and escalation entries in `agent_log.json`. `serve()` is the
  `POST /api/agent/run` thread body.
- `server/fitme/agent/profile.py` + CLI `profile` — peak VRAM/RAM across the slots (10.4's
  tool, shared with Sprint 10): real worker jobs per slot under the gate with 200 ms
  `nvidia-smi` sampling (it sees the subprocesses).
- `server/fitme/agent/__main__.py` — `python -m fitme.agent {probe,run,profile}`; exit
  codes follow the system: 0 fitted, 3 needs review/rejected, 1 broke, 2 bad input.
- Engine repairs routed through the job contract: `walk_render` gained `frame_spans`,
  `distance_scale`, `exposure_ev` (re-render the affected cut only), `WalkControls.repair`
  in `fitme/job.py`, sim override flags on `fitme.photo`/`fitme.fitting`, and
  `python -m fitme.blender.walk` gained its missing `__main__` entry (the agent's journey
  caught that gap: the template only ever ran in-process before).

**Evidence** (DoD — induced failures, autonomous diagnosis, bounded retry, clean recovery
or graceful failure):

| Induced failure | What the agent did | Result |
|---|---|---|
| Blurry/dark/head-cut capture (`lab/captures/poor/turn.mp4`, Workflow A) | diagnosed `BLURRY, UNDEREXPOSED, NO_PERSON`, guidance, **no retry** (the clip will not improve) | graceful reject, **exit 3**, 1 attempt, 0 escalations |
| Garment photo dark + blurred (Workflow B) | photo QC faults surfaced, no retry | graceful reject, **exit 3**, 1 attempt |
| Good flat-lay photo (Workflow B) | built + registered the gallery asset | fitted, **exit 0** |
| Photo-built outfit on a typed avatar (Workflow C, `--walk --seconds 3`) | fit fitted (46.6 s); walk bake fitted (134 frames, 91.9 s); walk render attempt 1 found `side_profile` + `rear_walk_away` cut off at the edge → re-rendered **only frames [34,67)** at `distance_scale 1.15`; attempt 2 clean | **fitted**, exit 0, 393 s total, 0 escalations — Outputs 2 (`output2.glb`) + 3 (`output3.mp4`) |
| Clipping / exploding cloth (unit: pre-render fit QC) | bump `cloth_substeps`/`collision_margin` within schema caps, re-bake | healed or escalated after exactly 3 attempts (1+2) |
| Black frame + head cut off + underexposed side cut (unit: post-render video QC) | named the failing cut's frame span, pulled camera back 1.15×, +0.75 EV | re-render of `[4,8)` only; well-framed cut untouched |
| Stage raising "cuda out of memory" | contained, retried within the cap, escalated | `broke` outcome + escalation log entry — never a crash loop |

Advisor hand-off: `probe` reports the advisor (`rules` here, `ollama` with the model
installed) and the gate peak report.

One real defect the live journey caught and the run fixed before sign-off: the first
framing metric used a whole-frame background reference, so the sky gradient registered as
"figure" and every walk cut was permanently "cut off at the top" — the repair loop re-shot
all four cuts three times (same 1.15× pull-back each attempt) and correctly escalated
within the cap instead of looping forever. The metric now uses per-row side-margin
backgrounds (the video segmenter's trick) and repairs **compound** across attempts
(1.15× → 1.32× → 1.52×), so a fault that survives one bump gets a bigger one — bounded by
the same hard cap. With the fix, well-framed cuts pass untouched and genuinely tight cuts
heal in one repair.

Suite: **154 passed, 1 xfailed** (+17 tests).

---

## Sprint 10 — Thin Mobile Client & E2E Hardening — delivered 22 Dec 2026

*Full FR-01–FR-16 / NFR-01–NFR-06 verification pass; needs all earlier sprints.*

**New:**

- `client/` — the thin mobile client at **`/app`** (tasks 10.1, 10.2): one HTML/JS/CSS
  bundle, mobile-first. Screens: height & gender base confirmation (builds Output 1),
  360° video capture upload, outfit photo upload (front + optional back), fit mode selector
  (Auto Size-Tier / Custom-Tailored + ease), gallery browser, job progress (live SSE), and
  the four output viewers — `<model-viewer>` 3D pan/zoom for Outputs 1/2/4, native player
  for Output 3, measurements summary. **Zero ML/3D compute on the device**: the client only
  uploads bytes and renders results the server produced.
- Server contract for the client: `POST /api/uploads` (raw capture/photo bytes, 512 MB),
  `POST /api/agent/run` (one workflow run as a tracked job with live events),
  `GET /app/*` (allowlisted static files only), artifact listings on job records,
  `db.add_event()` for the agent's stage updates.
- `docs/runbook.md` (task 10.5): install, model weights, the slot budget and LLM hand-off,
  agent behaviour and retry caps, **backup/retention rules** for `/avatars` (keep forever,
  erasure on request), `/gallery` (photo assets kept, catalogue regenerable), `/jobs`
  (30-day prune), `/uploads` (7-day prune) and `app.db` (backed up), the **v1 sign-off
  checklist**, and a troubleshooting table.

**Evidence** (DoD):

- API journey tests (`tests/test_client.py`) drive exactly what `app.js` calls, in order:
  screens served from `/app` (traversal blocked, allowlist enforced), upload → agent run →
  SSE events (`QUEUED→RUNNING→DONE`) → artifact fetch (`outfit.glb`, `agent_log.json`),
  gallery browse + artifact serving, and every malformed request refused (400).
- The four real journeys ran through the agent CLI in the sandbox (see §Sprint 9 table):
  **Output 1** (avatar build via the profile's worker job, exit 0, 1.6 s), **Output 2**
  (fit stage, `output2.glb`, 46.6 s), **Output 3** (walk bake 134 frames + render + stitch,
  `output3.mp4`, with one per-cut repair cycle that healed cleanly), **Output 4** (photo
  asset `photo-female-*` in the gallery, exit 0, 42 s). Full Workflow C with `--walk`:
  **fitted in 393 s, 0 escalations**.
- VRAM profile (`python -m fitme.agent profile --root . --slots 3,4`): real worker jobs —
  `avatar_build` exit 0 (1.6 s, RAM peak 1.0 GB), `garment_validate` exit 0 (27 s, RAM peak
  1.3 GB) — `within_budget: true`, `gpu_present: false`. **The real ≤8 GB verdict runs on
  the target PC's card** (the tool reads `nvidia-smi` per 200 ms there).
- **Open clause (like Sprint 7's accuracy clause):** physical iOS/Android device runs
  (10.3) and the real-GPU profile (10.4) await the shopper's hardware. The runbook's §7
  checklist closes both on site. The Expo-vs-Capacitor decision remains open — the web
  client is the shared core either shell wraps.

Latency benchmarks observed in the sandbox (2 CPU cores, Cycles CPU, no GPU): photo→asset
42 s, fit→Output 2 ~47 s, walk bake (3 s walk) 62 s, avatar build 1.6 s.

---

## Docs + Android APK shell — 22 Dec 2026

*Completes the install/build/run story for the two shipped front doors (browser + APK).*

- **`docs/INSTALL.md`** — the complete step-by-step guide: prerequisites, server setup
  (venv, pinned extras, mediapipe fallback, headless stubs), optional weights + Ollama,
  probe/seed/run, the four browser end-to-end journeys, the APK build path (Android
  Studio or CLI), APK install (adb or file), LAN/firewall notes, a smoke checklist and
  troubleshooting.
- **`client/android/`** — the APK shell the guide builds: a minimal Android project
  (Gradle 8 / AGP 8.5, JDK 17, minSdk 24) with **one Activity, one system WebView, zero
  third-party libraries**. The server URL is baked in from `gradle.properties`
  (`fitme.server=…/app`); `gradle assembleDebug` (or Android Studio) produces
  `app/build/outputs/apk/debug/app-debug.apk`. This is the v1 answer to the
  Expo-vs-Capacitor question: a WebView shell wraps the shared web client with the
  fewest moving parts; either framework can replace it later if store distribution or
  native plugins become a requirement.
- `client/app.js` — offline-LAN fallback: if the CDN `model-viewer` component did not
  load, the 3D pane degrades to a hint + download link instead of a dead screen.
- First-run fix (from the user's machine): Ubuntu 24.04/WSL ships Python 3.12 only and
  the venv silently grabbed it — `pip` then refused the install (`bpy` 4.5 exists only for
  CPython 3.11). §2 of the guide now installs 3.11 from deadsnakes first, checks
  `python --version` before installing, and §8 quotes the exact error.
- Second first-run fix: `import bpy` died on `libSM.so.6` — the bpy wheel is linked
  against the X11/GL runtime a minimal WSL lacks. §2 now installs the real libraries
  (`libsm6 libice6 libxext6 libxrender1 libxi6 libgl1 libegl1 libxkbcommon0 libxxf86vm1
  libglu1-mesa`) on desktop/WSL first and keeps the `tools/make_stubs.py` stand-ins as the
  true-headless fallback; §8 quotes the error.
- First user-journey bug (Workflow C "Fit it"): `"[object Object]" is not valid JSON` —
  the client `JSON.parse`ed `outfit.spec`, but `GET /api/gallery` already returns `spec`
  parsed, and seeded catalogue rows carry `status: "pending"` plus a spec, so every row
  took the photo-outfit branch. Fixed on both sides: `app.js` parses only strings and
  sends `outfit` + `spec` together; `machine._fit_target` resolves the target properly —
  catalogue id when `find_outfit` resolves it (entry size categories intact), otherwise
  the row's spec (photo-built assets). Regression test added. User machine report at this
  point: WSL2, RTX 4070 Laptop 8 GB, CUDA + EEVEE green (chosen), 32 threads, 16.6 GB RAM.
- Install FAQ: **no Blender app is ever installed** — the `bpy` pip wheel is Blender 4.5
  LTS as a Python library (stated at the top of `docs/INSTALL.md` so nobody installs the
  desktop app expecting the workers to use it).
- First live-server bug (Workflow C "Fit it" → job **REFUSED** with only `job.json`):
  two integration defects the unit tests' fakes masked. (1) `db.submit_job` puts agent
  runs in `QUEUED` and the FIFO queue's `next_queued` grabbed any queued row — the
  worker's job-spec validator refused the agent request (exit 2 = REFUSED).
  `next_queued` now excludes `agent_*` templates and `agent_run` marks the row RUNNING
  at once. (2) The API thread called `agent(request, job_id, folder)` but production
  `serve(db, request, job_id, folder)` needs the db — the thread died with a TypeError;
  the default binding now passes the db and wraps the thread so it can never die
  silently. Two regression tests: an active worker queue never executes an agent run
  (while plain jobs still flow), and the default binding reaches `machine.serve`.
- Client UX (user requirement): **live progress bar per agent job** on the Jobs screen —
  the bar advances per pipeline stage from the SSE event stream (`stage X attempt N`),
  with plain-language stage captions and red bars on failure; SSE replays history so a
  page reload catches up, and the list polls every 5 s. **The created avatar leads the
  Outputs screen** (photo, sex/age/height/chest/waist/hip, newest-first with a badge)
  with "View body (Output 1)" and "Fit outfits on this avatar" shortcuts.
- Client UX batch 2 (user requirement): (1) **human weight as an avatar parameter** —
  the Base form gains a weight field (kg/lb), the video journey passes it through the
  capture contract into `Person(weight=…)` (BMI-plausibility checked), it lands in the
  stored measurements and shows on the avatar card. (2) **Cancel + Delete everywhere** —
  `POST /api/jobs/<id>/cancel` stops a live run (cooperative stage checkpoints +
  terminate of the running child process, agent and worker alike; a CANCELLED status is
  sticky and no runner can overwrite it), `DELETE /api/jobs/<id>` (409 while live),
  `DELETE /api/jobs/<id>/artifacts/<name>` (single files, e.g. a video),
  `DELETE /api/avatars/<id>`, `DELETE /api/gallery/<outfit_id>` — all with confirm
  dialogs in the Jobs and Outputs screens. (3) **digital percentage** next to every
  progress bar. (4) **Log button per agent job** → live log window (event story with
  stage names, per-attempt results and durations — the agent sink now writes
  `stage <name> …` lines instead of dropping the stage name), newest 10 lines, scrolling
  up loads 10 more each time, Copy button (with clipboard fallback for plain-http LANs).
  Also fixed: `GET /api/jobs` now lists each job's artifacts (the Outputs "My jobs'
  artifacts" list was silently empty before).
- First-run bug batch (user screenshot, Outputs screen): (a) avatar cards showed
  `chest ? · waist ? · hip ?` and a broken photo — the build's derived girths were
  discarded and base avatars carry no image at all; the record now keeps the build's
  fitted measurements (folder `measurements.json` heals older rows) and the card shows
  a clean initials placeholder when there is no photo. (b) "View body" was a silent
  dead button when the model-viewer CDN didn't upgrade (`.src` on an unknown element)
  and the viewer sat below the fold; it now sets the `src` attribute, scrolls to the
  viewer, listens for the viewer's error event and states the situation in
  `#viewer-note` (with the Download link always working). (c) the fit screen's outfit
  dropdown could vanish silently (single Promise.all, no states) and the avatar preset
  raced a blind 300 ms timeout; selectors now load independently with visible
  loading/empty/error states and counts, a type-to-filter box narrows the 242-outfit
  catalogue, and "Fit outfits on this avatar" presets through a queued value instead of
  a timeout. Verified end-to-end with a jsdom harness (`lab/ui-check/`, gitignored)
  driving the real index.html + app.js against a live server.
- First-run bug batch 2 (user screenshot, empty dashboard): (a) **DELETE over HTTP
  answered 501** — `make_server`'s handler only had `do_GET`/`do_POST`, so the app-layer
  delete routes were unreachable from a browser while `dispatch()`-level tests stayed
  green. `do_DELETE`/`do_HEAD` added (HEAD sends headers only) and a real-HTTP
  regression test now covers cancel/delete/HEAD through a live socket — the exact gap.
  (b) **Empty outfit list** — the server's `--root` defaults to `./fitme-data` relative to
  the current directory and `--seed-gallery` seeds-and-exits, so a restart from another
  folder silently opened a fresh empty database (no outfits, avatars or jobs). The
  server now seeds the 242-row catalogue itself whenever the data folder is fresh,
  prints the **absolute** data path at startup and on `--seed-gallery`, and
  `docs/INSTALL.md` carries a "the data folder is everything" note.
- Job progress (user report: "every job stuck at 63%"): (a) 63% = two of three stages
  started — the bar sat through `walk_bake`, a monolithic subprocess with zero events;
  stages now heartbeat every 30 s ("attempt 2 still working — 90s") and `run_walk`
  reports live file/frame counts through a `note()` channel, so the card caption moves
  and hang-vs-slow is visible; stage labels corrected (`walk_bake` = baking the cloth
  simulation, `walk_render` = rendering the walk video). (b) The self-healing loop ran
  **bit-identical retries**: `run_fit` never reported the `sim` it used, so qc.py
  recomputed the same `collision_margin 0.0039` every time and `apply_sim` set the
  value it already had (user log shows the same REPAIR twice). `run_fit` now reports
  the effective sim values so repairs compound (0.0039 → 0.00507 → …), and the
  Orchestrator stops when a repair would change nothing (escalating instead of
  rerunning the same job). (c) Every job card shows **start time and total duration**
  ("started 04:38 · took 2m 13s" / "running 2m 13s").
- Performance (user: "max 3 mins to render a video", walk_render ran 55+ min): the walk
  video never touched the GPU. Three stacked defects — (a) `auto` only chose EEVEE with
  an `FITME_EEVEE=1` env opt-in instead of following the machine probe; (b) the walk
  template ignored `render.resolve()` entirely and passed `engine=None` for `auto`;
  (c) `walk_render` hardcoded `scene.cycles.device = "CPU"`. Now `auto` takes EEVEE
  whenever a safe child probe proves it works (answer cached on disk), then OptiX, then
  CPU; the walk render gets the resolved engine AND device; EEVEE honours the sample
  budget; the report records engine/device/notes so logs prove what ran. Also the
  workers were pinned to one core (`OMP_NUM_THREADS=1`) on a 32-thread machine — now
  bounded at 16. `FITME_CYCLES=1` forces the old path. Expected on the RTX 4070:
  ~720 frames EEVEE 1080p ≈ 1–2 min (inside the 3-minute budget).
- Walk-bake reliability + honest waits (user: "everything created still it in
  progressing mode. and taking more then 3 mins"): the 1502-frame cloth bake explodes
  mid-walk at default quality (marginal sim — same settings both completed in 999 s and
  broke three times at ~frame 215), and the Agent's broke-verdict carried an *empty*
  repair, so the Orchestrator reran the identical job three times ("REPAIR {}" loops,
  142 s each). Now (a) the cloth bake reports exactly where it stopped and which pieces
  exploded; (b) the bake retried in-job with harder sim settings (substeps 10→15→22,
  margin 0.003→0.0039→…) and logs every attempt; (c) `qc_walk_bake`'s broke verdict now
  carries the same compound bump as the fit policy instead of a blind retry; (d) the
  Orchestrator stops after **two identical failures** and escalates — no more
  re-running the same job; (e) the Fit screen offers **walk video length 15/30/60 s**
  (bake time scales with it: ≈5 min / 10 min / 16 min at default quality — the *render*
  stays ~1–2 min on the GPU), so the wait is chosen up front instead of discovered.
- Preview bakes are visible and half the cost (user: "taking too much time" at 7 min):
  the cloth bake now streams frame-level progress ("baking frame 215 of 504 — the cloth
  simulation") through the job event channel onto the card instead of a bare
  "still working — 210s", and a 15–30 s preview simulates at Blender's default quality
  (5 steps, ~half the cost of the full-length setting of 10) with the retry ladder still
  escalating quality if the sim explodes. The Fit screen now defaults to the 15 s
  preview. Honest budgets: 15 s ≈ 2.5–3.5 min bake, 30 s ≈ 4–5 min, 60 s ≈ 11–13 min
  (physics scales with length; the render stays ~1–2 min on the GPU).
- Tight outfits no longer waste minutes on doomed bakes (user: "still its taking more
  then 3 mins. even though all the necessary assets are created", job `agent-214ede3869`
  died at **frame 0** of a 422-frame preview on a sports top + leggings): (a) the bake
  now samples the cloth during the ramp every 12 frames, so a sim that is going to
  explode dies in seconds instead of after the whole lead-in; (b) the retry ladder
  reaches for the free stabilisers first — collision gap ×1.5, thicker air (+1.5), a
  gentler walk ramp (×1.4) — and only then better collision solves (+2) and quality
  steps (×1.25), so a retry does not simply cost more time; (c) the machine's repair
  carries the same five knobs (`collision_quality`, `air`, `ramp_scale` are now first-
  class simulation controls in the job schema); (d) explosion faults name the real
  pieces ("00 Sports top, 01 Leggings") instead of a mangled sentence. The fit assets
  (output2.glb, patterns, thumbnail) are delivered and served even when the walk
  bakes fail — unchecking "make the ramp-walk video" makes the job a ~1-minute
  asset run.
- Walk bakes end on a clock, not on luck (user: "its taking more 30 mins stil not
  completed"): one **wall-clock budget** now covers the whole walk_bake stage — every
  in-job ladder try *and* the agent's retries, past time counted against it (auto:
  6 min for a 15 s walk, 9 min for 30 s, 20 min for 60 s; `time_budget_s` in the
  request overrides). When it expires the bake stops mid-walk and reports
  "ran out of its N-minute budget (stopped at frame X of Y; T s spent across
  retries)" — and the Agent treats a timeout as terminal (a slower retry cannot beat
  a spent clock) instead of re-running. Also, agent repairs now compound from the
  **last sim the bake actually tried** (`check.baked.attempts[-1].sim`), so a retry
  never repeats settings the in-job ladder already disproved.
- The walk video renders on the real GPU, in minutes, with visible frame counts
  (user: "its still damn slow to generate… video generation", requirement: **video
  rendering ≤ 3 minutes locally**, no stage without visible progress). Measured on
  the user's machine (ASUS Vivobook Pro 16X OLED, RTX 4070 Laptop, WSL2) a 15 s walk
  video took **40+ minutes** — three stacked causes, each now fixed and proven:
  (a) **EEVEE was secretly software rendering** — on WSL, EEVEE falls back to llvmpipe
  (the processor) at ~11 s/frame, but the 48×48 probe only asked "did it render" and
  said OK. The probe child now reports the GL renderer string and **rejects software
  rasterizers** (llvmpipe/softpipe/swrast); probe caches carry a version so the old
  "ok: true" answer is re-probed, and `--probe` shows `eevee_renderer` and
  `eevee_probe_seconds`. (b) **CUDA was unreachable in jobs**: the worker forced
  `CUDA_VISIBLE_DEVICES=-1` (hiding the card from every template since the worker was
  written), `devices()` enumerated without ever setting `compute_device_type`, and
  `resolve()` had no CUDA branch. Now the worker leaves the environment alone,
  devices() asks OptiX and CUDA for by name, `auto` falls EEVEE → OptiX → **CUDA** →
  CPU (`cycles_optix` falls back to CUDA, `FITME_CYCLES=1` takes the best card), and
  `enable_cycles_device()` really switches the backend and enables the card in the
  preferences before rendering. (c) **every frame started a fresh render session**
  and re-loaded the denoiser (~3.5 s of every frame on WSL — measured 4.1 s → 0.5 s
  per frame on the user's own test); the render now keeps one session alive across
  the frame loop (`use_persistent_data`), writes transient PNGs uncompressed RGB and
  updates the depsgraph per frame.
- Frame progress is finally visible on the job card (user: "taking too much time"
  with a bare "still working — Ns"): the templates' `EVENT` lines had **no consumer**
  — the worker captured and discarded template stdout, and the file-count watcher
  called `note()` from a thread where the emit hook was not set (thread-local), so
  only 30-second heartbeats ever reached the card. The worker now streams and forwards
  `EVENT` lines as they are printed, the agent routes them onto the running job's
  card (helper threads find the hook by job id, the watcher defers to real events),
  and `walk_render` emits **"rendering frame N of M (cut)"** (first/last frame and
  ~2.5 s cadence) — the bake's "baking frame N of M" reaches the card too.
- The render keeps its own clock too (same 3-minute requirement): `walk_render`
  measures the first real frames and, if the projection would overrun, **halves the
  samples (8 → 4 → 2, never below 2)** with a visible note ("render budget: samples
  lowered to 4…") instead of silently running for minutes; `render_budget_s` in the
  request overrides (default 180 s). The report records the samples actually used and
  the budget. On the user's machine a 15 s walk ≈ 180 frames ≈ **1.5–3 minutes**;
  30 s fits with adapted samples, a 60 s walk (~880 frames) is the known exception —
  it can take ~4–6 minutes even adapted, with the progress visible on the card.
  Suites 183 passed (13 new): CUDA resolution, software-GL rejection, EVENT channel
  end to end, persistent-data redraw, rebudget maths, worker live forwarding, and
  walk_render executed end to end on a tiny cache.
- **A cloth explosion during the ramp no longer kills the job with a traceback**
  (business requirement NFR-01/FR-09: a failing garment must end in a clear
  `needs_review` with the story, never a BROKE job). Their 60-second walk broke with
  an `IndexError` in the cloth checker: the bake's in-job retry exploded while still
  in the lead-in ramp, before a single recorded frame had been measured, and the
  report builder crashed on the empty measurement list. Now: an unmeasured cloth gets
  an honest verdict (`measured: false`, exploded when that is why it stopped) and the
  job continues; the checker's `worst()` is hardened against the empty list too; a
  cache whose bake never finished is **refused by the render** ("the walk bake did not
  finish, so the video was not rendered") instead of rendering unwritten memory into
  a video; and the agent **skips a stage whose input never arrived** — no bake cache
  means no render attempt at all, so the job ends `needs_review` with one readable
  fault (e.g. "the cloth exploded — …") and the avatar, `output2.glb`, pattern and
  thumbnail all survive. Suites 188 passed (5 new, incl. the agent-dde956d36b
  scenario end to end: exploded ramp → ladder tried → render skipped → needs_review).
- **The ramp-walk video is fixed: it shows the garment, and it renders on the graphics
  card** (business requirement FR-07/NFR-01, and the owner's 23 Dec report). Their first
  completed job had two faults, both root-caused and reproduced in the sandbox before the
  fix: (1) the cloth cache is stored in metres but the render divided the garment by 1000,
  so the garment was 1.6 mm tall and the avatar walked naked — the division is gone (it
  was also distorting the framing check, which then re-rendered whole cuts for nothing);
  (2) Blender's `scene.cycles.device` accepts only "GPU"/"CPU", our code set "CUDA", the
  assignment raised and the error was swallowed into a silent CPU fallback — every walk
  frame rendered on the processor (~8 s/frame) while their RTX 4070 sat idle, which is
  why a 17-second video took 47 minutes. The device switch is corrected (the function now
  returns what the scene property actually accepts, verified against Blender 4.5), GPU
  denoising is enabled with it (their A/B measured ~4 s/frame of pure CPU-denoise stall),
  the report now records `device_actual` so the truth is visible in check.json, cameras
  frame the avatar's own stature (first pass lands clean instead of triggering a repair
  re-render), and preview walks bake their cloth at preview quality (5) again — the job
  schema had been silently forcing quality 10, doubling the bake. Regression tests render
  real frames and prove the garment is visible in pixels, the framing bbox sees the
  garment at metre scale, and the GPU/CPU device mapping is exact. Suites 192 passed.
- **The ramp walk is now a real runway walk, adapted to sex and age** (business
  requirement FR-07 and the owner's 23 Dec item 3). The walk engine (foot planning with
  heel-strike/toe-off and leg solving so feet never slide — already in place) gained the
  upper-body biomechanics of an authentic runway walk: the chest counter-rotates against
  the hips, the spine carries a lifted carriage, the head stays level while the body
  turns, the shoulder girdle participates in the arm swing, the elbow carries a natural
  bend and the wrist is relaxed. The presentation is sex-specific — a female walk
  carries more hip and a quieter arm on a narrower track, a male walk a squarer hip and
  a stronger arm swing — and the preset follows the age band (`auto`: senior walk for a
  70-year-old, child walk for a child), where previously every age strode identically.
  Slow deterministic variation on three incommensurate clocks means no two steps are
  identical, so a 60-second walk no longer reads as a loop, while staying deterministic
  and cloth-safe. Every claim is test-pinned: chest/hip counter-rotation correlation,
  head steadiness against chest rotation, posture raising the crown in real geometry,
  sex differences present in the motion, and age-band preset selection. (Facial
  animation remains out of scope — the avatar face is static.) Suites 199 passed
  (7 new).
- **New Assets tab with ramp walk stages and reusable ramp walks** (business requirements
  FR-07/FR-11 and the owner's 23 Dec items 4+5: "a ramp walk is reusable once created").
  The client gains an **Assets** tab with sub-tabs **Outfits | Ramp walk stages | Ramp
  walks**. The **default ramp stage** (grey ramp, studio lighting, the four camera
  angles) is created once and cached on disk — it appears in the tab like any other
  stage, and every walk job that selects it **reuses the cache instead of generating a
  stage**; new stages can be created and cached the same way, keeping the standard cut
  names so the quality checks stay meaningful. **Ramp walks by type**: the full
  catalogue of ten walks (five age bands × both sexes, built from the item-3
  biomechanics — child walk for kids, senior walk for seniors, ramp walk in between) can
  each be **built once and cached as its resolved style**; a job that selects a built
  type **replays the cached walk instead of creating it** (the job card says so, and
  check.json records both the stage and the walk type with a `reused` flag). The Fit
  screen gains a "Ramp walk stage" selector (default preselected, marked cached) and a
  "Ramp walk" selector that auto-matches the avatar's sex and age and shows which types
  are cached. Stage and walk-type previews render their own thumbnails in Blender
  (fire-and-forget; a machine without Blender still gets working assets, just without
  pictures). The cloth simulation remains per garment — folds belong to the specific
  outfit — but stage, cameras and walk motion all come from the cache. Verified in the
  jsdom UI harness (default stage listed, walk built through the real button, Fit
  selectors populated, zero JS errors). Suites 215 passed (16 new).
- **Fix: \"View body\" now shows the plain avatar** (owner's 24 Dec item 1: \"clicking
  avatar in avatar output must show the plain avatar in output\"). The button asked the
  server for `/api/avatars/<id>/avatar.glb` while the server only served avatar files
  under `/api/avatars/<id>/artifacts/<name>` — a 404, so the client showed \"could not
  load avatar.glb — the file is missing or damaged\" even though the file had been
  written correctly all along (proved live against the real API: old URL 404, correct
  URL 200 with the full file). This is also why the avatar only ever appeared *with* an
  outfit: the job-artifacts list used the correct `/artifacts/` address. The client's
  View-body button and the avatar photo thumbnail now use the correct address, and the
  server additionally accepts the old address shape so no saved link can break again
  (traversal still refused). A sweep of every other artifact link (jobs, gallery,
  stages, walks) confirmed they were already correct. The UI harness now actually
  fetches the View-body address and asserts the plain avatar file loads — it used to
  click the button without verifying the file, which is how this slipped through.
  Regression test pins both address shapes plus the unchanged record route.
- **The owner's eight ramp-walk categories, biomechanics and cloth kinematics**
  (owner's 24 Dec item 2, verbatim spec recorded in `docs/ramp_walk_spec.md` and stored
  word for word in each asset's description). The walk catalogue is reshaped from ten
  generic age-band walks to the eight named categories — Infant Unisex, Toddler
  Unisex, Kids Girl, Kids Boy, Teens / Juniors (Female), Young Men (Male), Adult
  Female, Adult Male — and every line of the spec became a concrete part of the
  motion: the infant's short rapid unsteady wide steps with arms held high and head
  bobbing, the toddler's bouncy flat-footed knee-bounce, kids girl vs kids boy as
  genuinely different walks, the teens' trailing wrist, the young men's square steady
  stride, the adult female's catwalk line and figure-eight hips, the adult male's
  grounded measured stride. Two new abilities the spec requires: **walks now end** —
  Kids Girl / Teens Female / Adult Female finish with a real pivot turn (the body
  turns a full 180° in the rendered video, verified frame by frame with the cloth
  simulated through the turn) and Young Men / Adult Male decelerate into a firm
  weight-shifted final pause (step amplitude 46 cm → 0.2 cm, measured) — and every
  category carries a **cloth dynamics profile** (inertia, fold depth, settling, air,
  tension scales taken from the spec's Cloth Kinematics lines) applied in the bake on
  top of the fabric's own character, so silk stays silk but an adult male's walk weighs
  it down and an infant's settles instantly. Bodies past 68 keep the earlier age
  adaptation (the adult category taken shorter and gentler). Old walk-type labels no
  longer crash a job — an unknown label falls back to the body's own sex and age. The
  Assets tab shows the eight categories with the owner's verbatim text under each, and
  the Fit screen auto-matches the avatar's sex and age to its category. Verified live
  in Blender: 5-second adult-female bake (pivot turn + profile) completed in 69 s on
  the sandbox CPU with zero explosions, the cached walk was reused (`reused: true`),
  the turn was viewed in rendered frames, and the infant/adult previews render their
  own mannequins. Suites 226 passed (11 new).
- **The owner's three runway stage types and background areas** (owner's 24 Dec item
  3, verbatim spec recorded in `docs/ramp_walk_spec.md` and stored word for word in
  each stage's description). The stage system now builds real looks, not just a grey
  ramp: the **Minimalist White Cyclorama Stage** — seamless white floor sweeping into
  a curved wall (camera-only, so it never blocks a light), diffused softbox lighting,
  eye-level deep-focus cameras — is the new default every job selects; the **Dark
  Industrial Brutalist Stage** — polished dark concrete under high-contrast spots and
  rim lights, pillars and overhead trusses fading into near-black haze, telephoto lens
  with genuine shallow depth of field; and the **Outdoor Reflective Water Stage** — a
  raised travertine walkway over a real mirror-like dark water sheet under a dusk sky
  with a stone colonnade, low-angle cameras that catch the reflection, and a **real
  breeze on the cloth during the bake** (the spec's "gentle open-air breeze adds mild,
  continuous directional flutter" — measured end to end: identical 2.5-second bakes
  with and without the breeze differ by up to 8.5 cm of hem motion, with zero
  explosions; Blender's WIND field type turned out never to reach the cloth solver in
  this build, measured, so the breeze is a distant force field, which does). All three
  are created once and cached out of the box with the four standard camera cuts, and
  the original grey ramp survives on existing machines as "Classic grey ramp" (the
  default badge moves to the cyclorama). Each stage preview renders in Blender and was
  viewed and tuned in the sandbox (the cyclorama wall initially blocked every light;
  the first industrial pass was floodlit — both fixed by looking at the pictures).
  Walk renders were timed per stage on the sandbox CPU against the grey baseline
  (×1.0): cyclorama ×1.15, outdoor water ×1.55, industrial ×2.0 (the haze and depth
  of field) — the renderer's existing adaptive sample budget keeps the whole video
  inside the 3-minute target. Suites 234 passed (8 new).

## Sprint 12 — Walk Garment Integrity: Same Cut, Real Colours, Tear Guard (24 Dec 2026)

Owner requirements (24 Dec): (1) garment measurements must match the avatar so cloth
never tears in the ramp walk; (2) the worn outfit in the walk video must show its real
colours, not white. Diagnosed first, then delivered on the owner's "go":

  **Why cloth tore — found and proven in code.** The walk re-assembled the garment from
  scratch, cut directly on the bare avatar with the style's default room — the fit's
  own decisions (the size each piece was cut for, and any ease the shopper asked for)
  were never passed to the walk job (`cut` was always empty; `ease` never travelled).
  The walk therefore wore a *different garment than the one that was fitted* — tighter
  wherever the shopper had asked for extra room — and over-stretched cloth reads as
  tears in the video. **Fixed:** the fit now saves its plan (`fit_plan/`: one saved body
  per cut frame + the ease in metres + the mode) and the walk job carries it through
  the job schema (`geometry_inputs.cut/ease/fit_mode/ease_boost_cm`); the walk
  re-assembles the *identical fitted garment*. When the plan is missing (older jobs,
  hand-written ones) the walk rebuilds the same careful sizing itself — cut for the
  closest standard size, or tailored with ease — never the bare tight cut again.
  **Tear guard:** every bake now records per-piece cloth health (sustained stretch,
  `check.cloth`); over-stretched cloth reads as torn (thresholds calibrated on real
  sandbox bakes: healthy walks measure p95 1.29–1.41, a visibly torn garment measured
  p95 1.71 — a healthy garment's single pin-edge maxima of 3–8 are normal and never
  count) and triggers an automatic re-bake with +2 cm room per part (compounding to
  +6 cm); if it still tears the run stops with the plain story — "the garment is too
  tight for this avatar; add room (ease) in the Fit tab or choose a looser fit" — and
  a torn garment is **never rendered into a video**.

  **Why the walk showed white — found and proven in code.** The walk renderer painted
  every garment piece flat light-grey on purpose. **Fixed:** the bake now saves every
  piece's look (colour, pattern, fabric, flat-pattern coordinates) into the walk cache
  (`looks.json` + UV data), and the render dresses each cloth mesh in its real colours
  through the same paint machinery the fitted 3D view uses — the pattern painted on
  the flat panels, the fabric's own weave as fine bump, and each fabric's real surface
  (cotton matte, silk sheen, denim dull). Older caches fall back to the base colour and
  fabric surface from the job's spec; only a cache with nothing known stays light grey.

  **Verified in the sandbox with real Blender runs:** a real Cycles render shows the
  avatar walking in a red-and-cream striped shirt (the colour pipeline end to end); a
  deliberately undersized garment rendered the exact torn look (cloth stretched
  skin-tight and deformed) used to calibrate the guard; an end-to-end worker job with
  the fit's cut passed in 77 s with `cut: {source: fit}` recorded, healthy cloth
  measures and colours saved with the cache. Suites 246 passed (12 new), UI harness
  green, zero errors.

## Sprint 13 — Garment Preview on Selection (24 Dec 2026)

Owner requirement (24 Dec): "when selecting the garment, show the preview of it."
Diagnosed: the Fit tab lists all 242 catalogue garments, but pictures exist only for
built outfits — and almost nothing was built, so a selection showed nothing.

  **Delivered:** picking a garment in the Fit tab now shows its preview immediately —
  when the outfit is built, its picture (the real front/back photograph) appears at
  once with an "Open 3D preview" button; when it is not built yet, its **real colours
  and details show instantly** (colour swatches per piece with fabric and pattern,
  read straight from the garment's specification) and its picture is **drawn in the
  background** through the same garment-building pipeline as the gallery — "no
  picture yet — drawing it now (a minute or two, saved for next time)" — polled
  until ready and kept in the gallery permanently. New API: `POST
  /api/gallery/<id>/preview` starts the build (injectable builder for tests; honest
  `failed: …` state instead of an endless "building"; a failed build may be
  retried), `GET /api/gallery/<id>/preview` reports `ready / building / failed /
  none`, and gallery records now carry `preview_state`. Outfit artifacts are served
  from the folder each row records — the groundwork for registering photo-built
  outfits from their job folders (Sprint 14) — and `register_built()` is now the one
  shared path that turns a finished outfit folder into its gallery row. Built outfit
  lists (Outputs and Assets) show their thumbnails too. Selection changes cancel the
  previous poll (a newer pick always wins). **Verified end to end with real
  Blender:** an unbuilt catalogue garment selected → its picture (front and back,
  640 px) drawn in 30 s → registered → thumbnail and 3D preview served through the
  API. Suites 250 passed (4 new), UI harness green, zero JavaScript errors.

## Sprint 14 — The Permanent Outputs History (24 Dec 2026)

Owner requirement (24 Dec): "previous outputs are being overridden by the current
output — every output must stay until the user deletes it." Diagnosis showed no file
on disk is ever overwritten (every run keeps its own folder); the override happened
on screen, in four places — all fixed:

  **1. The hundred-job cap.** The Outputs screen read only the newest 100 runs, so
  older outputs silently fell off the list. **Fixed:** new `GET /api/outputs` walks
  *every* job ever run (`db.jobs(limit=None)` — the honest query; the old capped one
  is unchanged for the Jobs screen) and lists each output file as its own card,
  newest first. **2. Invisible photo builds.** Outfits built from photos land one
  folder down inside the job's folder, where the list never looked — and they were
  never registered in the gallery, so each new build looked like it replaced the
  previous nothing. **Fixed:** every finished agent run now registers its built
  outfits into the gallery **additively** — each build gets its own unique id
  (build id + job suffix), its own folder, its own truth file; building the same
  photo twice yields two gallery outfits, never a replacement. Outfit artifacts are
  served from the folder each row records, and the outputs cards include built
  outfits from job subfolders with their own picture. **3. The single shared
  viewer.** Opening an output replaced the previous one and hijacked one shared
  download link. **Fixed:** the Outputs screen is now a permanent history — every
  output ever made (avatar bodies, measurements, fitted outfits, ramp-walk videos,
  built outfits) listed as its own card with its own open button, its own download
  link and its own Delete (which removes exactly that file — including a built
  outfit's whole folder, subpaths guarded against escapes). Opening an output in
  the viewer never touches the list. **4. Verified live:** a real server with 120+
  jobs in between still lists the oldest ramp-walk output; a photo-built outfit
  appears as a card with its picture and as a gallery outfit, served over HTTP;
  a card's Delete removes exactly that output and nothing else. The UI harness now
  exercises the outputs history and the garment preview too (fake preview builder,
  no Blender). Suites 254 passed (4 new), harness green, zero JavaScript errors.

---

## Sprint 15 — The Five Interface Changes (24 Dec 2026)

**Owner's request (24 Dec):** five changes in one go — (1) gallery assets must not be
shown in the Outputs tab; (2) a separate 3D view of assets inside the Assets tab, the
Outputs viewer showing only outputs; (3) a proper enterprise-grade job log for the
five pipeline steps and their sub-steps — processing time, created vs used-cached
marking, error logs in all five steps, attractively styled; (4) the entire CSS
redesigned in a modern, iPad-glassy style with modern fonts; (5) the Fit tab's
garment list filtered to the selected avatar's age and gender, showing only valid
garments. **Delivered:**

1. **Outputs tab is outputs-only.** The "Gallery assets" card is gone; the tab now
   shows "Your avatar" and the permanent "All my outputs" history, and nothing else.
2. **Assets has its own viewer.** The Assets tab gained a frosted preview panel of
   its own: built outfits open there in 3D, and stage and walk pictures open there
   enlarged on click. The Outputs viewer now serves output cards only, so browsing
   assets can never hijack the Outputs screen.
3. **The five-step pipeline log.** New server endpoint `GET /api/jobs/<id>/log`
   (built by the new `server/fitme/server/joblog.py`, pure and testable) turns the
   agent's own records — `agent_log.json`, the fit/bake/render check files, the
   telemetry and the event stream — into a structured log of the five steps: 1
   Avatar, 2 Outfit, 3 Fit outfit on avatar, 4 Bake the walk cloth, 5 Render the
   ramp-walk video. Each step carries a status (done / from cache / running /
   failed / needs review / skipped / waiting), its processing time, sub-steps each
   tagged **created** or **used cached** (avatar body, outfit pattern, saved fit
   plan, reused walk style, reused stage, simulation cache, frames, video), and its
   own error list; job-level errors are repeated in one red block naming the step
   each came from. The Jobs tab's old status/detail table is replaced by a styled
   timeline of these step cards — status pills, duration badges in tabular figures,
   green CREATED / blue USED-CACHED tags, red error blocks in monospaced type, a
   left rail with coloured dots, a pulsing dot while a step runs. The log refreshes
   itself every few seconds while the job runs (only redrawing on change); the raw
   event stream survives folded away under "raw event stream (for deep debugging)"
   and in the existing live Log window. Direct worker jobs (avatar build, garment
   validate, fit, bake, render) light up their one real step and mark the rest
   "not part of this run"; a running job lights the step its events name.
4. **The iPad-glass redesign.** `client/style.css` rewritten end to end: a light
   iPadOS-like look — soft cool gradient wallpaper, frosted translucent panels
   blurred with backdrop-filter (vendor-prefixed), large rounded corners and soft
   shadows, the system's own modern typeface (SF Pro on Apple devices, native
   system font elsewhere — nothing downloaded, offline-safe), iOS-blue accents, and
   the bottom navigation rebuilt as a floating glass dock like an iPad tab bar,
   with a segmented-control style for the Assets sub-tabs. Every existing class
   keeps working — restyled, not renamed — plus new styles for the pipeline log,
   the asset viewer and the avatar-filter tick.
5. **Garments filtered by the avatar.** The Fit tab's outfit list now shows only
   garments valid for the selected avatar: sex must match (an empty sex means
   unisex) and the avatar's age must sit inside the garment's age range (0/0 means
   all ages). Changing the avatar re-filters instantly, a line under the list says
   how many garments of the total fit "female, age 25" and why the rest are hidden,
   and a "show every garment" tick restores the full list so an empty filter can
   never block the flow.

**Verified:** three new server tests (a finished workflow-C job yields five steps
with exact times, created/cached sources and the self-repair error; a running job
lights its current step; a direct avatar-build job marks the other four steps "not
part of this run"; missing job → 404). The UI harness now asserts: the gallery
card is absent from Outputs, the assets viewer opens inside Assets without touching
the Outputs viewer, the job detail shows exactly five pipeline-log steps with
created/cached tags and the visible error (and no old table), and the Fit tab
filters 243 catalogue garments down to the 35 valid for a female 25-year-old, with
the tick bringing all 243 back. Suites 267 passed, harness green, zero JavaScript
errors.

---

## Sprint 16 — The Reference Ramp Walk: Dress.abc Reverse Engineered & Replicated (24 Dec 2026)

**Owner's request (24 Dec):** pull the current branch, reverse engineer
`uploads/Dress.abc` (a female adult model ramp walk), analyse it, and replicate/generate
the exact ramp walk for female and male — teen, kid and adult. **Delivered:**

1. **The file reverse engineered.** `Dress.abc` imported with Blender's Alembic reader
   and measured vertex by vertex across all 250 frames: it is a baked cloth animation —
   one mesh (a floor-length gown with a shoulder cape, 7,935 vertices), cloth-simulated
   over a walking body that is not in the file; no skeleton, no textures. 250 frames at
   24 fps (10.42 s), millimetre units, figure 1,311 tall. The walk: settle, accelerate,
   cruise at 1.38 m/s, decelerate, a 180-degree pivot turn (6.4-9.1 s), then walking
   back up the ramp — a 4.7 m out-leg with a gentle S-curve entry. Cadence 111 steps/min,
   confirmed three independent ways; head bob 2.4 percent of stature; waist sway 1.6
   percent. Full report: `docs/rampwalk_reference_analysis.md`.
2. **The exact replication engine** (`fitme/body/reference.py`). The measured route,
   heading and speed profile are embedded frame for frame; a route player replays them
   on any mannequin — same 250-frame timing, same path shape, same full pivot turn,
   steps shortening exactly where the source slows. Cadence anchored at the measured
   111 steps/min for the adult female and leg-scaled for the other groups; bob and sway
   from the measured shares, with each group's character from the owner's eight-category
   spec. One honest limit, documented: the source overstrides beyond human leg reach, so
   each body takes the longest clean step its legs allow — for the adult female that
   reproduces the measured cruise (1.34 vs 1.38 m/s) almost exactly, and the ramp
   length scales with each group's stride so the timing stays frame-identical.
3. **The six ramp walks generated** — `ref_kid_female`, `ref_kid_male`,
   `ref_teen_female`, `ref_teen_male`, `ref_adult_female`, `ref_adult_male`: each an
   animated, rigged GLB (104 bones, the 250-frame animation inside) + preview picture +
   a measured record of the replication, shipped in `fitme/data/reference_walks/` and
   cached out of the box like the built-in stages. The generator
   (`fitme/blender/refwalk.py`) can rebuild them at any time. The exported GLBs were
   verified by re-importing and comparing the bone-driven deformation against the
   reference math frame by frame — agreement to the millimetre; every figure walks out,
   pivots ~175-180 degrees, and walks back.
4. **In the app.** Assets → Ramp walks now lists 14 types: the owner's eight, then the
   six reference walks, each with a "replicated from your Dress.abc" badge, its preview
   and a **▶ Watch the walk (3D)** button that plays the generated walk in the assets
   viewer (autoplay); the reference rows carry the exact-replication story in their
   description. The Fit tab's walk selector offers all fourteen, so a job can walk with
   a reference walk's cadence, stride and character (job videos keep the stage-camera
   format; the out-and-back route lives in the generated walk assets).

**Verified:** 276 tests passed (3 new: cached-out-of-the-box serving of the animated
GLB + preview + record, the route player's start/route/turn/cadence on a kid
mannequin, cloth profiles inherited from the base categories); existing rampwalk/body
tests updated to the new fourteen-type contract with the owner's eight untouched and in
front. The UI harness now asserts the 14 walk rows, the six reference rows with their
badges, the served ramp_walk.glb (>1 MB, glTF magic) and the Watch button opening the
assets viewer — green, zero JavaScript errors. A warp/anny race found by the harness
(concurrent first-time mannequin builds inside the server) was fixed by precomputing
the six calibrated styles as constants — serving the walks no longer builds any body.

---

## Sprint 17 — The Torn-Jacket Job: Repair Wired, Tear Caught Early, Honest Endings (24 Dec 2026)

**Business requirement:** the owner ran their own jacket through a walk job and got a red
BROKE after ~7 minutes: the fit was clean, the cloth tore in the walk bake, the automatic
rescue never fired, the retry was starved to a one-minute budget, and the job log hid the
story. Owner approved a six-point fix ("go"): repair the crossed wire, catch tears early,
make the retry fair, end torn jobs as NEEDS REVIEW, test the walk's arm swing at the fit,
and show it all in the job log.

**What was wrong (confirmed in code):** the walk template finishes a torn bake with exit
code 3 ("a person should look"), but the job worker accepted only code 0 as a finished run —
so a torn bake was mislabelled BROKE, the agent's designed rescue (re-cut with +2 cm room)
was dead code, and the repair log showed an empty {}. The tear was only judged after every
frame (302 s), and the retry inherited the first bake's spent time, leaving it ~1 minute.

**Delivered:**

1. **The repair is wired.** A template that finishes and asks for review (exit 3 with its
   check file) is a completed run for review, never a break. The torn story now flows to
   the agent's designed repair: re-cut the garment with **+2 cm room** (up to +6 cm), and
   the whole job re-runs with the roomier cut — at the fit AND in the walk bake.
2. **Tears stop the bake early.** The bake measures the cloth as it simulates; two
   measured checkpoints in a row past the tear limit now stop the bake on the spot ("the
   cloth is torn (…) — stopping the bake early at frame N of M"). A doomed bake now dies
   in seconds instead of simulating all 422 frames.
3. **A fair retry.** Past bake time counts against the budget only when nothing about the
   job changed — same cut, same cloth settings. A repaired retry (more room, different
   settings) is a new decision and gets the full fresh budget.
4. **Honest endings.** Whatever happened along the way, a torn garment ends the job as
   **NEEDS REVIEW** with the plain advice ("the garment is too tight for this avatar; add
   room (ease) in the Fit tab or choose a looser fit") — never a red BROKE. The video
   guard stays: torn cloth is never rendered.
5. **The walk's arm swing is tested at the fit.** A clean standing fit can still tear when
   the walk swings the arms — the fit stage now poses the avatar into the walk's swing and
   settles the cloth for ~20 s. If it would tear, the agent adds room and refits
   automatically (2 cm at a time, up to 6); only a genuinely wrong-sized garment reaches
   a person, and it says so in plain words. The walk bake then inherits the repaired cut.
6. **The job log shows it all.** The pipeline log now tells the tear story in words:
   "walk swing tested — would tear at 01 Rain jacket", "tear caught at frame 97 of 422 —
   the bake stopped early to save time", "extra room added before baking: 2 cm", "repair:
   added 2 cm room and retried".

**Verified:** 277 tests passed (5 new: exit-3-torn folds to review not broke; two
consecutive torn checkpoints abort the bake; swing-tear repaired with +2 cm and capped at
+6 cm; torn bake reaches the ease repair it was denied; a torn job ends NEEDS REVIEW with
its plain advice; the job log carries the whole story). The UI harness is green, zero
JavaScript errors. Proven in real Blender, not fakes: a deliberately too-tight rain jacket
(cut for a 152 cm body, worn by a 162 cm one) was caught by the swing test at the fit in
21 s with the plain message; +2 cm of room still read torn, +4 cm fitted clean; a forced-tear
bake stopped at frame 7 of 254 in 67 s with the plain-words fault and folded to NEEDS
REVIEW at the worker; and the same tight cut with +4 cm of room baked 254/254 frames
clean, exit 0.

**For the owner's own jacket:** that jacket really is too tight for the avatar's walk —
the job will now say so in amber with advice instead of red BROKE. Immediate remedy: in
the Fit tab choose a looser fit or add ease (custom mode), then rerun — the automatic
+2 cm repair may also fix it on its own now.

---

## Sprint 18 — Six Interface Changes and the Walk Wrap Fix (24 Dec 2026)

**What the owner asked for:** eight items from the six screenshots: copy-log button; a bottom
log bar only when there is an alert; Custom-Tailored ease with every body measurement and
the ease list only in custom mode; a 3D preview popup, a colour palette and fabric chart,
and walk types listed only once cached; Outputs with avatar thumbnails, no ID numbers, a
plain-avatar "View body" popup, and no bottom 3D block; the Assets tab replaced by the
outfit gallery page with glassy fonts, pages, 2D sewing-pattern and 3D popups, and palette
and chart per garment; the ramp-walk video only when ticked, with default unticked; and the
Dress.abc ramp walk reflected in the job video without shoulder tears.

**What changed, in plain words:**

1. **Copy log.** The pipeline log panel has a Copy button for its text.
2. **Alert bar.** The bottom bar appears only when a real job or start problem needs a look,
   on Base, Video, Fit and Outfit tabs. The 3D-viewer notice no longer raises it on boot;
   the popup explains it when a 3D view is opened.
3. **Custom ease.** The chest/waist-only boxes are replaced by every body measurement. Only
   chest, waist, hip, thigh, arm and calf change the cut today; the rest show greyed "not
   used by the cut yet". The list appears only when custom ease is chosen.
4. **Fit preview.** "Open 3D preview" opens a popup inside the Fit tab. A colour palette
   (15 colours) and fabric chart (10 fabrics) let the owner customise the look, and the
   look is applied to the fitted garment. Walk types appear only once their cache exists.
5. **Outputs.** Avatar thumbnails, no agent ID numbers, "View body" shows the plain avatar
   in a popup, outfit output opens a 3D popup, and the bottom 3D block is gone.
6. **Gallery and Assets.** The Assets tab embeds the outfit gallery page (`/page`). Built
   outfits open 3D in a popup only. The page uses glassy fonts, pagination and scrolling;
   "Preview 2D" opens a popup headed "2D Sewing Pattern Marker (100% Scale)" with cut piece
   layouts, seam allowances, and cutting and stitching measurement specs. Each garment has
   a palette and fabric chart. The 3D viewer loads from an external CDN, so it needs internet.
7. **Ramp-walk video.** The Output 3 walk-length options show only when "make the ramp-walk
   video" is ticked, which is off by default.
8. **Dress.abc walk in the job video (partly fixed).** The job now uses the measured Dress.abc
   route for reference walk types instead of its own generic stride. Real-run findings, all
   fixed except the last two:
   - Fixed: the reference walk gave a fractional frame rate, which the renderer rejected.
   - Fixed: the job started recording after the walk had already ended, so the figure would
     have stood still. Recording now begins at the first step.
   - Fixed: the walk's stepping is scaled by the warm-up ramp so it eases in from rest.
   - Result: the bake of a 6 s walk in a male adult tee ran clean, with no shoulder tears,
     no torn frames and no faults. The tear is gone on this route.
   - **Still open:** the video render took 930 s for 6 s of walk. That breaks the 3-minute
     limit. The camera also cuts off the head or feet at the frame edge, so the job ends
     "needs review". Next: a camera that follows the measured route, and a faster render.

**Verified:** server suite passes (full pytest green, including 10 new Sprint 18 tests plus a
regression test for the two bugs found in the real run). The UI harness is green with zero
JavaScript errors: 242 catalogue rows seeded, gallery page 200 with 12 cards, walk-length
and ease gating, 15 palette buttons, 10 chart rows, cached-only walk types, the popup and
View body fetch 200, and the bottom bar hidden on Fit with no alert.

**For the owner:** the shoulder tears should be gone on the Dress.abc walk. The walk video
is not yet ready to ship: it is too slow to render and the camera framing needs work.

---

## Sprint 19 — The Twenty-One Interface Changes (24 Dec 2026)

**What the owner asked for:** 21 client/interface changes in one list: the alert log only when
an alert exists on Base/Video/Fit/Outfit; comparing 2–4 3D models in "All my outputs"; garment
combinations of tops and bottoms, inners and outers; ramp-walk options filtered by the avatar's
gender; a default "generate new" ramp walk instead of the cached one; only the three walk
options visible when the ramp-walk video is ticked; the pipeline log minimized by default; Jobs
cards in different view styles with completed and broke separated; "Build my avatar" disabled
once the unit process is complete; avatar thumbnails distinct by age and gender with the
"<gender> avatar" label removed; the gallery page code moved into the Assets tab and the
`/page` route deleted; `/` re-routed to `/app`; different view types for asset garments; the
2D pattern SVG fitted inside its window; deletes confirmed by a danger-sign popup instead of a
browser alert; "Fit it" resetting the Virtual fitting options to default and moving to the Jobs
tab; enterprise-level asset filters; and all four forms re-arranged to a fashion-world
enterprise standard.

**What changed, in plain words:**

1. **Alert log.** The bottom alert bar now appears only when an alert was actually created on
   Base, Video, Fit or Outfit — an empty log shows nothing.
2. **Compare 3D models.** In "All my outputs" the owner can tick 2–4 models and open them side
   by side in a popup.
3. **Garment combinations.** The Fit tab's builder now takes any combination of inner/outer
   tops and bottoms (four slots), not just one garment.
4. **Walk by gender.** Ramp-walk (reusable type) options are filtered by the selected avatar's
   gender and age band.
5. **Generate new walk.** The default ramp-walk option is "Generate a new walk for this avatar"
   (not cached); the server skips the cached walk style when the flag is set.
6. **Walk-only view.** When "Also make the ramp-walk video (Output 3)" is ticked, only Walk
   video length, Ramp walk stage and Ramp walk (reusable type) are visible and considered.
7. **Minimized pipeline log.** The Jobs pipeline log panel starts minimized by default.
8. **Jobs views.** Jobs are grouped Running / Needs review / Completed / Broke / Cancelled,
   with card and compact view styles.
9. **Build my avatar.** The button is disabled once the unit process completes successfully.
10. **Avatar thumbnails.** "Your avatar" thumbnails now differ by age and gender.
11. **Label removed.** The "<gender> avatar" label is gone; the card just says "Your avatar".
12. **Gallery in Assets.** The old `/page` rendering route and its server-rendered page code
    are deleted; the garment library is rendered inside the Assets tab itself.
13. **Front door.** `http://localhost:8080/` now re-routes to `http://localhost:8080/app`.
14. **Asset views.** Asset garments have grid, list and pattern view types.
15. **Pattern fits.** The "2D Sewing Pattern Marker (100% Scale)" SVG is contained inside its
    window and never overflows.
16. **Danger confirm.** Delete in Outputs and Jobs opens a popup with a danger-sign icon
    (proceed or cancel) instead of a browser alert.
17. **Fit it resets.** After a successful "Fit it" request, all Virtual fitting options reset
    to default and the cursor moves to the Jobs tab.
18. **Enterprise filters.** Asset filters are faceted by category, gender, age group, wave,
    fabric and built state, plus free text.
19. **Forms re-arranged.** Base, Video, Outfit and Fit forms are re-grouped into sections with
    a fashion-world enterprise layout.

**Verified:** the server suite passes except the tests that need `torch`/`bpy`/`warp`, which
are absent from this sandbox (all 134 remaining failures are `ModuleNotFoundError` for those
modules — pre-existing, not regressions). The three edited test files were updated to the new
contract (root redirect, `/page` gone, `walk_fresh` flag) and pass. A jsdom harness drove the
real client against the live server with zero JavaScript errors: 242 gallery rows with 6
filters and 3 views, avatar-filtered walk types with the generate-new default, the 4-slot
combination builder, the fit request posting `walk_fresh: true` and resetting to Jobs, the
compare popup, the danger-confirm delete, the grouped Jobs views with the minimized log, and
the alert bar hidden until an alert exists. Live checks: `/` → 302 `/app`, `/page` → 404,
`/app` → 200, `/api/gallery` → 242 rows.

### The ramp-walk camera framing fix (the Sprint 18 open item)

The real run of workflow C (agent-824abc6fc0) ended `NEEDS_REVIEW`: the render stage cut off
the head at the frame edge on `side_profile` and `rear_walk_away`, and the self-healing QC
pulled the camera back 1.15× three times without fixing `rear_walk_away`.

**Root cause:** the camera aimed at 37% of stature (chest height) while the camera itself sat
1.2–1.35 m high. On the higher cuts the head's angle above the view axis exceeded the lens's
vertical half field of view, so the head clipped at the top edge. The fixed 1.15× pull-back
was geometrically insufficient for the highest camera (`rear_walk_away`).

**Fix:** the renderer now aims at the figure's **vertical centre** (0.5 × stature) and frames
each cut geometrically — the cut's direction is kept, and the distance grows until both the
head and the feet fit the lens's vertical field of view with a safety margin
(`frame_offset` / `half_vertical_fov` in `blender/walk.py`). A pure-math helper, so the
framing is testable without Blender. The QC repair is now adaptive: it pulls the camera back
by the measured overshoot (`frac / TARGET_FRAC`) instead of a fixed 1.15, so any residual
framing issue converges in one pass. Two regression tests pin the framing for every standard
cut and for a tall avatar.

**Verified:** the new framing tests pass; every other failure in `test_walk.py` /
`test_agent.py` is a missing `bpy`/`torch` module (environment-limited, not regressions).

---

## Pending (plan fitme_ai_plan.md)

| Sprint | Content (reordered plan) | State |
|---|---|---|
| 5 | 60 s ramp-walk & Output 3 | ✅ delivered 22 Dec 2026 |
| 6 | Server, storage, job queue & outfit gallery | ✅ delivered 22 Dec 2026 |
| 7 | 360° video intake, segmentation & body fit from video | ✅ delivered 22 Dec 2026 (±1–2 cm accuracy clause open — see Sprint 7) |
| 8 | Outfit image → 3D asset (Output 4) | ✅ delivered 22 Dec 2026 |
| 9 | Local LLM agent & self-healing QC | ✅ delivered 22 Dec 2026 |
| 10 | Thin mobile client & E2E hardening | ✅ delivered 22 Dec 2026 (device runs + real-GPU profile open — see Sprint 10) |

Open decisions (from the requirements document): body-fitting stack (Anny morphs vs
4D-Humans), walk source (Mixamo/BVH vs generated gait), GPU availability on the client
machine, whether the catalogue includes children (0–80 in size charts; analysis is adults
18+), the three carry-over drapes (abaya, kaftan, patiala), real brand size charts, and the
client framework (Expo vs Capacitor).
