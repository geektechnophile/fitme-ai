# Autonomous AI Virtual Fitting Agent — 10-Sprint Delivery Plan

**Source Baseline:** `ai_virtual_fitting_hld_notes.md` & `ai_virtual_fitting_requirements.md`

**Constraint:** Single local server (**≤ 8 GB VRAM** hard ceiling, **16–32 GB System RAM**), Thin Mobile Client (iOS/Android), **No code in this document**

**Suggested Cadence:** 1–2 weeks per sprint (adjustable to team size)

## Sprint Overview Matrix

| Sprint | Focus Area | Mapped Requirements / HLD | Primary Milestone / Exit Deliverable | 
| ----- | ----- | ----- | ----- | 
| **Sprint 1** | Foundation, Storage & Queue | NFR-01, HLD §1–2, §7 | Local server skeleton, FIFO job queue, DB & `/avatars`, `/gallery`, `/jobs` store | 
| **Sprint 2** | Capture Intake, Video QC & Segmentation | FR-01–FR-04, Slots 1–2 | Validated 360° video intake + clean silhouette masks with VRAM flush | 
| **Sprint 3** | Body Fitting & Output 1 Plain Avatar | FR-05, FR-06, NFR-03, NFR-04, Slot 3 | **Output 1:** Metric rigged male/female `.glb` avatar + measurements JSON | 
| **Sprint 4** | Headless Blender Worker & JSON Contract | FR-15 (partial), HLD §5 | Versioned studio scene templates (`1 unit = 1 m`) + JSON job runner | 
| **Sprint 5** | Outfit Gallery & Wave 1 Patterns | FR-07, FR-09 (partial) | Reusable Outfit Gallery registry seeded with Wave 1 catalog & fabric presets | 
| **Sprint 6** | Outfit Image → 3D Asset (Output 4) | FR-08, FR-09, Slot 4 | **Output 4:** Front (+ opt. Back) photo → `.glb` outfit asset saved in gallery | 
| **Sprint 7** | Virtual Fitting, Dual Fit Modes & Output 2 | FR-10, FR-11 | **Output 2:** Fitted `.glb` avatar using Auto Size-Tier & Custom-Tailored modes | 
| **Sprint 8** | 60s Ramp-Walk & Output 3 (1080p HD) | FR-12–FR-14, NFR-05, Slots 5–7 | **Output 3:** 60s 1080p HD sequential-cut `.mp4` (+ optional RIFE smoothing) | 
| **Sprint 9** | Local LLM Agent & Self-Healing QC | FR-15, FR-16, NFR-01, NFR-06, Slot 0 | Autonomous `Qwen 2.5 Q4_K_M` orchestrator with `keep_alive=0` & 2-retry QC | 
| **Sprint 10** | Thin Mobile Client & E2E Hardening | FR-01–FR-16, NFR-01–NFR-06 | End-to-end iOS/Android thin client + verified 8 GB VRAM full-pipeline QA | 

## Detailed Sprint Breakdown

### Sprint 1 — Foundation, Storage Layout & Job Queue

* **Goal:** Establish the local server foundation so all downstream AI and Blender workers plug into one deterministic job queue and storage layout.

* **HLD / Req Scope:** HLD §1, §2, §7; NFR-01 (single active GPU job gate).

* **Key Tasks:**

  * Confirm local server runtime setup (GPU driver/CUDA visibility, CPU threads, RAM, Blender 4.2+ headless installation, FFmpeg).

  * Create logical artifact directories: `/avatars/<avatar_id>/`, `/gallery/<outfit_id>/`, `/jobs/<job_id>/`.

  * Define metadata DB schema for Users/Avatars, Outfit Gallery assets, Jobs, Fit Reports, and QC telemetry.

  * Define REST API contract (upload endpoints, job status polling/SSE, artifact download) and FIFO single-GPU job queue.

* **Definition of Done:** Dummy job moves cleanly from `QUEUED → RUNNING → DONE`, logs to DB, and writes artifacts under `/jobs/<job_id>/`.

### Sprint 2 — Unified 360° Video Intake, QC & Segmentation (Slots 1–2)

* **Goal:** Accept standard 360° RGB video from any smartphone and produce validated, background-free keyframe silhouettes.

* **HLD / Req Scope:** FR-01, FR-02, FR-03, FR-04; Workflow A (Steps 1–3); Slots 1–2.

* **Key Tasks:**

  * Define mobile input contract: 360° MP4/MOV video, user height (cm/in), male/female body-base confirmation.

  * Specify **Stage 1 Video QC** rules (`FFmpeg`/`OpenCV` + `YOLO11n-pose` / MediaPipe Pose): blur score, exposure, head-to-toe framing, single person, full 360° coverage.

  * Design actionable re-capture feedback messages for rejected videos.

  * Integrate **Stage 2 Segmentation** (`RobustVideoMatting` or `SAM 2 Tiny`) to sample front, 45°, side, and rear silhouette masks.

  * Verify VRAM release after Slot 1 and Slot 2 exit.

