# fitme studio · backend

An agentic studio around **[SwiftTailor](https://github.com/Qualcomm-AI-research/garment-gen)**
(`Qualcomm-AI-research/garment-gen`). A request — *women · outerwear · Wrap Dress · M* —
goes through five agents that plan it, run the two upstream model stages, check what
came back, and publish a bundle of deliverables.

```
intake ──▶ pattern ──▶ sewer ──▶ critic ──▶ publish
  │           │           │          │          │
 brief   PatternMaker  GarmentSewer  renders  artifacts
 prompt  (VLM → 2D)    (DPT → 3D)    + score   + bundle
```

The console in `patterns/` is the only client. It is served by this process, so there
is one origin, no build step, and no second server to forget about.

## What a run produces

| output | file | why it exists |
| --- | --- | --- |
| sewing pattern | `pattern.svg` | the marker: panels, seam allowance, grainline, notches, seam schedule, title block |
| specification | `pattern.json` | SwiftTailor's own schema — `pattern.panels` / `pattern.stitches` / `properties.units_in_meter` |
| garment mesh | `garment.obj`, `garment.glb` | stage 2's surface; GLB opens in any 3D viewer, 1 unit = 1 m |
| geometry image | `garment.gim.png` | the UV-space position map — written by the stand-in; the real pipeline keeps it in memory and ships only the mesh, so this file is absent on GPU runs |
| turntable | `frame-00.svg … frame-11.svg` | twelve orthographic ink views, rendered server-side (no WebGL in the console) |
| run log | `run.log` | the copyable log: brief, every stage event, verdict, notes |
| bundle | `garment-studio.zip` | all of the above in one download |

## The five agents

| agent | stage | what it is allowed to refuse |
| --- | --- | --- |
| **intake** | `intake` | a garment that is not in the catalog; it also normalises size and fabric and writes the prompt: garment first, the pieces it is cut from next, then the cloth — see **The prompt** below |
| **pattern** | `pattern` | a spec with open edge loops, out-of-range endpoints, dangling stitches, more panels than the ceiling or an implausible area — then retries with the rejection as a hint |
| **sewer** | `sewer` | a collapsed mesh (under 15 cm), a garment three times the body, or panels that never sewed (boundary edges) — then retries |
| **critic** | `critic` | grades 0–100 from the spec, the mesh and the renders it just drew; `pass` ≥ 85, `review` ≥ 60, else `fail` |
| **publisher** | `publish` | packs the manifest, the GLB and the ZIP, and writes the log |

Everything an agent decides lands in one report (`app/schemas.py`), which is what the
viewer polls — progress, verdict and the log are all the same payload.

## Build & run

```bash
cd backend
make install     # .venv + fastapi, uvicorn, pydantic, numpy, pillow, pytest  (~10 s)
make run         # serve on 0.0.0.0:8000
#   console   → http://localhost:8000/
#   API docs  → http://localhost:8000/docs
#   health    → http://localhost:8000/api/healthz
make dev         # the same, reloading on every edit
make test        # the suite: agents, spec checker, renderers, GLB, DXF, HTTP
make uitest      # optional: drives the console in jsdom (needs node)
make engine      # prints the steps for the real SwiftTailor engine
make clean       # drop .venv, job directories, caches
```

`make` is a convenience over four plain commands; either form works:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pytest
```

Useful overrides: `make run PORT=9000`, `make run HOST=127.0.0.1`,
`make VENV=/tmp/venv install`. On a system Python with PEP 668 protection,
either use the venv or `pip install --break-system-packages -e '.[dev]'`.

## The real engine

The backend does **not** vendor SwiftTailor — it drives the checkout. Clone it next to
this repository and follow its own install instructions (conda env `swifttailor`,
`torch 2.6 + cu124`, `transformers 4.54`, `hydra-core`, NVIDIA Warp fork, GarmentCode):

```bash
git clone https://github.com/Qualcomm-AI-research/garment-gen ../garment-gen
cd ../garment-gen && bash scripts/download_weights.sh     # GitHub release v1.0.0 → weights/
PYTHONPATH=src:$PWD/GarmentCode python scripts/run_e2e.py   # smoke test upstream first
```

Then point the studio at it:

```bash
SWIFTTAILOR_ROOT=/abs/path/garment-gen \
SWIFTTAILOR_DEVICE=cuda:0 \
FITME_ENGINE=swifttailor \
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`app/engines/swifttailor.py` shells out to the upstream entrypoints exactly as their
README documents them:

```
<model python> scripts/run_patternmaker_generate.py input_text="a women wrap dress" \
    precision=bf16 output_dir=<job>/patternmaker hydra.run.dir=<job>/patternmaker \
    hydra.job.chdir=False

<model python> scripts/run_garmentsewer.py --spec <id>_specification.json \
    --output-dir <job>/sewer
```

and collects `*_specification.json` and `*.obj` from those directories (GT/edit specs are
excluded). Each stage is timed against `FITME_STAGE_TIMEOUT` and its stdout/stderr is kept
in `stage1.log` / `stage2.log` inside the job directory. The mesh is published as
`garment.obj` / `garment.glb` whatever the model called it.

Two things that matter on a real box:

* **Which python.** The studio must not need torch; the model must not run without it.
  So the interpreter is a separate decision: `SWIFTTAILOR_PYTHON` (path or full command)
  or `SWIFTTAILOR_ENV=<conda env>`. It defaults to this process, which is correct when
  the studio itself was installed into the conda env.
* **The spec checker speaks GarmentCode's schema, not the mock's.** Panels are closed
  edge loops with flat endpoints — `[0,1], [1,2], … [n,0]` — and stitches name a panel
  *and* an edge index. The mock originally modelled endpoints as indexed point pairs,
  which the first real specification (8 panels, 18 stitches) disproved by crashing the
  checker; both shapes are now accepted, and anything unrecognised becomes a retry hint
  rather than a traceback. `tests/data/upstream_shirt_specification.json` is a real
  upstream file guarding that.
* **Overrides are quoted, because hydra's grammar is not the shell's.** Stage 1 is
  invoked hydra-style (`input_text=… precision=…`), and hydra reads an unquoted comma
  as a *sweep*: a prompt like `a men oxford shirt, size S` fails with
  `Ambiguous value for argument`. The adapter wraps every value in single quotes
  (escaping any quote inside), which hydra strips again — verified against
  hydra-core 1.x's own parser. Wrong-call failures raise `EngineConfigError` and are
  **not retried**, since the same argv fails identically.
* **The probe asks that interpreter**, not this one — `ready()` runs a torch snippet in
  the model environment, so "ready on cuda:0" describes the env that will actually run
  the model. It also checks that `pygarment` resolves, because `pip install -e
  GarmentCode` installs `garmentcode`/`meshgen`/`pattern` and never a package called
  `pygarment`; upstream imports `pygarment.*`, so the directory containing `pygarment/`
  must be on `PYTHONPATH`. The adapter adds `<root>/GarmentCode` (or `SWIFTTAILOR_GC_ROOT`)
  itself; manual upstream runs need the export.

`python -m app.cli check` (or `make check`) prints the probe and exits non-zero unless
the real engine is usable: checkout, entry scripts, weights, torch. `docs/GPU-DEPLOY.md`
is the full walk-through.

### `FITME_ENGINE=auto` (the default)

Before a run, the adapter probes four things: the checkout exists, the three entry
scripts are there, `weights/` holds a model, and `torch` imports. If any is missing the
studio runs the **mock engine** and *says so* — in `/api/capabilities`, in the log and in
the artifact manifest. The mock writes the same file types in the same schema from the
body chart, so the renderers, the critic and the UI are exercised for real. It is never
presented as a model result.

## Which build is running

`make check` prints it first, `/api/healthz` returns it, and the console puts it in
the header lamp's plaque (`swifttailor · build 576eaa8 · ready`). Uvicorn without
`--reload` keeps serving the code it imported at start-up, so "I pulled but the old
error is still there" is answerable in one line instead of a process listing.

## The prompt

PatternMaker is asked to draw a garment, so the sentence handed to it describes a
garment. The old one described a customer — `a women nursing bra, innerwear
garment, size S, Denim 12 oz fabric, flat pattern pieces, natural, standard
nursing bra drafting` — and the model, which predicts a panel class from that
text, drafted a skirt. Now:

```
nursing bra, innerwear garment for women, size S, made of two cups, an underband
and two shoulder straps. Cut from jersey 180 g/m2, natural colour.
Flat 2D pattern pieces for sewing.
```

| part | where it comes from |
| --- | --- |
| garment noun | first, because it is the class the model predicts |
| the pieces | `garments.parts()` — one row per family (bra: cups, underband, straps; skirt: front, back, waistband; shirt: front, back, sleeves, collar) |
| the cloth | the request's fabric, or a per-garment default (bra → jersey, skirt → denim, coat → wool) |
| the notes | the user's own words, appended last, never blended in |

No possessives, no em dashes and no superscripts: the sentence goes out as one
quoted hydra `input_text=` value, is flattened to ASCII on the way, and it should
reach the model exactly as it reads in the report.

## The garment list (`data/garments.json`)

Every garment in the catalog, expanded over the rules in `app/garments.py` — one
line per name, 1 648 of them, read **once at import**:

```json
{"name": "Padded Bra", "audiences": ["women"], "categories": ["innerwear"],
 "families": ["sleeve", "torso"], "parts": "two cups, an underband and two shoulder straps",
 "draftable": false, "missing": "cups, an underband or straps", "size_limited": true}
```

| field | used by |
| --- | --- |
| `families` | the pattern gate and the critic — a draft outside these is the wrong garment |
| `parts` | the prompt: *made of two cups, an underband and two shoulder straps* |
| `draftable` / `missing` | intake refuses in 0.0 s instead of 112 s of GPU; the console marks the tile |
| `size_limited` | small innerwear may not come back 64 cm across |
| `audiences` / `categories` | so the file stands on its own as the garment list |

The rule tables stay in code (they are the knowledge, and the file is generated
from them); lookups read the file first and fall back to the rules for a name it
does not have, so a new catalog entry never hard-fails. Regenerate with
`make garments` (`python -m app.garments --write`); `--check` compares the file
with the catalog and is what the test suite runs, so a stale file is a test
failure rather than a mystery.

`/api/healthz` and `/api/capabilities` report what was loaded —
`{"count": 1648, "source": "garments.json", "error": null, "undraftable": 200}`.

## What the model cannot draft at all

PatternMaker's vocabulary is a fixed list of 77 classes from GarmentCodeData:
torso, sleeve, collar, hood, skirt, waistband and trouser panels. There is no cup,
no underband and no gusset — so a bra or a pair of briefs cannot be drafted from
text, and the model rounds the request to the nearest class it does have. Four
attempts at a bra produced `skirt_front`, `skirt_back`, `wb_front` and `wb_back`,
with and without a hint.

The intake now says so **before the first stage runs** (0.0 s instead of 112 s),
names what is missing, and suggests garments in the same audience and category
that the vocabulary can cut:

```
intake fail  PatternMaker has no panel class for cups, an underband or straps,
             and a Padded Bra is built from them. Its vocabulary is torso, sleeve,
             collar, hood, skirt, waistband and trouser panels, so the model rounds
             the request to the nearest class it has — a bra comes back as a skirt.
             Nothing was run. Draftable instead: Full Slip, Half Slip, Camisole, Robe.
```

`/api/catalog` carries the same list as `undraftable`, so the console marks those
tiles with a cross and a plaque that says *not in the model's vocabulary* — 200 of
the 2 293 catalog garments. They stay pickable: `FITME_TRY_UNSUPPORTED=1` lets a
run go to the model anyway, and the family gate still refuses the result if it is
the wrong garment.

## Is the draft the garment that was asked for?

`app/garments.py` maps the model's panel vocabulary back to garment families
(`skirt_front` → skirt, `left_ftorso` → torso, `pant_f_l` → pant, …) and compares
them with what the request implies. A nursing bra may come back as torso or
sleeve panels; it may not come back as a skirt, and the draft is refused with the
mistake in the sentence the user sees:

```
pattern retry   rejected the draft · the draft is a skirt (skirt_back, skirt_front),
                not a Nursing Bra — draft the Nursing Bra itself
```

Rules, in `garments.py`:

| rule | what it does |
| --- | --- |
| family | refuses when the produced families and the requested families are disjoint. Unrecognised names (`front`, `back`, `panel_0`) are never judged |
| size | small innerwear (`bra`, `brief`, `thong`, …) may not have a panel over 60 cm across or 3 000 cm² of cloth in total |
| retry budget | a wrong garment gets **one** hinted redraft, not three: the class prediction does not move for a hint, and each redraft is a minute of GPU |
| critic | audits the same spec again, so a bad draft cannot be graded pass even if the pattern gate was bypassed |

The intake agent also picks the default fabric per category — the catalog starts
with denim, which is right for a jacket and wrong for a bra.

## Diagnostics

A failed run is the one you cannot debug from a screenshot, so every run — good or
bad — leaves its evidence in the job directory and in the bundle:

| file | what it holds |
| --- | --- |
| `run.log` | the publisher's story of the run, with the diagnostics appended |
| `debug.txt` | the same, standalone: environment, request, **every command with its argv/cwd/PYTHONPATH/exit code**, each stage's output tail, the spec panel by panel |
| `debug.json` | the same as data, for a script or an issue template |

`app/diagnostics.py` builds it: the engine's resolved interpreter and device (not
the ones configured), the probe, the checkout, the panel list with per-panel
vertex/edge counts, the problems the agents reported, and the artifacts. A failed
run gets the same treatment *plus* the spec file it was refused for and the stage
logs, published as artifacts so the console can offer them.

