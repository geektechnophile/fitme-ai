# Pink Drees #14: source project audit

`uploads/Pink Drees #14.zprj` SHA-256:
`c3dd09b443c3aa40bd6d1e9bb46fd0c52b010c216cd729ce16ab1575101b9800`.
Its outer ZIP, embedded garment ZPAC and avatar AVT all passed archive CRC
checks. The ZPAC contains a proprietary 11,804,487-byte `.pac`, a `.pos` and
10 image resources. Texture filenames mention silk organza, cotton stretch
velvet and pique jersey; filenames alone do not establish which materials are
used, their physical settings or the appearance of the assembled dress. The AVT
contains a `.dan` avatar payload. Environment XML records wind as disabled;
this is not a sewing pattern or fabric specification.

The PAC is not itself ZIP and no standard FBX, glTF, XML, AC1015 DXF or
GarmentCode-style pattern signature was found by a byte search. This is not
proof of the absence of any embedded data; it means those representations were
not established by this inspection. No panel outlines, sewing relations,
measurements, avatar dimensions, mesh, or drape have been recovered. The local
archive integrity test is `server/tests/test_pink_dress_project.py`; passing it
only verifies archive contents, not garment construction or fit.

The [CLO DXF documentation](https://support.clo3d.com/hc/en-us/articles/115000493067-2D-Pattern-DXF-Import-Export)
describes export via the application. The [CLO API](https://developer.clo3d.com/)
and tools such as [clo3d-mcp](https://github.com/Dpsley/clo3d-mcp) rely on a
running CLO session; none establishes an offline reader for this PAC. Neither
CLO nor a working Blender installation is available in this environment. The
project itself therefore cannot yet validate the imported reference pattern,
or safely drive the current simulator. A source application or independently
verified compatible reader would be needed to establish its actual data.

Point 1 remains incomplete: the experimental stitch plan is not connected to
cloth meshing and simulation, editing is not integrated in the fitting UI, and
no reference dress fit/construction validation has been completed. We must not
substitute the unrelated pencil dress and claim it reproduces this project.
