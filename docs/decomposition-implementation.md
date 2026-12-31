# Decomposition implementation log

Live status of the phase-by-phase extraction from the single-process FitMe
server into independently deployable components. Blueprint: the Phase 1–3
audit produced in chat at the start of this branch (components S1–S13,
extraction steps 0–9). Each phase lands as its own commit with tests green.

| Step | Scope | Status |
|---|---|---|
| 0 | Golden contracts, P0 audits/fixes | **done** — see notes below |
| 1 | Extract pipeline-docs (S11) from `fitme.server` | **done** — 14 modules in `fitme/pipeline_docs/`, shims at old paths |
| 2 | Shared contracts + artifact manifests | **done** — `fitme/contracts/` facade + `manifests.py`; worker writes `manifest.json` |
| 3 | Slot-lease interface (S12), in-process backend first | **done** — `SlotLease`/`LeaseHandle` over the shared gate; distributed backend deferred to step 6 |
| 4 | Split API/worker images; async avatar build | **partial by design** — images + async avatar done; split topology opt-in, monolith stays default because agent stages are same-image subprocesses (`fitme.worker`/`fitme.fitting` via `sys.executable`): converting them to queue jobs needs a bpy-capable verification env, not a blind refactor |
| 5 | Body (S6) + garment (S7) services | **steps 1–3 done** — async avatar routing live; HTTP/RPC surface pending |
| 6 | Jobs (S3) + orchestrator (S4); DB ownership split | **done (physical)** — jobs.db split + migration, jobs-only runner, file lease backend, cross-process submit; agent runs still in-process threads |
| 7 | Photo (S9) + video (S10) with pinned weights | **done (physical)** — `fitme.photo.service`/`fitme.video.service` job-file CLIs under slot leases + `Dockerfile.video` + `fitme-video` profile; weights still MISSING per weights.lock (honest degradation, nothing fabricated) |
| 8 | Static web (S1) + asset store | **done (physical)** — static serving extracted to `fitme.server.static` (stdlib-only), standalone web server + `Dockerfile.web` + `web` profile with /api proxy, `FITME_STATIC_ORIGIN` redirects; default monolith serving unchanged |
| 9 | Pattern-lab quarantine (S13) + reference data | **done as enforced boundary** (no code moved; see notes) |

## Step 0 notes (grounded findings)

- **Ungated GPU paths found and fixed**: `stage6_render` serialised previews only
  against themselves (`_slot` semaphore) — now also holds slot gate 6;
  outfit-preview builds (`api._build_outfit_preview` → `fitme.library`) now hold
  slot 4; avatar GLB export (`fitme.avatar.export`) holds slot 3; rampwalk preview
  renders hold slot 6. Queue and agent paths already held the shared gate.
- **Readiness split**: `/api/health` unchanged (liveness + queue depth); new
  light `/api/ready` (DB ping + data root, 503 when not ready); `/api/runtime`
  now uses a 60 s cached probe (`FITME_RUNTIME_CACHE_TTL`, 0 disables) instead of
  spawning bpy/torch child imports per request.
- **Honest ML status**: `fitme.server.runtime.video_ml_status()` reports
  mediapipe/ultralytics/cv2 presence, YOLO/SAM weights presence, the effective
  QC method and whether it is the degraded silhouette fallback. Weights are
  tracked in `infra/weights.lock` — all currently **missing/external**, none
  fabricated. Ollama is provisioned in compose behind the `llm` profile.
- **Golden contracts**: `server/tests/test_contracts_golden.py` locks Job
  schema routing for all six templates, walk bake→render cache sharing,
  job.json disk round-trip, worker exit-code folding (3 = needs_review),
  probe caching, video-ML honesty, and /api/ready vs /api/health.
- **Test baseline**: `test_contracts_golden` + `test_worker` (minus the
  bpy studio-render test) green. Broader server/agent/client suites have
  pre-existing failures on pristine `main` (torch/bpy absent in this sandbox;
  pipeline warning/status assertion drift; gallery embed assertion) —
  verified by re-running the failing tests on an unmodified HEAD worktree.
  Later phases must not add *new* failures beyond this baseline.

## Step 1 notes

