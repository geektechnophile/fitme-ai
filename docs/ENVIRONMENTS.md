# Environments

The pipeline's law is **1 model = 1 task**: a stage runs in its own environment
and the only thing that crosses the boundary is a file in
`workspace/<job_id>/`. This document is how you build those environments.

```
scripts/bootstrap.sh          one pip/venv env for the whole CPU pipeline (no conda)
scripts/create_envs.sh        the per-stage conda envs from envs/*.yml
config/envs.toml              which env each stage runs in
```

## 1. The no-conda path (recommended to start)

```bash
bash scripts/bootstrap.sh --dev
source .venv/bin/activate
python scripts/doctor.py
bash scripts/demo.sh
```

That single venv covers Stages 1-3 completely: the offline spec extractor, the
procedural block generator, the SVG reader, the seam-QA gate, ezdxf, reportlab
and the sim bridge. No GPU, no model, no conda, no Blender.

`.env` is written from `.env.example` on first run (gitignored) for the optional
model endpoint variables.

## 2. The per-stage path

```bash
bash scripts/create_envs.sh --list                    # what exists, for which stage
bash scripts/create_envs.sh --dry-run                 # print the conda commands
bash scripts/create_envs.sh --only env_cad            # build one
bash scripts/create_envs.sh                           # build everything missing
bash scripts/create_envs.sh --force --only env_vlm    # rebuild one
```

The script skips envs that already exist, installs the repo editable
(`pip install -e . --no-deps`) into the envs marked `# fitme: install-repo = true`,
prints a licence note for anything academic, and finishes with the exact
`config/envs.toml` edit needed to put the envs to work. It needs
`conda`, `mamba` or `micromamba`; without one it tells you and stops (except
under `--dry-run`, which prints the plan anyway).

| Env file | Stage | Licence | Notes |
|---|---|---|---|
| `envs/env_cad.yml` | 3 (`cad`) | commercial-safe | **build this one.** shapely + ezdxf + reportlab, CPU only |
| `envs/env_vlm.yml` | 1 (`spec`) | commercial-safe | in-process Qwen2.5-VL; Ollama/vLLM need no python env at all |
| `envs/env_blender.yml` | 4a-5b | commercial-safe | pip `bpy` for headless boxes; full Blender preferred |
| `envs/env_pygarment.yml` | 2 (`panels`) | **academic-nc** | Design2GarmentCode / GarmentCode — install the checkout yourself |
| `envs/env_sewformer.yml` | 2 (`panels`) | **academic-nc** | photo → pattern |
| `envs/env_neuraltailor.yml` | 2 (`panels`) | **academic-nc** | 3D scan → pattern |
| `envs/env_motion.yml` | 4b (`motion`) | **academic-nc** | MDM / StableMoFusion; the default retargets a free BVH |

No env file fetches a model repository: every `git+https://…` line is commented
out on purpose. What you install is your licence decision — see
[`../LICENSE_AUDIT.md`](../LICENSE_AUDIT.md). `tests/test_envs.py` enforces that
(the marker comments, the pinned python, the required packages per stage, and
that nothing auto-downloads a repo).

## 3. Pointing stages at envs

`config/envs.toml` ships with every stage set to `kind = "local"` so a fresh
clone runs immediately. Switch a stage over by uncommenting/adjusting its block:

```toml
[stages.cad]
kind = "conda"
target = "env_cad"

[stages.panels]
kind = "conda"
target = "env_pygarment"
backend = "garmentcode"
license = "academic-nc"     # the orchestrator now warns and records it
```

The orchestrator turns that into
`conda run --no-capture-output -n env_cad python -m pipeline.stage3_cad …`; with
`kind = "docker"` it becomes a container with the repo mounted at `/work`, and
`kind = "blender"` becomes `blender --background --python …`. Nothing else
changes — same artifacts, same logs, same manifest.

`--local` on the orchestrator overrides all of it for a single run, which is how
CI and the test suite execute stages.

## 4. Verifying

```bash
python scripts/doctor.py            # stages, binaries, licence notes
bash scripts/create_envs.sh --list  # env inventory with stage + licence
python -m pytest tests/test_envs.py -q
```

`doctor.py` marks each stage `ready` / `missing` with the dependency that is
absent, so a failed run is diagnosed before a 40-minute cloth bake starts.

## 5. Notes per environment

* **env_cad** — the only mandatory env. `shapely` drives the mitred seam
  allowance (a bisector fallback exists but is approximate); `ezdxf` writes the
  AAMA layers; `reportlab` writes the 1:1 tiled PDF.
* **env_vlm** — Ollama on the host is the lightest option
  (`FITME_SPEC_BACKEND=ollama`, no python deps). The file pins CPU torch by
  default; uncomment `pytorch-cuda` for a GPU build.
* **env_blender** — pip `bpy` is CPython-version specific (4.2 ↔ python 3.11) and
  does not ship MPFB2, the Freestyle SVG addon or FFmpeg, so the pipeline falls
  back to the primitive body, annotation-only flats and no `walk.mp4`. Prefer a
  real Blender install with `kind = "blender"`.
* **env_pygarment / env_sewformer / env_neuraltailor** — pinned to the pythons
  those research codebases need (3.9/3.10) and numpy `<2`. Point Stage 2 at them
  with `[backends.<name>] command = [...]`; Stage 2 validates their output and
  falls back to the procedural generator if it fails.
* **env_motion** — optional. `walk_motion.bvh` can also just be dropped into
  `input/` or pointed at with `FITME_WALK_BVH`.
