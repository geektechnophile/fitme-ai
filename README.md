# fitme-ai — accurate 2D garment pattern drafting

A file-driven garment pattern engine whose **cut shapes are correct by construction**.
Draft a spec, get sewing panels whose seam lengths match to machine precision, plus an
AAMA DXF (R12), a tiled 1:1 PDF, a measurement chart and a QA report.

This repository is the answer to "the requirement document is fine, but the patterns it
implies will be wrong". Everything below is the fix, and the fix is measurably true:
**100/100 catalog garments draft and pass seam QA with a worst-case seam error of
0.000000 mm.**

```console
$ python -m venv .venv && . .venv/bin/activate
$ pip install -e '.[dev]'
$ fitme check                      # draft all 100 garments, run QA
100/100 garments drafted and passed seam QA (worst seam error 0.000000 mm) in 7.4s

$ fitme draft --item f-021 --out out/dress     # full artifact set for one garment
$ python scripts/contact_sheet.py --items f-021,m-010,f-045 --out sheet.png

$ pip install -e '.[ui]' && fitme serve     # studio at http://localhost:8000
$ fitme assets --out assets                  # avatars.json, garments.json, 100 thumbnails

$ fitme select "a relaxed crew neck tee in cotton jersey" --out out/tee   # stage 1
$ fitme drafter --spec out/tee/spec.json --out out/tee                    # stage 2
$ fitme cad --panels out/tee/panels.json --out out/tee                    # stage 3

$ scripts/setup_local_model.sh               # optional: local model (ollama + qwen2.5vl)
$ fitme brief "a relaxed crew neck tee in cotton jersey, short sleeves" \
      --out out/tee --draft                  # sentence -> pattern, no cloud
```

---

## 1. What was actually blocking accurate patterns

| # | Bottleneck in the original plan | What this repo does instead |
|---|---|---|
| 1 | "100 garments from GarmentCode" — its design space holds ~6 base blocks, not 100 garments | Own block engine: bodice, sleeve, skirt, trouser + bands. 100 catalog entries are *real parameterisations* of those blocks, each drafted and QA'd |
| 2 | `spec.json` with 8 fields cannot be drafted from | The 8 selector fields are kept verbatim (a VLM can fill them) and a typed `design` block carries the parameters the blocks need |
| 3 | `stitch_pairs.json` does not exist upstream; seam pairing was to be discovered after the fact | The seam contract is declared up front (`SeamPair`), and every pair is matched **by construction** |
| 4 | 2 mm seam QA corrupted by SVG curve flattening | Seam lengths are integrated analytically (Gauss-Legendre) *and* re-measured on the flattened export; the report shows the gap (measured: ≤ 0.004 mm) |
| 5 | AAMA DXF conventions (sew line vs cut line, R12 limits) undocumented | Both lines are exported on documented layers; R12-safe entities only; a round-trip test re-reads the file and re-measures every piece |
| 6b | Nothing in the plan says what a block is *shaped* like, and a triangle passes seam QA | `tests/test_proportions.py` asserts shoulder breadth, armscye depth, seat line, rise, crotch extension, knee, hem width and square hem corners on all 100 drafts |
| 6 | 1:1 PDF tiling is hand-waved | Exact mm→pt transform, A4 tiles with 6 mm overlap, a 100 mm calibration square **on every page**, verified by parsing the PDF content stream |
| 7 | Notches/grainlines are conventions nobody defined | Notches are placed at 50 % of *arc length* on both sides of every paired seam, so they meet when the seam closes |

## 2. The three ideas that make it exact

**(a) Two representations of every edge.** Analytic (`Line`, `Cubic`) for measuring,
flattened polylines for exporting. Seam QA measures the analytic edge; the exporter
flattens at a declared tolerance. A curve artefact can never be mistaken for a seam
error — `qa_report.json` reports `flat_gap_mm` next to every seam so you can see it.

**(b) Arc length by quadrature, not by sampling.**

```python
Cubic(...).length()   # composite Gauss-Legendre, 16 nodes per sub-interval
```
A 300 mm cubic integrates to ~1e-12 mm. That precision is what allows the second idea:

**(c) Solve, never patch.** Where two seam sides are genuinely different curves, one
scalar parameter is bisected until the analytic arc length hits the target exactly:

