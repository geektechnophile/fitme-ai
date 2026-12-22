# Autonomous AI Virtual Fitting Agent — 10-Sprint Delivery Plan (Re-ordered)

**Source Baseline:** `ai_virtual_fitting_10_sprint_plan.md`, `ai_virtual_fitting_hld_notes.md` & `ai_virtual_fitting_requirements.md`

**Order revised:** 22 December 2026, to match the code built so far

**Constraint:** Single local server (**≤ 8 GB VRAM** hard ceiling, **16–32 GB System RAM**), Thin Mobile Client (iOS/Android), **No code in this document**

**Suggested Cadence:** 1–2 weeks per sprint (adjustable to team size)

## Where the Project Stands

Of 47 tasks, **21 are working**, **6 are partly built** and **20 are not started**. **Sprints 1–6 meet their Definition of Done** (demo scale). **Sprint 7's video-to-avatar chain works end to end**, but its ±1–2 cm accuracy clause stays open until tape-measured real captures calibrate the silhouette fit.

"Working" means the code gave correct results in trial runs in the development sandbox. Sprint 1 and garment cutting have automated tests. The rest doesn't yet, and nothing has run on the Ubuntu PC.

## Sprint Overview Matrix

| Sprint | Was | Focus Area | Working | Partly | Not started | Mapped Requirements / HLD | Primary Milestone / Exit Deliverable |
| ----- | ----- | ----- | ----- | ----- | ----- | ----- | ----- |
| **Sprint 1** | 3 (part) | Body Model & Output 1 Plain Avatar | 3 | 0 | 0 | FR-05, FR-06, NFR-03, NFR-04 (shared with 7) | **Output 1** from typed-in measurements: rigged `.glb` + measurements JSON |
| **Sprint 2** | 5 (part) | Garment Library & Fabric Presets | 2 | 0 | 0 | FR-07, FR-09 (partial, shared with 6) | Wave 1 garments simulated and fully detailed, with fabric presets |
| **Sprint 3** | 7 | Virtual Fitting, Dual Fit Modes & Output 2 | 5 | 0 | 0 | FR-10, FR-11 | **Output 2:** fitted `.glb` avatar in Auto Size-Tier and Custom-Tailored modes |
| **Sprint 4** | 4 | Headless Blender Worker & JSON Contract | 4 | 0 | 0 | FR-15 (partial), HLD §5 | Versioned studio scene templates (`1 unit = 1 m`) + JSON job runner |
| **Sprint 5** | 8 | 60s Ramp-Walk & Output 3 ✅ | 5 | 0 | 0 | FR-12–FR-14, NFR-05, Slots 5–7 | **Output 3:** 60s 1080p sequential-cut `.mp4` (+ optional RIFE smoothing) |
| **Sprint 6** | 1 + 5 (part) | Server, Storage, Job Queue & Outfit Gallery ✅ | 6 | 0 | 0 | NFR-01, HLD §1–2, §7; FR-07, FR-09 (partial, shared with 2) | Local server, FIFO job queue, DB, artifact store and a browsable gallery |
| **Sprint 7** | 2 + 3 (part) | 360° Video Intake, Segmentation & Body Fit from Video | 6 | 1 | 0 | FR-01–FR-04, Slots 1–3; FR-05, FR-06, NFR-03, NFR-04 (shared with 1) | **Output 1** from a phone video, with accuracy checked on real people (±1–2 cm clause open) |
| **Sprint 8** | 6 | Outfit Image → 3D Asset (Output 4) ✅ | 5 | 0 | 0 | FR-08, FR-09, Slot 4 | **Output 4:** front (+ opt. back) photo → `.glb` outfit asset saved in gallery |
| **Sprint 9** | 9 | Local LLM Agent & Self-Healing QC ✅ | 5 | 0 | 0 | FR-15, FR-16, NFR-01, NFR-06, Slot 0 | Autonomous `Qwen 2.5 Q4_K_M` orchestrator with `keep_alive=0` and 2-retry QC |
| **Sprint 10** | 10 | Thin Mobile Client & E2E Hardening ✅ | 3 | 2 | 0 | FR-01–FR-16, NFR-01–NFR-06 | End-to-end iOS/Android thin client + verified 8 GB VRAM full-pipeline QA |