- Moved `pipeline`, `pipeline_evidence`, `pipeline_guide`, `stage_documents`,
  `stage2_products`, `stage5_materials`, `stage6_products`, `stage7_products`,
  `draft_products`, `draft_exports`, `evidence_records`, `review_notes`,
  `dimensioned_pattern`, `derived_artifacts` from `fitme/server/` to the new
  stdlib-only `fitme/pipeline_docs/` package (git mv, internal relative imports
  unchanged). `joblog`/`diagnostics` stayed in `fitme.server` and now import
  the new package absolutely; `pipeline.py` imports `fitme.server.joblog`
  absolutely. Compatibility shims remain at `fitme.server.pipeline*` (identity
  asserted in `tests/test_pipeline_docs.py`).
- Verified: golden + pipeline-docs tests green; `test_server.py` still fails
  exactly the 7 baseline tests, no new ones.

## Step 2 notes

- New `fitme/contracts/` package: lazy facade (`Job`, `split`, `JOB_SCHEMA`,
  `TEMPLATES`, `GarmentSpec`, `Person`) over the canonical schema homes, so
  importing it pulls in nothing heavy. Canonical modules were *not* moved —
  every existing import keeps working.
- `fitme/contracts/manifests.py`: `ArtifactManifest`/`ArtifactEntry`
  (pydantic, extra=forbid), `write_manifest` (atomic replace, sha256+size per
  file, symlinks skipped, `cache/` excluded by default, never self-listed),
  `load_manifest`, `verify_manifest` (missing/changed detection, traversal
  names treated as changed).
- Integration: `fitme.worker.run()` writes `manifest.json` (subject_type=job,
  producer=fitme.worker, schema_version=JOB_SCHEMA) after telemetry; failures
  are swallowed so bookkeeping can never fail a finished job. Verified by
  `tests/test_contracts_package.py` (fake template end-to-end) and green
  worker/golden/pipeline-docs suites.

## Step 3 notes

- `fitme/agent/slots.py` gains the lease interface: `LeaseBackend` contract,
  `InProcessLeaseBackend` (wraps a `SlotGate`), `SlotLease.lease(*slots)`
  context manager, `SlotLease.acquire()` returning an idempotent
  `LeaseHandle`, `lease_service()` process singleton and
  `FITME_SLOT_BACKEND` selection. `SlotGate`/`default_gate()` are unchanged,
  and the shared lease service is backed by the same `default_gate()`
  singleton — so queue/agent `hold()` callers and new `lease()` callers still
  serialise on one lock in-process. (Caught in testing: `lease_service()` must
  resolve `default_gate()` *before* taking `_default_lock`, or it
  self-deadlocks; fixed and covered by `test_slot_lease.py`.)
- The four Phase-0 gated call sites (stage6 preview, outfit preview, avatar
  export, rampwalk preview) now use `lease_service().lease(...)`. The
  distributed (TTL/heartbeat) backend is honestly refused until step 6: it
  needs the jobs service's durable lease store. `agent/profile.py` still
  creates its own measurement `SlotGate` — deliberately, it is a benchmark
  harness, not a production path.
- Verified: slot-lease + golden + contracts + pipeline-docs + worker suites
  green (34 tests); `test_agent.py` fails exactly its 6 baseline tests.

## Step 4 notes (partial — images done, default topology not yet switched)

- `Dockerfile.worker`: full deps (bpy/torch/anny/warp + GL/ffmpeg), CMD is the
  `fitme.worker --probe` pre-flight; jobs override the command. Process-per-job
  stays the contract.
- `Dockerfile.api`: slim apt (libcairo2 only) + `--no-deps -e .` + the light
  subset the API chain actually imports (pydantic/numpy/scipy/pillow/CairoSVG/
  ezdxf/jsonschema/shapely), CMD `fitme.server --no-queue`. Verified light
  behaviour in `tests/test_api_light.py`: jobs POST without a queue is a clean
  503, avatar build without torch is the mapped 422 dependency error, and the
  api import chain loads no bpy/torch/anny/warp/mediapipe/ultralytics/cv2.