* sleeve cap ↔ armhole — two independent cap bulges are solved so the cap is the
  armhole length plus *designed* ease (`design.cap_ease_mm`);
* trouser back inseam ↔ front inseam — the crotch extension is solved;
* trouser back crotch — matches its own mirror by symmetry, so nothing is computed.

Where the two sides share geometry (shoulder, side seam, hem, waist, waistband), they
are given **identical coordinates**, so equality is structural, not numerical. There is
no "scale the panel to fit" step anywhere: that is what silently distorts cut shapes.

## 3. Three components, three contracts

The pipeline is the requirement document's three jobs, and each crossing is a file with
a schema — not a function call that quietly depends on the stage before it.

```
brief / photo ──► 1 · selector ──spec.json──► 2 · drafter ──panels.json──► 3 · cad ──► DXF/PDF
                  pattern.selector            pattern.drafter             pattern.cad
```

| # | component | its one job | what breaks if you skip it | artifact |
|---|---|---|---|---|
| 1 | **selector** — Qwen2.5-VL, or the offline parser | text/photo → selectors + typed `design` block | every parameter typed by hand | `spec.json` |
| 2 | **drafter** — analytic blocks | spec + body → matched **net** panels + the seam contract | no panels, and no proof the paired seam lengths agree | `panels.json`, `stitch_pairs.json` |
| 3 | **cad** — `ezdxf` + `shapely` | allowances, notches, grainlines → AAMA DXF, 1:1 PDF | a cutter gets raw outlines it cannot safely cut | `.dxf`, `.pdf`, `.svg`, `cut_report.json` |

Each stage runs alone, which is the whole point of the split:

```console
$ fitme select  "women's a line midi skirt in linen" --out out/skirt   # 1
$ fitme drafter --spec out/skirt/spec.json --out out/skirt             # 2
$ fitme cad     --panels out/skirt/panels.json --out out/skirt         # 3
$ fitme draft   --item f-021 --out out/dress                           # all three
$ fitme stages                                                          # the map above
```

The drafter emits **net** geometry and computes no allowance; the CAD stage owns the cut
line, the notches and the grainline and verifies them (`cut_report.json`). That is
enforced, not just documented: `panel.cut_boundary()` delegates to
`pattern.cad.allowances`, a round trip through `panels.json` changes no edge length at
all, and `fitme cad` on a job drafted yesterday reproduces the same DXF polylines vertex
for vertex. Full detail, including why the drafter is native rather than GarmentCode or
Seamly2D, is in [`docs/architecture.md`](docs/architecture.md).


## 4. The blocks are shaped like clothes, not like triangles

A seam can match perfectly and still be wrong: two equal triangles pass every seam
check ever written. So the block geometry is pinned to drafting conventions and then
*tested* as ranges over all 100 garments (`tests/test_proportions.py`, 800 assertions).

| landmark | was | now | why it mattered |
|---|---|---|---|
| shoulder tip | `neck_w + 0.55·sh_len` → **258 mm** on a 225 mm shoulder | lands **on** the body's shoulder breadth (225 mm) | the garment was 7 cm too wide across the shoulders and the armhole was squeezed into a sliver |
| armscye depth | `0.23·bust + 5` → **235 mm** | `0.42·nape_waist` → **175 mm** | the underarm sat at the waist: every tee had a dropped, gaping armhole |
| hip (seat) line | `0.13·height` → **227 mm**, i.e. at the crotch | `0.10·height` → **175 mm** | skirts flared from the crotch instead of the hip |
| bicep / thigh girth | **385 / 315 mm** | **330 / 560 mm** | thigh was 30 cm on a 100 cm hip - legs drafted as narrow cones |
| body crotch depth | `0.27·hip − 10` → 260 mm | same, but validated as the CF edge | the solver could drift it |
| sleeve cap | solved with one bulge, wide and flat | height solved first (`h ≈ 0.85·w`), width opened to fit the armhole | caps looked like trapezoids and the sleeve flared past the shoulder |
| trouser leg | one diagonal from crotch to hem | CF → crotch hook → knee → hem, leg centred on its own axis | legs were triangular; the outseam splayed outward below the seat |
| back crotch extension | *solved* (came out **smaller** than the front) | fixed at `0.078·hip`, and the crotch *drop* is solved instead | an anatomically backwards seat seam, and a hook so tight the 10 mm allowance folded through itself |
| side seam / outseam | free to meet the hem at any angle | **arrives vertical**, so the hem corner is 90° | oblique corners produced 40 mm mitre spikes |
| notches | mid-*parameter* of the first curve of a seam | mid-**arc length of the whole seam** | notches on a two-curve inseam did not meet when the seam closed |

