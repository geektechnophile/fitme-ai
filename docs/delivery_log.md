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

## Pending (plan fitme_ai_plan.md)

| Sprint | Content (reordered plan) | State |
|---|---|---|
| 5 | 60 s ramp-walk & Output 3 | ✅ delivered 22 Dec 2026 |
| 6 | Server, storage, job queue & outfit gallery | ✅ delivered 22 Dec 2026 |
| 7 | 360° video intake, segmentation & body fit from video | ✅ delivered 22 Dec 2026 (±1–2 cm accuracy clause open — see Sprint 7) |
| 8 | Outfit image → 3D asset (Output 4) | ✅ delivered 22 Dec 2026 |
| 9 | Local LLM agent & self-healing QC | pending |
| 10 | Thin mobile client & E2E hardening | pending |

Open decisions (from the requirements document): body-fitting stack (Anny morphs vs
4D-Humans), walk source (Mixamo/BVH vs generated gait), GPU availability on the client
machine, whether the catalogue includes children (0–80 in size charts; analysis is adults
18+), the three carry-over drapes (abaya, kaftan, patiala), real brand size charts, and the
client framework (Expo vs Capacitor).
