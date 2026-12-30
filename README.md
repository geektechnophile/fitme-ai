# fitme-ai

A virtual fitting agent for one local server. When it's finished, a phone video or typed-in sizes become a 3D avatar, the avatar tries on an outfit, and the result is a 60-second ramp-walk video.

**What works today:** the avatar, from typed-in sizes (Sprint 1 of 10). See the [plan](docs/ai_virtual_fitting_10_sprint_plan_reordered.md) for the rest.

![A woman of 160 cm and a man of 172 cm, seen from the front, the side and the back, and in mid-step](docs/images/sample-avatars.jpg)

## Install on Ubuntu

It needs Python 3.11, because Blender 4.5 loads in no other version, and about 10 GB of disk.

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.11 python3.11-venv libgl1 libice6 libsm6 libxfixes3 libxi6 libxrender1 libxkbcommon0

cd server
python3.11 -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
```

## Upgrade page

The particle-based prototype is integrated as a separate page at **`/upgrade`** on the FitMe server. Its browser files are included in the project, so there is no separate client build or server to start. Run FitMe as usual:

```bash
cd server
python -m fitme.server --root . --port 8080
```

Then visit `http://localhost:8080/upgrade`. The existing app remains at `/app`. The build icon submits an avatar job; choose one catalogue outfit and submit a fitting job, optionally with a 10-second ramp walk. The notifications panel tracks jobs submitted from the current browser. Fitting and video generation require the configured Blender/FFmpeg runtime; a submitted job is not a guarantee that it will succeed.

### Missing Python modules during avatar creation

SciPy and Warp are required server dependencies, not browser dependencies. If an avatar job reports `No module named 'scipy'` or `No module named 'warp'`, stop the server and install the server package into **the same Python environment** used to run it:

```bash
cd server
# Activate the same virtual environment used to start the server, if applicable.
python -m pip install -e .
python -c "import sys, scipy, warp; print(sys.executable, scipy.__version__, warp.__version__)"
python -m fitme.server --root . --port 8080
```

Then submit a new avatar job; old failed jobs do not restart automatically. If only Warp is missing and the other dependencies are already installed, `python -m pip install warp-lang==1.20.1` is a targeted repair (the import name is `warp`, but the package is `warp-lang`). The equivalent targeted SciPy repair is `python -m pip install scipy==1.17.1`. The upgrade notifications panel has a pipeline-log view with a dependency-presence check; presence alone does not verify binary compatibility. A package installed into a different Python or virtual environment will not fix the server.

For developers changing the upgrade frontend, Node.js 20.19+ or 22.12+ is needed to regenerate the checked-in browser files: run `npm ci && npm run build` in `client/upgrade`, and include the updated `built/` files with the source changes. OBJ files are read directly from `client/upgrade/assets-obj/` by the Python server; they are not duplicated in the bundle.

## Make an avatar

Lengths are in centimetres and weight is in kilograms. Sex, age and height are required, and every other size you add makes the body closer to the person. [How to measure](docs/measurements.md) lists all of them.

```bash
fitme-avatar --sex female --age 28 --height 160 --weight 56 --chest 88 --waist 72 --hip 96 --id sample
```

This writes three files to `avatars/sample/`:

| File | What it is |
| --- | --- |
| `avatar.glb` | Life-size avatar with a skeleton. Opens in any glTF viewer |
| `measurements.json` | Every size on the avatar, which ones were typed or estimated, how well they match, and the check of the finished file |
| `body.npz` | The exact body, used by later stages |

It takes 10 to 30 seconds on a two-core machine. The first run takes about a minute longer and stores 0.8 GB in `~/.cache/anny`.

The body is fitted on the CPU, so `gpu_memory_mb` in `measurements.json` should be 0 on a PC with an NVIDIA card. It is `null` where the driver can't be asked.

The command ends with code 0 when the avatar matches the sizes, 3 when it was made but some sizes can't be true together, 2 when the input is refused (nothing is written), and 1 if something broke.

To see avatars as a picture:

```bash
python tools/preview.py avatars/sample/avatar.glb --out preview.png
```

`avatars/` holds people's bodies, so Git ignores it.

## Make the garment library

```bash
cd server
python -m fitme.library --list                 # 242 sizes across 160 garments
python -m fitme.library young-adults-male-polo-shirt
python -m fitme.library --wave 1 --workers 2   # a whole wave
```

Every garment is cut from our own patterns, settled on its mannequin through
cloth simulation, checked (nothing clipped, no missing details) and
photographed. Each outfit lands in `gallery/<outfit-id>/`:

* `outfit.json` — the template file: status, faults, fit numbers, fingerprint.
* `thumbnail.jpg` — front and back, with plain underwear drawn where the
  garment would otherwise show bare skin.
