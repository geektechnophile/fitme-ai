# Deploying on a GPU box

Two environments, one process each:

```
  .venv-fitme      (studio)      fastapi · uvicorn · numpy · pillow · no torch
  conda swifttailor (the model)  torch 2.6+cu124 · transformers · hydra · GarmentCode
        ▲                                     ▲
        └── HTTP /api/jobs ── subprocess ─────┘   SWIFTTAILOR_PYTHON / SWIFTTAILOR_ENV
```

The studio never imports torch, so it runs happily in a plain venv. The upstream
scripts must never run without CUDA, so they are launched by the interpreter you
point at. That is the whole trick: **`SWIFTTAILOR_PYTHON`** (or
`SWIFTTAILOR_ENV`) picks the model environment; everything else stays the same.

Measured footprint: envs ≈ 12 GB, weights ≈ 8.6 GB, weights download ≈ 15 min on
a fast line, first stage ~40 s on a 24 GB card once warm.

---

## 0 · Check the GPU (WSL2 or native Linux)

```bash
nvidia-smi                          # driver + card + free VRAM
python3 -c "import torch" 2>/dev/null || echo "no torch here yet — expected"
```

* **Native Ubuntu**: install a recent NVIDIA driver and CUDA 12.4 toolkit
  (`nvcc --version` must work — the Warp build needs it, step 3).
* **WSL2** (your `DESKTOP-9P8PTR2` shell): install the *Windows* NVIDIA driver
  only; do **not** install a Linux driver inside WSL. Check the passthrough:

```bash
ls /usr/lib/wsl/lib/libcuda.so*     # must exist
nvidia-smi                          # must print the card
```

If `libcuda` is missing, the Windows driver is too old — update it on Windows and
`wsl --shutdown` from PowerShell. VRAM is what matters: 16 GB is comfortable,
24 GB+ gives headroom for the 2B VLM at bf16.

## 1 · Fetch SwiftTailor next to this repo

```bash
cd ~/ai-space
git clone https://github.com/Qualcomm-AI-research/garment-gen
cd garment-gen
```

Keep it as a sibling of `fitme-ai`, or point `SWIFTTAILOR_ROOT` at wherever it is.

## 2 · Create the model environment

Everything below is upstream's own `INSTALL.md`, condensed. Run it inside
`garment-gen/`.

```bash
conda create -n swifttailor python=3.10 -y
conda activate swifttailor

# CUDA wheels, pinned by upstream
pip install torch==2.6.0+cu124 torchvision==0.21.0+cu124 torchaudio==2.6.0+cu124 \
    --extra-index-url https://download.pytorch.org/whl/cu124

python -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
# → 2.6.0 True NVIDIA GeForce RTX ...
```

`torch.cuda.is_available()` must be `True` **here** — if it is `False`, stop and
fix the driver before continuing. Nothing downstream can recover from it.

```bash
pip install -r requirements.txt        # transformers 4.54, hydra-core 1.3.2, timm, trimesh …
pip install -e .                       # swifttailor package
```

`pytorch3d` (benchmark metrics only) and `flash_attn` (optional, falls back) can
be skipped for inference. If `flash_attn` fails to build, that is fine — the
model uses standard attention.

## 3 · GarmentCode (required) and Warp (only for cloth simulation)

GarmentCode is needed by stage 2 for the body/boxmesh; the Warp fork only if you
want cloth simulation downstream.

```bash
git clone https://github.com/maria-korosteleva/GarmentCode.git
pip install -e GarmentCode
export PYTHONPATH=$PWD/GarmentCode          # ← required, see below
python -c "from pygarment.data_config import Properties; print('GarmentCode OK')"
```

**The `pip install -e` alone is not enough, and that is not a broken install.**
GarmentCode's `setup.cfg` declares

```ini
[options]
package_dir = =pygarment
packages = find:
[options.packages.find]
where = pygarment
```

so the project root is *inside* `pygarment/`: the editable install exposes
`garmentcode`, `meshgen`, `pattern`, `data_config` as top-level modules and adds
`<GarmentCode>/pygarment` to `sys.path` — but never a package called `pygarment`.
SwiftTailor imports `pygarment.*` in 16 places, and the directory *containing*
`pygarment/` therefore has to be on `PYTHONPATH`:

```bash
(correct)  export PYTHONPATH=$PWD/src:$PWD/GarmentCode     # from garment-gen/
(broken)   python -c "import pygarment"                    # ModuleNotFoundError
```

