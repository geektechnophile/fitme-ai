# fitme-ai · garment studio

An **agentic studio for garment generation** built around
[SwiftTailor](https://github.com/Qualcomm-AI-research/garment-gen)
(`Qualcomm-AI-research/garment-gen`). Pick a garment in a retro, icon-only
console; five agents plan the request, run the two-stage model, check what came
back, and hand you a sewing pattern, a 3D garment mesh and a turntable of renders.

```
intake ──▶ pattern ──▶ sewer ──▶ critic ──▶ publish
 brief     2D pattern  3D mesh    renders    artifacts
```

Stage 1 is SwiftTailor's **PatternMaker** (InternVL3-2B vision encoder + Qwen2 LLM)
turning a prompt into a sewing-pattern specification. Stage 2 is **GarmentSewer**
(DPT → garment geometry image in UV space → remesh + dynamic stitch) turning that
specification into a mesh. No cloth simulator is involved; the studio adds the
agentic layer, the renderers and the deliverables around the model.

```bash
cd backend
make install     # venv + dependencies (~10 s, no GPU needed)
make run         # → http://localhost:8000/   (console)  ·  /docs  (API)
make test        # 119 tests on the deterministic engine
make uitest      # optional: the console itself, in jsdom (needs node)
```

Full backend documentation — agents, engine adapter, environment variables,
endpoints, layout — lives in [`backend/README.md`](backend/README.md).

## What you get out of a run

| output | file |
| --- | --- |
| sewing pattern, marked up (seam allowance, grainline, notches, seam schedule) | `pattern.svg` |
| specification in SwiftTailor's schema (`pattern.panels` / `pattern.stitches`) | `pattern.json` |
| garment mesh | `garment.obj` · `garment.glb` |
| geometry image in UV space — the map GarmentSewer predicts before remeshing | `garment.gim.png` |
| turntable, twelve orthographic views | `frame-00.svg … frame-11.svg` |
| the copyable run log: brief, every stage event, verdict, notes | `run.log` |
| everything, zipped | `garment-studio.zip` |

## The console

One centred console in `patterns/`, four pictogram steps, no visible words:
who → which group → which garment → which size, then ▶.

* **step 1 · who** — men / women / boy / girl
* **step 2 · which group** — outerwear or innerwear
* **step 3 · which garment** — one plate per garment, 24 to a page, the whole
  2 293-garment catalog (`◂ ▸` and ↑↓ page it; the magnifier opens a local
  filter, the only text input on the page)
* **step 4 · which size** — a pip ladder, audience aware
* **▶** posts the request and the console shows the room while the agents work:
  the reel spins, a **clock counts the run**, the line under it says what the
  agents are doing right now (`pattern · drafting the pattern`, then
  `sewer · sewing the panels`, …) and a **five-lamp rail** lights intake →
  pattern → sewer → critic → publish as each one finishes. The report is polled
  sub-second and the readout updates in place, so the spin never restarts.
  Under the bar, a **command prompt** streams the same stage events as the log
  (`$ fitme make … `, then `[pattern:start] …`), auto-follows the tail and has
  its own copy button — a screenshot is never the only evidence.
  Then the **sewing pattern**, the **front and back views**, and a
  **turntable strip** you can scrub — tap any view to make it the front, the
  back follows at half a turn, the geometry image closes the strip
* **any pane is a button**: tap the sheet, the front or the back (or the ⤢ in
  its tag) and it opens full screen — wheel or `+`/`−` to zoom, drag to pan,
  double-click for 2.5×, `esc` to close, ⤓ to keep it. At 20 cm the piece names
  and grainlines are not readable; this is where they are
* a **refused run has no sheet** (the renderer never ran), so it offers ⤢ **see
  the pieces it produced**: the panels drawn straight from the spec's vertices,
  each captioned with its name and size — front, band, back, in the order the
  model made them
* the finished sheet is stamped with its own duration, engine and panel count
  (`0:38 · swifttailor · 8 panels`)
* **the garment list is a file** — `backend/data/garments.json`, every one of the
  1 648 catalog names with the families it may be drafted from, the pieces it is
  described by, and whether the model has a class for it. Read once at start-up,
  regenerated with `make garments`.
* **a bra is refused before it costs a GPU minute.** The model's vocabulary is
  torso, sleeve, collar, hood, skirt, waistband and trouser panels — no cups, no
  band, no gusset — so a bra always comes back as a skirt, however the prompt is
  worded. Those garments are marked with a cross on the grid (*not in the model's
  vocabulary*, 200 of 2 293) and the run stops in intake with the reason and four
  things it *can* draft. `FITME_TRY_UNSUPPORTED=1` overrides.
* **the draft has to be the garment you asked for.** PatternMaker predicts a
  panel class from a fixed vocabulary, and it does not always listen: asked for
  a nursing bra it returned `skirt_front` and `skirt_back`, 64 × 58 cm, which used
  to sail through every structural check and be graded 100/100. The studio now
  reads the class back as a garment family (`app/garments.py`) and refuses a
  draft whose family cannot be the request — one hinted redraft, then a refusal
  that says which garment it got instead. Small innerwear is also checked for
  size: a bra is not 64 cm across. The critic runs the same audit again, so even
  a spec that reached the model whole cannot be marked pass.
* **copy log** is the whole bug report: the stage story, then a diagnostics section
  with the exact command that ran (argv, cwd, PYTHONPATH, exit code), what it
  printed, and the specification panel by panel. A refused run also offers
  `debug.txt` and the specification it was refused for as downloads
* under the drawing: **copy log** · save the pattern · save the front view ·
  save the mesh (GLB) · save the pattern data (JSON) · save everything (ZIP) ·
  zoom − · zoom + · **create again**
* the hover plaque under a pictogram is the only sanctioned text: it names the
  thing, and on the header lamp it reports the critic's verdict and score
* **create again** throws the run away and returns to step 1. Nothing is kept:
  no `localStorage`, no session storage, no cookies, no replay of the last run.
  Reload and you start at the first question again

The pictograms are real drawings: 25 black-and-white ink plates in
`patterns/icons/<key>.webp`, 256 px, under 5 KB each. They are
`mix-blend-mode: multiply` on cream, so the white paper drops away and only the
line work sits on the console; choosing one inverts the plate into a
paper-on-ink negative. `scripts/icon_plates.py` builds them under the byte
budget, and `scripts/icon_agent.py` is the loop that draws a missing one.

## Why an agent layer instead of one call

The model is good, not infallible. Each agent is allowed to refuse:

* **intake** normalises the request and writes the prompt the model actually sees
  — a sentence about the garment, not about someone wearing it: the garment noun
  first (it is the class the model predicts), then the pieces it is cut from
  ("made of two cups, an underband and two shoulder straps"), then the cloth.
  Nothing in it is about a body, a photograph or a mannequin; there is no human
  in this pipeline to morph
* **pattern** checks the spec the model returned — closed edge loops, endpoints
  in range, stitches that point at real panels, a panel count under the ceiling and area —
  and re-asks with the rejection as a hint
* **sewer** measures the mesh — collapsed body, garment far taller than the body,
  panels that never sewed — and reruns
* **critic** draws the sheet and the turntable, then grades the run 0–100 from
  what it drew plus what the stages reported (`pass` ≥ 85, `review` ≥ 60, else
  `fail`)
* **publisher** packs the manifest, GLB, ZIP and log

Nobody has to look at a broken sheet to discover it is broken: a refused run
shows a cross, a red lamp, and a log that says which gate bit.

## The real model, and the honest stand-in

`FITME_ENGINE=auto` probes the SwiftTailor checkout, its weights and `torch`. When
all three are present the studio drives the real entrypoints
(`scripts/run_patternmaker_generate.py`, `scripts/run_garmentsewer.py`) in that
checkout. When they are not — a laptop with no CUDA — it runs a deterministic
mock engine that writes the **same file types in the same schema** from the body
chart, and says so in `/api/capabilities`, in the log and in the artifact
manifest. It is never presented as a model result.

```bash
git clone https://github.com/Qualcomm-AI-research/garment-gen ../garment-gen
cd ../garment-gen && bash scripts/download_weights.sh   # release v1.0.0, ~8.6 GB

cd ../fitme-ai/backend
python -m app.cli init                    # writes .env: checkout, conda python, device
make check                                # exit 0 only if the real engine is usable
make run
```

The studio keeps its own venv (no torch); the adapter launches the upstream scripts with
the interpreter you point it at. [`docs/GPU-DEPLOY.md`](docs/GPU-DEPLOY.md) is the full
walk-through — conda env, CUDA wheels, GarmentCode, weights, the upstream smoke test, WSL2
notes and a troubleshooting table.

Removing it again is one command, and the studio keeps working on the mock engine:

```bash
bash scripts/teardown-model.sh          # what would go, and how big
bash scripts/teardown-model.sh --yes    # weights, conda env, GarmentCode, caches
bash scripts/uninstall.sh               # the same, plus this checkout and its state
```

## Tests

```bash
cd backend && make test     # or: pytest   — 119 tests, mock engine, no GPU
```

The suite runs on the mock engine: it needs neither GPU nor weights, and it still
exercises the validators, both renderers, the GLB writer and the whole HTTP
surface.

## Repository layout

```
backend/      the studio: FastAPI + five agents + SwiftTailor adapter + renderers
patterns/     the console (index.html · app.css · app.js · icons.{js,webp})
scripts/      icon tooling (icon_agent · icon_plates · icon_sketch · rasters)
```

## License

The studio code here is BSD-3-Clause-Clear, matching
[SwiftTailor](https://github.com/Qualcomm-AI-research/garment-gen). The model
weights, the upstream source and any GarmentCode assets keep their own licences —
read them before shipping anything generated with them.
