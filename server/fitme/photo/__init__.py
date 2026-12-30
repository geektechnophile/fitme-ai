"""Output 4 (Sprint 8): an outfit photo in, a reusable 3D garment asset out.

The mobile app sends a front photo of a garment (an optional back photo too) and this
package turns it into the same outfit asset the catalogue builds produce: settled on the
neutral mannequin, checked, textured from the photo itself, exported as `outfit.glb`, and
registered in the gallery where fitting can pick it up.

The pieces: `qc` (is the photo good enough, task 6.1), `classify` (what garment is it —
the pattern synthesis of task 6.2 on our own pattern engine, open decision A),
`texture` (project the photo onto the panels, task 6.3), `validate` (manifold geometry,
task 6.4) and `pipeline` (build, register, free the memory — task 6.5).
"""

SCHEMA = "1.0"

MIN_SIDE = 512  # pixels; below this the photo cannot show the garment clearly
