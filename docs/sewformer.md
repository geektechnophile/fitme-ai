# SewFormer — the fourth drafting source, and exactly what was read

The top bar's fourth tile drafts with **[SewFormer](https://github.com/sail-sg/sewformer)**, the
research system from *Towards Garment Sewing Pattern Reconstruction from a Single Image*
(Liu, Xu, Lin, Liang & Yan — SIGGRAPH Asia 2023, [arXiv 2311.04218](https://arxiv.org/abs/2311.04218)).
This page is the honest account of what that means in a browser, because the honest answer is not
"we ran the model".

**Upstream:** `sail-sg/sewformer` at commit **281202a**.
**Licence: none published.** The repository carries no `LICENSE` file, so this page claims no licence
for it, copies none of its code and reproduces none of its template JSON. What is implemented here is
the *pattern format* the model writes and the *parameter mechanism* its dataset uses — both of which
are documented in the paper and observable in the published spec files — and the notice in
[`NOTICE`](../NOTICE) says exactly that.

---

## 0. The main-page SewFormer studio

The main page now has a fully labelled **SewFormer studio** tab alongside **Drafting board**. The
old fourth source remains the measurement/template-driven `SF-2D` engine; the new tab is a separate
RGB workspace, not another icon for that engine.

The tab is arranged around the paper's feature pipeline:

1. **RGB input** — one PNG, JPEG or WebP photograph of a clothed person.
2. **Direct SewFormer outputs** — variable 2D panels, closed Bézier edge loops, panel-edge stitch
   pairs, and each panel's 3D rotation and translation. The page also explains that human pose was
   used by the model's SMPL regularization, while human shape β was not supervised.
3. **2D pattern and front/back previews** — the existing spec decoder and flat-view geometry render
   the returned panels. These are 2D drawings, not draped garment renders.
4. **Downstream 3D applications** — Qualoth draping for a garment mesh/normals, RSC-Net SMPL
   estimates, and texture/shape/pose editing. Virtual try-on, digital avatars and character animation
   are further downstream uses. SewFactory depth, segmentation, mesh and texture annotations are
   training labels, not direct inference outputs. These applications require external services; they
   are not direct outputs of the pattern network.

The initial **local approximation** is explicitly template-based geometry from the existing
`SF-2D` engine. It makes the workspace inspectable without a model, but it does not analyse a photo.
The schematic texture, body-width and arm-angle controls only redraw an SVG and are labelled as
approximations. The 3D mesh button is disabled because no Qualoth/RSC-Net/Maya service is connected.

### Optional RGB adapter

A real photo is sent only when the operator configures a separately deployed service. The upstream
research repository is a Python/PyTorch program, not an HTTP API, so the adapter defines a small
JSON boundary that an operator can implement around their inference pipeline:

```text
Browser  POST /planner/sewformer/reconstruct
         { "image": "data:image/jpeg;base64,…", "options": { "input": "rgb" } }
         → planner POST /sewformer/reconstruct
         → ${SEWFORMER_BASE_URL}/reconstruct  (same JSON; optional Bearer token)

Upstream 200 response:
{ "spec": { "pattern": { "panels": { … }, "stitches": [ … ] } }, "model": "…" }
```

### Debug log after a failed upload

The studio's **Debug log** button is intentionally separate from the safe reconstruction error. The
browser sends an `X-Request-Id` correlation id with reconstruction and then calls only the
same-origin route:

```text
Browser  GET /planner/sewformer/debug?requestId=<failed-request-id>
         → planner GET /sewformer/debug?requestId=<failed-request-id>
         → ${SEWFORMER_BASE_URL}/debug?requestId=<failed-request-id>  (optional Bearer token)
```

The planner combines its own request events with the included adapter's recent CLI `stdout` and
`stderr`. This is what exposes the upstream traceback behind the generic `check the upstream service
logs` response. The button is request-scoped: it does not dump all service logs, and it never sends
the photo or its data URL to the debug route. If an older adapter cannot provide `/debug`, the
planner events remain visible and the panel says that upstream CLI output is unavailable.

Diagnostics are bounded and sanitized at both process boundaries: recent request ids and entries
are evicted, output streams and the upstream reply have size limits, and credentials, private keys,
URLs, local paths, embedded photos and long encoded payloads are redacted. They are not a general
log viewer or a replacement for the operator's terminal logs. Reconstruction problem responses
remain safe and do not contain the CLI output.

A bare spec with `pattern`, or the same object under `data`, is accepted too. The adapter validates
the image signature and size, bounded request body, panel loops, edge references and stitch pairs;
it returns RFC 9457 problem responses without upstream bodies, URLs or credentials. The browser
uses the same-origin nginx route, so the upstream URL and key never enter the page bundle.

Set these in the planner environment (`.env.example` documents all of them):

```sh
SEWFORMER_BASE_URL=http://127.0.0.1:8090
SEWFORMER_API_KEY=                 # optional; never logged
SEWFORMER_TIMEOUT_MS=120000        # 1000..120000; nginx allows 130 s
SEWFORMER_MAX_IMAGE_BYTES=8388608  # 1024..16777216
```

`GET /planner/sewformer/status` reports whether the adapter is configured and that mesh/editing are
external. With no `SEWFORMER_BASE_URL`, reconstruction returns `503 sewformer_not_configured`;
the local approximation remains available and no photo is sent anywhere. The official model still
needs its conda/PyTorch environment, pretrained checkpoint, RSC-Net SMPL predictions and, for
simulation, Maya. No upstream service URL, checkpoint or running model is configured by default in
this checkout. The host-side adapter code is provided for local deployment, but real RGB inference
and true 3D editing are not claimed until an operator runs and configures it.

### Local upstream installation (operator-run)

The [official SewFormer repository](https://github.com/sail-sg/sewformer) has its own installation
and testing instructions. They are useful for running the research model, but they do **not** create
the HTTP service expected by this app. An operator can set up that upstream separately with:

```sh
git clone https://github.com/sail-sg/sewformer.git
cd sewformer/Sewformer
# Download the pretrained checkpoint from https://huggingface.co/liulj/sewformer
# and place it in assets/ckpts (the path named by configs/test.yaml).
conda env create -f environment.yaml
conda activate garment

# The upstream README's real-image inference example:
python inference.py -c configs/test.yaml \
  -d assets/data/deepfashion -t deepfashion -o outputs/deepfashion
```

For a directory of real images, the upstream CLI also supports `-t real` with `-d` naming that
directory and `-o` naming the output directory. Its predictions are written as pattern files and
visualizations, not as the JSON response required by `POST /reconstruct`. The included host-side
adapter described below converts and validates that output. The checkpoint, Conda/PyTorch
environment, input data, RSC-Net SMPL predictions, and Maya simulation are separate prerequisites;
none is bundled in this checkout.

### Local HTTP adapter for your machine

`server/sewformer-local.mjs` and `scripts/sewformer-local-adapter.mjs` provide that adapter. It is a
separate, opt-in host process; it is not started by the planner or included in its container. After
installing the upstream repository and its environment, run:

```sh
# In the FitMe repository, with the upstream environment activated if needed:
export SEWFORMER_LOCAL_REPO=/absolute/path/to/the/cloned/sewformer/repository
export SEWFORMER_LOCAL_PYTHON=/absolute/path/to/the/garment/env/bin/python
export SEWFORMER_LOCAL_CONFIG=configs/test.yaml
export SEWFORMER_LOCAL_HOST=127.0.0.1
export SEWFORMER_LOCAL_PORT=8090
npm run sewformer:local
```

`SEWFORMER_LOCAL_REPO` names the outer clone containing `Sewformer/inference.py`.
`SEWFORMER_LOCAL_CONFIG` is relative to that inner `Sewformer` directory unless it is an absolute
path. The adapter invokes the CLI as `inference.py -c … -d <request-input> -t real -o <request-output>`,
finds the predicted `*_specification.json`, validates it with the planner's spec validator, and
returns `{ "spec": …, "model": "local-sewformer-cli", "source": "sewformer-local-cli" }`.
Input and output directories are temporary and are removed after each request. The CLI is spawned
without a shell, and request/output sizes and inference time are bounded. The adapter also keeps a
small request-scoped stdout/stderr journal for `GET /debug?requestId=…`; the planner exposes it through
the studio's sanitized **Debug log** panel.

The upstream `inference.py` derives `SewFactory/packages` from three parent directories, which can
point outside the clone (for example, `~/ai-space/SewFactory/packages` instead of
`~/ai-space/sewformer/SewFactory/packages`). The adapter prepends the repository's actual package
directory, plus the alternate parent layout, to the CLI child's `PYTHONPATH` and preserves any
existing `PYTHONPATH`. This fixes `ModuleNotFoundError: No module named 'customconfig'` without
modifying the upstream checkout. `SEWFORMER_LOCAL_REPO` should name the outer clone containing both
`Sewformer/` and `SewFactory/`.

The optional settings are:

| variable | default | purpose |
| --- | --- | --- |
| `SEWFORMER_LOCAL_REPO` | required | outer path of the official clone |
| `SEWFORMER_LOCAL_PYTHON` | `python3` | Python executable from the upstream environment |
| `SEWFORMER_LOCAL_CONFIG` | `configs/test.yaml` | upstream inference config |
| `SEWFORMER_LOCAL_HOST` | `127.0.0.1` | listen address; keep loopback for a local-only deployment |
| `SEWFORMER_LOCAL_PORT` | `8090` | adapter port |
| `SEWFORMER_LOCAL_TIMEOUT_MS` | `120000` | inference ceiling, 1000–120000 ms |
| `SEWFORMER_LOCAL_MAX_IMAGE_BYTES` | `8388608` | decoded photo ceiling |
| `SEWFORMER_LOCAL_API_KEY` | empty | optional Bearer token required by the adapter |
| `SEWFORMER_LOCAL_MODEL` | `local-sewformer-cli` | model label returned in responses |

If you enable authentication, set the planner's `SEWFORMER_API_KEY` to the same token. Do not expose
the adapter to an untrusted network without authentication and appropriate network controls.

In the planner's environment, point the existing integration at that adapter:

```sh
SEWFORMER_BASE_URL=http://127.0.0.1:8090
SEWFORMER_TIMEOUT_MS=120000
```

Those loopback URLs are for a host-run planner. If the planner runs in Docker, `127.0.0.1` refers to
the planner container, so use an address reachable from that container (such as your host gateway)
and bind the adapter accordingly. The browser still uses only the same-origin planner route.

The adapter's `GET /healthz` is liveness only; it does not claim that weights or inference are ready.
A missing checkpoint or a failed CLI invocation produces a safe reconstruction error, not a mock
pattern. The offline tests use a fake CLI process and do not require model weights.

Until that adapter is running and `SEWFORMER_BASE_URL` points to it, use the labelled **local
approximation** in the SewFormer studio. The app deliberately does not substitute a mock response
for real RGB inference.

## 1. The boundary

SewFormer is Python and PyTorch. Its inference path wants:

| part | what it needs | here |
| --- | --- | --- |
| the model (`Sewformer/garment_detr_2d.py`, `garment_backbone.py`) | PyTorch weights, a checkpoint from HuggingFace (`liulj/sewformer`), a conda env (`garment`) | **not run** |
| the input | a single garment photograph, plus SMPL body predictions and an RSC-Net cloth-agnostic parse of the same person | **not run by `SF-2D`**; the separate studio tab has an optional adapter, not a bundled model |
| the output | a **pattern specification**: panels as vertex loops, one relative control point per curved edge, a 3D translation per panel, a stitch list, and a parameter list | **read** — `src/engines/sw-spec.js` |
| the dataset side (`SewFactory/`) | sample generation in **Autodesk Maya** (`mayapy`, Windows) — the simulator that turns a pattern into a garment | **not run** |

So the original `SF-2D` source is **not a port and not a binding**. It is the decoder for the thing
SewFormer predicts, plus a template library written in that format, driven by the same nine
measurements the other three sources read. The separate studio tab can call an operator-supplied
adapter, as described above, but it does not bundle that model. Every `SF-2D` draft's trace ends
with the sentence that says so, and its sheet's stamp reads
`SEWFORMER 281202A (SPEC) · TEMPLATE <name>` rather than claiming a photograph was involved.

Why not ship the model? Because a browser cannot: PyTorch plus a checkpoint plus SMPL is not a
Vite bundle, and a 200 MB Pyodide runtime would still have no weights to load. The pattern, however,
is small, declarative and completely portable — that is the part worth reading.

## 2. The format, as read

```json
{
  "pattern": {
    "panels": {
      "back": {
        "translation": [0.5, 29.6, -46.5],
        "rotation":    [0, 0, 0],
        "vertices":    [[-25, 25], [25, 25], [15, -25], [-10, -25]],
        "edges":       [{ "endpoints": [0, 3] },
                        { "endpoints": [2, 1], "curvature": [0.7, -0.4] }]
      }
    },
    "stitches": [[{ "panel": "back", "edge": 7 }, { "panel": "front", "edge": 1 }]]
  },
  "properties": { "curvature_coords": "relative", "units_in_meter": 100 },
  "parameters": {
    "sllength": { "type": "additive_length", "value": 0, "range": [-20, 110],
                  "influence": [{ "panel": "lfsleeve",
                                  "edge_list": [{ "id": 3, "direction": "end", "along": [1, 0] }] }] }
  },
  "parameter_order": ["sllength"]
}
```

Four ideas, and all four are implemented:

1. **A panel is a closed loop of vertices**, in centimetres, plus per-edge `endpoints`. Its
   `translation` is where the panel sits *on the body* in three dimensions — which is why a front
   panel has a positive `z` and a back panel a negative one.
2. **Curvature is relative.** An edge with `curvature: [tx, ty]` is a quadratic Bézier whose control
   point sits `tx` of the way along the edge and `ty` of the edge's *length* across it. Stretch the
   edge and the bow stretches with it; that is the whole point of the convention, and it is why a
   template can be resized without redrawing its curves. `sw-spec.js` `controlPoint()` implements it.
3. **Stitches are pairs** of `(panel, edge)` references. A stitch that names a panel or an edge the
   spec does not have is a broken spec and is rejected, not half-drawn — the same stance the
   upstream loader takes.
4. **Parameters move edge ends.** A parameter has a `type` (`length` — a multiplier on the edge's
   projection; `additive_length` — centimetres added to it; `curve` — a multiplier on a control
   point), a `value`, a `range`, and an `influence` list saying which end of which edge it moves and
   along which axis (`along`). Several edge ids in one `edge_list` entry are a **meta edge**: one
   run measured as a single edge, with the pivot at the far end of the run.

`applyParameters()` is the upstream `_update_pattern_by_param_values` / `_extend_edge` pair, in full:
pivot on the far end, project each moving vertex onto the axis, then either add the value to that
projection or use it as the scale. `parameter_order` is honoured, because the order is part of the
format — a hem scaled before it is lengthened is a different cut than the other way round.

## 3. What is drafted

| file | what it is |
| --- | --- |
| `src/engines/sw-spec.js` | the format: `decodePanel`, `decodeSpec`, `controlPoint`, `quad`, `applyParameters` — with range clamping that is reported, not silent |
| `src/engines/sw-pieces.js` | the vocabulary the templates are built from: `bodiceHalf`, `sleeve`, `skirtHalf`, `trouserQuarter`, `jumpsuitQuarter`, `band`, `hoodHalf`, and the influence helpers (`widen`, `hemDown`, `sleeveDown`…) that say how a parameter moves them |
| `src/engines/sw-templates.js` | eight templates in the upstream format — `tee`, `jacket`, `hoodie`, `dress`, `skirt`, `pants`, `jumpsuit`, `cape` — with panel names from the dataset's own vocabulary (`front`, `back`, `top_front`, `skirt_front`, `lfsleeve`, `wb`→`waistband`, `pant_front_left`…), cut counts, fold lines and stitch lists |
| `src/engines/sewformer.js` | the engine: measurements → parameter values → `applyParameters` → `decodeSpec` → the page's panel model, plus the trace, the detail record and the stamp |

Twelve garment kinds map onto eight templates, in the same spirit as the GarmentCode mapping:

| kind | template | kind | template |
| --- | --- | --- | --- |
| tee | `tee` | trousers, shorts | `pants` |
| shirt | `jacket` | jumpsuit | `jumpsuit` |
| dress | `dress` | hoodie | `hoodie` (jacket + two hood halves) |
| skirt | `skirt` | vest | `tee`, sleeves dropped |
| coat, robe | `jacket`, long and wide | cape | `cape` |

A parameter value is a number the *template* understands, derived from the body the way upstream's
dataset derives it: `wideness` is the body plus its ease over the reference bust, `length` is
centimetres added to the template's own hem, `sllength` centimetres added to its sleeve,
`waist_wideness` the waist over the reference waist, `skirt_length` centimetres on a skirt's hem.
`sfParameters()` is exported so the tests and the docs can read the mapping without drafting.

## 4. The three places this is deliberately not literal

1. **No photograph in `SF-2D`.** The model's own input is an image; the original engine has none.
   The parameters come from the garment's measurements, exactly as they do for the other three
   sources, so the same garment drafted four ways is still the same garment. The trace says the
   photo half did not run. Only the separate studio's optional adapter can send a photograph, and
   its status text identifies whether that adapter answered.
2. **One sleeve per side, one band.** The dataset splits each sleeve into a front half and a back
   half (`lfsleeve` + `lbsleeve`) and the waistband into `wb_front` + `wb_back`, because it
   *simulates* cloth and needs the pieces the simulator stitches. A cutter would rather have one
   sleeve and one band, so `lfsleeve` here is the whole sleeve and `waistband` the whole band. Both
   departures are listed at the top of `sw-templates.js` too.
3. **The templates are ours.** No template JSON from the repository is included. The eight here are
   drafted for this page on a 92 cm bust / 74 cm waist / 95 cm hip reference body, in the same
   schema, with the same panel vocabulary and the same parameter names. If you run the upstream
   `inference.py` on a photograph yourself, the spec it writes is the same shape as these, and
   `decodeSpec()` will read it.

## 5. What the sheet and the board show

- **The sheet** prints the pieces with their cut counts (`A · FRONT HALF · CUT 2`), a notch at both
  ends of every edge the spec stitches, a grain line on every panel that is cut on the fold, and the
  stamp `SEWFORMER 281202A (SPEC) · TEMPLATE TEE`.
- **The board** sews the front and the back from those very panels: `lib/stitch.js` places each half
  by mirroring it about the centre line, hangs sleeves off the shoulder, drops a hood above the
  neckline and a waistband above a skirt or a trouser. Nothing on the board is drawn from a picture.
- **The trace** names the template, the parameter values with their clamps, the panel and point
  counts, how many edges were bowed, and how many stitch pairs were read.

## 6. Verifying it

```sh
npm run test            # 119 tests: original engine, HTTP adapter, local CLI adapter, and diagnostics suites
npm run pattern:check   # 2 000 drafts: 500 freesewing, 500 seamly, 500 garmentcode, 500 sewformer
npm run art             # renders both views and the production sheet for every offered source
```

`tests/sewformer.test.mjs` asserts the format itself, not just the output: that a relative curvature
bows a longer edge further, that an additive parameter moves only the edge ends its influence names,
that a value outside a range is clamped *and* reported, that a spec with a dangling stitch is
refused, that every template decodes into closed outlines with real width and height, that a mirrored
pair moves together, and that a sleeveless garment loses its sleeves without losing its stitch list.

`tests/sewformer-api.test.mjs` separately covers the optional HTTP adapter: configuration, safe
unconfigured responses, photo/options/auth forwarding, invalid image content, upstream failures,
malformed specs, timeouts and sanitized debug retrieval. `tests/sewformer-local.test.mjs` covers the
host-side CLI adapter with a fake spawned process: configuration, spec discovery/validation, safe
failures, CLI stdout/stderr debug retrieval, Python import-path setup, authentication and timeouts.
`tests/diagnostics.test.mjs` covers redaction and retention bounds. `scripts/flow.jsx` drives the
labelled tab, a real file input, a failed recovery and the **Debug log** button with mocked upstream
responses; no model is needed for those checks.