* `pattern.svg` — the real-size sewing pattern in millimetres.

`gallery/library.json` indexes them all. A build whose code and size chart
haven't changed is skipped, so a second run is instant. The command ends with
code 0 when everything passed, 3 when some outfits need review (their `faults`
say why), 2 when the input is refused, and 1 if something broke.

`gallery/` is generated output, so Git ignores it. One garment takes about a
minute; a wave of 141 sizes takes hours.

## Fit an outfit on a person

```bash
cd server
python -m fitme.fitting --avatar avatars/sample --outfit young-adults-male-polo-shirt
python -m fitme.fitting --body my-body.npz --sex female --age 30 \
    --outfit young-adults-female-formal-shirt --mode custom_tailored --ease chest=2
```

Two fit modes, as the catalogue declares. `auto_size_tier` (the default) sizes every piece
separately, so a small shirt with medium trousers is fine; `custom_tailored` cuts on the wearer,
with `--ease PART=CM` setting the ease by hand (chest, waist, hip, thigh, arm, calf). Each
fitting writes into `fits/`:

* `output2.glb` — the dressed avatar for 360° viewing, textures packed in.
* `fit_reconciliation_report.json` — what was asked for, what was cut and how the cloth sits:
  stretch, clearance and tension/clearance zones per body zone.
* `thumbnail.jpg` and `pattern.svg`, as the library writes them.

The same exit codes as `fitme.library`: 0 passed, 3 a person should look, 2 bad input, 1 broke.
A fitting takes one to two minutes.

## Run Blender as a service

Everything Blender does goes through one JSON job specification and one worker:

```bash
cd server
python -m fitme.worker job.json          # run one job, write telemetry.json
python -m fitme.worker --check job.json  # validate the job and stop
python -m fitme.worker --probe           # which render engine this machine can use
```

A job names its template (`avatar_build`, `garment_validate`, `outfit_fit`, `studio_render`)
and fills in the sections it needs: identifiers, geometry inputs, fit controls, simulation
controls, render controls, and outputs and telemetry. The worker validates it, runs the
template in headless Blender and writes `telemetry.json` — status, clipping vertex count, a
bounding-box check, keyframe samples and the render settings used. Exit codes: 0 passed,
3 a person should look, 2 the job was refused, 1 it broke.

`studio_render` uses the canonical studio scene (1 unit = 1 m, neutral ramp backdrop,
three-point light). The render engine resolves per machine: EEVEE when `FITME_EEVEE=1` says it
runs here (`--probe` tests that for you), otherwise Cycles on an OptiX card, otherwise Cycles
on the processor — and the choice lands in the telemetry.

## Test

```bash
pytest
```

This builds real avatars and settles real garments, and takes about five minutes.

## Garment studio backend (`backend/` + `patterns/`)

The second codebase merged into this repository (branch
`arena/9b98dee5-fitme-ai`, continued on `feature/2d-pattern-hold`) is an
**agentic studio for garment generation** built around
[SwiftTailor](https://github.com/Qualcomm-AI-research/garment-gen): pick a
garment in a retro, icon-only console, and five agents — intake → pattern →
sewer → critic → publish — plan the request, run the two-stage model
(PatternMaker produces the sewing-pattern specification, GarmentSewer turns
it into a 3D mesh), check what came back, and hand you the pattern, the mesh
and a turntable of renders. No cloth simulator is involved; the studio adds
the agentic layer, the renderers and the deliverables around the model.

```bash
cd backend
make install     # venv + dependencies (~10 s, no GPU needed)
make run         # → http://localhost:8000/   (console)  ·  /docs  (API)
make test        # deterministic-engine test suite, no GPU
```

Full backend documentation — agents, engine adapter, environment variables,
endpoints, layout — lives in [`backend/README.md`](backend/README.md), with
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and
[`docs/GPU-DEPLOY.md`](docs/GPU-DEPLOY.md) for the real-model setup. With no
GPU/weights the studio runs a deterministic mock engine that writes the same
file types in the same schema and says so in `/api/capabilities`, the log and
the artifact manifest. Each run produces `pattern.svg`, `pattern.json`,
`garment.obj`/`garment.glb`, `garment.gim.png`, twelve turntable frames, a
copyable `run.log` and `garment-studio.zip`. Removing the model again is one
command (`bash scripts/teardown-model.sh`); `bash scripts/uninstall.sh` also
removes this checkout's studio state.

Repository layout for this part: `backend/` (FastAPI studio: five agents +
SwiftTailor adapter + renderers), `patterns/` (the console), `scripts/`
(icon tooling). The studio code is BSD-3-Clause-Clear, matching SwiftTailor;
model weights and upstream assets keep their own licences.