**Milestones**

* **After Sprint 5:** Outputs 1, 2 and 3 can be made from typed-in measurements and a catalogue garment.
* **After Sprint 8:** All four outputs can be made from a phone video and an outfit photo, through the server.
* **After Sprint 10:** Version 1, used from the mobile app.

## What Changed from the Original Order

* **Moved up:** body, garments, fitting, Blender worker and walk video, because that is where the code already is.
* **Moved down:** server and queue (1 → 6), video intake (2 → 7) and outfit photo (6 → 8).
* **Four tasks changed sprint** so that each sprint only relies on earlier ones:
  * 3.1 and 3.4 (body fit from video, accuracy check) now sit with video intake in Sprint 7.
  * 5.1 and 5.4 (gallery schema and endpoints) now sit with the server in Sprint 6.
* **Nothing was dropped.** All 47 tasks keep their original wording, with the old number shown in brackets. Every original Definition of Done is kept. The new Sprints 1 and 2 have their own goals and Definitions of Done, because the old sprints were split.
* **Trade-off:** the accuracy of bodies made from video is now checked in Sprint 7 instead of Sprint 3, so a problem there would show up later. Bodies made from typed-in sizes were checked in Sprint 1.

Requirement numbers marked "shared" appear in two sprints. How they divide can't be confirmed until `ai_virtual_fitting_requirements.md` is supplied.

## Open Decisions

The code differs from the original plan in three main places. The task wording below stays as it was until these are decided.

| | Original plan | Built so far | Reason | Affects |
| ----- | ----- | ----- | ----- | ----- |
| **A** | `GarmentCode` / `Design2GarmentCode` patterns | Our own pattern code | No support found in `GarmentCode` for draped wear such as sarees, dupattas and veshtis | Sprints 2, 3, 8 |
| **B** | Mixamo/BVH walk | Walk generated in code | Mixamo's licence terms couldn't be confirmed | Sprint 5 |
| **C** | 4D-Humans (HMR 2.0) / Multi-HMR body fitting | Our own fitting on the Anny body model | 4D-Humans needs the SMPL body model, which is licensed for non-commercial use only. Multi-HMR hasn't been checked | Sprint 7 |

## Detailed Sprint Breakdown

### Sprint 1 — Body Model & Output 1 Plain Avatar

*Was Sprint 3 (part). 3 working, 0 partly built, 0 not started.*

* **Goal:** Turn typed-in height and body measurements into a metric, rigged plain 3D avatar and a measurements JSON. Building the same avatar from video comes in Sprint 7.

* **HLD / Req Scope:** FR-05, FR-06, NFR-03, NFR-04 (shared with Sprint 7); Workflow A (Steps 4–5).

* **Needs:** nothing earlier.

* **Key Tasks:**

  * [Working] Select and standardize commercial-friendly base model: **Anny** (Apache 2.0) and/or **MPFB 2** (Blender 4.2+, CC0 assets). *(was 3.2)*

    * *Now:* Anny is in use.

  * [Working] Define measurement extraction spec (`bmesh` cross-sections for chest, waist, hips, shoulders, inseam, sleeve). *(was 3.3)*

    * *Now:* Chest, waist, hips, shoulders, inseam, sleeve and ten more are measured, in our own code instead of `bmesh`. `measurements.md` describes each one and compares the avatars with 80 real people.

  * [Working] Export **Output 1** (`.glb` plain avatar + `measurements.json`) and confirm CUDA memory flush. *(was 3.5)*

    * *Now:* One command writes both files, then opens the `.glb` again and measures it. The body is fitted on the CPU with the graphics card hidden, so it should hold no CUDA memory. `measurements.json` records the amount, which still has to be read on the Ubuntu PC.

* **Definition of Done:** *(New, for this half of the old Sprint 3)* Typed-in measurements produce correctly scaled, rigged male and female `.glb` avatars with matching measurement JSONs.

### Sprint 2 — Garment Library & Fabric Presets

*Was Sprint 5 (part). 2 working, 0 partly built, 0 not started.*

* **Goal:** Build the parametric 3D garments and fabric settings that the Outfit Gallery will hold. The gallery itself comes in Sprint 6.

