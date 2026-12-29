# GarmentCode — the third drafting source, and exactly what was ported

The top bar's third tile drafts with **[GarmentCode](https://github.com/maria-korosteleva/GarmentCode)**,
the research pattern engine from *Garment Code: Computational Sewing Pattern Design for Non-Experts*
(Korosteleva & Sorkine-Hornung). This page is the honest account of what that means in a browser,
because the honest answer is not "we embedded it".

**Upstream:** `maria-korosteleva/GarmentCode` at commit **3b3c23c**, MIT, © 2024 Maria Korosteleva.
The licence text is reproduced in [`NOTICE`](../NOTICE).

---

## 1. The boundary

GarmentCode is Python: `numpy`, `scipy`, `shapely`, an SMPL body mesh, and a cloth simulation
pipeline. A browser cannot run it, and Pyodide would mean a ~200 MB download to draw a bodice.

What GarmentCode actually contains is three separable things:

| part | what it is | here |
| --- | --- | --- |
| **body parameters** (`assets/bodies/body_params.py`, `mean_all.yaml`) | 26 measurements + 6 derived values, cm and degrees | **ported** — `src/engines/gc-body.js` |
| **design parameters** (`assets/design_params/*.yaml`) | a tree of `{v}` leaves: which components, and with what numbers | **ported** — `src/engines/gc-body.js` |
| **garment programs** (`assets/garment_programs/*.py`) | the panel arithmetic: `tee`, `bodice`, `sleeves`, `skirt_paneled`, `circle_skirt`, `pants`, `bands`, `collars` | **ported** — `src/engines/gc-panels.js` |
| simulation, mesh, fittings, OBJ export | the cloth solver and the 3D body | **not ported** — and not needed to draw a pattern |

So this is a **port, not a binding**: the numbers are GarmentCode's, computed by GarmentCode's
formulas, in JavaScript. Nothing here pretends to be the Python package, and the trace printed with
every draft says so in as many words.

---

## 2. What is drafted

`KIND_PROGRAM` in `src/engines/gc-body.js` maps each of this page's twelve garment classes onto a
composition of GarmentCode components — the same job its own `MetaGarment` does with its `meta`
leaves:

| this page's class | GarmentCode composition | source programs |
| --- | --- | --- |
| tee | `Shirt` + short sleeve | `tee.py`, `sleeves.py` |
| shirt | `FittedShirt` + cuff | `bodice.py`, `sleeves.py`, `bands.py` (CuffBand) |
| dress | `FittedShirt` + `Skirt2` | `bodice.py`, `skirt_paneled.py` |
| skirt | `Skirt2` + `StraightWB` | `skirt_paneled.py`, `bands.py` |
| trousers | `Pants` + `StraightWB` | `pants.py`, `bands.py` |
| shorts | `Pants` (short leg) + `StraightWB` | `pants.py`, `bands.py` |
| jumpsuit | `FittedShirt` + `Pants` | `bodice.py`, `pants.py` |
| hoodie | `Shirt` + `Hood2Panels` | `tee.py`, `collars.py` |
| vest | `FittedShirt`, sleeveless, V neck | `bodice.py`, `collars.py` (necklines) |
| coat | `FittedShirt`, long, wide | `bodice.py`, `sleeves.py` |
| robe | `Shirt`, very relaxed | `tee.py`, `sleeves.py` |
| cape | `SkirtCircle` (×2 panels) + neck band | `circle_skirt.py`, `bands.py` |

GarmentCode has no cape; the nearest construction in its library is the circle skirt — a full circle
of cloth gathered onto a small opening — so that is what a cape is drafted as, and both the trace and
this table say so rather than inventing a component upstream does not have.

The design numbers come from the garment itself: ease becomes `shirt.width`, the hem sweep becomes
`shirt.flare` and `skirt.flare`, the garment length becomes `shirt.length` / `skirt.length` /
`pants.length` (as fractions of the body's own lines, exactly as the published design tree stores
them), and the sleeve length becomes `sleeve.length`. Change the body and the panels change, which
`npm run pattern:check` holds every source to over 1 500 drafts.

---

## 3. The three places the port is deliberately not literal

1. **Darts are drawn, not cut out.** GarmentCode substitutes a V-shaped cutout into an edge; this
   sheet is a cutter's drawing, so the outline stays closed and the dart is marked with its apex and
   two feet (`darts: [{apex, a, b}]`), which is how the sheet already draws FreeSewing's and the
   atelier's darts. The *reductions* are the published ones (`0.75 · (width − bust_point)`,
   `2/3` of the waist difference, `dart_frac` 0.8 front / 0.85 back).
2. **The sleeve cap comes from the armhole's chord, not a 3D projection.** Upstream projects the
   front and back armhole interfaces onto a cylinder (`pygarment/connector.py`) and uses the
   resulting `open_shape`. That projection needs the body mesh. Here the cap is as wide as the
   armhole's own chord, as tall as `tan(sleeve_angle)` asks, and the sleeve tapers to the wrist —
   the same three quantities, one step less faithful, and named in the trace.
3. **No simulation.** The panels are not draped, fitted or relaxed. That is the whole point of the
   page: it drafts, it does not simulate.

Everything else — the shoulder inclination taking fabric off the shoulder edge, the hip inclination
taking `hw_shift` out of a skirt's side seam, the waist rise interpolation, the crotch extension
`leg_circ − hips/2 + 5` (the 2-inch ease from the pattern-making book GarmentCode cites), the
circle-skirt radius `opening / (f · 2π)` — is the published arithmetic.

---

## 4. What the sheet and the board show

* **The 2D sheet** draws each panel GarmentCode produced: outline, seam allowance, grain, darts,
  notches, cut count (`×2` on a half, `×1` on a whole circle panel), and the stamp
  `drafted live · garmentcode 3b3c23c (port) · upper:Shirt + sleeve:short`.
* **The board** sews two views from those panels through `src/lib/stitch.js`, the same path every
  other engine uses: halves are mirrored about their centre, a bodice and a skirt stack with a waist
  seam between them, sleeves hang outboard of the shoulder line, and a cape — one whole symmetric
  panel per view — is drawn once rather than mirrored, so it reads as the fan it is.

Nothing about the two views is engine-specific; if the panels are right, the garment is right, which
is the property `tests/garmentcode.test.mjs` asserts for all twelve classes.

---

## 5. Verifying it

```bash
node --test tests/garmentcode.test.mjs   # body, design, necklines, all 12 classes, both views
npm run pattern:check                    # 1 500 drafts (500 per source): validator + audit + re-draft
npm run smoke                            # 60 studio runs, three sources, distinct cuts per kind
npm run flow                             # arms the third tile in jsdom and drafts through it
```

The test asserts the port's own claims: the six derived body keys by their published formulas, every
neckline starting at the centre front and ending at the neck point, every piece closed and above the
sliver floor, darts inside their own piece, a deterministic re-draft, a *different* draft when the
body changes, and a front and back view in one shared frame for every class.
