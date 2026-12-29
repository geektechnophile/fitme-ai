# The drawer: one sprite, 80 garments

The third screen offers **twenty garments per body per layer** — 4 × 2 × 20 = 160 tiles — but it
is drawn from **one SVG sprite of 80 traced symbols**: 20 innerwear + 20 outerwear garments, each
at the drawer's two body proportions. Four bodies share them: a man and a woman draw the same
glyph, a boy and a girl draw the same glyph, and the pattern underneath is still drafted from the
individual body's own measurements.

```
npm run dev                      # step 1 body → step 2 layer → step 3 the drawer
python3 tools/garment-sprite.py  # studies → src/assets/garment-sprite.svg
node scripts/sprite-sheet.mjs    # sprite → docs/garment-drawer.png (the QA sheet)
```

There are no per-garment image files. `src/assets/garment-sprite.svg` is the only artefact — 657 kB
of vector paths, inlined once by `GarmentSprite` (a `<use href="#id">` only resolves inside its own
document, so an external `sprite.svg#id` would draw nothing), then referenced per tile as
`<use href="#g-inner-undervest-adult">`.

## What a garment is here

A garment is **a construction block plus numbers** (`src/data/garments.js`): which block in
`blocks.js` cuts it, how long the body is, how long the sleeve, how wide the hem, how much room over
the bare chest. Two garments may share a block — the greatcoat, the storm coat and the carrick
really are the coat block at three lengths — but no two may draft the same panels; `npm run smoke`
fails if any two of a rack collide.

That fact decides how the art is made. There are **forty garments**, and the twenty icons on a rack
are those garments drawn at that garment's length, sleeve and proportion:

| layer | garments |
| --- | --- |
| innerwear | undervest, field tee, henley, camisole, blouse, shirt, tunic, shift, gown, circle skirt, trousers, leggings, shorts, suit, waistcoat, hood, robe, stays, pinafore, chemise |
| outerwear | greatcoat, carrick, stormcoat, cloak, mantle, ritual robe, open robe, gilet, field vest, hooded coat, hearth hood, overshirt, shacket, coverall, over-trousers, overdress, surcoat, apron skirt, poncho, over-tunic |

`tools/garment_studies.py` holds the recipe for each: which study it starts from, how far down the
silhouette the crop runs, whether it is mirrored (a wrap front opens the other way), and how wide it
sits. The crop is not a stand-in for the garment — it *is* the garment: a coat block at 88 cm is that
coat, cut short.

Each proportional class then redraws the study at its own proportion (adult 1.00, child 0.88 × 0.92,
anchored at the hem), because a child's greatcoat is the same greatcoat, narrower and shorter. Forty
garments × two classes = the sprite's **80 symbols**.

## The sources

Two kinds of source, both real photographic renders (never drawings), both matte'd to true alpha:

1. **`src/assets/icons/<kind>.png`** — the twelve per-block renders the atelier already shipped
   (`tee`, `shirt`, `robe`, `dress`, `vest`, `trousers`, `skirt`, `jumpsuit`, `shorts`, `hoodie`,
   `coat`, `cape`). They stay in the repo because the back-view plates and the sheet still use them.
2. **`raw-icons/<layer>-<slug>.png`** — studies shot for this drawer on a **solid black** ground,
   keyed by `tools/matte.py --key=black`: `inner-undervest`, `inner-field-tee`, `inner-henley`,
   `inner-camisole`, `inner-blouse`, `inner-shirt`, `inner-tunic`, `inner-shift`, `inner-leggings`,
   `inner-stays`, `inner-pinafore`, `inner-chemise`, `inner-waistcoat`, `outer-greatcoat`,
   `outer-carrick`, `outer-mantle`, `outer-poncho`, `outer-field-vest`, `outer-shacket`, and the
   folded `layer-inner` stack the layer tile is drawn from. `raw-icons/` is git-ignored (the files
   are large); the prompts below are the source of record.

The prompt skeleton, unchanged for all of them:

> Studio product photograph, front view, of **{garment}**, in **{pale fabric}**, displayed as if
> worn on an invisible transparent mannequin so it holds a human silhouette with empty sleeves,
> centred and filling the frame, isolated on a solid pure black background with no floor and no
> shadow, soft diffuse light from front left, visible weave and folds, no model, no person, no
> hanger, no text, no watermark, photorealistic, sharp focus