- `pyproject.toml` gains named `worker`/`body` extras (additive; base list
  unchanged so the default monolith install is untouched). Compose gains
  opt-in `api`/`worker` profiles sharing the data volume — with an explicit
  warning: SQLite on a shared volume means run at most one of
  {fitme, fitme-api} per volume until the step-6 DB split.
- **Blocker for switching the default**: the `avatar_build` Blender template
  consumes a *prebuilt* `body.npz`; the Person→body step (torch/anny) lives in
  `fitme.avatar.build_avatar`, and the outfit-preview builder similarly needs
  a mannequin body from the torch model. Making avatar creation fully async
  therefore needs the step-5 body component as a callable step first — not
  just a job submission. The default compose service stays the monolith.

## Step 9 notes (pattern lab)

- Verified by grep: the experimental modules (`pattern_first/*`,
  `garment/pattern2d|pattern_mesh|stitch_plan|garmentcode_reference`) are
  consumed only by each other, the pattern-first adapter, tests, and two
  *lazy draft-document* import sites (`api.py` pattern-first blueprint routes,
  `pipeline_docs.stage_documents`). No production fitting/worker/agent path
  touches them. Instead of moving files (pure churn), the boundary is now
  documented in `docs/pattern-lab.md` and enforced by
  `tests/test_pattern_lab_boundary.py`, which imports the whole production
  chain in a subprocess and asserts no lab module loads. Lab test suites pass
  (except the pre-existing torch-env dress test).

## Step 8 audit notes (clients — no code moved yet)

- `client/android` is a single-Activity WebView shell (`MainActivity.java`,
  compileSdk 34/minSdk 24): it loads the build-time `fitme.server` URL from
  `gradle.properties` (currently a hard-coded LAN IP — `192.168.1.100:8080/app`)
  and contains zero API/ML code. A static-hosting move only changes that
  property; nothing to port.
- `client/upgrade/blender/` holds two offline Blender authoring scripts
  (`create_penguin.py`, `export_garment.py`) that produced the `assets-obj`
  models; nothing in `upgrade/src` or the Vite config references them. They
  belong with asset authoring, not the web bundle.
- The hosting move itself (nginx/CDN for S1, object store for the 51 MB
  `assets-obj`, CI-owned `built/`) is deferred until a deployment target is
  chosen: it changes absolute `/upgrade/assets-obj/` URLs in `upgrade/src`
  and the Python static routes together, and doing it speculatively would
  just create a second path to maintain.

## Step 5 notes (step 1: body callable)

- New `fitme/body/service.py::build_body(sex, age, targets) -> (Body,
  measured)` — the exact Person→body step previously open-coded in
  `fitme.avatar.build_avatar`, now the single callable seam for S6.
  `build_avatar` uses it; textures/GLB export/report stay with the caller.
  Importing the service loads neither torch nor bpy (verified in a
  subprocess); the real build test runs only where torch/anny exist.
  Remaining for full S6: an RPC/HTTP surface + body-only image (torch-CPU)
  and routing `POST /api/avatars` through it (unblocks step 4's default
  switch). S7 garment is already a package (`fitme/garment`); its callable
  seam (`apply_look`, catalogue, spec) needs no move, only the image/RPC
  split, which follows the same pattern once S6 proves it.

## Step 5 notes (step 2: deployable body + callable garment)

- `fitme/body/service.py` grows the component surface: `BodyJobRequest`
  (strict pydantic), `build_body_for_person(person)`, `write_body_artifacts`
  (body.npz + measurements.json + manifest, subject_type=body), `run_job`,
  and a process-per-job CLI (`--probe` dependency presence without importing
  torch; `--check` validation; exit 0/1/2 mirroring fitme.worker, missing
  torch/anny/warp = exit 1 with a named dependency). `fitme.avatar` now calls
  `build_body_for_person`.
- `Dockerfile.body`: torch-CPU wheel (explicit CPU index) + anny/warp +
  numpy/scipy/pillow/pydantic, no BLAS/GL/bpy apt stack beyond libgomp1;
  compose profile `body`. This is the S6 image the step-4 blocker pointed at.
