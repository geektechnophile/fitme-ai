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

## 1. The boundary

SewFormer is Python and PyTorch. Its inference path wants:

| part | what it needs | here |
| --- | --- | --- |
| the model (`Sewformer/garment_detr_2d.py`, `garment_backbone.py`) | PyTorch weights, a checkpoint from HuggingFace (`liulj/sewformer`), a conda env (`garment`) | **not run** |
| the input | a single garment photograph, plus SMPL body predictions and an RSC-Net cloth-agnostic parse of the same person | **not run** — this page has no camera and no body mesh |
| the output | a **pattern specification**: panels as vertex loops, one relative control point per curved edge, a 3D translation per panel, a stitch list, and a parameter list | **read** — `src/engines/sw-spec.js` |
| the dataset side (`SewFactory/`) | sample generation in **Autodesk Maya** (`mayapy`, Windows) — the simulator that turns a pattern into a garment | **not run** |

So this is **not a port and not a binding**. It is the decoder for the thing SewFormer predicts, plus
a template library written in that format, driven by the same nine measurements the other three
sources read. Every draft's trace ends with the sentence that says so, and the sheet's stamp reads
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

1. **No photograph.** The model's own input is an image; this page has none. The parameters come
   from the garment's measurements, exactly as they do for the other three sources, so the same
   garment drafted four ways is still the same garment. The trace says the photo half did not run.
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
npm run test            # 95 tests, 13 of them this source's
npm run pattern:check   # 2 000 drafts: 500 freesewing, 500 seamly, 500 garmentcode, 500 sewformer
npm run art             # renders both views and the production sheet for every offered source
```

`tests/sewformer.test.mjs` asserts the format itself, not just the output: that a relative curvature
bows a longer edge further, that an additive parameter moves only the edge ends its influence names,
that a value outside a range is clamped *and* reported, that a spec with a dangling stitch is
refused, that every template decodes into closed outlines with real width and height, that a mirrored
pair moves together, and that a sleeveless garment loses its sleeves without losing its stitch list.
