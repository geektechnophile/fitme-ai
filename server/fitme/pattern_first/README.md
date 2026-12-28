# Pattern-first foundation (experimental)

This directory is **not connected to the live fitting pipeline or Stage 2 exports**.
The existing mesh visualization is not a cutting pattern. The schema describes
explicit pieces and seam references in millimetres. `validate` checks the JSON
shape, closed boundaries, sampled self-intersections, seam chains and numerical
arc lengths, but does not prove physical fit, seam construction or manufacturing
readiness. Passing data must remain **DRAFT — PENDING PHYSICAL SAMPLE FIT**.

`adapter.to_pattern2d` bridges graph-passing documents to the existing
experimental PatternMesh infrastructure. It is not connected to Blender placement,
material mapping, sizing or garment simulation. It does not preserve all metadata
in the experimental Pattern2D object; retain the original JSON.

The registry deliberately has no block implementations. Top, shirt, bottom,
skirt, dress, outerwear and draped blocks must fail closed until their geometry,
seam construction and dependencies are genuinely implemented and verified.
The experimental SVG and DXF exporters offset sampled seamline polygons for cut lines;
these are approximations, not factory patterns. They use supplied grainlines and notch
positions; no fold geometry or absent details are invented. POM/grading calculation,
all archetype builders, remaining exporters, and live job integration are not implemented.
