# Public garment references for the dress benchmark

## Candidate: GarmentCode pencil dress

[GarmentCode](https://github.com/maria-korosteleva/GarmentCode), inspected at
commit `3b3c23cff7fb541238da3bfa3dbe8263ab8a97eb`, provides an upstream
`assets/Patterns/dress_pencil_specification.json` example. The repository's root
license is MIT; check the terms of each separately obtained dataset, body model
and dependency before redistributing them.

A local structural inspection of that JSON found six panels and 23 explicit
stitch pairs, including same-panel pairs (darts). The format includes 2D
vertices, straight and quadratic curved edges, panel placement and rotation,
and stitch references by panel and edge index. `units_in_meter: 100` means the
example coordinates are in centimetres. Curvature coordinates are relative;
they must be converted using upstream's definitions, not treated as absolute
control points. This is a more relevant complete-dress construction reference
than the previously inspected sleeve meshes. Its corresponding avatar
measurements, intended ease and independently validated real-world fit have not
been established. The sample is not the existing Wrap design, so a direct
style-to-style accuracy claim would be invalid.

The upstream [running guide](https://github.com/maria-korosteleva/GarmentCode/blob/3b3c23cff7fb541238da3bfa3dbe8263ab8a97eb/docs/Running_garmentcode.md)
describes parameter units; the project source contains the representation and
simulation pipeline. A useful next step is a pinned, reproducible importer for
this example into FitMe's experimental 2D model: convert units and curves,
preserve darts and directed stitch references, reject unsupported structures,
then independently compare edge lengths and pairings to upstream. Do not assume
all 23 stitches have zero ease. Validate the original representation before
connecting its sewing data to simulation. A passing conversion test alone cannot
establish fit or drape.

## Draping and sewing research

The authors' [GarmentCodeData paper](https://arxiv.org/html/2405.17609v3)
describes sewing panel edges into a mesh, placing it around a corresponding body,
and using an XPBD draping pipeline with collision handling and quality checks.
It reports 115,000 synthetic garments and a 72% simulation success rate during
generation; simulation output is a useful comparison, not proof of real-world
fit. Its body distribution and materials have limitations. The dataset and body
models have separate provenance and usage terms; no dataset has been downloaded
or licensed in this investigation.

[CLO's DXF documentation](https://support.clo3d.com/hc/en-us/articles/115000493067-2D-Pattern-DXF-Import-Export)
describes scale and cutting/sewing line options; DXF interoperability and seam
metadata still need independent testing, and DXF alone should not be assumed to
specify stitch pairings.

## Status

Research has found a source with explicit panels and stitch references without
requiring the user to provide exports. No importer, seam-to-solver integration,
physical dress simulation or comparison has been completed by this research.
The first garment accuracy gate remains open; the subsequent fit and drape gates
must not be declared passed. Blender and full visual validation remain unavailable
in this environment.