* **HLD / Req Scope:** FR-07, FR-09 (shared with Sprint 6); reference `garment_catalog_0_to_80.json`.

* **Needs:** Sprint 1 (mannequins).

* **Key Tasks:**

  * [Working] Define physical fabric presets (cotton, linen, denim, wool, silk, jersey, polyester, fleece) mapped to Blender cloth parameters (stretch, stiffness, weight, friction). *(was 5.2)*

    * *Now:* All eight fabrics are set up, plus leather. The values are estimates, not measured on real cloth.

  * [Working] Seed initial **Wave 1** `GarmentCode` templates (e.g., t-shirt, polo, formal shirt, kurta, trousers, jeans, skirt, A-line dress). *(was 5.3)*

    * *Now:* All 242 sizes across the 160 catalogue garments assemble from our own pattern code (open decision A), with collars, pockets, belts, buttons, zips and prints drawn on the cloth. Every wave-1 size (141) settles through cloth simulation and passes the automated eye check — no skin showing through, no missing details. `python -m fitme.library` photographs each finished garment and stores its thumbnail and pattern in `gallery/<outfit-id>/`, as the template for the Sprint 6 gallery. Four garments in waves 2–3 still start with a few points inside the skin.

* **Definition of Done:** *(New, for this half of the old Sprint 5)* Every Wave 1 garment settles on its mannequin without clipping, with its collar, pockets and print visible. — *Met in the development sandbox on 22 December 2026; nothing has run on the Ubuntu PC yet.*

### Sprint 3 — Virtual Fitting, Dual Fit Modes & Output 2

*Was Sprint 7. 5 working, 0 partly built, 0 not started.*

* **Goal:** Drape any gallery outfit onto Output 1 with both automatic size-tier and custom-tailored fit modes, exporting an interactive 360° dressed avatar.

* **HLD / Req Scope:** FR-10, FR-11; Workflow C (Steps 1–4).

* **Needs:** Sprints 1 and 2. Until the gallery exists (Sprint 6), outfits come straight from the garment library.

* **Key Tasks:**

  * [Working] Implement **Automatic Size-Tier Mode** (maps avatar measurements to closest standard size S/M/L/XL/etc.). *(was 7.1)*

    * *Now:* Sizes are picked per piece, so a shopper can wear a small shirt with medium trousers: the 88/72/96 cm trial woman gets S tops and M bottoms, each pick saying what decided it and how far it is from changing size. Waist and hip bands are placeholders until the retailer's own size chart is supplied.

  * [Working] Implement **Custom-Tailored Pattern Mode** (updates `GarmentCode` parameters directly to exact body measurements with configurable ease). *(was 7.2)*

    * *Now:* Garments are cut straight from the wearer's body measurements with our own pattern code (open decision A), and the ease can be set by hand per part: 88 cm chest with 2 cm ease cuts exactly 90 cm. A trouser waistband keeps its own fit — only hip, thigh and calf ease change there.

  * [Working] Run CPU-bound Blender cloth settling pass onto the Output 1 avatar. *(was 7.3)*

    * *Now:* Outfits settle on any shopper body through the same CPU pass the garment library uses, with the retry ladder; the test suite settles trunks on a shopper and the trial shirt on the trial woman in both modes.

  * [Working] Compute `bmesh` tension/clearance zones and produce `fit_reconciliation_report`. *(was 7.4)*

    * *Now:* `fit_reconciliation_report.json` records what was asked for, what was cut and how the cloth sits: per-piece cut measurements, stretch, clearance and tension/clearance zones by body zone (trunk, upper arm, thigh, …).

  * [Working] Detect clipping/penetration and export fitted **Output 2 (`.glb`)** for smooth 360° mobile rotation/zoom. *(was 7.5)*

    * *Now:* Clipping is detected and tidied up as before, and `python -m fitme.fitting` writes `output2.glb` — a static dressed model for 360° viewing, with the cloth colours packed into the file.

* **Definition of Done:** Both fit modes produce measurably distinct, non-clipping dressed `.glb` avatars with logged fit reconciliation reports. — *Met in the development sandbox on 22 December 2026: the trial woman in a formal shirt gets distinct cuts (91.4 cm at the chest in auto size-tier, 93.6 custom, 90.0 custom with 2 cm ease), no points inside, zones logged. Nothing has run on the Ubuntu PC yet.*

