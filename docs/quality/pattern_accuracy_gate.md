# Gate 1: dress pattern and construction accuracy

The governing product requirement and sequential acceptance criteria are in
[`autonomous_garment_quality_plan.md`](autonomous_garment_quality_plan.md).
FitMe must build its own garments; vendor projects and exports are optional
comparisons, not prerequisites or runtime dependencies.

Status: **not passed**. The existing garment builder produces flattened simulation
panels, not a validated, editable patternmaking model. The experimental
`fitme.garment.pattern2d` module is a separate experimental foundation; it
does not change dress generation or the UI and does not demonstrate parity.

## Public product references

- CLO's Check Sewing Length highlights differences at a **default 5 mm**. That is
  a tool warning setting, not an accuracy guarantee or universal manufacturing
  tolerance: https://support.clo3d.com/hc/en-us/articles/115000495467--2D-Tool-Check-Sewing-Length
- Marvelous Designer documents explicit segment sewing, direction and length
  comparisons; its interactive sewing tool indicates a difference over 1 inch in
  red. This is a UI alert threshold, not a standard for a finished pattern:
  https://support.marvelousdesigner.com/hc/en-us/articles/47358199517209-Segment-Sewing-2D
- Marvelous Designer also documents matching 2D pattern measurements:
  https://support.marvelousdesigner.com/hc/en-us/articles/47358409839001-Match-2D-Pattern-Measurements

Neither source establishes a universal tolerance, drafting formula, fit guarantee,
or interchangeable default settings. The following are **proposed project gates**
for review and refinement against actual references, not vendor claims:

1. Select one precisely specified dress, measured body and documented ease; use
   independently sourced drafting and construction references for validation.
   Comparisons against vendor tools are optional when available, not a dependency.
   Outputs made from different drafting recipes are not a fair parity comparison.
2. Editable named pieces, lines/curves and explicit paired sewing segments; preserve
   IDs and sewing direction through editing and save/load. Warn on missing pairs,
   invalid loops, intersections, and ambiguous construction. Support deliberate
   ease rather than forcing every pair to equal length.
3. For that fixed reference, propose: individual zero-ease seam length residual
   ≤1 mm; finished landmark measurements within ±2 mm; true-scale exported
   calibration square within ±0.5 mm when measured digitally. Compare to agreed
   reference stitch lines, not cut lines or a body measurement without ease.
   Intentional ease uses its explicitly specified target. These numbers are not
   derived from CLO or Marvelous Designer and remain provisional.
4. Compare corresponding curves and landmarks after rigid alignment, without
   scaling or reshaping. Record max and percentile deviations and the measurement
   process. Thresholds must be agreed after reference accuracy is known; do not
   certify based only on a screenshot or seam lengths.
5. The agent owns the validation work: check piece shape, seam orientation, grain,
   notches, darts, closures and allowances against suitable references and automate
   checks wherever possible. A physical toile and comparisons in both commercial
   products require access to those resources; do not claim they were performed or
   claim vendor parity without evidence.

## Current increment

`pattern2d` now supports straight and cubic Bézier stitch-line edges, named seam
references, whole-seam length checks with declared ease, connected vertex and
Bézier-control edits, explicit seam add/replace/remove operations, and validated
experimental JSON save/load (millimetres). Cubic length uses
adaptive numerical integration; an analytic parabola is part of the tests.
Topology checks approximate curves with short straight segments and are **not**
a proof that curves do not intersect. An adapter extracts the current flat mesh
panel outlines into editable polygonal edges; it deliberately infers no seams,
rejects disconnected outlines and holes, and cannot recover original curves.

Run `python -m fitme.garment.pattern2d cloth.npz pattern.json` for an existing
`Cloth.save` NPZ. The resulting file is experimental, not a manufacturing pattern;
it is not yet connected to the UI or simulated output. An actual catalogue Wrap
dress was tested for extraction and JSON round-trip, not for reference accuracy.

It still lacks seam subsegments, darts, allowance generation, production
interchange, a garment UI, real reference comparisons and sewing/fit validation.
Direction is checked for continuity of adjacent references on the same panel, but
correct sewing orientation between panels still requires review. It cannot yet
be used to claim point 1 is finished or to move on to point 2.

## Current dress diagnostic baseline

For catalogue `young-adults-female-wrap-shift-bodycon-maxi-dress`, `Wrap` variant,
using the project's young-adult female M mannequin, the existing shared-topology
SVG audit reported 4 panels, 5 panel pairs and 5 pairs above its existing 3 mm
sum-of-absolute-edge-differences diagnostic; 0 edges were ambiguous. This is a
mesh-flattening warning, **not** an explicit sewn-seam length comparison: it merges
all shared segments for a panel pair and does not subtract intended ease. It
cannot by itself quantify dress fit or compare against either product.

