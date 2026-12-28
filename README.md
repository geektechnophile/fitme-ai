# fitme-pipeline

An open-source, **file-driven** garment generation pipeline: prompt (or sketch /
photo / scan) -> structured spec -> 2D panels -> ASTM/AAMA DXF + 1:1 printable
pattern -> rigged avatar -> walk cycle -> sewn cloth simulation -> Cycles renders,
3D stitches and 2D technical flats.

It is built as a replacement for CLO 3D's **file outputs** without CLO 3D: every
stage writes a named artifact, and no stage ever imports another stage's code.

```
prompt/sketch/photo ──> spec.json ──> panels_raw.svg + stitch_pairs.json
                                        │
                                        ├──> pattern_aama.dxf  (layers 1/8/4/7/11)
                                        ├──> pattern_1to1.pdf  (tiled, 1:1, calibration)
                                        └──> sim/garment_mesh.json + sim/fabric.json
                                                   │
                                        avatar.blend + walk_motion.bvh
                                                   │
                                        garment_animated.glb  (baked cloth)
                                                   │
                                renders/*.png, tension_map.png, walk.mp4, flats.svg
```

## Core architectural law

**1 model = 1 task.** Every AI model lives in its own conda env or Docker image,
selected in [`config/envs.toml`](config/envs.toml); the orchestrator launches
each stage as a subprocess and the two ends communicate *only* through typed
files in `workspace/<job_id>/`. Nothing is passed in memory, nothing is imported
across an environment boundary, and any stage can be re-run in isolation.

## Quickstart

```bash
bash scripts/bootstrap.sh --dev      # one venv, no conda: pip install -e '.[cad,dev]'
source .venv/bin/activate

python scripts/doctor.py             # what can this machine run?
bash scripts/demo.sh                 # prompt -> spec -> panels -> DXF + PDF

# or drive it directly
python -m pipeline.orchestrator run --input examples/prompt_shirt.txt --steps spec,panels,cad
python -m pipeline.orchestrator status  --job workspace/<job_id>
python -m pipeline.orchestrator validate --job workspace/<job_id>
python -m pipeline.orchestrator run --job workspace/<job_id> --steps cad --force
```