- New `fitme/garment/service.py` (S7 seam): `load_spec` (closed-vocabulary
  validation), `apply_look` (delegates colourways), `build_outfit` (cut for +
  worn by the same body via `outfit.assemble`, CPU-only), `build_outfit_from_npz`
  (optional cloth saves + summary + manifest), and the same CLI shape
  (`--probe` catalogue size, `--check` spec+look, job mode exits 0/1/2).
  Top-level imports stay torch/bpy-free (geometry imports are lazy).
- Verified: `test_body_service` + `test_garment_service` green (8 passed,
  real torch builds skip in this sandbox; garment build test runs when
  `FITME_TEST_BODY_NPZ` points at a real body). avatar/garments/fitting
  suites: failure count identical before/after (20, all missing-torch/bpy
  environment baseline). Still pending: HTTP/RPC surfaces and routing
  `POST /api/avatars` + outfit previews through these components (step 3),
  which is what finally unblocks the step-4 default image switch.

## Step 5 notes (step 3: async avatar routing)

- `fitme.job`: `GeometryInputs` gains optional `person`/`skin`;
  `split()` routes person-mode `avatar_build` to the new `fitme.avatar_job`
  template (prebuilt-body mode unchanged, golden tests lock both key sets).
- `fitme/avatar_job.py`: thin worker template around `fitme.avatar.build_avatar`
  — builds in a staging sibling folder, copies avatar.glb/body.npz/
  measurements.json (+ appearance.json when skinned) into the job folder,
  writes check.json from the report's file check and a manifest; exit
  0/1/2 (built/broke/refused), staging always cleaned up.
- `POST /api/avatars` accepts `{"async": true}`: validates the Person as
  before, then submits an `avatar_build` person job and answers 202
  `{job_id, avatar_id, events, record}`. Duplicate pending builds for the
  same avatar_id -> 409; no queue -> clean 503 (sync path untouched when
  `async` is absent/false). On completion `JobQueue._collect` registers the
  avatar row (job folder as the avatar folder; typed+measured merged exactly
  like the sync path; user_id is not carried by the job schema and stays
  None on this path).
- Client: `client/app.js` now sends `async: true` for Output 1 and polls via
  the new `waitForJob` helper (1500 ms GET polling, resolves on
  DONE/NEEDS_REVIEW, rejects with the job error), then refreshes the avatar
  options. Sync response handling kept as fallback.
- The `/api/upgrade/avatar-job` endpoint still wraps the sync builder in a
  thread (its client expects avatar.glb copied into its own job folder);
  migrating it onto the queue is left with the Phase 6 jobs work.
- Verified: `test_avatar_async` green (split routing both modes, API 202/
  503/409, collect registration merging, adapter artifact copying with a
  faked builder, refusal); server/client/sprint18 failures unchanged vs
  baseline (10 pre-existing).

## Step 6 notes (jobs DB split, runner, distributed lease)

- `fitme/server/db.py`: catalog (`app.db`: meta/users/avatars/outfits/
  fit_reports) and jobs (`jobs.db`: jobs/job_events/telemetry) are now
  separate connections/files via `Database(path, jobs_path=None)` ->
  `conn`/`jobs_conn`, both WAL + busy_timeout. Job methods (submit/job/jobs/
  next_queued/mark_*/delete_job/events/add_event/add_telemetry) use
  `jobs_conn`; `count_jobs`/`active_jobs` added. A legacy single-file app.db
  is migrated on open (ATTACH copy, union-by-PK if both files already have
  history, legacy tables dropped; one-shot, verified by reopening).
  `Database(":memory:")` keeps both connections in-memory (unused today).
- Cross-process submit: `POST /api/jobs` with no in-process queue now writes
  the job row itself (201 QUEUED) instead of 503 — the jobs runner polls.
  `--no-queue` help text updated accordingly.
- `fitme.server --jobs-only` (new `run_jobs_only`): queue thread, no HTTP,
  blocks until interrupted. Compose profile `jobs` runs it from the worker
  image; the `api` profile sets `FITME_SLOT_BACKEND=file`.