…with `{garment}` being, per file:

| file | garment |
| --- | --- |
| `inner-undervest` | sleeveless ribbed cotton undervest, scooped neck, narrow straps, pale bone |
| `inner-field-tee` | plain crew-neck short-sleeve tee with a ribbed neck band, pale oatmeal cotton |
| `inner-henley` | long-sleeve henley with a short buttoned placket and ribbed cuffs, ivory |
| `inner-camisole` | silk camisole with thin straps and a lace-trimmed hem, cream |
| `inner-blouse` | high-collar blouse, pintucked front, covered buttons, long cuffed sleeves, bone voile |
| `inner-tunic` | knee-length tunic, buttoned placket, side slits, three-quarter sleeves, pale oatmeal linen |
| `inner-shift` | sleeveless straight shift dress, narrow shoulders, hem below the knee, ivory crepe |
| `inner-leggings` | narrow stretch jersey leggings, elastic waistband, tapered ankles, chalk white jersey |
| `inner-stays` | short boned corset stays, deep V, spiral front lacing, straight high-hip hem, bone coutil |
| `inner-pinafore` | sleeveless bib-front pinafore, square neckline, high waist seam, gathered knee skirt, oat linen |
| `inner-chemise` | loose ankle-length chemise, short sleeves, gathered drawstring neckline, cream linen |
| `inner-waistcoat` | fitted single-breasted waistcoat, deep V, pointed hem, two welt pockets, bone wool |
| `outer-greatcoat` | full-length double-breasted greatcoat, wide lapels, back vent, pale oatmeal wool |
| `outer-carrick` | short single-breasted coat to mid-thigh, wide notch collar, two flap pockets, bone wool |
| `outer-mantle` | short shoulder mantle to the waist, high stand collar, one clasp, ivory wool |
| `outer-poncho` | poncho, round neck opening, no closures, wide draped hip hem, cream knitted wool |
| `outer-field-vest` | short sleeveless field vest, high collar, full button front, four bellows pockets, chalk canvas |
| `outer-shacket` | boxy short shacket, shirt collar, button front, two flap chest pockets, bone cotton |

## The drawing

Three steps, one hand:

1. **`tools/garment_studies.py`** composes a garment: the base study, cropped to that garment's
   length, mirrored where the wrap opens the other way, redrawn at the body class's proportion, and
   lifted into one tonal band inside its own silhouette (so a navy robe and a bone tunic read as the
   same pencil).
2. **`tools/sketch.py`** reduces that to the graphite alpha map every other chooser icon speaks —
   tone from luminance, contour from a Sobel pass, paper tooth, one warm ink.
3. **`tools/garment-sprite.py`** traces the alpha map into vector paths: blur by a hair, cut at two
   alpha levels (ink and mid-tone), walk each mask's boundary pixel edge by pixel edge into closed
   loops, drop specks, simplify with Ramer–Douglas–Peucker, and emit one `evenodd` path per level —
   so holes (a neck opening, the gap between an arm and a body) punch through.

The result is real geometry, not a raster in a wrapper: **321 kB for forty symbols at 384 px**
(657 kB for all eighty), scaled by the browser rather than resampled, and identical at every size
the size bar offers. Two tone levels are what keep it a pencil drawing rather than a silhouette.
`docs/garment-drawer.png` is the QA contact sheet, rendered from the sprite by
`node scripts/sprite-sheet.mjs` — the four rows are adult innerwear, adult outerwear, child
innerwear, child outerwear, so the two proportions can be compared side by side.

## What the glyphs are not

- They are not photographs any more. They are traced from photographs at two tone levels, and the
  grain of the paper went with the trace.
- They are not per body. Four bodies share two glyphs (adult, child), because the icon shows the
  garment, not the wearer; names, fabrics and drafted numbers still differ per body.
- They are not 160 files. They are 80 symbols referenced 160 times.
- They are not the pattern. The pattern is drafted from the press, at call time; the glyph only has
  to make the garment recognisable in a five-by-four grid.
- They are not labelled. The name lives in `aria-label`/`title` and on the sheet's title block.

`npm run smoke` checks the drawer as data — twenty garments per body × layer, twenty distinct
names, twenty distinct cuts, twenty distinct symbols, a sprite of exactly eighty with no missing id,
and adult ≠ child for every garment — and `npm run flow` checks that each tile's `<use>` resolves to
a symbol present in the document.