Output for the default shirt prompt (all verified in this repo's test suite):

```
seam QA PASS: 4 ok / 4 warn / 0 fail of 8 seams
stage3: 4 panels -> pattern_aama.dxf ({'1': 4, '8': 4, '4': 50, '7': 20, '11': 16}),
        33 PDF pages, 91 sim triangles
```

## Environments

Two paths, both scripted:

```bash
bash scripts/bootstrap.sh --dev            # single pip/venv env (Stages 1-3, CPU, no conda)
bash scripts/create_envs.sh --list         # per-stage conda envs from envs/*.yml
bash scripts/create_envs.sh --only env_cad # build one (or omit --only for all)
bash scripts/create_envs.sh --dry-run      # print the conda commands, change nothing
```

`envs/` holds one file per task, matching `config/envs.toml`:
`env_cad` (Stage 3, the only mandatory one), `env_vlm` (Stage 1 VLM),
`env_blender` (pip `bpy` for headless boxes), and the opt-in academic ones
`env_pygarment`, `env_sewformer`, `env_neuraltailor`, `env_motion`. No env file
fetches a model repository — those lines ship commented out, because what you
install is your licence decision. Details: [`docs/ENVIRONMENTS.md`](docs/ENVIRONMENTS.md).

```toml
[stages.cad]           # after `create_envs.sh --only env_cad`
kind = "conda"
target = "env_cad"
```

## Stages

| # | Stage | Runs in | Reads | Writes |
|---|-------|---------|-------|--------|
| 1 | `spec` | `env_vlm` (Ollama / vLLM / HF) or the offline extractor | `input/prompt.txt`, `input/sketch.png`, `input/photo.png` | `spec.json` |
| 2 | `panels` | `env_pygarment` / `env_sewformer` / `env_neuraltailor` or procedural | `spec.json` | `panels_raw.svg`, `stitch_pairs.json` |
| 3 | `cad` | `env_cad` (svgpathtools/shapely/ezdxf/reportlab) | panels + stitch graph | `pattern_aama.dxf`, `pattern_1to1.pdf`, `sim/garment_mesh.json`, `sim/fabric.json` |
| 4a | `avatar` | `blender` (MPFB2 + Rigify) | `spec.json` | `avatar.blend` |
| 4b | `motion` | `blender` (CMU BVH retarget, or MDM output) | `avatar.blend` | `walk_motion.bvh` |
| 4c | `sim` | `blender` (cloth + sewing) | avatar, motion, mesh, fabric | `garment_animated.glb` |
| 5a | `render` | `blender` (Cycles) | `garment_animated.glb` | `renders/*.png`, `tension_map.png`, `walk.mp4` |
| 5b | `flats` | `blender` (Freestyle SVG) | mesh + spec | `flats.svg` |

Every stage is also a standalone CLI (`python -m pipeline.stage3_cad --workspace …`),
and `python -m pipeline.blender.blender_pipeline --stage validate` checks the
artifact contract without Blender installed.

## The file contract

One folder per job, names fixed by [`pipeline/workspace.py`](pipeline/workspace.py):

```
workspace/<job_id>/
├── input/prompt.txt | sketch.png | photo.png
├── spec.json                    # Stage 1: strict Pydantic spec (see below)
├── panels_raw.svg               # Stage 2: 1:1 cm, Y up, one <g> per panel
├── stitch_pairs.json            # Stage 2: the sewing graph
├── pattern_aama.dxf             # Stage 3: layers 1 cut / 8 sew / 4 notch / 7 grain / 11 note
├── pattern_1to1.pdf             # Stage 3: tiled, 100 mm calibration square per sheet
├── sim/garment_mesh.json        # Stage 3 -> 4: triangulated panels + seam loops
├── sim/fabric.json              # Stage 3 -> 4/5: cloth physics + shading profile
├── avatar.blend                 # Stage 4a
├── walk_motion.bvh              # Stage 4b
├── garment_animated.glb         # Stage 4c
├── flats.svg                    # Stage 5b (+ tension_map.png, walk.mp4, renders/)
├── qa/*.json                    # seam gate, per-stage reports
├── logs/<stage>.log              # stdout+stderr of every subprocess
└── meta/run.json                # manifest: status, durations, commands, warnings
```

`spec.json` is validated with `extra="forbid"`, so a model that invents a field
fails at the boundary instead of poisoning Stage 3:

```json
{
  "category": "shirt", "silhouette": "regular", "neckline": "crew", "sleeve": "long",
  "length": "74cm", "ease_cm": {"chest": 6.0, "waist": 4.0, "hip": 5.0}, "size": "M",
  "measurements_cm": {"chest": 94.0, "waist": 78.0, "hip": 102.0, "height": 174.0, "shoulder": 42.0},
  "fabric_gsm": 160, "stretch_pct": 0.0, "material_type": "cotton",
  "seam_allowance_cm": 1.0, "stitch_type": "lockstitch"
}
```

## What Stage 3 actually guarantees

* **Seam-length gate.** Every pair in `stitch_pairs.json` has both edges
  measured; a difference above 2.0 mm (+ any ease the seam *declares* via
  `ease_mm`) is reported per seam in `qa/seam_qa.json` and printed. A drafting
  error shows up as a diagnostic, never as a crash: the DXF/PDF are still
  produced so you can fix the pair in Seamly2D.
* **Seam allowance** via a mitred `shapely` offset (bisector fallback if shapely
  is absent, with a warning), self-intersection checked per panel.
* **Notches** at quarter/mid points of sewn edges, **grainlines** with arrowheads,
  **labels** carrying cut count, size, seam allowance and stitch type.
* **ASTM/AAMA layer discipline** (`1` cut, `8` sew, `4` notches, `7` grain,
  `11` annotation), `$INSUNITS = 4` (cm), title block, panels shelf-packed onto a
  sheet so nothing overlaps.
* **1:1 PDF** tiled across sheets with overlap, crop marks, per-tile labels and a
  100 x 100 mm calibration square on the cover page (verify it with a ruler
  before cutting anything).
* **Sim bridge** in typed JSON: a low-resolution triangulated mesh with named
  seam loops, so the Blender environment never parses DXF or SVG.

## Fabric, cloth and shading

`sim/fabric.json` is the single mapping from `fabric_gsm` / `stretch_pct` /
`material_type` to physics (mass, structural/bending/shear stiffness, damping,
friction, thickness) and to Principled BSDF hints (sheen, sheen roughness,
roughness, fuzz, alpha). The Blender stage only reads that file, so a different
solver can reuse the same numbers.

## Licensing

See [`LICENSE_AUDIT.md`](LICENSE_AUDIT.md). Short version: the default path
(offline spec extractor, procedural block generator, Stage 3 CAD, MPFB2 avatar,
CMU-style mocap, Cycles) is **commercial-safe**. Academic/non-commercial models
(Design2GarmentCode/PyGarment, Sewformer, NeuralTailor, MDM) are optional
adapters that must be enabled explicitly; when they are, the orchestrator warns
at run time and records the decision in `meta/license_audit.json`.

## What is verified, and what needs a GPU/Blender box

Verified by `pytest` (207 tests) on a plain CPU container:

* the data contract, SVG parsing (units, transforms, arcs, edge chaining),
* the procedural block generator (closed, non-self-intersecting panels, exact or
  declared seam-length parity for every seam family),
* the whole Stage 3 chain end-to-end: DXF re-opened with ezdxf and layer counts
  asserted, PDF produced, tile coverage proven geometrically, sim JSON validated,
* the orchestrator (stage graph, resume, caching, artifact gates, manifest,
  license audit), the offline spec extractor, the BVH writer, stitch path maths,
  the tension ramp and the flats composer, plus the no-Blender `validate` stage,
* the environment definitions themselves: every `envs/*.yml` parses, pins python,
  carries its stage/licence marker, ships the packages its stage needs, and never
  auto-fetches a model repo (see `tests/test_envs.py`).

Requires your own hardware and is therefore **not** executed here: MPFB2 body
generation, Rigify weights, cloth baking, Cycles renders and Freestyle SVG
export. Each of those is wrapped so that a missing addon degrades to a documented
fallback (primitive body, welded seams instead of sewing springs, beveled curves
instead of Geometry Nodes) rather than failing the run.

## Repository map

```
pipeline/
├── schema.py            # the data contract (spec + stitch graph)
├── workspace.py         # artifact names, stage graph, manifest
├── envs.py              # local / conda / docker / blender runners
├── orchestrator.py      # CLI: run, status, validate, stages
├── stage1_spec.py       # input -> spec.json (offline | ollama | openai | transformers)
├── stage2_panels.py     # spec -> panels + sewing graph (procedural | ML adapters)
├── stage3_cad.py        # panels -> DXF + PDF + sim bridge   (alias: cad_processor.py)
├── physics.py           # fabric profile mapping
├── cad/                 # svg reader/writer, geometry, QA gate, DXF, PDF, mesh
└── blender/             # avatar, motion, cloth, stitches, render, flats (headless)
envs/                    # one conda env file per task (env_cad, env_vlm, ...)
config/envs.toml         # stage -> environment, licence flags, model adapters
tests/                   # 207 tests, no mocks for the CAD/orchestrator paths
scripts/                 # doctor.py (environment), demo.sh (end-to-end demo)
docs/ARCHITECTURE.md     # stage-by-stage design notes and extension points
```

## Extending

* **New Stage 2 model:** add `[backends.<name>] command = [...]` to
  `config/envs.toml`; it must accept `--spec`/`--out` and write the two contract
  files. Stage 2 validates them and falls back to the procedural block if they
  fail. No code change needed.
* **New spec field:** add it to `pipeline/schema.py` (with bounds), then read it
  in the stage that needs it. Validation is automatic for every backend.
* **New stage:** declare it in `STAGE_IO`, add a module, and map it in
  `orchestrator.STAGE_MODULES`; the dependency expansion and artifact gates come
  for free.
* **Different renderer/solver:** consume `sim/garment_mesh.json` +
  `sim/fabric.json`; that is the whole interface.
