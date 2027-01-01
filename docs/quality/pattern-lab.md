# Pattern lab (quarantine boundary)

Experimental pattern/geometry research lives behind this boundary. It is
**not** part of the production fitting path, and the boundary is enforced by
`server/tests/test_pattern_lab_boundary.py` (the production import chain must
never load these modules).

## Inside the lab

- `server/fitme/pattern_first/` — measurement-driven pattern-first foundation
  (schema-validated documents, shirt block, SVG/DXF export). Its own
  `__init__` says it plainly: *"not connected to production fitting"*.
  `registry.py` raises `NotImplementedError` for unimplemented blocks rather
  than generating anything.
- `server/fitme/garment/pattern2d.py` — experimental explicit 2D sewing
  pattern model (mm). *"No seams are inferred."*
- `server/fitme/garment/pattern_mesh.py`, `stitch_plan.py` — experimental
  panel triangulation / sampled sewing constraints.
- `server/fitme/garment/garmentcode_reference.py` — experimental import of a
  restricted GarmentCode reference specification.
- `tools/pattern-reference/` — Node/FreeSewing Sophie reference generator
  (offline; writes a test fixture) and `inspect_fbx.py` (needs the optional
  `ufbx` package in a separate dev environment; never uploaded at runtime).

## Production touch-points

- `fitme.pattern_first.job.load_job_blueprint` / `load_blueprint` are imported
  **lazily, for draft-document rendering only**, by `fitme.server.api` (the
  pattern-first draft blueprint routes) and `fitme.pipeline_docs.stage_documents`.
  Those routes render documents from already-recorded job data; they never feed
  a fitting, a worker template, or the agent's stage execution.
- `fitme.agent.fashion_designer` (the Fashion Designer Architect publish gate)
  lazily imports `fitme.pattern_first.validate.validate` inside its pattern-maker
  section — the deployed lab validator is the pattern-maker core of the gate
  (schema, seamline connectivity, seam ratios with declared ease) — and adds the
  agent-owned checks the lab validator disclaims (per
  `docs/quality/pattern_accuracy_gate.md` point 5: "the agent owns the validation work").
  Nothing runs the lab at import time; the boundary test still passes.

Everything the lab exports is labelled experimental/unverified in its own
output (cut offsets are approximations, measurements may be
`avatar_measurement_unverified`). A pattern that passes the fashion gate is
*accurate as drafted*; it is still not a physically sampled production pattern
(the lab validator's own warning stands).

## Rules

1. No **module-level** import of lab modules from `fitme.server.api`,
   `fitme.agent`, `fitme.worker`, `fitme.fitting`, `fitme.library` or the
   production half of `fitme.garment`. The only lab imports allowed are the
   lazy, in-function touch-points listed above. The boundary test enforces the
   import chain in a subprocess (importing production must never load the lab).
2. Promoting a lab module to production means: remove it from the lab list
   here, delete its experimental labelling, add golden tests against real
   garments, and update this page — in that order, in one commit.
3. Lab dependencies (`ezdxf`, `shapely`, `jsonschema`) stay out of the worker
   image's critical path; they are only needed by the draft-document routes.