Cut-shape consequences, all now asserted per garment: the cut polygon is valid (no
self-intersection), it contains its stitch line, every cut vertex sits within a sane
multiple of its allowance, no hem corner is oblique, and grainlines are vertical.

## 5. Cut lines are derived, never drawn twice

The cut line is a mitred offset of the stitch boundary with a **per-edge allowance**, so
one panel can carry 10 mm seams, 30 mm hems, a 6 mm neckline and a 0 mm fold edge:

```
stitch ─┐ ┌─ 10 mm seam allowance ─┐
        └─┘                          (mitred at the corner, clamped on outward spikes)
```

Details that cost real bugs to get right, all covered by tests:

* the mitre is **clamped only on outward spikes** — clamping a reflex corner drags the
  cutting line inside the stitch line and shaves the piece (`test_reflex_corner_...`);
* where the allowance changes between adjacent edges, the corner is the intersection of
  the two offset lines, which is what a cutter expects at a seam/hem junction;
* every panel is asserted to be a valid polygon, hole-free and to **contain** its own
  stitch line, with the allowance width re-measured from the geometry (max error
  0.008 mm across all 100 garments).

## 6. Artifacts per job

```
out/<job>/
  spec.json                 validated spec (selector fields + design block)
  panels_raw.svg            stitched + cut lines, notches, grainlines, labels
  pattern_aama.dxf          AAMA DXF R12, millimetres, one block per piece
  pattern_1to1.pdf          A4 tiles at true scale + 100 mm calibration square
  measurements_chart.json   body, ease, finished dimensions, per-panel edges
  measurements_chart.csv    the same, flat
  stitch_pairs.json         every seam pair, its two lengths, ease and verdict
  qa_report.json            seam + panel verdicts, tolerances, warnings
  preview.png               raster of the sheet
```

DXF layers (change them in one place — `pattern/exporters.py:LAYERS`):

| layer | content |
|---|---|
| `1` | stitch / sew line (the piece perimeter) |
| `11` | cut line (allowance applied) |
| `4` | notches |
| `7` | grainline |
| `8` | annotation (ASCII only — R12 has no Unicode) |
| `9` | internal markings (darts, fold lines) |

Vendor AAMA profiles disagree about individual layer numbers, so treat the table as the
integration point rather than a truth claim. Both the sew line *and* the cut line are in
the file so a receiving CAD system never adds a second allowance.

## 7. Blocks and the catalog

| block | panels | matched by |
|---|---|---|
| bodice (front/back) | neck, shoulder, armhole, side, hem/waist | shared coordinates |
| sleeve | cap (two solved halves), underarm, hem | solved to the armhole + designed ease |
| skirt | CF/CB, hem, side, waist | shared coordinates |
| trouser | CF/CB, crotch, inseam, hem, outseam | outseam identical, inseam solved |
| band | neckband / waistband | length = the edge it is sewn to, × counts |

`pattern/catalog.py` holds 50 male + 50 female garments across four silhouettes
(top, dress, skirt, trousers) — tees, shirts, kurtas, polos, sweatshirts, chinos, jeans,
joggers, shorts, dresses, skirts, palazzos and so on. `fitme check` drafts all of them.

Body profiles (`pattern/measure.py`) are EN 13402-aligned S/M/L for both genders with
every derived measure written as a documented proportional rule, so a measured table can
be substituted without touching the blocks.

## 8. Static assets — thumbnails that cannot lie

The requirement document asks for `avatars.json` and `garments.json` with a thumbnail
per garment. Generated assets usually rot, so the thumbnails here are **renders of the
real drafted sheet** (cut line red, stitch line blue, grainline green, notches, labels):

