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

## The one production touch-point

`fitme.pattern_first.job.load_job_blueprint` / `load_blueprint` are imported
**lazily, for draft-document rendering only**, by `fitme.server.api` (the
pattern-first draft blueprint routes) and `fitme.pipeline_docs.stage_documents`.
Those routes render documents from already-recorded job data; they never feed
a fitting, a worker template, or the agent. Everything the lab exports is
labelled experimental/unverified in its own output (cut offsets are
approximations, measurements may be `avatar_measurement_unverified`).

## Rules

1. Nothing in `fitme.server.api` (module level), `fitme.agent`, `fitme.worker`,
   `fitme.fitting`, `fitme.library` or the production half of `fitme.garment`
   may import the lab modules. The boundary test enforces this in a subprocess.
2. Promoting a lab module to production means: remove it from the lab list
   here, delete its experimental labelling, add golden tests against real
   garments, and update this page — in that order, in one commit.
3. Lab dependencies (`ezdxf`, `shapely`, `jsonschema`) stay out of the worker
   image's critical path; they are only needed by the draft-document routes.