- `FileLeaseBackend` (flock on `<lease_dir>/slots.lock` + lease.json with
  pid/slots/acquired_at; kernel releases on holder death) selectable via
  `FITME_SLOT_BACKEND=file` + `FITME_SLOT_LEASE_DIR`. Queue and orchestrator
  now lease through `lease_service()` (SlotLease gained a `hold` alias), so
  in split topology all GPU paths coordinate cross-process on one host.
  Honest limit: flock is single-host/shared-volume only — multi-host needs a
  real lease store (Postgres/Redis), documented in slots.py, not faked.
  Agent *runs* still execute as threads in the API process (the orchestrator
  state machine is unchanged); extracting them into the jobs runner is the
  remaining step-6 item, gated on the agent's direct DB writes moving behind
  the jobs connection (already physically separate after this split).
- Verified: `test_db_split` (fresh split, legacy migration + reopen,
  jobs-only runner with a fake queue), `test_file_lease` (flock contention
  across backends, lease.json lifecycle, shared-gate identity), updated
  `test_slot_lease`/`test_api_light`; server/client/sprint18/agent failures
  identical to baseline (the one new failure was a test querying telemetry
  via the catalog connection — updated to `jobs_conn`).

## Step 7 notes (photo/video intake services)

- `fitme/photo/service.py`: `PhotoJobRequest` (strict, front/back/folder +
  sex/group/tier/kind/fabric/name/pixels/samples) + `check_job` (existence +
  PIL verify) + `run_job` under slot-4 lease -> `photo_report.json` +
  manifest (`subject_type=photo`). CLI: `--probe` (deps w/o import),
  `--check`, job mode; exits 0 fitted / 3 rejected / 1 broke (missing dep
  named) / 2 refused. Existing `python -m fitme.photo` CLI unchanged.
- `fitme/video/service.py`: `VideoJobRequest` (`capture` = the mobile
  contract as JSON, `folder`, `expected?`, `pose_weights?`) +
  `validate_capture` (Capture + check_file) + `run_job` under slots 1+2+3
  (the same slots workflow A holds) -> `report.json` + manifest
  (`subject_type=video`, subject = fitted avatar_id) + qc_method surfaced.
  `--probe` reports `fitme.server.runtime.video_ml_status()` honestly.
- `Dockerfile.video`: slim + GL/X libs + ffmpeg + worker stack + `[video]`
  extras (MediaPipe 0.10.21 for bundled pose models, protobuf<5,
  ultralytics), CMD `--probe`. Compose `fitme-video` profile with the file
  lease env. Weights are NOT baked in: per `infra/weights.lock` they are
  still MISSING (the sandbox could not reach the release CDN); deployments
  provision via `FITME_YOLO_POSE_WEIGHTS`/`FITME_SAM_WEIGHTS` on the volume,
  and the YOLO -> MediaPipe -> silhouette chain stays honest about which ran.
- Verified: `test_intake_services` (check accept/refuse, slot-4 lease run
  with faked pipeline, exit codes 3/1/2, video capture validation,
  report+manifest, both `--probe`s, light-import subprocess); photo+video
  suites = 14 failures on both this branch and pristine HEAD (missing cv2 in
  the sandbox — pre-existing baseline, unchanged).

## Step 8 notes (static web extraction + standalone server)

- `fitme/server/static.py` (new, stdlib-only): owns `Response`/`ok`/`bad`,
  the CLIENT/UPGRADE path constants, `_client`/`_upgrade`/`_upgrade_models`
  logic (as `client_file`/`upgrade_index`/`upgrade_asset`/`models_manifest`/
  `model_file`) and the whole non-API route table (`static_response`).
  `api.py` re-exports the names (tests patch `api.UPGRADE_*` — the fixture now
  patches both modules) and delegates; `/page` stays API-side (DB-backed).
  Behaviour preserved exactly (same whitelist, traversal/symlink guards):
  `test_upgrade` + baseline suites identical.
- Cache policy now explicit in the responses: built upgrade assets
  (Vite content-hashed names) `max-age=31536000, immutable`; OBJ models
  `max-age=3600`; `models.json` `no-cache`; client files keep the handler's
  existing `no-store`.
- `FITME_STATIC_ORIGIN`: when set, the API 302s every static GET/HEAD to that
  origin (path preserved; `/` -> `{origin}/app`). This is how an external
  static host/CDN takes over assets: the shipped upgrade bundle has its
  `BASE_URL` baked in at build time, so the lever is server-side. The static
  host must send `Access-Control-Allow-Origin: *` for cross-origin OBJ
  fetches (the standalone server does).