```console
$ fitme assets --out assets
avatars   assets/avatars.json     6 profiles x 9 measurements, mm
garments  assets/garments.json    100 garments: default_spec + fabric_defaults
thumbs    100 PNG, 345 KB          the actual cut shapes, ~4 px/mm
```

Two details that took a second pass: the sheet is rendered *at thumbnail scale* rather
than shrunk afterwards (a hairline cut line averages into the paper otherwise, so the
test asserts red pixels survive), and the palette is fixed to the sheet's own ink
colours so 16-colour quantisation cannot drop the cut line either. The studio serves
them from `GET /thumbs/{id}.png`, so the catalog list shows the shapes you are picking.

## 9. The studio (watch every operation)

`fitme serve` runs one FastAPI process that serves a zero-build vanilla-JS studio and
streams the drafting pipeline over NDJSON, so **every operation is visible while it
happens** — not a spinner, not a log file to tail:

```console
$ fitme serve                 # uvicorn on 0.0.0.0:8000
INFO:  Uvicorn running on http://0.0.0.0:8000
```

Pick an avatar (6 profiles: M/F × S/M/L) and a garment from the searchable catalog, and
the Operations tab fills in live:

```
validate spec            0.02 ms   f-021 A-Line Dress | Female M | ease 8.0 cm
draft blocks            10.42 ms   6 panels, 8 seam pairs, 31 edges
seam + shape QA        140.91 ms   seam QA PASS: 8 pass / 0 warn / 0 fail of 8 seams, 6/6 panels ok
write spec.json          0.30 ms   selector fields + design block
export SVG              52.83 ms   16 KB
export PNG preview     182.87 ms   raster of the sheet
export AAMA DXF        114.54 ms   R12, 6 blocks, mm
export 1:1 PDF        1371.96 ms   28 A4 tiles plus calibration square
measurement chart       13.55 ms   6 panels measured
write QA + seam contract 1.05 ms   8 seams, 6 panels
finalise job             0.37 ms   10 operations in 1889 ms
```

The five tabs:

| tab | what it shows |
|---|---|
| **Pattern** | the SVG sheet inline (stitch lines solid, cut lines dashed, notches, grainlines) + download links for DXF/PDF/SVG |
| **Measurements** | body vs finished, ease column, per-panel edges |
| **Seams** | every pair: panel A/B, tagged edges, both arc lengths, ease, delta, verdict |
| **Operations** | the timeline above, colour-coded by level, plus any browser-side error captured by `window.onerror` |
| **Logs** | the server's structured log ring (API + access lines) and every job's stage records, each with its own copy button |

Buttons that matter: **QA sweep · all 100** drafts the entire catalog server-side and
returns pass/fail plus the worst seam error; **Copy logs** puts the full timeline +
console capture on the clipboard (falls back to `execCommand` inside sandboxed frames,
then to a toast). Job history is read back from `workspace/jobs/` through
`GET /api/jobs`, so a reload never loses a run.

Logs are aggregated the same way the containerised design would do it, minus Docker:
`GET /api/logs/api` (this process' ring buffer), `GET /api/logs/{job_id}` (that job's
stages replayed from `ops.json`) and `GET /api/logs/bundle` (both, zipped as NDJSON +
an `index.json`). That is the requirement document's log-aggregator contract, satisfied
by one process instead of five.

Every job is a directory of plain files (`ops.json`, `manifest.json`) — the studio is a
*view* over the same artifacts the CLI writes, never a second source of truth. Since the
refactor into three components, the job directory is also the contract *between* them:
`spec.json` (1→2), `panels.json` + `stitch_pairs.json` (2→3), and `manifest.json` records
each stage with its artifacts and a short sha256 of every file. The Operations tab now
tags every line with the stage that produced it.

## 10. The AI layer — a local VLM that never invents a curve

The requirement document asks for an image→spec VLM and a text→spec LLM. Both are here,
both run on the machine, neither needs an API key:

```
brief text ─┐
            ├─►  local VLM/LLM  ─►  spec.json  ─►  pydantic  ─►  deterministic engine
photo     ─┘     (Qwen2.5-VL)      8 selectors   validation    blocks, QA, DXF, PDF
```

The model does **classification, not CAD**. It fills the eight selector fields from the
requirement doc plus a typed `design` block; the geometry after that is arithmetic. This
is the only defensible split: a wrong `neckline` is a returned garment, a wrong armscye
is a wasted bolt.

