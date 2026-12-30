# T-shirt.zprj reference audit

Source: user-provided Google Drive `clo-3d-assets/T-shirt.zprj`, downloaded for
inspection; the file itself is not included in this repository. SHA-256:
`e3cbce5c3d252d71d883a5e384159f69cbbfc9b695e4425ff6f8dd7773b13817`.

The 57,171,513-byte file is a ZIP container with 12 entries. It, its embedded
`T-shirt.zpac`, and its `T-shirt_0.avt` all passed ZIP CRC checks. The garment
package contains `T-shirt.pac` (4,687,619 bytes), `T-shirt.pos` (166,147
bytes), display settings and four images; the avatar package contains a `.dan`
and numerous image resources. A display-settings JSON lists display toggles,
not measured pattern outlines or seam pairings. The `.pos` begins with a CLO
POS binary signature. The `.pac` is a binary payload with no recognized FBX,
glTF, XML, DXF or readable GarmentCode-pattern signature in a byte search.
Such a search does not prove that data is absent; its format has not been read.

This is a T-shirt reference, not the requested first dress benchmark. Having
all native extensions in the container does not make their content readable to
FitMe. We have not established pattern geometry, stitch pairings, units, body
measurements, material properties or 3D drape from the garment data. No import,
fit comparison, or simulation was performed, and point 1 remains open. The
online GarmentCode dress example remains a separate, unvalidated reference; it
is not this T-shirt or the Pink Dress.
