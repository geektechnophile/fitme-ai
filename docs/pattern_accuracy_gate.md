# Gate 1: dress pattern and construction accuracy

Status: **not passed**. The existing garment builder produces flattened simulation
panels, not a validated, editable patternmaking model. The experimental
`fitme.garment.pattern2d` module is a separate, straight-edge-only foundation; it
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

1. Select one precisely specified dress, measured body and documented ease; obtain
   an independently drafted reference and, if possible, the same pattern exported
   from *both* vendor tools with version, units, settings and redistribution rights.
   A pair of outputs made from different drafting recipes is not a fair comparison.
2. Editable named pieces, lines/curves and explicit paired sewing segments; preserve
   IDs and sewing direction through editing and save/load. Warn on missing pairs,
   invalid loops, intersections, and ambiguous construction. Support deliberate
   ease rather than forcing every pair to equal length.
3. For that fixed reference, propose: individual zero-ease seam length residual
   ≤1 mm; finished landmark measurements within ±2 mm; true-scale exported
   calibration square within ±0.5 mm when measured digitally. Compare to agreed
   reference stitch lines, not cut lines or a body measurement without ease.
   Intentional ease uses its explicitly specified target. These numbers are not
   derived from CLO or Marvelous Designer and require patternmaker review.
4. Compare corresponding curves and landmarks after rigid alignment, without
   scaling or reshaping. Record max and percentile deviations and the measurement
   process. Thresholds must be agreed after reference accuracy is known; do not
   certify based only on a screenshot or seam lengths.
5. Independently review piece shape, seam orientation, grain, notches, darts,
   closures, seam and hem allowances, and perform an appropriate sample/toile
   check. Compare results in both products using the same underlying pattern and
   inputs. Record failures and vendor versions; no parity claim until performed.

## Current increment

`pattern2d` adds explicit straight-edged panels, named seam references, whole-seam
length checks, declared ease and a vertex edit that preserves connectivity. Its
unit tests use synthetic rectangles only. It does **not** support curved edges,
seam subsegments, darts, allowance generation, import/export, persistence,
garment UI integration, real reference comparison or sewing/fit validation.
The sewing direction flag is stored but not validated. It cannot yet be used to
claim point 1 is finished or to move on to point 2.

## Current dress diagnostic baseline

For catalogue `young-adults-female-wrap-shift-bodycon-maxi-dress`, `Wrap` variant,
using the project's young-adult female M mannequin, the existing shared-topology
SVG audit reported 4 panels, 5 panel pairs and 5 pairs above its existing 3 mm
sum-of-absolute-edge-differences diagnostic; 0 edges were ambiguous. This is a
mesh-flattening warning, **not** an explicit sewn-seam length comparison: it merges
all shared segments for a panel pair and does not subtract intended ease. It
cannot by itself quantify dress fit or compare against either product.
