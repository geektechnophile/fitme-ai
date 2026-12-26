# Dress accuracy: current diagnostics and limits

The first benchmark garment is a dress. These checks are a starting point, not a
claim of CLO 3D/Marvelous Designer equivalence or a substitute for a qualified
patternmaker, physical samples, and measured fabric parameters.

## 2D marker

Newly generated markers retain their original millimetre coordinates and include
a 100 × 100 mm calibration square. Browser previews are scaled to fit. Download
the original SVG and print at 100%, then measure the square. `audit_shared_edges`
compares 2D lengths on panel boundaries that already share simulation vertex
IDs; its per-pair total is a sum of absolute segment differences. It does not
identify every seam, infer intentional ease, validate construction, add seam or
hem allowances, or establish that a pattern can be sewn. Review flagged seams
and construction manually. Existing SVG files must be rebuilt to include these
changes.

## Walk quality

At sampled checkpoints, the walk bake measures both the raw simulation and the
cleaned mesh actually saved for rendering; the worse values feed the existing
explosion/overstretch guard. This prevents some cleanup-induced artifacts from
being reported as clean, but it does not guarantee a tear-free or collision-free
walk, and intermediate frames are not exhaustively measured. Validate a failed
job against its log and rendered frames before tuning collision, stiffness or ease.

## Remaining validation

No new external animation has been added. An Alembic cache can contain baked
cloth without the avatar rig or simulation settings, so it cannot automatically
supply a reusable walk for new bodies. Any candidate needs clear redistribution
and intended-use rights, its sampling rate and units checked, and a comparison
against the user's dress on the target Blender runtime.

Photorealistic fabric requires material-specific measured optical/physical inputs
and controlled render comparisons. A static exported GLB viewer cannot provide
CLO-style cloth pinching without an interactive cloth solver; a visual mesh warp
would not be an equivalent replacement. Neither capability has been claimed as
complete by these diagnostics.