* **Definition of Done:** Good test videos yield clean multi-angle masks with GPU memory fully freed; poor videos are rejected early with clear user guidance.

### Sprint 3 — 3D Body Fitting & Output 1 Plain Avatar (Slot 3)

* **Goal:** Convert multi-angle video silhouettes and user height into a metric, rigged plain 3D avatar and structured measurements JSON.

* **HLD / Req Scope:** FR-05, FR-06, NFR-03, NFR-04; Workflow A (Steps 4–5); Slot 3.

* **Key Tasks:**

  * Configure **4D-Humans (HMR 2.0) / Multi-HMR** multi-view fitting locked to user-supplied height scale anchor.

  * Select and standardize commercial-friendly base model: **Anny** (Apache 2.0) and/or **MPFB 2** (Blender 4.2+, CC0 assets).

  * Define measurement extraction spec (`bmesh` cross-sections for chest, waist, hips, shoulders, inseam, sleeve).

  * Validate metric accuracy tolerance target (**±1–2 cm** with snug clothing + height input).

  * Export **Output 1** (`.glb` plain avatar + `measurements.json`) and confirm CUDA memory flush.

* **Definition of Done:** Both male and female test captures produce correctly scaled, rigged `.glb` avatars and measurement JSONs within agreed tolerance.

### Sprint 4 — Headless Blender Worker Foundation & JSON Contract

* **Goal:** Build the deterministic, template-driven headless Blender execution layer—removing any reliance on ad-hoc LLM `bpy` scripts.

* **HLD / Req Scope:** FR-15 (worker contract), HLD §5.

* **Key Tasks:**

  * Lock canonical Blender studio scene template (`1 unit = 1 meter`, neutral ramp backdrop, consistent 3-point lighting).

  * Finalize validated JSON job specification schema: `identifiers`, `geometry_inputs`, `fit_controls`, `simulation_controls`, `render_controls`, `outputs_and_telemetry`.

  * Lock default render engine choice (**`EEVEE Next`** recommended default vs. **`Cycles OptiX`**) for 1080p HD on 8 GB VRAM.

  * Standardize structured telemetry output (`clipping_vertex_count`, `bounding_box_check`, `keyframe_samples`, exit codes).

* **Definition of Done:** Passing a test JSON spec launches headless Blender (`--background`), renders a clean test frame, writes telemetry, and exits cleanly.

### Sprint 5 — Outfit Gallery Registry & Wave 1 Garment Templates

* **Goal:** Stand up the persistent Outfit Gallery backed by parametric 3D sewing-pattern garments and fabric metadata.

* **HLD / Req Scope:** FR-07, FR-09 (gallery schema); reference `garment_catalog_0_to_80.json`.

* **Key Tasks:**

  * Define gallery schema: `outfit_id`, thumbnail, `.glb` preview, pattern source, age group, gender, `category`, `simulation_wave` (1–3), `default_fabric`, `view_coverage` (`front_only` | `front_back`).

  * Define physical fabric presets (cotton, linen, denim, wool, silk, jersey, polyester, fleece) mapped to Blender cloth parameters (stretch, stiffness, weight, friction).

  * Seed initial **Wave 1** `GarmentCode` templates (e.g., t-shirt, polo, formal shirt, kurta, trousers, jeans, skirt, A-line dress).

  * Provide gallery browse/filter/select API endpoints for the mobile client.

* **Definition of Done:** Mobile/test client can browse, filter, and retrieve metadata + 3D previews for seeded Wave 1 gallery garments.

### Sprint 6 — Outfit Image → 3D Asset Pipeline (Output 4, Slot 4)

* **Goal:** Allow users to upload an outfit photo (front required + optional back) and automatically save a reusable 3D garment asset into the Outfit Gallery.

* **HLD / Req Scope:** FR-08, FR-09; Workflow B; Slot 4.

* **Key Tasks:**

  * Add image QC check (garment clarity, low occlusion, resolution threshold).

  * Integrate **`Design2GarmentCode`** pattern synthesis handling both:

    * **Front only:** Symmetric/default back panel + inferred default fabric properties.

    * **Front + Back:** Back silhouette, neckline, seams, and back panel texture mapping.

  * Implement texture projection from uploaded image(s) onto garment panels.

  * Validate manifold geometry and settle on a neutral mannequin in headless Blender; generate thumbnail + **Output 4 (`.glb`)**.

  * Register the validated asset permanently in `/gallery/<outfit_id>/` and flush VRAM after Slot 4.

* **Definition of Done:** Uploading a front-only or front+back garment photo produces an inspectable 3D `.glb` outfit asset persisted in the gallery and selectable for fitting.

### Sprint 7 — Virtual Fitting, Dual Fit Modes & Output 2 (`.glb`)

