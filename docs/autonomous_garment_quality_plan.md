# Autonomous garment creation: five quality gates

## Product requirement

FitMe is an autonomous, agentic garment-creation and virtual-fitting system.
Given a garment design, body measurements or an avatar, and relevant constraints,
it should plan, draft, sew, fit, simulate, validate and deliver its **own**
garment. The agent owns the work and its checks; users may review results but
should not have to operate a third-party design tool to make the system work.

CLO3D and Marvelous Designer are **quality and workflow benchmarks**, not
engines, required file formats, or runtime dependencies. User-provided vendor
projects are optional references. Inability to read `.pac` or `.zprj` is not a
reason to stop developing FitMe's own pipeline. Vendor parity must be supported
by controlled, like-for-like evidence; a claimed tolerance is not a vendor
specification unless the vendor actually states it.

## Work in order

The first benchmark is a complete dress. The user has requested development and
testing of all five points in one effort, without further questions. Work across
the pipeline as needed, while validating the gates in dependency order and
never claiming a downstream gate has passed without its prerequisites. Research,
implementation, automated validation and comparison are the agent's responsibility. A test passing proves only what
the test actually measures; unavailable physical or visual comparisons must be
reported, not silently treated as passing. The gates are acceptance criteria,
not claims that these capabilities already exist.

### 1. Pattern and construction accuracy — OPEN

- Agent interprets a specified dress design, measurement set and fit/ease into
  named, editable 2D pieces with real units, curves, landmarks and construction
  metadata. Record assumptions and report missing inputs rather than inventing
  reference facts. Dimensions must respond to the corresponding measurements.
- Define explicit sewing relationships, direction and intentional ease, including
  darts where needed; validate closed outlines, seam completeness, orientation,
  measurements, grain and any construction details relevant to the benchmark.
- The same pattern and seams must **drive cloth meshing and assembly**: edits
  change the generated garment. Saved, reloaded, displayed and simulated data
  must agree. A drawing derived from an unrelated mesh is not sufficient.
- Test independently on a clearly specified body and dress, including more than
  one measurement set, negative cases, edit-to-mesh effects and reference
  comparisons. Initial proposed targets: zero-ease seam residual ≤1 mm,
  designated finished landmarks ±2 mm and a 100 mm digital export calibration
  square ±0.5 mm. Explicit ease is subtracted before seam checking. These are
  provisional project targets, not vendor-certified thresholds; curve and fit
  tolerances need a documented reference and method.
- **Current reality:** experimental pattern geometry, reference import and 2D
  stitch-point sampling exist. They do not drive the current fitting simulator;
  the Wrap dress diagnostics show unresolved discrepancies. The gate is not
  passed. See `pattern_accuracy_gate.md` for detailed evidence.

### 2. Fit and interaction — NOT STARTED AS A VALIDATED GATE

- Automatically fit the constructed dress to the selected avatar and size,
  handle body differences and intended wearing ease, and expose understandable
  diagnostics and editable adjustments. Preserve the single selected outfit per
  fitting job and existing avatar selection workflow.
- Quantify fit at agreed landmarks and detect intersections, excess tension or
  insufficient clearance with stated methods and limits. Check representative
  poses and measurement changes; validate that edits actually update the fitting.
- Compare like-for-like body, garment, pose and material settings against suitable
  references. Numerical fit metrics are proxies, not proof of wearer comfort.

### 3. Drape and walk stability — NOT STARTED AS A VALIDATED GATE

- Simulate the constructed and fitted dress during settling and a selected walk;
  preserve seams and respond consistently to body motion. Existing procedural
  walk styles must not be presented as imported or replicated vendor animations.
- Measure failure rates, body/cloth penetration, seam integrity, stretch and
  temporal stability across the full evaluated sequence and multiple runs;
  publish precise metrics, sampling and limitations. Check output videos as well
  as simulation data. Select test motions and thresholds before comparison.
- Compare matching garment/body/material/motion setups where available; do not
  equate an unrelated baked reference with ground truth.

### 4. Fabric appearance — NOT STARTED AS A VALIDATED GATE

- Apply identifiable, editable fabric properties and render the fitted garment
  under controlled lighting, with coherent scale, color, texture, grain and
  surface response. Separate physical drape parameters from visual parameters.
