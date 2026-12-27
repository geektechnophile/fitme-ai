# User-supplied CLO3D project inventory

Inspected from `uploads/CLO3D` after pulling commit `fef15ac`. Descriptions below
are inferred from internal filenames, not from opening the garments or inspecting
their actual pieces, fit or construction. The ten outer projects, their nested
garment packages and avatar archives all passed ZIP CRC checks; CRC is not an
authenticity or semantic-validity check.

| File | Internal garment name | Other observations from package members |
| --- | --- | --- |
| fashion1.zprj | v_neck_sweater_20221114_men | Named stitch textures; same bytes as fashion10. |
| fashion2.zprj | basic training short | Named coverstitch and zipper-component textures. |
| fashion3.zprj | Buttom-front midi skirt-denim-1 | Button-related files and stitch textures. |
| fashion4.zprj | denim_jacket_20210503_gender_inclusive_child | Button-related files and stitch textures; internal name indicates child. |
| fashion5.zprj | Fitted cardigan | Button-related file, normal and roughness textures. |
| fashion6.zprj | Kaftan top | Button-related file and stitch texture. |
| fashion7.zprj | Knitted midi dress | Ribbed normal and roughness textures; the only internal garment name identifying a dress. |
| fashion8.zprj | mini skirt | Named zipper-component and stitch textures. |
| fashion9.zprj | tapered_pants_20221219_men | Button-related files and stitch textures. |
| fashion10.zprj | v_neck_sweater_20221114_men | Byte-for-byte duplicate of fashion1 (SHA-256 `c8ac05456c7ca9d7e1e9d8388b43341e14294569705934b721dcb0746550bf49`). |

Every outer project contains 13 files including an `.avt` avatar archive, `.zpac`
garment archive, environment XML and other application-specific scene files. Each
nested garment archive contains a `.pac` garment data file, a `.pos` file, images
and a manifest; each avatar archive contains a `.dan` file, textures and a
manifest. The readable XML is environment configuration, not a 2D pattern export.
The images identified above are named assets, not proof of the actual finished
piece geometry or stitching. No DXF, SVG or PDF pattern exports were found among
the outer or nested garment/avatar archive members.

These packages are useful *project references* when opened in CLO3D. However,
the `.pac` garment data has not been interpreted, and CLO3D is not available in
this environment. We therefore cannot state piece counts, pattern coordinates,
sewing relationships, ease, size, grain or whether the files meet the pattern
accuracy gate. In particular fashion7 is not established to be the same design
or size as FitMe's Wrap benchmark. A DXF/ASTM or AAMA pattern export, known units
and body measurements, and a sewing-relationship reference would enable a
meaningful comparison. No rights to redistribute these projects or extract their
assets are assumed from the filenames.
