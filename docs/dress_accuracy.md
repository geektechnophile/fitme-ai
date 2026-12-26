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

## Walk simulation setup

The generated walk pipeline creates a fresh metric Blender scene, a separate
armature-deformed body collider, and separate cloth meshes. In walk bakes it now
keeps skinning and cloth pins only on named shoulder, collar or waistband loops;
missing anchors fail explicitly. Self-collision is enabled and the default walk
quality is 10 cloth steps / 6 collision steps. A 36-frame hold of the *existing
starting pose* precedes the motion ramp; this is not a Mixamo A-pose. A fresh
scene is evaluated sequentially from its first frame; output cache files are
rewritten for each attempt. The baked report contains setup details and estimated
raw-mesh body penetration counts at the first recorded frame and gait-cycle
checkpoints. The estimate excludes squeezed vertices and does not detect every
possible intersection. Incomplete bakes may not reach those checkpoints.

This is the application's generated procedural walk, not an importer or repair
utility for arbitrary Mixamo `.blend` scenes. It cannot verify or fix modifiers,
scales, pins, actions or stale caches in an external Blender file. These settings
and their impact on drape and runtime need an actual Blender bake and visual
inspection; they do not establish realistic drape or collision-free results.