The console's **copy log** hands back `run.log`; the failure view also offers
`debug.txt` and the refused specification as downloads. `GET /api/jobs/{id}` carries
the same bundle as `debug` once the run has finished (`?debug=1` while it runs).

## Configuration

A deployment is a handful of variables, so `backend/.env` is read at import —
copy `.env.example`, edit, and every command sees it. Anything already exported
wins over the file, and `python -m app.cli check` prints which keys it read.
`python -m app.cli init` writes that file for you: it finds the checkout, resolves
the conda interpreter, asks it whether it can see a GPU, and then runs the probe
on the result. It never overwrites an existing file without `--force`.

| variable | default | meaning |
| --- | --- | --- |
| `FITME_ENGINE` | `auto` | `auto` · `swifttailor` · `mock` |
| `SWIFTTAILOR_ROOT` | `<repo parent>/garment-gen` | the checkout to drive |
| `SWIFTTAILOR_DEVICE` | `auto` | `cuda:0`, `cpu`, … |
| `SWIFTTAILOR_PYTHON` | this process | path **or command** that runs python in the model env, e.g. `~/miniconda3/envs/swifttailor/bin/python` or `conda run -n swifttailor python` |
| `SWIFTTAILOR_ENV` | – | conda env name; shorthand for `conda run --no-capture-output -n <env> python` |
| `SWIFTTAILOR_GC_ROOT` | `<root>/GarmentCode` | passed through to stage 2 as `--gc-root` |
| `SWIFTTAILOR_RESOLUTION` | model default | stage 2 `--resolution` (larger = coarser/faster) |
| `SWIFTTAILOR_GS_CHECKPOINT` | `weights/garmentsewer/dpt.pt` | stage 2 `--gs-checkpoint` |
| `SWIFTTAILOR_PRECISION` | `bf16` | `bf16` · `fp16` · `fp32` |
| `SWIFTTAILOR_EXTRA_ARGS` | – | extra hydra overrides for stage 1, e.g. `data_wrapper.dataset.max_num_patches=8` on a small card |
| `SWIFTTAILOR_SEWER_ARGS` | – | extra flags for stage 2, e.g. `--resolution 0.03` |
| `FITME_ENV_FILE` | `backend/.env` | file read at import (KEY=value, `export` tolerated, real env wins) |
| `FITME_STAGE_TIMEOUT` | `1800` | seconds per stage |
| `FITME_MAX_PANELS` | `24` | ceiling on the panel count — a draft under it continues, over it is refused as noise (upstream's own patterns run 6–12) |
| `FITME_PATTERN_RETRIES` | `2` | extra attempts the pattern agent gets |
| `FITME_SEWER_RETRIES` | `1` | extra attempts the sewer agent gets |
| `FITME_FRAMES` | `12` | turntable views |
| `FITME_GIM` | `256` | geometry image resolution |
| `FITME_VAR` | `backend/var` | job directories (ephemeral) |
| `FITME_CATALOG` | `backend/data/catalog.json` | the taxonomy |
| `FITME_UI` | `<repo>/patterns` | the console to serve |
| `FITME_CACHE_JOBS` | `256` | finished jobs kept in memory for repeat requests |
| `FITME_HOST` / `FITME_PORT` | `0.0.0.0` / `8000` | bind address |

## API

| method | path | |
| --- | --- | --- |
| `GET` | `/api/catalog` | audiences → categories → garments, sizes, fabrics, stage and output names |
| `GET` | `/api/capabilities` | which engine is live, why, device, precision, outputs |
| `POST` | `/api/jobs` | `{audience, category, garment, size, fabric?, colorway?, notes?, max_panels?}` → `202` + report |
| `GET` | `/api/jobs/{id}` | the report: stages, artifacts, verdict, score, notes |
| `GET` | `/api/jobs` | the last few runs |
| `GET` | `/api/jobs/{id}/files/{name}` | an artifact, with the right content type |
| `GET` | `/api/healthz` | liveness + engine readiness |

Runs are serialised through one worker thread — a 2B VLM and a DPT head do not share a
GPU politely. Finished runs are cached by request, so asking for the same garment twice
returns the finished job with `cache_hit: true`. When the cache overflows the oldest job
directory is removed: **nothing is kept between runs** apart from the icon plates, which
are the UI's own cache.

## Layout

```
backend/
  app/
    main.py          FastAPI surface (catalog, capabilities, jobs, files, UI)
    jobs.py          one worker thread, bounded cache, artifact paths
    schemas.py       JobRequest · Brief · JobReport · Artifact · Capabilities
    settings.py      env-driven frozen settings
    measure.py       body charts in cm
    catalog.py       the taxonomy, as data
    agents/
      pipeline.py    intake → pattern → sewer → critic → publish
      intake.py      request → brief + prompt
      pattern.py     runs stage 1, validates the spec, retries with a hint
      sewer.py       runs stage 2, measures the mesh, retries
      critic.py      renders the sheet + turntable, grades the run
      publisher.py   manifest, GLB, ZIP, run.log
    engines/
      base.py        the two-stage contract + error types
      swifttailor.py the real adapter (subprocess, hydra, timeouts)
      mock.py        deterministic stand-in in the same schema
    render/
      pattern.py     spec → marked-up pattern sheet (SVG)
      mesh.py        OBJ → turntable frames (SVG) + GLB + mesh metrics
  data/catalog.json  2 293 garments · 12 fabrics (prompt data only)
  tests/             agents, renderers, GLB, HTTP end to end
```
