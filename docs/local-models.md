# The local model layer (VLM + LLM)

fitme turns a sentence — and, if you have one, a photo — into a cuttable pattern.
The model is the first stage and the smallest part of the system:

```
brief text  ─┐
             ├─►  local VLM  ─►  spec.json  ─►  validator  ─►  drafting engine  ─►  panels, DXF, PDF
photo       ─┘     (this doc)    8 selectors     (pydantic)     (deterministic)      + seam QA
```

**The model never draws geometry.** It fills the eight selector fields from the
requirement doc (`garment_type`, `ease_cm`, `fabric_gsm`, `stretch_pct`, `neckline`,
`sleeve`, `length`, `seam_allowance_cm`) plus a typed `design` block (silhouette,
darts, flare, hem sag, trouser hem width, waistband). Everything after `spec.json` is
arithmetic you can re-run tomorrow and get the same millimetre.

That split is why a 3-billion-parameter model is enough: it is doing classification,
not CAD.

---

## 1. Three ways to run it

| mode | what it needs | latency | quality | when to use |
|---|---|---|---|---|
| `ollama` | 6 GB RAM or ~4 GB VRAM | 2–20 s | best | local laptop/desktop, the default |
| `llama` (llama.cpp) | ~3 GB VRAM (Q4_K_M) | 1–6 s | good | smallest footprint, GPU box |
| `heuristic` | nothing | 1–5 ms | rules | CI, offline, air-gapped, no model yet |

The last row is not a stub: `pattern/selector/heuristic.py` is a real parser that reads
category, silhouette, neckline, sleeve, length, fabric, ease, seam allowance, flare and
hem width from the brief. It is the *fallback*, and it is what answers when no model is
reachable — so the studio, the CLI and the tests never depend on a checkpoint.

Selection order (`FITME_VLM_BACKEND=auto`, the default):

```
llama.cpp healthy? ─► use it
      │ no
ollama healthy?    ─► use it
      │ no
heuristic parser   ─► always answers
```

---

## 2. Ollama (recommended)

```bash
scripts/setup_local_model.sh          # installs ollama, pulls the model, smoke tests it
export FITME_VLM_BACKEND=ollama
export FITME_OLLAMA_MODEL=qwen2.5vl:3b
fitme vlm                              # backend, model, url, reachable: True
```

Manual equivalent:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama serve &                         # systemd usually does this for you
ollama pull qwen2.5vl:3b               # ~3.2 GB
ollama run qwen2.5vl:3b "describe this shirt" --format json
```

Model options, all runnable on a laptop:

| model | pull | size | notes |
|---|---|---|---|
| `qwen2.5vl:3b` | `ollama pull qwen2.5vl:3b` | 3.2 GB | **default**: Apache-2.0, strong on garment attributes, fast |
| `qwen2.5vl:7b` | `ollama pull qwen2.5vl:7b` | 6.0 GB | better on busy photos, needs ~8 GB VRAM or 16 GB RAM |
| `minicpm-v` | `ollama pull minicpm-v` | 5.5 GB | strong OCR/detail, good CPU-only option |
| `llama3.2:3b` | `ollama pull llama3.2:3b` | 2.0 GB | text-only: briefs without photos |

Text-only models work fine when `--photo` is not used; the backend only adds an image
message when there is an image.

---

## 3. llama.cpp (smallest footprint)

```bash
# build (or download a release binary from github.com/ggml-org/llama.cpp/releases)
git clone https://github.com/ggml-org/llama.cpp && cd llama.cpp
cmake -B build -DGGML_CUDA=ON && cmake --build build -j

# Qwen2.5-VL-3B-Instruct, Q4_K_M + the multimodal projector
huggingface-cli download Qwen/Qwen2.5-VL-3B-Instruct-GGUF \
    qwen2.5-vl-3b-instruct-q4_k_m.gguf --local-dir models
huggingface-cli download Qwen/Qwen2.5-VL-3B-Instruct-GGUF \
    qwen2.5-vl-3b-mmproj-f16.gguf --local-dir models

./build/bin/llama-server \
    -m models/qwen2.5-vl-3b-instruct-q4_k_m.gguf \
    --mmproj models/qwen2.5-vl-3b-mmproj-f16.gguf \
    -c 4096 -ngl 99 --host 127.0.0.1 --port 8081 --jinja