The studio sets this itself for every stage (it puts `<root>/GarmentCode`, or
`SWIFTTAILOR_GC_ROOT`, on the child process's `PYTHONPATH`), so `make check` is a
better test than the copy-paste import: it reports `garmentcode ok|missing` and
prints the fix.

Warp is optional — skip unless you need simulation:

```bash
sudo apt-get install -y git-lfs
git clone https://github.com/maria-korosteleva/NvidiaWarp-GarmentCode.git
cd NvidiaWarp-GarmentCode && CUDA_PATH=/usr/local/cuda python build_lib.py && pip install -e .
```

Note that GarmentCode pins `numpy<2`; the studio's own venv is independent, so
the two versions cannot fight.

## 4 · Weights (≈ 8.6 GB)

```bash
cd ~/ai-space/garment-gen
bash scripts/download_weights.sh
```

That fetches the release parts plus the InternVL3-2B tokenizer/source into
`cache/InternVL3-2B-Instruct`. Expected:

```
weights/patternmaker/model.safetensors
weights/garmentsewer/dpt.pt
cache/InternVL3-2B-Instruct/tokenizer_config.json
```

## 5 · Smoke-test upstream before involving the studio

Two minutes now saves an hour of guessing later.

```bash
cd ~/ai-space/garment-gen
export PYTHONPATH=$PWD/src:$PWD/GarmentCode

python scripts/run_patternmaker_generate.py input_text="a women wrap dress, size M" precision=bf16
# → output/patternmaker_generate/<name>/<name>_specification.json

python scripts/run_garmentsewer.py \
  --spec output/patternmaker_generate/*/*_specification.json \
  --output-dir output/pipeline
# → output/pipeline/<name>.obj
```

If those two work, the studio will work.

## 6 · Point the studio at it

```bash
cd ~/ai-space/fitme-ai/backend

# studio deps stay in their own venv
source ../.venv-fitme/bin/activate          # or: make install
pip install -e '.[dev]'

python -m app.cli init                      # writes .env from what is on this box
```

`init` looks for the garment-gen checkout (sibling directory, `~/ai-space/garment-gen`,
`~/garment-gen`, `SWIFTTAILOR_ROOT`), finds the `swifttailor` conda env through
`conda env list --json`, asks that interpreter whether it can see a GPU (writing
`SWIFTTAILOR_DEVICE=cpu` if not), writes `.env` with comments saying what it
guessed, and immediately runs the probe — so the next thing you read is whether
the guess worked. An existing `.env` is never overwritten (`--force` does that).

To write it by hand instead:

```bash
cp .env.example .env
nano .env                                   # $EDITOR is often unset on a fresh box
```

`.env` is read at import (no `source`, no re-exporting in every new shell), and a
real environment variable always wins over the file:

```ini
SWIFTTAILOR_ROOT=/home/you/ai-space/garment-gen
SWIFTTAILOR_ENV=swifttailor                 # → conda run -n swifttailor …
# SWIFTTAILOR_PYTHON=/home/you/miniconda3/envs/swifttailor/bin/python
                                            # (use this if conda is not on PATH)
SWIFTTAILOR_DEVICE=cuda:0
SWIFTTAILOR_PRECISION=bf16
FITME_STAGE_TIMEOUT=1800
```

`make check` also works with exports instead, if you prefer:

```bash
export SWIFTTAILOR_ROOT=~/ai-space/garment-gen SWIFTTAILOR_ENV=swifttailor
python -m app.cli check
```

Expected:

```
engine          swifttailor
real engine     ready
reason          torch 2.6.0 · NVIDIA GeForce RTX … · cuda · bf16
```

`python -m app.cli check` exits `0` only when the real engine is actually usable,
so it works as a deployment gate. When it fails it prints which of the four
checks failed: checkout, entry scripts, weights, or torch in *that* interpreter.

Then serve:

```bash
make run            # 0.0.0.0:8000 — console at /, API at /docs
```

`backend/.env` is git-ignored — the variables are the deployment, not the code.
Every command (`make check`, `make run`, `python -m app.cli check`) picks it up,
and `check` prints which keys it read.

## 6b · Cards with 8 GB — the RTX 4070 laptop class

This is the tight case, and it does work: the arithmetic is the whole story.

| stage | resident weights | headroom needed | 8 GB verdict |
| --- | --- | --- | --- |
| 1 · PatternMaker (InternVL3-2B) | ≈ 4.4 GB at bf16 | activations for the vision tiles | fits, ~6 GB peak |
| 2 · GarmentSewer (DPT-ViT + remesh) | ≈ 0.4 GB | boxmesh remeshing runs on CPU | fits easily |
| fp32 anywhere | ≈ 8.8 GB | — | will not fit; don't |

Two things eat the margin before the model does:

* **WSL shares VRAM with Windows.** The desktop compositor, a browser with many
  tabs, Teams, a game — `nvidia-smi` shows their usage even with "No running
  processes found" on the Linux side. Close them before a run; the 986 MiB in the
  sample below is Windows, not the studio.
* **A whole run keeps each stage's memory briefly.** Runs are serialised
  (`FITME_CACHE_JOBS` worker is single-threaded) so two stages never overlap.

If stage 1 runs out of memory, turn the knobs in this order — each is a config
value in `configs/patternmaker/data_wrapper/dataset/gcd_mm.yaml`, passed through
as a hydra override:

```ini
SWIFTTAILOR_EXTRA_ARGS=data_wrapper.dataset.max_num_patches=8     # default 12
# then 6, then 4 — fewer image tiles, less activation memory
```

And, if it is still tight:

```bash
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True   # less fragmentation
```

`SWIFTTAILOR_PRECISION=fp16` is the same size as bf16 (no help), but on older
kernels it can be faster; `fp32` is not an option on this class of card. Stage 2
takes `SWIFTTAILOR_SEWER_ARGS`, e.g. `--resolution 0.03` for a coarser, faster
remesh.

## 7 · Confirm from the API, not the UI

```bash
curl -s localhost:8000/api/capabilities | python3 -m json.tool   # engine: swifttailor
curl -s -X POST localhost:8000/api/jobs -H 'content-type: application/json' \
  -d '{"audience":"women","category":"outerwear","garment":"Wrap Dress","size":"M"}' | python3 -m json.tool
curl -s localhost:8000/api/jobs/<id> | python3 -m json.tool        # stages fill in as it runs
```

The first real run is minutes, not seconds: stage 1 loads a 2B VLM, stage 2 loads
the DPT head. The console polls, so watch the lamp; the log stays copyable.

---

## 8 · Removing the model again

Steps 1–5 can be undone in one command. The studio stays a working application
afterwards: the console, the catalog, `garments.json` and the whole test suite
are the repo, not the model — what changes is that runs answer on the **mock
engine** instead of the GPU.

```bash
cd ~/ai-space/fitme-ai
bash scripts/teardown-model.sh              # dry run — what, where, how big
bash scripts/teardown-model.sh --yes        # delete it
```

A dry run prints the plan and a total, and deletes nothing:

```
weights     would delete  weights/                 …/garment-gen/weights · 8.6G
tokenizer   would delete  cache/InternVL3-2B-Instruct    …/garment-gen/cache · 1.1G
GarmentCode would delete  GarmentCode/             …/garment-gen/GarmentCode · 60M
env         would delete  env swifttailor          …/envs/swifttailor · 12G
caches      would delete  models--OpenGVLab--InternVL3-2B  ~/.cache/huggingface · 4.2G
this would free 26G  — rerun with --yes to do it
```

**What it removes by default** — the model and the environment built for it:

| phase | path | why |
| --- | --- | --- |
| `weights` | `<root>/weights` | the 8.6 GB checkpoint |
| `tokenizer` | `<root>/cache/InternVL3-2B-Instruct` | the 2B VLM's tokenizer/source |
| `gccheckout` | `<root>/GarmentCode` | stage 2 imports `pygarment` from here |
| `env` | conda env `swifttailor` | `conda env remove -n swifttailor -y`; ≈ 12 GB with CUDA wheels |
| `residue` | `site-packages/__editable__*` | when the env stays, links into a deleted checkout make imports raise `FileNotFoundError` instead of `ImportError` |
| `hfcache` | `~/.cache/huggingface/models--*InternVL*`, `~/.cache/torch` | downloads kept outside the checkout |

**What it never touches** without being asked — because you cannot re-download it
in five minutes:

| phase | path | how to ask |
| --- | --- | --- |
| `jobs` | `backend/var/jobs` | `--only jobs` — every pattern, spec, DXF and log you have rendered |
| `checkout` | the `garment-gen` clone itself | `--only checkout`, or `--all` |
| `envfile` | `SWIFTTAILOR_*` lines in `backend/.env` | `--only envfile` — comments them out, keeps `.env.bak` |

`--all` means all nine phases: the model, the env, the clone, `.env` and your
rendered patterns. `--only weights,env` and `--skip hfcache` narrow or widen any
of the above. Sizes are measured before anything is deleted, so the total is what
you actually get back, not an estimate.

Two guards are deliberate: paths that look like the studio itself (`backend/app`,
`backend/data`, the repo root, `$HOME`) are refused, and if the studio is
serving, the script says so first — a run that is mid-stage will fail when the
files go.

Afterwards, the expected answers are:

```bash
cd backend
python -m app.cli check     # checkout … none · engine mock   ← correct, not broken
make test                   # 119 passed, still
make run                    # console works; runs use the mock engine
```

If you would rather it never looks for the model at all, `FITME_ENGINE=mock` in
`.env` (or the environment) pins the mock engine and skips the probe.

Getting it back is [step 1](#1--fetch-swifttailor-next-to-this-repo) onwards — the
download is the slow part, roughly 15 minutes on a fast line.

## 9 · Removing everything, this checkout included

§8 takes the model away and leaves the studio usable. This takes the studio too:
the checkout, its venv, its rendered output, the model and the environment built
for it, all of it.

```bash
cd ~/ai-space/fitme-ai
bash scripts/uninstall.sh                  # the whole plan, and how much it returns
bash scripts/uninstall.sh --yes            # do it — it asks you to type DELETE
bash scripts/uninstall.sh --yes --force    # no prompt (scripts, CI)
```

| phase | what goes |
| --- | --- |
| `server` | a running `uvicorn app.main` **from this checkout** — matched by its working directory, so an unrelated server is left alone. SIGTERM, then SIGKILL after 10 s |
| `model` | `scripts/teardown-model.sh --all`: weights, InternVL tokenizer, GarmentCode, the `swifttailor` conda env, HF/torch caches **and the garment-gen clone** |
| `state` | `backend/var` (every pattern you rendered), `backend/.venv`, `.env`, `*.egg-info`, `.pytest_cache`, `node_modules`, `__pycache__` |
| `rc` | lines mentioning `SWIFTTAILOR`/`garment-gen`/`fitme` in `~/.bashrc`, `~/.profile`, `~/.zshrc`, and any matching systemd unit — **reported with line numbers, never edited** |
| `repo` | the checkout itself, `.git` and all |

A dry run is the default and prints the same total a real run reports, so the
number you see is the disk you get back:

```
server    not running
model     … weights · 8.6G … env swifttailor · 12G … garment-gen clone
state     backend/var · 84M   backend/.venv · 151M   node_modules · 8M …
repo      the checkout · 190M
this would free 21G — rerun with --yes to do it
```

Narrow it when you do not mean *everything*:

```bash
bash scripts/uninstall.sh --model-only     # the GPU side, keep the code and your patterns
bash scripts/uninstall.sh --project-only   # the checkout, keep the conda env
bash scripts/uninstall.sh --keep-repo      # model + local state, keep the code
```

Three deliberate refusals: it will not delete `$HOME`, `/`, or anything that does
not look like this studio (`backend/app/main.py` missing needs `--force`); it will
not prompt-and-then-half-delete — if the checkout is in scope and stdin is not a
terminal, it stops **before** the first byte is removed; and it never edits a shell
profile, it prints the lines and leaves the decision to you.

**Before you run it**: `git status` should be clean and your branch pushed. The
script deletes the clone; the remote branch is what you get back.

```bash
git status --short          # empty
git push                    # your commits are on the remote, not in .git
```

To come back afterwards, `git clone <remote> fitme-ai && cd fitme-ai/backend &&
make install` is a minute; the model is §1–§5, ~15 minutes of download. What does
not come back is anything you rendered and did not copy out of `backend/var`.

## What can go wrong

| symptom in `app.cli check` or the run log | cause | fix |
| --- | --- | --- |
| `interpreter not found` | `SWIFTTAILOR_ENV`/`PYTHON` wrong | `conda env list`; use `SWIFTTAILOR_PYTHON=$CONDA_PREFIX/bin/python` |
| `garmentcode missing` in `make check` | stage 2 cannot import `pygarment` | step 3: clone GarmentCode beside the checkout, or set `SWIFTTAILOR_GC_ROOT` |
| `has no torch · ModuleNotFoundError` | interpreter is the studio venv | set `SWIFTTAILOR_ENV=swifttailor`, reopen the shell |
| `torch … has no CUDA` | CPU-only wheels installed | reinstall the `+cu124` wheels (step 2) |
| `weights are not downloaded` | release not fetched | `bash scripts/download_weights.sh` in `garment-gen` |
| `Ambiguous value for argument 'input_text=…'` | hydra read a comma in the override as a sweep | fixed in the adapter (values are quoted); if it reappears, check `SWIFTTAILOR_EXTRA_ARGS` for an unquoted comma |
| `OverrideParseException` | an override does not parse (`:`, brackets, stray quote) | the adapter quotes and flattens prompts; look at the override in the stage log |
| `No module named 'pygarment'` | `pip install -e GarmentCode` never creates that package name (see step 3) | `export PYTHONPATH=$PWD/src:$PWD/GarmentCode`, or `export SWIFTTAILOR_GC_ROOT=/abs/path/GarmentCode` and let the studio wire it |
| `CUDA out of memory` | 2B VLM + DPT at once on a small card | `SWIFTTAILOR_PRECISION=fp16`, or free the GPU; the adapter adds this hint to the error itself |
| stage times out at 1800 s | first run + cold cache on a slow disk | raise `FITME_STAGE_TIMEOUT` |
| `source: .env.gpu: No such file` | the file was never created | `cp .env.example .env` — no `source` needed, it is read at import |
| OOM on an 8 GB card | vision tiles + desktop VRAM | `SWIFTTAILOR_EXTRA_ARGS=data_wrapper.dataset.max_num_patches=8`, close Windows GPU apps, `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` |
| `… panels is past the 24-panel ceiling` | the draft is noise, not a garment | it retries with that hint; if the garment really is that complex raise `FITME_MAX_PANELS` (upstream's own patterns run 6–12) |
| `PatternMaker has no panel class for cups …` | a bra or briefs: the vocabulary has no cup, band or gusset class | pick a garment the model can cut (the message lists four), or set `FITME_TRY_UNSUPPORTED=1` to send it anyway |
| `the draft is a skirt …, not a Padded Bra` | the model drafted the wrong garment — its class is not the one asked for | one hinted redraft happens automatically; if it persists the request is outside what this checkpoint does |
| a failed run | — | the job dir keeps `run.log`, `debug.txt`, `debug.json`, `stage1.log` and the refused `pattern_specification.json`; copy log in the console gives you the same text |
| engine reverts to `mock` after a good `check` | the server was started before the exports | restart `make run` in the same shell |
| Hydra: `Could not override 'input_text'` | a prompt with `:` or brackets | the adapter flattens prompts; report it if you still see it |

### Confirming the vocabulary guard on real weights

Two runs, one of each half, is enough after any prompt change:

| ask for | expect |
| --- | --- |
| `Padded Bra` · women · innerwear | fails in **under a second**, the message beginning `PatternMaker has no panel class for cups…`, and **no** `stage1.log` — the engine was never started |
| `Camisole` · women · innerwear | runs the two stages; the prompt in `stage1.log` begins `Camisole, innerwear garment for women, size S, made of …`, all ASCII, and the panels come back as torso/sleeve pieces rather than a skirt |

`FITME_TRY_UNSUPPORTED=1` flips the first into a real run; do not leave it set.

## Running the studio inside the conda env instead

Perfectly valid, and the shortest path if you do not care about the venv: install
the studio's four dependencies into `swifttailor` and skip the interpreter wiring
entirely.

```bash
conda activate swifttailor
cd ~/ai-space/fitme-ai/backend
pip install -e '.[dev]'          # fastapi, uvicorn, pydantic, numpy, pillow
SWIFTTAILOR_ROOT=~/ai-space/garment-gen FITME_ENGINE=swifttailor make run
```

The adapter defaults to this process's interpreter, which is now the right one.

## Serving beyond localhost

`make run` binds `0.0.0.0:8000`, so a LAN client can reach it. Two things to keep
in mind: there is no authentication, and runs are serialised through one worker,
so a public address means anyone can queue GPU work. Put it behind a reverse
proxy with auth, or keep it on the tailnet/VPN. Artifact files are served by the
same process and contain no secrets.