* **Goal:** Drape any gallery outfit onto Output 1 with both automatic size-tier and custom-tailored fit modes, exporting an interactive 360° dressed avatar.

* **HLD / Req Scope:** FR-10, FR-11; Workflow C (Steps 1–4).

* **Key Tasks:**

  * Implement **Automatic Size-Tier Mode** (maps avatar measurements to closest standard size S/M/L/XL/etc.).

  * Implement **Custom-Tailored Pattern Mode** (updates `GarmentCode` parameters directly to exact body measurements with configurable ease).

  * Run CPU-bound Blender cloth settling pass onto the Output 1 avatar.

  * Compute `bmesh` tension/clearance zones and produce `fit_reconciliation_report`.

  * Detect clipping/penetration and export fitted **Output 2 (`.glb`)** for smooth 360° mobile rotation/zoom.

* **Definition of Done:** Both fit modes produce measurably distinct, non-clipping dressed `.glb` avatars with logged fit reconciliation reports.

### Sprint 8 — 60s Ramp-Walk Simulation & Output 3 (1080p HD, Slots 5–7)

* **Goal:** Deliver a deterministic, 60-second, 1080p HD sequential-cut ramp-walk video rendered from a single cached cloth simulation.

* **HLD / Req Scope:** FR-12, FR-13, FR-14, NFR-05; Workflow C (Steps 5–7); Slots 5–7.

* **Key Tasks:**

  * Retarget standardized Mixamo/BVH ramp-walk animation onto the `Anny` / `MPFB 2` rig for **60 seconds**.

  * Bake cloth physics **once on CPU** to a reusable cache file (Slot 5) so every angle matches identically.

  * Configure **sequential camera cuts** (Front → 45° three-quarter → Side profile → Rear walk-away) totaling **60 seconds** at **1080p HD (`1920×1080`)** (Slot 6).

  * Stitch cuts via **FFmpeg** into **Output 3 (`.mp4`)** (Slot 7).

  * Add optional **RIFE** (`FP16` / `ncnn-vulkan`) post-step to interpolate 15–24 fps renders up to 30/60 fps to reduce GPU render time.

* **Definition of Done:** Output 3 renders cleanly at 1080p HD, 60 seconds total, with identical garment folds/motion across every angle cut and zero blank/corrupted frames.

### Sprint 9 — Local Quantized AI Agent Orchestrator & Self-Healing QC (Slot 0)

* **Goal:** Wrap all workers inside the bounded autonomous AI agent with strict 8 GB VRAM handoffs and capped self-healing retries.

* **HLD / Req Scope:** FR-15, FR-16, NFR-01, NFR-06; HLD §4, §6; Slot 0.

* **Key Tasks:**

  * Stand up **local quantized orchestrator LLM** (`Qwen 2.5 3B/7B Q4_K_M` via Ollama / llama.cpp) with strict **`keep_alive=0`** unload before any GPU worker starts.

  * Wire agent state machine across Workflows A, B, and C (routing, sequential slot locking, status updates, error handling).

  * Implement **Pre-Render Fit QC** (vertex penetration / exploding cloth check → bump collision margin/substeps and re-bake).

  * Implement **Post-Render Video QC** (head/feet framing, exposure, black/corrupted frames → adjust camera distance/exposure and re-render affected cut).

  * Enforce hard **max 2 automated retries** per failing stage with diagnostic escalation logs.

* **Definition of Done:** Induced failures (blurry clip, minor clipping, bad framing) trigger autonomous diagnosis, bounded retry, and clean recovery or graceful failure without OOM crashes.

### Sprint 10 — Thin Mobile Client Integration, E2E QA & Hardening

* **Goal:** Connect the iOS/Android thin client to the autonomous local server, verify all 4 outputs end-to-end, and stress-test the 8 GB VRAM ceiling.

* **HLD / Req Scope:** Full FR-01–FR-16 & NFR-01–NFR-06 verification.

* **Key Tasks:**

  * Wire mobile UI screens: 360° video capture/upload, height & gender base confirmation, fit mode selector (Auto Size-Tier / Custom-Tailored), Outfit Image upload (front + opt. back), Outfit Gallery browser, job progress view.

  * Wire mobile viewers: Output 1 `.glb` + measurements summary, Output 2 360° interactive viewer, Output 3 60s 1080p `.mp4` player, Output 4 standalone 3D outfit viewer.

  * Execute full E2E runs on **both iOS and Android** devices against the local server (confirming zero ML/3D compute on mobile).

  * Profile peak VRAM & RAM across concurrent queued jobs to verify **≤ 8 GB VRAM** holds across all slots (0–7).

  * Finalize operational runbook, backup/retention rules for `/avatars`, `/gallery`, `/jobs`, and sign off v1 baseline.

* **Definition of Done:** End-to-end user journeys pass on both iOS and Android with verified Outputs 1–4, zero OOM errors, and documented accuracy/latency benchmarks.