## Independent dress-reference experiment

FreeSewing Sophie 4.10.2 is a measurement-driven slip dress, not the existing
Wrap dress. Its MIT-licensed implementation provides an independent geometry
reference, not proof of physical fit. See https://freesewing.eu/designs/sophie/
and the license in `tools/pattern-reference/FREESewing-LICENSE`. The fixture
contains only the two cut-on-fold skirt panels, using FreeSewing's synthetic
`cisFemaleAdult38` measurements and default options; it omits the cups, straps,
notches, grain and allowances. It is not a complete garment.

Reproduce with Node 20+: `cd tools/pattern-reference && npm ci && npm run generate`.
The extra direct config and transform dependencies compensate for omissions in
the published packages. The Python test imports the fixture into the experimental
model, checks curves against FreeSewing's path lengths, pairs the shared side
segments, round-trips JSON, and detects a deliberate edit. This tests representation
and measurement, not our dress drafting. Sophie is a different style and its
measurements are not mapped to our mannequin, so comparing its outlines to the
existing Wrap dress would be misleading. The existing generator is unchanged and
point 1 remains open.

## Connected-boundary diagnostics on the Wrap benchmark

The drawing now splits shared-topology observations into connected components
instead of presenting only totals per panel pair. It reports net length difference
and sum of absolute segment differences separately; discrepancies in disjoint
boundaries can otherwise cancel. Branching or closed topology is labelled, not
silently treated as a single ordered sewing seam. These observations still cannot
establish seam identity, sewing direction, intentional ease or fit.

On the young-adult female M Wrap benchmark, front/back has four distinct open
boundaries. Two are approximately -30.9 mm each; the other two are +7.9 mm and
+9.8 mm. There are four additional front/back-to-sleeve observations, all beyond
3 mm net difference, for eight observations overall. This confirms the current
mesh-derived draft fails even this preliminary diagnostic; it does **not** prove
how much correction should be applied to the real sewing construction. Changing
flattening without respecting 3D rest geometry risks making the drawing and
simulation disagree, so no cosmetic flattening change has been substituted for a
correct pattern-to-mesh workflow. New pattern SVGs include these diagnostics;
existing cached SVGs are unchanged until their garment is rebuilt.

## User-supplied CLO3D and Marvelous Designer references

User-provided attribution: `uploads/dress2.fbx`, `dress3.fbx` and `dress4.fbx`
are CLO3D exports; `dress1.zprj` is a Marvelous Designer project. Different file
names do not establish that the same garment, body, size, pose or export settings
were used, so they are not treated as a like-for-like accuracy benchmark.

A local inspection using the optional `ufbx` reader found:

| FBX | Meshes | Vertices | Faces | UV sets | World bounding-box extents in metres (X, Y, Z) |
| --- | ---: | ---: | ---: | ---: | --- |
| dress2 | 1 | 160,104 | 157,321 | 1 | 0.632, 1.129, 0.627 |
| dress3 | 1 | 200,443 | 198,989 | 1 | 0.847, 1.481, 0.384 |
| dress4 | 1 | 187,896 | 180,800 | 1 | 106.034, 95.700, 39.877 |

All three scenes report centimetre units, contain no skin/blend deformers and
have no animation stacks. These observations concern the exported scene, not what
may have existed in the source application. For dress4 the FBX also declares a
roughly 100x node scale; applying it together with the declared unit yields an
implausibly large result. Its intended scale is **not known**; do not silently
correct it or use it for dimensional comparison. UV coordinates alone are not
verified stitch lines, seam pairings or body measurements. No comparable 2D
pattern or sewing construction has been established from these FBXs.

The ZPRJ is a ZIP container holding a garment package and avatar file; the
readable environment XML is not a pattern export. The project has not been opened
in Marvelous Designer and its proprietary garment data has not been decoded.
Consequently neither a 2D piece comparison nor CLO/MD parity has been demonstrated.
An application-exported 2D pattern with known units, associated measurements,
and sewing relationships would be needed to compare construction accurately.

For a repeatable **local-only** geometry audit, in a developer environment install
`ufbx==0.0.13`, then run `python tools/pattern-reference/inspect_fbx.py
uploads/dress2.fbx uploads/dress3.fbx uploads/dress4.fbx`. It applies the FBX
geometry transform and declared unit, flags extreme scales and reports UV bounds;
it does not upload files or claim pattern/fit verification. It is not a runtime
dependency or part of the fitting pipeline.

The ten additional user-supplied CLO3D project containers were inventoried in
[`clo3d_project_inventory.md`](../references/clo3d_project_inventory.md). Their names suggest a
range of garment examples, including one knitted midi dress, but the actual 2D
construction has not been decoded or compared and none supplies a separate DXF
pattern in its outer or nested garment/avatar archive.
