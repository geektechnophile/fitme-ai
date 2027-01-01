# CLO motion reference inspection

The user supplied a Google Drive folder containing 19 `.mtn` files, including an
idle and 18 files named as walking/catwalk motion. All 19 were downloaded for
local inspection and have the `MTN CLO` binary signature. They are not ZIP
archives. Readable compatibility metadata, where present, names CLO female,
male or child avatar templates; the animation samples, skeleton mapping, units
and timings have **not** been recovered or validated. A template name does not
prove compatibility with FitMe's avatars. File names are not motion measurements.
The assets' redistribution terms are not established; these files are not included
in the application or repository by this change.

FitMe now exposes its **existing procedural walk categories** in the fitting
panel when walk video is enabled. The automatic choice remains the previous
avatar category. A selected category is validated against the backend catalogue,
cached if needed, and passed into the existing walk pipeline. These are not CLO
motions, do not claim to reproduce them and are not derived from the supplied
files. The selectable categories are also not a guarantee of age or anatomy fit.

To reproduce a supplied motion, the data must be read through a supported format,
retargeted to FitMe's skeleton, then compared frame-by-frame and rendered. No
`.mtn` reader or CLO application is available here. An FBX or BVH animation
export containing the animated skeleton, timing and corresponding rest pose is a
potential interchange source; support and export settings must be verified.
Without that data, exact replicas cannot honestly be presented as implemented.
The other Drive asset types were inventoried by name only, not analyzed here.
Blender rendering and local visual validation remain outstanding.
