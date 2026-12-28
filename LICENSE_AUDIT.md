# Licence audit

Every stage exists in two forms: a **commercial-safe default** and an optional
**research model**. This file records which is which, so a run can be audited
without reading the code. The orchestrator emits the same information per run in
`workspace/<job_id>/meta/license_audit.json`, and warns on stdout whenever an
academic/non-commercial component is selected.

## Commercial-safe path (default, no opt-in needed)

| Component | Where | Licence | Notes |
|---|---|---|---|
| Pydantic, `shapely`, `ezdxf`, `reportlab` | Stage 1/3 | MIT / BSD | geometry, DXF, PDF |
| Offline spec extractor | `pipeline/stage1_spec.py` | this repo | regex/keyword, no model |
| Procedural block generator | `pipeline/cad/blocks.py` | this repo | drafts from measurements + ease |
| SVG reader / seam gate / DXF / PDF | `pipeline/cad/` | this repo | no third-party model |
| Blender (Cycles, Freestyle, Geometry Nodes) | Stage 4/5 | GPL (as an executable) | invoked as a subprocess, not linked |
| MPFB2 / MakeHuman assets | Stage 4a | CC0 | parametric body, **no SMPL** |
| CMU-style BVH walk cycle | Stage 4b | free/CC | retargeted by bone-name aliases |
| Poly Haven / ambientCG textures | Stage 5 | CC0 | optional HDRI via `FITME_HDRI` |
| Inkscape, Seamly2D / Valentina | optional CLI | GPL (external tools) | called out to, never bundled |

**Nothing in that table requires a GPU, an API key, or a non-commercial licence.**

## Academic / non-commercial components (opt-in only)

| Component | Stage | Licence | How it is enabled |
|---|---|---|---|
| Design2GarmentCode + GarmentCode / PyGarment | 2 | academic / non-commercial | `[stages.panels] backend="garmentcode"`, `license="academic-nc"` + `[backends.garmentcode].command` |
| Sewformer (photo -> pattern) | 2 | research-only | `backend="sewformer"` + command |
| NeuralTailor (scan -> pattern) | 2 | research-only | `backend="neuraltailor"` + command |
| GarmentDiffusion / SewingLDM | 2 | research-only | adapter via `[backends.*]` |
| MDM / StableMoFusion (motion) | 4b | research-only | set `[stages.motion] license="academic-nc"` and drop the BVH in `input/walk_motion.bvh` |
| SMPL / SMPL-X body models | 4a | explicitly **excluded** | not used anywhere in this repo |

### What the pipeline does when one is enabled

1. `python -m pipeline.orchestrator run …` prints
   `license: backend 'garmentcode' is academic-nc` before the first stage starts.
2. `meta/license_audit.json` records every stage's `kind`, `backend`, `license`
   and an `academic: true|false` flag.
3. `python scripts/doctor.py` lists the same warnings.
4. The stage's output is otherwise identical, so switching back to the
   commercial-safe path needs no artifact changes -- only a config edit.

### Model weights are never redistributed

No model weights, no mocap files and no textures are committed here. Every
adapter takes a local command; the repo ships only the *contract* (files in,
files out). `examples/mocap/walk.bvh` is a procedurally generated placeholder
walk cycle produced by `pipeline/blender/motion.py`, not third-party data.

## Verdict

* Shipping a commercial product with the default path: **clear**.
* Shipping with an academic model enabled: the user is responsible for that
  model's terms; the pipeline records the choice rather than hiding it.