```

```bash
export FITME_VLM_BACKEND=llama
export FITME_VLM_URL=http://127.0.0.1:8081
export FITME_VLM_MODEL=qwen2.5-vl-3b-instruct-q4_k_m
fitme vlm
```

`--jinja` matters: it enables `response_format: json_schema`, so sampling is
*constrained* to the spec schema. A 3B model then cannot emit an unknown key or an
illegal enum — the grammar and the pydantic contract are built from the same object
(`pattern/selector/prompt.py: json_schema()`).

---

## 4. Environment variables

| variable | default | meaning |
|---|---|---|
| `FITME_VLM_BACKEND` | `auto` | `auto` \| `llama` \| `ollama` \| `heuristic` |
| `FITME_VLM_URL` | `http://127.0.0.1:8081` | llama.cpp server |
| `FITME_VLM_MODEL` | `qwen2.5-vl-3b-instruct-q4_k_m` | label only |
| `FITME_VLM_TIMEOUT` | `120` | seconds per request |
| `FITME_VLM_CTX` | `4096` | context window |
| `FITME_VLM_VRAM_GB` | `3.0` | shown by `fitme vlm` |
| `FITME_OLLAMA_URL` | `http://127.0.0.1:11434` | ollama server |
| `FITME_OLLAMA_MODEL` | `qwen2.5vl:3b` | ollama tag |

---

## 5. The gateway process

The VLM can live in its own small process — useful when the drafting engine runs on a
CPU-only box and the model lives on the machine with the GPU:

```bash
pip install -e '.[ui]'                      # the gateway needs fastapi + uvicorn
fitme-vlm                                   # FastAPI on 0.0.0.0:8090   (stage 1 only)
FITME_VLM_BACKEND=ollama fitme-vlm --port 8090
```

```
GET  /health        backend, model, licence, url, reachable
GET  /schema        the JSON schema the decoder is constrained to
POST /extract       {"brief": "...", "image_b64": "...", "avatar": "female-m"}
POST /extract/batch ["brief", "brief", ...]
```

The studio does **not** require it: `pattern.pipeline.select()` calls `pattern.selector.extract_spec`
in-process, so `fitme serve` is one process with one port. Start the gateway only when
you want to split the model across machines, then point the studio at it with
`FITME_VLM_BACKEND=llama|ollama` and the URL variables above.

Nothing here imports `torch`, and there is no extra dependency: the backends are
`urllib` clients, so `pip install -e .` is enough.

---

## 6. What the model is prevented from doing

| risk | control |
|---|---|
| invents keys | `response_format: json_schema` (llama.cpp `--jinja`) or `format:` (Ollama) built from `GarmentSpec` |
| illegal enum (`sleeve: "three-quarter"`) | pydantic validation, then **one repair round** carrying the validator's message |
| nonsense geometry | there is no geometry field — only block selectors |
| impossibility (a skirt with sleeves) | `_settle_block()`: category wins, sleeve forced to `none` |
| gender/avatar mismatch | `_settle_avatar()`: gender wins, size suffix kept |
| garbage or a dead backend | merge the good fields with the parser, else the parser alone; `source` records which happened |
| prompt injection through a brief | the model's only output channel is a schema-constrained JSON object |

Every answer carries provenance, which the studio shows next to the garment:

```
[heuristic] [qwen2.5vl:3b] [2 attempts · repaired] [1840 ms]
```

`source` is one of `vlm` (the model's answer, validated), `fallback` (model fields
merged with the parser), `heuristic` (parser only).

---

## 7. Verification without a model

Everything below runs with no checkpoint, no GPU and no network:

```bash
pytest tests/test_vlm.py -q     # 56 tests: parser, repair loop, HTTP backends, API
fitme brief "women's a line midi skirt in linen, high waist" --out /tmp/skirt --draft
```

The HTTP tests spin up a real socket that speaks llama.cpp and Ollama replies, and
assert on the exact request body — including that the photo is sent as
`data:image/jpeg;base64,…` — so the wire format is tested even when no model is
installed.

---

## 8. Privacy

The brief, the photo and the spec stay on the machine. The backends only ever dial
`127.0.0.1` (or whatever you set in `FITME_VLM_URL` / `FITME_OLLAMA_URL`), there is no
telemetry, and the studio sends nothing to a third party. If you expose the gateway on
`0.0.0.0`, put it behind your own auth — it has none by design, because it is meant to
be a loopback service.
