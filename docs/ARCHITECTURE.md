# Architecture and design notes

This is the reasoning behind the code: what each stage owns, why the boundaries
are files, and where the known approximations are.

## 1. Why files, not calls

The pipeline spans environments that cannot coexist in one process: a CUDA
PyTorch env for a vision model, a CUDA-free env for `ezdxf`, and Blender's own
Python. The LLD's rule is *1 model = 1 task*, so the only thing stages share is a
directory:

```
workspace/<job_id>/…      # exactly the names in pipeline/workspace.py:ARTIFACTS
```

Consequences that are deliberate:

* Every stage is individually runnable and individually re-runnable
  (`--steps cad --force`) without re-running upstream work.
* Failures are debuggable from files: `logs/<stage>.log`, `qa/*.json`, and the
  manifest in `meta/run.json` with the exact argv that ran.
* A stage is only started when its declared inputs exist, and only accepted when
  its declared outputs exist (`STAGE_IO` + `Workspace.require`). A stage that
  exits 0 without producing its artifacts is a failure, not a success.

## 2. Stage boundaries

### Stage 1 — spec (`pipeline/stage1_spec.py`)

Four backends, one output gate: `offline`, `ollama`, `openai` (vLLM/TGI/llama.cpp),
`transformers` (in-process). Image inputs are base64-encoded into the VLM request
only; nothing is written outside `input/`.

The offline extractor is not a toy: it is the *floor*. It turns "oversized denim
jacket, size L, chest 104, topstitch, 380 gsm" into a complete, valid spec with
no network and no GPU, which is what makes the rest of the pipeline testable.
Model outputs are validated with `pydantic`; a failure triggers exactly one
repair round-trip carrying the validation error, then the offline extractor takes
over (with a recorded warning) rather than leaving a half-written `spec.json`.

### Stage 2 — panels + sewing graph (`pipeline/stage2_panels.py`)

Routing is by *input modality*, as specified: text/sketch -> Design2GarmentCode,
photo -> Sewformer, scan -> NeuralTailor. Those models are adapters: Stage 2 runs
their command, then parses the two files they wrote and validates them
(`Pattern.load`, edge references, closed outlines). If a backend is unconfigured,
not on PATH, crashes, or writes geometry that fails validation, the stage falls
back to the procedural block generator and records the exact reason in
`qa/panels_report.json`.

The procedural generator (`pipeline/cad/blocks.py`) drafts bodice / skirt /
trouser blocks from measurements + ease. Two properties matter:

* **Seamed edges are drafted identically on both panels** (shoulder, side seam,
  underarm, outseam, inseam), so seam-length parity is exact, not approximate.
* **Sleeve cap ease is declared, not hidden.** The cap is a cubic whose fullness
  is solved by bisection to hit `armhole_length + ease`, and the resulting
  difference is written into the seam's `ease_mm`. The Stage 3 gate therefore
  distinguishes a real cap ease from a drafting bug.

Output is outline-only: no seam allowance, no notches, no grainline. Stage 3 owns
those, which is why Stage 2 can be swapped for any model without touching CAD.

### Stage 3 — CAD (`pipeline/stage3_cad.py`, `pipeline/cad/`)

`svg.py` reads panels with **no third-party dependency** (own path parser:
M/L/H/V/C/S/Q/T/A/Z, relative forms, arcs converted to cubics, transform chains,
`<polygon>`), normalises everything to centimetres with Y up, and chains edges
into a closed outline — reordering or reversing edges when the file is not drawn
in order, and saying so.

Then, per panel: seam-length QA, mitred seam allowance, notch ticks at
quarter/mid points of sewn edges, grainline with arrowheads, and labels carrying
cut count, size, allowance and stitch. Panels are shelf-packed onto a sheet
(deterministic: tallest first) so DXF entities never overlap.

Exports:

* `pattern_aama.dxf` — layers `1` cut, `8` sew, `4` notch, `7` grain, `11`
  annotation; `$INSUNITS = 4`; title block; custom header vars with the spec hash
  so a DXF can be traced back to the run.
* `pattern_1to1.pdf` — one tile per page with a named overlap, crop marks, a
  cover page with the seam-QA table and a 100 mm calibration square. Tile
  coverage is proven in `tests/test_cad.py::TestTiling`, not eyeballed.
* `sim/garment_mesh.json` + `sim/fabric.json` — the only interface the 3D side
  gets. Panels are simplified (0.5 mm) and ear-clipped into a coarse sim mesh,
  with named vertex loops per seam. Coarse on purpose: bake cheap, subdivide for
  render.

### Stage 4 — avatar, motion, cloth (`pipeline/blender/`)

* **Avatar**: MPFB2 if the addon is present, otherwise a bmesh primitive body.
  Both go through the same measurement fitter: scale to the specified height, then
  scale vertices radially inside three anatomical bands (Gaussian falloff) until
  the measured circumference matches chest/waist/hip. Ratios are clamped to
  ±38 % so a bad spec cannot explode the mesh.
* **Motion**: import a free BVH, alias-match bones onto the rig and keyframe the
  retarget; if no BVH is available, write a valid procedural walk cycle
  (`examples/mocap/walk.bvh` is one of these, so the path is always exercised).
* **Cloth**: panels are wrapped onto a cylinder around the torso and sewn.
  `--sew-mode auto` tries real Blender sewing springs first; if the operator is
  unavailable in that build, cross-panel seams are **welded** (`bmesh`
  `remove_doubles` after averaging paired loop vertices), which closes the garment
  geometrically. The mode actually used is recorded in `qa/blender_sim.json`.
* **Stitches**: geometry nodes (`Mesh to Curve -> Resample -> Curve to Mesh`)
  generating 0.3 mm thread in three profiles: dashed lockstitch, serpentine
  overlock, 6 mm offset topstitch. Falls back to beveled curves without GN.

### Stage 5 — render, tension, flats

Cycles with OpenImageDenoise, AgX view transform, 3-point area rig, optional HDRI
via `FITME_HDRI`, Principled BSDF fed from `sim/fabric.json` (sheen, sheen
roughness, roughness, fuzz, alpha) plus a procedural weave bump.

The tension map measures per-edge stretch on the evaluated (deformed) mesh against
the rest mesh, pushes it to vertices, and rasterises a blue->red ramp into
`tension_map.png` — a debugging artefact as much as a render.

Flats come from Freestyle's SVG exporter in orthographic front/back, then a pure
Python pass adds the spec table, the dashed topstitch overlay and the title
block. Because both the flats and the render come from the same mesh, the 2D
technical drawing cannot drift from the 3D garment.

## 3. Known approximations (stated, not hidden)

1. Panels start wrapped on a cylinder, not positioned by a 3D garment tool. The
   sim pulls them home; a production pipeline would use a marker/mannequin
   placement pass.
2. Without sewing springs available in a given Blender build, seams are welded
   rather than dynamically sewn. Visually similar, physically stiffer.
3. The block generator covers bodice/skirt/trouser with no darts, plackets,
   pockets or waistband; those are listed in `panels_report.json`.
4. The tension map is a stretch ratio per vertex, not a stress tensor.
5. Freestyle SVG output needs the Blender addon; without it `flats.svg` contains
   annotations only.

## 4. Testing strategy

The rule: **never mock a boundary that can be run.** Tests execute the real
offline extractor, the real procedural generator, the real SVG round trip and the
real Stage 3 chain into a temp job directory, then assert on the artifacts by
re-opening them (`ezdxf.readfile`, `Pattern.load`, `json.load`, `%PDF-` header).
Blender-only code is tested either side of `bpy`: BVH text validity, stitch path
maths, loop pairing, the colour ramp, flats composition, and the no-Blender
`--stage validate` contract check.