**Three runtimes, one interface** (`pattern/selector/`):

| mode | needs | latency | how |
|---|---|---|---|
| `ollama` | 6 GB RAM / ~4 GB VRAM | 2–20 s | `scripts/setup_local_model.sh` → `qwen2.5vl:3b` (Apache-2.0, 3.2 GB) |
| `llama` | ~3 GB VRAM | 1–6 s | `llama-server --mmproj … --jinja` on `:8081` (Q4_K_M + mmproj) |
| `heuristic` | nothing | 1–5 ms | `pattern/selector/heuristic.py`, a real brief parser |

`FITME_VLM_BACKEND=auto` prefers llama.cpp, then Ollama, then the parser — so the studio,
the CLI and CI work with no checkpoint at all. A model that dies mid-request degrades to
the parser instead of failing the job.

**What keeps a 3B model honest**

* the decoder is constrained to the *same* JSON schema the validator enforces
  (`prompt.json_schema()` is built from `GarmentSpec`), so illegal keys cannot be sampled;
* one repair round feeds the validator's own message back to the model;
* impossible combinations are repaired, not obeyed (a skirt cannot have sleeves —
  `_settle_block`), mismatched gender/avatar is settled (gender wins, size kept);
* an unparseable answer is *merged*: every field the model got right is kept, the rest
  comes from the parser, and `source` records exactly which of `vlm` / `fallback` /
  `heuristic` produced the spec.

```console
$ fitme vlm
backend : heuristic
model   : heuristic-brief-parser
reachable: True offline parser, no model needed

$ fitme brief "women's a line midi skirt in linen, high waist" --out /tmp/skirt
brief   : women's a line midi skirt in linen, high waist
backend : heuristic / heuristic-brief-parser (heuristic)
spec    : ai-e3c116ed Women A Line Midi Skirt
fields  : skirt skirt / crew neck / none sleeve / midi / 4 cm ease / 150 gsm
$ fitme brief "…" --out /tmp/skirt --draft
qa      : seam QA PASS: 2 pass / 0 warn / 0 fail of 2 seams, 3/3 panels ok
```

![six briefs, six drafted garments, all seams at 0.0000 mm](examples/ai_briefs.png)

That image is one command — `scripts/contact_sheet.py --briefs "…; …"` — six sentences in,
six cuttable pattern sets out, each with its own panel names and seam verdict. Nothing was
hand-tuned between the brief and the pieces.

In the studio the same thing is a panel: type a brief, optionally attach a photo, press
**Read brief**. The eight fields come back with provenance chips
(`[heuristic] [qwen2.5vl:3b] [2 attempts · repaired] [1840 ms]`), a dry-run drafts the
silhouette in memory to report panel and seam counts, and **Draft this pattern** streams
the real job exactly like a catalog item. `POST /api/vlm`, `POST /api/extract` and
`POST /api/draft/spec` are the endpoints; `fitme-vlm` (needs the `[ui]` extra) runs the
model as its own gateway when the GPU is on another machine.

Full detail — model table, llama.cpp flags, env vars, gateway API, threat model, and how
to verify the layer without a model — is in [`docs/local-models.md`](docs/local-models.md).

## 11. Tests

```console
$ pytest
734 passed, 252 skipped in 87s
```

986 tests are collected; the 252 skips are shape-driven, not environment-driven — a
skirt has no bodice to assert on, a tee has no trouser rise. Every test that *can* run
on this machine runs.

The suite is aimed at the failure modes that matter:

* arc length vs dense sampling, and flattening convergence;
* miter behaviour on convex, reflex and acute corners;
* seam equality for every silhouette × avatar (`< 1e-6 mm`);
* flattened-vs-analytic agreement (`< 0.05 mm`);
* cut polygon validity, hole-freeness, stitch containment, allowance width;
* DXF round trip re-measures each piece from the file (`± 0.05 mm`), checks R12, layers,
  ASCII labels;
* PDF: A4 page size, tile count, **100 mm calibration square** parsed out of the content
  stream, and the true-scale matrix;