- Test material/texture assignments, units, persistence and reproducible renders;
  compare calibrated like-for-like images and measured material inputs where
  available. State color-management and lighting conditions; screenshots alone
  cannot establish physical fabric accuracy.

### 5. Production output — NOT STARTED AS A VALIDATED GATE

- Produce consistent deliverables appropriate to the chosen garment: true-scale
  patterns and construction/seam information, fit/validation report, and the
  requested 3D or video assets. Include units, size, version, provenance and
  limitations; distinguish sewing lines, cutting lines and seam allowances.
- Validate exported geometry, scale, completeness, file integrity and round-trip
  behavior in supported tools. Manufacturing readiness requires independently
  verified construction, allowances and, where applicable, physical sampling;
  do not label a simulated or unverified result production-ready.

## Agent workflow and evidence

For each gate, the agent should draft a testable plan; implement the smallest
end-to-end change; run positive, negative and regression tests; compare against
suitable independent evidence; and record results and unresolved limitations.
When a check fails, diagnose and revise rather than moving the goalposts. Keep
third-party licenses and sample provenance with any redistributed fixtures. Do
not require vendor software, user-supplied exports or a human-in-the-loop as the
normal path. If a specific external comparison cannot be run, state that gap.

## Latest implementation increment

`fitme.garment.pattern_mesh` converts simple 2D stitch-line panels and an
explicit stitch plan to triangulated panel boundaries and indexed loose sewing
edges. Edits to panel geometry and sewing direction change this topology; seam
lengths inconsistent with declared ease are rejected. Tests cover rectangles,
a deliberate geometry edit, seam reversal, and the six-panel public reference
using **synthetic test-only** ease assumptions (not verified construction).

This is a prototype: it creates no interior refinement or 3D placement and is
not connected to the fitting simulator, avatar, UI, rendered walk or production
export. Its polygon triangulation and sampled curves are not manufacturing
accuracy validation. The public reference's actual seam direction/ease remain
unverified. No completed end-to-end dress or CLO-equivalent result is claimed;
all five gates remain open.

An additional experimental mesh increment adds conforming internal-edge
refinement (preserving existing boundary sewing vertices) and explicit rigid 3D
panel placement. Tests verify seam preservation, area, edge lengths, topology
and rigid distance preservation on small synthetic panels. This is not yet
body-aware placement or a simulated fit. A trial on the public six-panel dress
with *unverified test-only* seam-ease assumptions hit the refinement safety
limit; the mesh strategy needs further work before it can be used on that dress.
No fitting or walk path uses it yet.

The refinement failure recorded above was reproduced and addressed for the
six-panel public test fixture by flipping eligible internal diagonals before
refinement. A regression test now triangulates and refines that dress, checks
that all boundary and sewing-edge indices remain intact, checks manifold edge
counts and compares panel areas. The reference still uses synthetic assumed ease
and unverified directions; this does **not** validate its real construction or
fit. On the test fixture with 30 mm boundary spacing and a 40 mm interior target,
the result had 9,037 vertices, 17,530 triangles and 190 sewing edges.

Per the user's instruction, Blender testing is not required for this effort.
Other tests remain necessary and do not by themselves demonstrate fitting, walk,
fabric appearance or production readiness. The prototype is not yet wired into
the fitting application.

## Pattern-to-cloth adapter increment

`pattern_mesh.to_cloth` now converts a manually placed, explicitly sewn pattern
mesh into the existing quad-based `Cloth` representation, retaining the pattern
coordinates and loose sewing-edge indices. Cloth NPZ persistence includes these
indices and can read legacy files without them. The cloth solver adapter is
prepared to register validated loose edges as sewing springs. Tests cover mesh
to cloth conversion, flat outlines, serialization compatibility and existing
surface refinement; the frontend build and targeted non-Blender tests pass.

This is **not yet end-to-end fitting integration**: normal catalogue jobs still
use the existing generator, placements are explicit rather than body-driven, and
no agent-generated dress uses this adapter in the application. Solver execution,
collision behavior, cloth fit, fabric appearance, walking and production output
have not been verified for this new path. The old path has not been removed, since
the replacement is not yet functional or validated. The sewing-spring adapter
was not run in Blender in accordance with the instruction to omit Blender testing.