- Standalone S1 server: `python -m fitme.server.static --root client
  --port 8080 [--api-origin URL]` serves the same trees and proxies
  `/api/*` + `/page` (streaming both ways, no socket timeout for long agent
  runs; request bodies are Content-Length buffered — chunked uploads are a
  documented limitation). Without an upstream it answers 503 JSON honestly.
  `Dockerfile.web` copies only package inits + static.py + client/ (no deps);
  compose `fitme-web` profile (8082) defaults `FITME_API_ORIGIN` to the
  `fitme-api` service — run `--profile web --profile api --profile jobs`.
- Verified: `test_static_web` (whitelist/traversal 404s, cache headers,
  origin redirects, real-socket proxy POST passthrough + streamed GET,
  no-upstream 503), `test_upgrade` green, server/client/sprint18 failures
  identical to baseline (10 pre-existing).

## Fashion-designer publish gate (post-phase feature)

- The Fashion Designer Architect validation already existed in deployed form:
  the lab validator `fitme.pattern_first.validate.validate` (schema, exact
  seamline connectivity, sampled intersections, seam-graph ratios with
  declared ease) plus the acceptance criteria in
  `docs/pattern_accuracy_gate.md` ("the agent owns the validation work: piece
  shape, seam orientation, grain, notches, darts, closures and allowances").
  `fitme/agent/fashion_designer.py` composes with it instead of duplicating
  it: the pattern-maker section delegates to the lab validator (lazy import,
  the sanctioned touch-point pattern; documented in `docs/pattern-lab.md`),
  and the agent adds the layers the lab validator explicitly disclaims —
  grain direction/placement, notch fractions, seam-allowance minimums,
  cut-quantity sanity (pattern maker); measurement accuracy (fitter: assembled
  garment circumferences at chest/waist/hip/bicep/neck vs body measurements +
  per-category ease ranges, sleeve/garment lengths, points of measure
  recomputed); the 2D front/back pose (designer: assembled front/back widths,
  hem balance, front/back chest balance, neckline scoops, shoulder slope,
  straight center edges); grade-rule sanity (grader). Body measurements
  resolve from provenance, then folder/avatar `measurements.json`
  (units-aware). `published` only with zero faults; every fault carries role
  + computed guidance.
- Publish wiring: `publish_gate(doc, folder, avatar_folder)` caches the
  verdict in `fashion_check.json` keyed by document hash. `api.py`
  `pipeline_stage2` serves blueprint.svg/json/dxf/pdf only when published —
  otherwise 409 with faults/guidance and a link to the report artifact.
  `pipeline_docs/stage_documents.py` likewise refuses to embed a held pattern
  (caption records the hold; no legacy fallback). Agent integration mirrors
  the house QC contract: `run_fashion_check(req)` + `qc_fashion(report)` in
  `machine.py` (exported from `fitme.agent`). CLI exits 0 published /
  3 held / 2 refused / 1 broke; `--probe` prints roles and ease ranges.
- Finding worth knowing: the lab shirt draft feeds the avatar `upper_arm`
  *circumference* into its `bicep` input but uses it as a flat sleeve width,
  so its garment bicep carries ~459 mm ease over a 320 mm arm. The gate
  correctly holds that draft (`bicep_ease` fault). Ranges were NOT loosened
  to pass it — fixing the draft's sleeve-width semantics is lab work; the
  gate now prevents the inaccurate draft from publishing meanwhile.
- Verified: `test_fashion_designer` (accurate fixture publishes with the full
  measurement table; lab-validator faults for open seamline/seam mismatch,
  held hem imbalance, allowance/grain faults; no-measurements held; lab draft
  held on bicep; gate caching; CLI exits; orchestrator QC pair; API 200 vs
  409 publish path), `test_pattern_lab_boundary` still green, and the
  server/client/sprint18/agent regression set identical to baseline.

## Edna MCP advisor integration (post-phase feature)

Edna (the garment MCP service on the Edna host, port 8766 — Phase 1 already
deployed there) is now a first-class advisor for fitme, wired with the
persistent-connector pattern: one session at startup, heartbeat every 60 s,
auto-reconnect with backoff, token from `.env`.

- `fitme/agent/edna.py`: `EdnaConnector` mirrors the Edna example connector's
  interface (`EdnaConnector()`, `start()`, `heartbeat_loop(60)`,
  `chat_stream(question, history)`, `call(tool, args)`) over the `mcp`
  streamable-HTTP client with a Bearer token, on its own loop thread with
  sync bridges (`call_sync`, `chat_sync`, `health_sync`, `available()`).
  Module import never requires `mcp` (lazy), so light images stay light.
  CLI `python -m fitme.agent.edna` mirrors the Phase 4 verification:
  `--check` (health + tools), `--agent` (interactive streamed chat with
  rolling history), `--call TOOL JSON`.
- Advisor precedence in `llm.pick()`: Edna (when `FITME_EDNA_ENABLED=1` and
  the heartbeat reports healthy) → Ollama `LLM` → deterministic `Rules`.
  `EdnaAdvisor.diagnose()` asks Edna for one bounded decision and runs it
  through the same `decide()`/`clamp_fix()` allowlist, so Edna advises with
  garment knowledge while the state machine stays bounded; any failure falls
  back to Rules. `OLLAMA_HOST`/`OLLAMA_MODEL` are now honoured as fallbacks
  behind `FITME_LLM_URL`/`FITME_LLM_MODEL`.
- Fashion gate advisory: with `FITME_EDNA_ADVISORY=1`, `publish_gate` asks
  Edna for stitching/construction advice on a report's faults and attaches it
  as `edna_advice` in `fashion_check.json`. Advisory only — the deterministic
  publish verdict never changes, and an unreachable Edna degrades to an
  `unavailable:` note.
- Packaging/config: `edna` extra in pyproject (`mcp`, `langchain-mcp-adapters`,
  `langchain-ollama` per the Edna setup instructions; the connector itself
  needs only `mcp`); `Dockerfile.server` installs `.[edna]`; compose `fitme`
  service passes `EDNA_MCP_URL` (default `http://host.docker.internal:8766/mcp`)
  and `FITME_EDNA_ENABLED` (default off); `.env.example` documents the vars
  (real `.env` stays gitignored).
- Verified: `test_edna_connector` (fake-session call/chat/heartbeat/reconnect,
  advisor bounding + fallback, pick() precedence, fashion advisory isolation,
  no-mcp import safety; live check opt-in via `EDNA_MCP_URL` +
  `FITME_EDNA_LIVE=1`, skipped in sandbox) and the regression set identical
  to baseline. The Phase 4/7 live checks (health/tools printout, Edna restart
  mid-conversation recovery) run on the Edna host against the real server.
- Avatar canonical home (2026-12-31 bugfix): async avatar builds registered
  their avatars to the build's job folder, so later fits/walks chased
  `<root>/jobs/avatar-<job>/body.npz` (never written there). Registration now
  copies artifacts into `<root>/avatars/<avatar_id>` and points the row there;
  `fitme.avatar_job` fails loudly when builder artifacts are missing instead
  of filing a hollow job; `resolve_avatar_folder` (storage) heals stale rows
  at agent-run time, and `heal_avatar_folders` repairs them at server start.
- Stage-validation gate (business rule, 2026-12-31): every autonomous stage
  outcome (pipeline stages 1–12) is validated by the Edna fashion designer
  before acceptance — deterministic enterprise checks (outcome/fault
  coherence, claimed artifacts) plus an Edna standards review. `concerns` /
  `rejected` hold the outcome at needs-review (a blocked walk bake also
  withholds the render); Edna can never turn a deterministic fail into a pass,
  and an unreachable Edna records `unavailable` and leaves the deterministic
  verdict standing. Every call is appended to the stage logs:
  `EDNA_VALIDATION` job events, `edna_validation_log.jsonl` in the job folder,
  attempt records in `agent_log.json`, and a per-stage `edna_validation`
  summary in the pipeline projection/support diagnostics
  (`fitme.agent.stage_validation`). `FITME_STAGE_VALIDATION=0` disables it.