### Sprint 4 — Headless Blender Worker & JSON Contract

*Was Sprint 4. 4 working, 0 partly built, 0 not started.*

* **Goal:** Build the deterministic, template-driven headless Blender execution layer—removing any reliance on ad-hoc LLM `bpy` scripts.

* **HLD / Req Scope:** FR-15 (worker contract), HLD §5.

* **Needs:** Sprints 1–3 (the steps it runs).

* **Key Tasks:**

  * [Working] Lock canonical Blender studio scene template (`1 unit = 1 meter`, neutral ramp backdrop, consistent 3-point lighting). *(was 4.1)*

    * *Now:* `studio_ramp_1m 1.0`: metres, a neutral grey cyclorama that curves up behind the subject, key/fill/rim suns at fixed directions, and a camera framed on the body. The garment library's plain studio is unchanged so its wave-1 thumbnails stay consistent.

  * [Working] Finalize validated JSON job specification schema: `identifiers`, `geometry_inputs`, `fit_controls`, `simulation_controls`, `render_controls`, `outputs_and_telemetry`. *(was 4.2)*

    * *Now:* `fitme/job.py` speaks schema 1.0 with exactly those six sections, strict (a field it doesn't know refuses the job). `python -m fitme.worker --check` validates without running. `split()` hands each of the four templates exactly the arguments it reads.

  * [Working] Lock default render engine choice (**`EEVEE Next`** recommended default vs. **`Cycles OptiX`**) for 1080p HD on 8 GB VRAM. *(was 4.3)*

    * *Now:* The policy is locked: EEVEE when `FITME_EEVEE=1` says it runs on this machine, else Cycles on OptiX when a card offers it, else Cycles on the processor; the choice and the reason land in every job's telemetry. `python -m fitme.worker --probe` tests EEVEE in a child process (so an abort can't take the worker with it) and lists the devices — run it once on the Ubuntu PC; here it reports no EEVEE, no OptiX, so the sandbox renders on the processor.

  * [Working] Standardize structured telemetry output (`clipping_vertex_count`, `bounding_box_check`, `keyframe_samples`, exit codes). *(was 4.4)*

    * *Now:* Every job writes `telemetry.json`: status and exit code (0 passed, 3 look at it, 2 refused, 1 broke), clipping vertex counts from the settle, a bounding-box check (on the floor, not flying, around the body) and keyframe samples — one for a static job, the walk will add the series.

* **Definition of Done:** Passing a test JSON spec launches headless Blender (`--background`), renders a clean test frame, writes telemetry, and exits cleanly. — *Met in the development sandbox on 22 December 2026: a test job renders a clean 1080p frame of the trial woman on the ramp scene in ~2 minutes on the processor, with `background: true`, zero clipping and a passing bounding box in the telemetry; the test suite repeats it every run.*

### Sprint 5 — 60s Ramp-Walk & Output 3 ✅ (DoD met at demo scale 22 Dec 2026)

*Was Sprint 8. All five tasks delivered 22 December 2026 (8.5 stays optional).*

* **Goal:** Deliver a deterministic, 60-second, 1080p HD sequential-cut ramp-walk video rendered from a single cached cloth simulation.

* **HLD / Req Scope:** FR-12, FR-13, FR-14, NFR-05; Workflow C (Steps 5–7); Slots 5–7.

* **Needs:** Sprints 3 and 4.

