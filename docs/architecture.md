# Architecture: three components, three contracts

The requirement document describes a pipeline with three jobs and a promise that each
one protects the next. This repository is that pipeline, with the boundary made
enforceable: every crossing is a file with a schema, and every stage can be run alone.

```
        brief text / photo                          body measurements (avatars)
                 │                                            │
        ┌────────▼────────┐   spec.json   ┌────────▼────────┐   panels.json   ┌────────▼────────┐
        │ 1 · selector    │ ────────────► │ 2 · drafter     │ ──────────────► │ 3 · cad         │
        │ pattern.selector│               │ pattern.drafter │                 │ pattern.cad     │
        │ Qwen2.5-VL /    │               │ analytic blocks │                 │ ezdxf + shapely │
        │ offline parser  │               │ seam matching   │                 │ allowances      │
        └─────────────────┘               └─────────────────┘                 └─────────────────┘
              spec.json                    panels.json  stitch_pairs.json      SVG PNG DXF PDF
                                           qa_report.json                       cut_report.json
```

| # | Component | Its one job | What breaks if you skip it | Code | Artifact |
|---|---|---|---|---|---|
| 1 | **selector** (Qwen2.5-VL, or the offline parser) | read text / sketch / photo and write `spec.json`: garment type, ease, fabric GSM + stretch, neckline/sleeve/length, seam allowance, and a typed `design` block | every design parameter has to be typed by hand | `pattern/selector/` | `spec.json` (+ `spec.provenance.json`) |
| 2 | **drafter** (this repo's blocks; GarmentCode-shaped interface) | `spec.json` + exact body measurements → mathematically matched 2D **net** panels + the seam contract | you have no panels, and no proof that paired seam lengths agree | `pattern/drafter/` | `panels.json`, `stitch_pairs.json`, `qa_report.json` |
| 3 | **cad** (`ezdxf` + `shapely`) | add seam allowances, notches and grainlines, then export ASTM/AAMA DXF and a 1:1 PDF | a tailor or cutting machine gets raw outlines it cannot safely cut | `pattern/cad/` | `panels_raw.svg`, `preview.png`, `pattern_aama.dxf`, `pattern_1to1.pdf`, `measurements_chart.*`, `cut_report.json` |

The shared vocabulary lives in `pattern/contracts/` (`GarmentSpec`, `PanelsArtifact`,
`StitchPairsArtifact`, `CutCheck`), which imports nothing but pydantic: a contract that
depends on a stage is not a contract.

---

## 1 · selector — the only stage that may be wrong

The model classifies; it never draws. Its output is constrained to `GarmentSpec` with a
JSON schema derived from the pydantic model, so it cannot emit a key the drafter would
reject, and it is validated before anything else runs.

* backend: llama.cpp (`/v1/chat/completions` + `json_schema`), Ollama (`/api/chat` +
  `format`), or `pattern.selector.heuristic` — a real brief parser, not a stub;
* one repair round carrying the validator's message; impossible combinations repaired,
  not obeyed; a dead backend degrades to the parser;
* provenance (`source`, `backend`, `model`, `attempts`, `repaired`, `latency_ms`) is
  written next to the spec, so a bad pattern can be traced to a bad reading.

Details: [`docs/local-models.md`](local-models.md).

## 2 · drafter — the only stage that defines geometry

Input: a validated `spec.json` and a body (one of six avatars, or your own measures).
Output: **net** panels — a closed loop of tagged analytic edges — plus the seam pairs
that say which tagged edge sews to which.

* every edge is a `Line` or a `Cubic`; lengths come from Gauss-Legendre quadrature, not
  from the flattened polyline that gets exported;
* seam pairs are solved, not hoped for: where a curve must meet a fixed length, the
  parameter is found by bisection to `1e-11`, which is why `fitme check` reports a worst
  case of `0.000000 mm`;
* `qa.py` re-measures every seam twice (analytic and flattened) and shows the gap, so a
  flattening artefact cannot masquerade as a seam error;
* the drafter computes **no** allowance, notch, grainline or DXF. That is stage 3.

### Why not GarmentCode / PyGarment / Seamly2D here?

Those are the right names to reach for, and the interface above is deliberately shaped
like GarmentCode's (spec + measurements in, panels + stitch pairs out), but they solve a
different problem:

| | GarmentCode / PyGarment | Seamly2D | this drafter |
|---|---|---|---|
| what it is | a Python DSL that compiles a garment spec into meshes/panels, plus a cloth simulator | a desktop CAD app with an XML pattern format | ~1500 lines of analytic blocks |
| seam lengths | sampled on the mesh, then approximated | drawn by hand, matched visually in the app | analytic, solved to `1e-11` |
| runs in CI | heavy (simulation stack) | not headless | yes, 8 s for 100 garments |
| swap-in cost | new panel objects + new QA | XML parser + formula engine | — |

Adopting either would replace an exactness guarantee this repo tests with something
that has to be *checked* rather than *believed*. The contract is the hedge: a
GarmentCode-derived drafter could be dropped in behind `panels.json` without touching
stage 1 or stage 3.

## 3 · cad — the only stage that decides what gets cut

Input: `panels.json` (and nothing else — no drafting, no model). Output: cut files.

* **allowances**: a mitred offset of the stitch boundary with a **per-tag** allowance
  (`hem 20 mm`, `neck 7 mm`, `cf 0 mm` for a fold, `seam 10 mm`), so one panel can carry
  four different allowances and none of them can drift from the seam line;
* **notches**: cut normal to the seam at matched arc-length fractions, and placed by
  intersecting that normal with the *actual* cut polygon — a notch that does not start on
  the cut line is invisible to the cutter;
* **grainline**: the longest chord through the cut shape, trimmed at both ends and
  clipped so it stays inside a concave panel;
* **checks** (`cut_report.json`): cut polygon validity, holes, stitch containment, and
  the allowance measured on the geometry (stitch line → cut line) rather than read back
  from the parameter that produced it. A mitre folding through a 4 mm notch at a 10 mm
  allowance is reported as `FAIL`, not shipped;
* **writers**: AAMA/ASTM DXF R12 in millimetres (one block per piece, layer numbers in
  `pattern/cad/style.py`), a tiled 1:1 PDF with a 100 mm calibration square, an SVG sheet
  and a PNG preview — all from the same derived curves.

---

## Running one stage at a time

```console
$ fitme select "women's a line midi skirt in linen, high waist" --out out/skirt
stage   : 1 · selector   (heuristic / heuristic-brief-parser)
written : out/skirt/spec.json
next    : fitme drafter --spec out/skirt/spec.json --out out/skirt

$ fitme drafter --spec out/skirt/spec.json --out out/skirt
stage   : 2 · drafter
panels  : 3 net pieces, 2 seam pairs
qa      : seam QA PASS: 2 pass / 0 warn / 0 fail of 2 seams, 3/3 panels ok
written : out/skirt/panels.json, out/skirt/stitch_pairs.json

$ fitme cad --panels out/skirt/panels.json --out out/skirt --no-pdf
stage   : 3 · cad
  svg         out/skirt/panels_raw.svg
  dxf         out/skirt/pattern_aama.dxf
  cut         out/skirt/cut_report.json
```

`fitme draft` runs all three in one process and writes `manifest.json`, which records
each stage's duration, its artifacts and a short sha256 fingerprint of each file — so a
job directory can prove what it contains.

The same split is available over HTTP: `POST /api/extract` (1), `POST /api/draft/spec`
(2 + 3, streamed), `GET /api/stages` (the map above), and `fitme-vlm` runs stage 1 as
its own process when the model lives on another machine.

---

## Invariants this refactor is allowed to claim

Each of these is a test in `tests/test_stages.py`, not a comment:

1. `panels.json` stores analytic edges; a full round trip changes no edge length by even
   a bit (`a.edge_length(tag) == b.edge_length(tag)`) and the worst seam error is
   identical before and after.
2. Stage 2 runs with no model, no network and no GPU, and writes no cut file.
3. Stage 3 runs from `panels.json` alone, on a job drafted earlier, and reproduces the
   same DXF polylines vertex for vertex.
4. The drafter computes no cut geometry: `panel.cut_boundary()` is a delegation to
   `pattern.cad.allowances.cut_boundary(panel)` and returns the identical list.
5. The CAD check can fail: a V-notch 4 mm deep under a 10 mm allowance is reported
   `FAIL` with a 4 mm allowance error.
6. Every notch starts on the cut line (measured with shapely, `< 0.05 mm`).
7. The manifest lists all three stages, their artifacts and fingerprints.
