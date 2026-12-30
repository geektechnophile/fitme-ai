# 53 Sleeves: preliminary reference inspection

Scope: Google Drive `/clo-3d-assets/53 Sleeves  (ZPRJ  FBX  OBJ  MTL)`.
The parent contains 53 numbered folders and one JPEG. The contents of folders
1, 20 and 53 were listed; each contains a ZPRJ, FBX, OBJ, MTL and PNG. This is
a sample, not an audit of all 53 folders. PNG previews for those three were
viewed, and the files in folder 1 were examined. They appear to be cropped tops
with differing sleeve styles, not complete dresses; the previews alone do not
establish pattern dimensions or construction.

## Sample 1

* ZPRJ: ZIP integrity check passed. It contains an avatar, a nested ZPAC and
  other project resources. The ZPAC also passed its ZIP integrity check and
  contains a `.pac`, `.pos` and image resources. Proprietary garment data was
  not decoded; actual sewing relationships and source measurements are unknown.
* FBX: four separate meshes named `Pattern2D_111826`, `Pattern2D_111827`,
  `Pattern2D_44701`, `Pattern2D_44702`; 16,711 vertices and 16,272 polygon
  faces in total. There is one UV set per mesh, no skin/blend deformers and no
  animation stacks. The file declares centimetres with identity node transforms;
  this does not by itself prove the intended scale. Separate 3D mesh names do
  not establish original editable 2D outlines or seam pairings.
* OBJ: 16,711 vertices, normals and texture coordinates and 16,272 faces in
  four named groups, matching the FBX aggregate counts. It references the MTL;
  the inspected MTL defines one material and no texture map. OBJ is a posed
  3D mesh; no pattern or seam data has been established from it.
* The sample's rendered PNG shows a cropped top with flared sleeves. It is a
  useful visual reference, but cannot establish physical accuracy.

## Relevance and next steps

These exports are useful for reference geometry, segmentation and appearance
comparisons, and potentially for development of a sleeve benchmark. They do not
yet satisfy the first dress benchmark or prove that FitMe can edit, sew, resize,
or accurately simulate the original sleeve patterns. UVs must not be assumed to
be true-size 2D sewing patterns. No comparison against FitMe, fit test, animation
or simulation has been performed.

For measurable reconstruction, supply a supported 2D pattern export (for
example DXF with units and a known calibration dimension), identification of
matching seam segments, and the corresponding avatar measurements and garment
size. Exact export capabilities/settings need verification in the source app.
A known-size 2D export paired with the same sample FBX permits an independent
scale and geometry comparison; a seam map is needed to validate stitching and
ease. Confirm usage and redistribution rights before bundling any assets. No
source asset is committed with this report.