* the whole 100-garment catalog, drafted and QA'd, in one test;
* **800 proportional assertions** over the catalog: shoulder tip on the body shoulder,
  armscye depth, sleeve cap height/width and cap-to-armhole length, rise, crotch drop and
  extension, knee/hem width, square hem corners, valid cut polygons, vertical grainlines;
* the API surface: catalog filters, job round-trip through files only, artifact
  downloads, refused paths, the NDJSON stream's ordering and completeness, and the log
  endpoints (per-source replay, refused job ids, zip bundle contents);
* the static assets: 6 x 9 measurements, 100 garments with the exact selector fields,
  and a thumbnail test that fails if the red cut line has been quantised away;
* the AI layer: a 15-brief parser table whose every row is drafted and QA'd, the repair
  loop and its budget, partial/garbage/dead-backend degradation, and the llama.cpp +
  Ollama wire formats asserted against a real local socket (temperature 0, JSON schema,
  `data:image/jpeg;base64,…` image part) — all without a checkpoint;
* the **component contracts**: a JSON round trip that changes no edge length, stage 2
  running with no model and writing no cut file, stage 3 re-exporting a finished job with
  identical DXF polylines, the drafter delegating (not duplicating) the cut math, a CAD
  check that *can* fail a folded mitre, and notches that provably start on the cut line.

## 12. Limits (read before trusting it)

* **No 3D.** This is a 2D drafting engine. No avatar mesh, no cloth simulation, no GLB.
* **Patterns are geometrically consistent, not fit-tested.** Seam matching proves the
  panels agree with each other; it does not prove the block fits a real body. Before
  production, sew a sample in the target size.
* **Proportional blocks.** Measurements are derived from primary girths by documented
  rules; professional blocks are drafted from measured tables. Swap in your own: the
  landmark formulas live in `pattern/measure.py` and `pattern/blocks.py:landmarks`.
* **Simplified details.** No fly front, no pleats, no pockets, no lapels, no separate
  collars/cuffs; darts are internal markings rather than boundary cuts. A "blazer" is
  therefore not on offer — the catalog names what it actually drafts.
* **R12/AAMA convention** needs confirming against the CAD system that will receive the
  file. Layer numbers are in one table for exactly that reason.
* **The AI layer is not a designer.** It classifies a brief into 8 selectors + a design
  block; it cannot invent a new block, a pocket, or a collar shape. Ambiguous briefs get
  the ordinary retail default, and the studio shows you which fields were guessed.
* **Model quality is model quality.** Qwen2.5-VL-3B reads a clear photo and a plain
  brief well; it will misread a busy mirror selfie. The validator and the parser bound
  the damage, they do not make the model smarter — raise to `qwen2.5vl:7b` if you need
  better reading, and check the provenance chips.
* **No Docker.** One process, one port; the model is a second process only if you choose
  to split it.

## 13. Layout

```
pattern/contracts/    the artifacts that cross a boundary: spec, panels, stitch pairs, cut check
pattern/selector/     COMPONENT 1  brief/photo -> spec: backends, prompt, parser, extractor
pattern/drafter/      COMPONENT 2  spec + body -> net panels; geom, measure, blocks, qa
pattern/cad/          COMPONENT 3  allowances, checks, layout, svg, png, dxf, pdf, chart
pattern/pipeline.py   the three stages, run in order, with a manifest per job
pattern/ops.py        operation timeline (timed, stage-tagged, JSON-serialisable)
pattern/server.py     FastAPI: catalog, avatars, draft, NDJSON stream, jobs, stages, sweep
pattern/web/          the studio: index.html, styles.css, app.js (no build step)
pattern/catalog.py    100 garments
pattern/assets.py     avatars.json + garments.json + real-sheet thumbnails
pattern/cli.py        fitme select | drafter | cad | draft | brief | stages | vlm | check …
scripts/contact_sheet.py   render several garments (or briefs) into one sheet
scripts/setup_local_model.sh  ollama + qwen2.5vl, with a smoke test
docs/architecture.md  the three components, their contracts, and why not GarmentCode
docs/local-models.md  the model layer: runtimes, flags, contract, limits
tests/                986 tests
```

assets/avatars.json   6 profiles, 9 measurements each
assets/garments.json  100 garments with default_spec + fabric_defaults
assets/thumbs/        one PNG per garment, rendered from its own draft

MIT licensed.