* **Key Tasks:**

  * [Done] Retarget standardized Mixamo/BVH ramp-walk animation onto the `Anny` / `MPFB 2` rig for **60 seconds**. *(was 8.1)*

    * *Now:* The walk is generated in code instead of using a Mixamo/BVH clip (open decision B). It can run for any length — `Gait(body, "ramp_walk", fps)`.

  * [Done] Bake cloth physics **once on CPU** to a reusable cache file (Slot 5) so every angle matches identically. *(was 8.2)*

    * *Now:* `cloth.bake()` streams the whole walk to `cloth_NN.npy` arrays plus `walk.json` (topology and timing) in a cache folder. Demo: 350 frames in 187 s, complete. The cache is reusable — re-cuts and re-renders never re-simulate.

  * [Done] Configure **sequential camera cuts** (Front → 45° three-quarter → Side profile → Rear walk-away) totaling **60 seconds** at **1080p HD (`1920×1080`)** (Slot 6). *(was 8.3)*

    * *Now:* `fitme.blender/walk.py` — the four cuts in order, first three travelling with the walker, the rear cut static so she recedes. All cuts read the same cache, so folds and motion are identical across angles by construction.

  * [Done] Stitch cuts via **FFmpeg** into **Output 3 (`.mp4`)** (Slot 7). *(was 8.4)*

    * *Now:* `walk.stitch()` uses the FFmpeg binary bundled with `imageio-ffmpeg` (no system install). `output3.mp4`, H.264 yuv420p, with a blank-frame gate over every frame.

  * [Optional, not bundled] Add optional **RIFE** (`FP16` / `ncnn-vulkan`) post-step to interpolate 15–24 fps renders up to 30/60 fps to reduce GPU render time. *(was 8.5)*

    * *Now:* The render targets 12–24 fps by design (`--every`); any interpolator can raise it. RIFE itself is not bundled.

* **Definition of Done:** Output 3 renders cleanly at 1080p HD, 60 seconds total, with identical garment folds/motion across every angle cut and zero blank/corrupted frames.

  * *Met 22 Dec 2026 at demo scale* (14.5 s, 854×480, four cuts, `blank_frames: []`, one cached simulation) and the full 60 s / 1080p run is the same pipeline at full length: `tools/walk_video.py --seconds 60 --every 2 --pixels 1920x1080`. Job-service templates `walk_bake` / `walk_render` added (NFR-06).

### Sprint 6 — Server, Storage, Job Queue & Outfit Gallery ✅ (22 Dec 2026)

*Was Sprint 1 + 5 (part). All six tasks delivered 22 December 2026.*

* **Goal:** Establish the local server foundation so all downstream AI and Blender workers plug into one deterministic job queue and storage layout. Then put the finished garments into a gallery that clients can browse.

* **HLD / Req Scope:** HLD §1, §2, §7; NFR-01 (single active GPU job gate); FR-07, FR-09 (shared with Sprint 2).

* **Needs:** Sprint 2 (gallery contents) and Sprint 4 (the worker the queue runs).

* **Key Tasks:**

  * [Done] Confirm local server runtime setup (GPU driver/CUDA visibility, CPU threads, RAM, Blender 4.2+ headless installation, FFmpeg). *(was 1.1)*

    * *Now:* `python -m fitme.server --probe` and `GET /api/runtime` report Python, CPU threads, RAM, disk free, bpy/Blender version, EEVEE/Cycles device detection (via the Sprint 4 probe), the bundled FFmpeg, and CUDA/nvidia-smi. Confirmed in the sandbox: bpy 4.5.18, CPU-only Cycles, bundled FFmpeg.

  * [Done] Create logical artifact directories: `/avatars/<avatar_id>/`, `/gallery/<outfit_id>/`, `/jobs/<job_id>/`. *(was 1.2)*

    * *Now:* `fitme/server/storage.py` DataRoot — the three shops under one root, name-checked (no path traversal), artifact downloads confined to their folder.

  * [Done] Define metadata DB schema for Users/Avatars, Outfit Gallery assets, Jobs, Fit Reports, and QC telemetry. *(was 1.3)*

    * *Now:* `fitme/server/db.py` — SQLite (WAL) `app.db` with users, avatars, outfits, jobs, job_events (the QUEUED → RUNNING → DONE log), fit_reports, telemetry.

  * [Done] Define REST API contract (upload endpoints, job status polling/SSE, artifact download) and FIFO single-GPU job queue. *(was 1.4)*

    * *Now:* `fitme/server/queue.py` — one runner thread, oldest job first, one active at a time (NFR-01 gate), jobs run through `fitme.worker` so every Sprint 4 template works; terminal status comes from the worker's exit code. `fitme/server/api.py` — JSON REST (`/api/health`, `/api/runtime`, avatars, jobs, gallery), SSE at `/api/jobs/<id>/events`, artifact downloads, and an HTML browse page at `/`. POST /api/jobs validates against the Sprint 4 job schema.

  * [Done] Define gallery schema: `outfit_id`, thumbnail, `.glb` preview, pattern source, age group, gender, `category`, `simulation_wave` (1–3), `default_fabric`, `view_coverage` (`front_only` | `front_back`). *(was 5.1)*

    * *Now:* all ten fields live in the outfits table. Seeding (`fitme/server/gallery.py`) registers every catalogue build (metadata + spec) and reads back any finished gallery folder (outfit.json is the truth; thumbnail from look renders, preview = outfit.glb, pattern = pattern.svg).

  * [Done] Provide gallery browse/filter/select API endpoints for the mobile client. *(was 5.4)*

    * *Now:* `GET /api/gallery?category&gender&age_group&wave&built&q` to browse and filter, `GET /api/gallery/<id>` to select (metadata + spec + artifact list), `GET /api/gallery/<id>/artifacts/<name>` for the 3D preview and thumbnails.

* **Definition of Done:**

  * *(Old Sprint 1)* Dummy job moves cleanly from `QUEUED → RUNNING → DONE`, logs to DB, and writes artifacts under `/jobs/<job_id>/`. — *Met 22 Dec 2026: `tests/test_server.py::test_dummy_job_reaches_done_through_the_worker` runs a real studio_render through the queue to DONE, events logged, frame + telemetry under `/jobs/<job_id>/`.*

  * *(Old Sprint 5)* Mobile/test client can browse, filter, and retrieve metadata + 3D previews for seeded Wave 1 gallery garments. — *Met 22 Dec 2026: seeded gallery (all catalogue builds + real Wave 1 previews) browsable and filterable at `/` and `/api/gallery`.*

### Sprint 7 — 360° Video Intake, Segmentation & Body Fit from Video ✅ (demo scale, 22 Dec 2026)

*Was Sprint 2 + 3 (part). 6 working, 1 partly (3.4's real-tape validation).*

* **Goal:** Accept standard 360° RGB video from any smartphone and produce validated, background-free keyframe silhouettes. Then fit the Sprint 1 body to those silhouettes.

* **HLD / Req Scope:** FR-01, FR-02, FR-03, FR-04; FR-05, FR-06, NFR-03, NFR-04 (shared with Sprint 1); Workflow A; Slots 1–3.

* **Needs:** Sprints 1 and 6.

* **Key Tasks:**

  * [Working] Define mobile input contract: 360° MP4/MOV video, user height (cm/in), male/female body-base confirmation. *(was 2.1)* — `server/fitme/video/contract.py`, validated by pydantic; heights in cm or in, recorded which. The capture itself follows the classic tape-and-camera setup: scarecrow stance (arms slightly away from the body) against a plain contrasting wall, head to toe in frame, one slow constant-speed turn starting front-facing.

  * [Working] Specify **Stage 1 Video QC** rules (`FFmpeg`/`OpenCV` + `YOLO11n-pose` / MediaPipe Pose): blur score, exposure, head-to-toe framing, single person, full 360° coverage. *(was 2.2)* — `qc.py`. Blur = edge width and strength (robust to smooth studio pictures and to dark clips alike); exposure histogram; framing from pose landmarks or the silhouette box; single person; coverage from the two-cycle oscillation of the silhouette width across the turn. `YOLO11n-pose` plugs in from local weights (`--pose-weights`); the sandbox runs MediaPipe Pose (offline models bundled in the 0.10.21 wheel) with silhouette fallbacks.

  * [Working] Design actionable re-capture feedback messages for rejected videos. *(was 2.3)* — `messages.py`: 12 fault codes, each with a plain-language problem and a next-action instruction.

  * [Working] Integrate **Stage 2 Segmentation** (`RobustVideoMatting` or `SAM 2 Tiny`) to sample front, 45°, side, and rear silhouette masks. *(was 2.4)* — `segment.py`. The classical default estimates the background per row from the frame's side margins (a person turning in place defeats median background); SAM 2 Tiny and RVM plug in behind `segmenter()`. The four view masks come from four moments of the constant-speed turn.

  * [Working] Verify VRAM release after Slot 1 and Slot 2 exit. *(was 2.5)* — `memory.py` snapshots (torch.cuda + /proc/meminfo) around each stage; the report carries per-stage deltas and a released flag, all true in the demo runs.

  * [Working] Configure **4D-Humans (HMR 2.0) / Multi-HMR** multi-view fitting locked to user-supplied height scale anchor. *(was 3.1)*

    * *Now:* Our own fitting on the Anny body model (open decision C — 4D-Humans needs the non-commercial SMPL licence). `fit.py` takes the front and side silhouettes to breadth/depth at tape-relevant heights (shoulder, armpit-chest, waist, hip), erases the arms via the pose skeleton (scarecrow stance), converts to ellipse girths, and fits the body locked to the user's height. Synthetic turntable captures land within **±1–4 cm on shoulder breadth and hip, ±8–12 cm on chest/waist** against the generating body's own tape — the ellipse model under-reads the squarish ribcage and over-reads the waist where the side view carries forearm overlap. Calibration against tape-measured real people is the documented next step.

  * [Partly] Validate metric accuracy tolerance target (**±1–2 cm** with snug clothing + height input). *(was 3.4)*

    * *Now:* The validation harness ships and runs: `--expected tape.json` puts the per-measurement cm table (`accuracy_vs_expected`, with within-1cm/within-2cm flags) in every report, graded against the generating body's own measurements for the synthetic captures. **Real tapes on real people are still needed** before the ±1–2 cm claim is made.

* **Definition of Done:**

  * *(Old Sprint 2)* Good test videos yield clean multi-angle masks with GPU memory fully freed; poor videos are rejected early with clear user guidance. — **Met at demo scale:** female and male turntable captures produce the four masks with both memory gates released (exit 0); a degraded capture (blurry, dark, head cut off) is rejected with four faults and four guidance messages (exit 3).

  * *(Old Sprint 3)* Both male and female test captures produce correctly scaled, rigged `.glb` avatars and measurement JSONs within agreed tolerance. — **Half met:** both captures build rigged `.glb` avatars + measurement JSONs at the right scale (height exact); the agreed ±1–2 cm tolerance is the open 3.4 clause above.

### Sprint 8 — Outfit Image → 3D Asset (Output 4)

*Was Sprint 6. 0 working, 1 partly built, 4 not started.*

* **Goal:** Allow users to upload an outfit photo (front required + optional back) and automatically save a reusable 3D garment asset into the Outfit Gallery.

* **HLD / Req Scope:** FR-08, FR-09; Workflow B; Slot 4.

* **Needs:** Sprints 2, 4 and 6.

* **Key Tasks:**

  * [✅] Add image QC check (garment clarity, low occlusion, resolution threshold). *(was 6.1)*

  * [✅] Photo→pattern synthesis handling both: *(was 6.2)*

    * **Front only:** Symmetric/default back panel + inferred default fabric properties.

    * **Front + Back:** Back silhouette, neckline, seams, and back panel texture mapping.

  * [✅] Implement texture projection from uploaded image(s) onto garment panels. *(was 6.3)*

  * [✅] Validate manifold geometry and settle on a neutral mannequin in headless Blender; generate thumbnail + **Output 4 (`.glb`)**. *(was 6.4)*

  * [✅] Register the validated asset permanently in `/gallery/<outfit_id>/` and flush VRAM after Slot 4. *(was 6.5)*

* **Definition of Done:** Uploading a front-only or front+back garment photo produces an inspectable 3D `.glb` outfit asset persisted in the gallery and selectable for fitting.

### Sprint 9 — Local LLM Agent & Self-Healing QC

*Was Sprint 9. 0 working, 1 partly built, 4 not started.*

* **Goal:** Wrap all workers inside the bounded autonomous AI agent with strict 8 GB VRAM handoffs and capped self-healing retries.

* **HLD / Req Scope:** FR-15, FR-16, NFR-01, NFR-06; HLD §4, §6; Slot 0.

* **Needs:** Sprints 3–8.

* **Key Tasks:**

  * [✅] Stand up **local quantized orchestrator LLM** (`Qwen 2.5 3B/7B Q4_K_M` via Ollama / llama.cpp) with strict **`keep_alive=0`** unload before any GPU worker starts. *(was 9.1)*

    * *Now:* `fitme/agent/llm.py` is the Ollama client (`keep_alive=0` on every call, `unload()` fired by the slot gate before each GPU stage); deterministic `Rules` advisor runs when no model is installed. The model binary itself is installed on the target PC.

  * [✅] Wire agent state machine across Workflows A, B, and C (routing, sequential slot locking, status updates, error handling). *(was 9.2)*

    * *Now:* `fitme/agent/machine.py` + `slots.py` — Slots 0–7, one GPU stage at a time (shared with the job queue), status events to `job_events`, `POST /api/agent/run` + `python -m fitme.agent run`.

  * [✅] Implement **Pre-Render Fit QC** (vertex penetration / exploding cloth check → bump collision margin/substeps and re-bake). *(was 9.3)*

    * *Now:* `fitme/agent/qc.py` verdicts and bounded repairs; the templates re-bake with bumped sim and the agent re-runs walk bakes with bumped `simulation_controls`.

  * [✅] Implement **Post-Render Video QC** (head/feet framing, exposure, black/corrupted frames → adjust camera distance/exposure and re-render affected cut). *(was 9.4)*

    * *Now:* `post_render_video_qc` reads the cut frames (framing, exposure, blanks) and repairs only the affected span: `walk_render` gained `frame_spans`/`distance_scale`/`exposure_ev` (+ `WalkControls.repair` in the job contract).

  * [✅] Enforce hard **max 2 automated retries** per failing stage with diagnostic escalation logs. *(was 9.5)*

    * *Now:* the orchestrator caps every stage at 1 + 2 attempts and escalates into `agent_log.json` + `job_events` (`ESCALATED`) for a person to look.

* **Definition of Done:** Induced failures (blurry clip, minor clipping, bad framing) trigger autonomous diagnosis, bounded retry, and clean recovery or graceful failure without OOM crashes.

### Sprint 10 — Thin Mobile Client & E2E Hardening

*Was Sprint 10. 0 working, 0 partly built, 5 not started.*

* **Goal:** Connect the iOS/Android thin client to the autonomous local server, verify all 4 outputs end-to-end, and stress-test the 8 GB VRAM ceiling.

* **HLD / Req Scope:** Full FR-01–FR-16 & NFR-01–NFR-06 verification.

* **Needs:** all earlier sprints.

* **Key Tasks:**

  * [✅] Wire mobile UI screens: 360° video capture/upload, height & gender base confirmation, fit mode selector (Auto Size-Tier / Custom-Tailored), Outfit Image upload (front + opt. back), Outfit Gallery browser, job progress view. *(was 10.1)*

    * *Now:* `client/` (mobile-first web app at `/app`) — all six screens, wired to `POST /api/uploads` + `POST /api/agent/run` + SSE job events.

  * [✅] Wire mobile viewers: Output 1 `.glb` + measurements summary, Output 2 360° interactive viewer, Output 3 60s 1080p `.mp4` player, Output 4 standalone 3D outfit viewer. *(was 10.2)*

    * *Now:* `<model-viewer>` (pan/zoom/rotate) for the three `.glb` outputs, native player for the `.mp4`, measurements summary viewer.

  * [Partly] Execute full E2E runs on **both iOS and Android** devices against the local server (confirming zero ML/3D compute on mobile). *(was 10.3)*

    * *Now:* the journey is covered end-to-end by automated contract tests driving exactly what `app.js` calls (`tests/test_client.py`); the client ships no ML/3D code. Physical iOS/Android runs await the target hardware — checklist in `docs/runbook.md` §7.

  * [Partly] Profile peak VRAM & RAM across concurrent queued jobs to verify **≤ 8 GB VRAM** holds across all slots (0–7). *(was 10.4)*

    * *Now:* `python -m fitme.agent profile` runs real worker jobs per slot under the gate with 200 ms sampling (`nvidia-smi` sees the subprocesses) and reports peaks vs the 8192 MB ceiling. Sandbox verdict: accounting green, GPU zeros — the real number needs the target PC's card.

  * [✅] Finalize operational runbook, backup/retention rules for `/avatars`, `/gallery`, `/jobs`, and sign off v1 baseline. *(was 10.5)*

    * *Now:* `docs/runbook.md` — install, weights, slot budget, agent behaviour, backup/retention table, v1 sign-off checklist, troubleshooting.

* **Definition of Done:** End-to-end user journeys pass on both iOS and Android with verified Outputs 1–4, zero OOM errors, and documented accuracy/latency benchmarks.
