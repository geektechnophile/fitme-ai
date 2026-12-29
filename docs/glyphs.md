# The wardrobe: one sprite, 100 drawings

The bottom bar offers **the whole wardrobe of a body** — 25 innerwear + 25 outerwear = **50 names**,
10 bodies × 50 = the 500-name catalogue — and the drawing side of it is **one SVG sprite of 100
traced symbols**: 25 innerwear + 25 outerwear studies, each at the drawer's two body
proportions. Ten bodies share them: the five adult bodies (teen, adult, senior) draw the adult
glyph, the five child bodies (infant, kid) the child one, and the pattern underneath is still
drafted from the individual body's own measurements.

The bar itself is two **dropdowns with no icons at all** — fifty drawings at once is a wall, and
fifty *names* is a list. The sprite is inlined once for anything that still needs a garment mark;
the board itself does not draw one: its front and back views are sewn from the drafted panels by
`src/lib/stitch.js`, so a garment is shown as the thing that was cut, not as a study of the idea of
one.

```
npm run dev                      # the rail, the two bars, and generate
python3 tools/garment-sprite.py  # studies → src/assets/garment-sprite.svg
node scripts/sprite-sheet.mjs    # sprite → docs/garment-drawer.png (the QA sheet)
```

There are no per-garment image files. `src/assets/garment-sprite.svg` is the only artefact — 650 kB
of vector paths. It is **not shipped to the page**: since the board sews its front and back from the
drafted panels (`src/lib/stitch.js`), nothing on screen needs a traced study, so the sprite is
imported only by the checks (`src/data/sprite.js`) and by the QA sheet script. Dropping it from the
bundle removed an 850 kB chunk from the build and an invisible 650 kB inline `<svg>` from the DOM.

## What a garment is here

A garment is **a construction block plus numbers**. The catalogue is fixed — `src/data/garment-catalogue.json`,
500 names, five age bands × two genders × two layers × 25 — and `classify()` in
`src/data/garments.js` reads each name and answers three things: which block in `blocks.js` cuts it
("Boys Quilted Hooded Puffer Jacket" → the coat block), which fit modifiers the name carries
("quilted", "puffer" → extra room; "cropped" → 0.66 × length), and why — every garment stores the
rule that decided it, and `npm run smoke` fails on a name with no reason.

Two garments may share a block, but no two may draft the same panels: where two names classify to
the same block at the same numbers the second is nudged two centimetres and the garment records
`nudge: n`, so a rack is always 25 different cuts.

That fact decides how the art is made. There are **fifty studies**, and the twenty-five tiles on a
rack are those studies picked per garment by block, with a drawing repeated only in a different row:

| layer | studies |
| --- | --- |
| innerwear | undervest, field tee, henley, thermal, tunic, blouse, shirt, pajama, shift, gown, pinafore, circle skirt, trousers, leggings, shorts, brief, bloomer, suit, bodysuit, waistcoat, stays, camisole, hood, robe, slip |
| outerwear | greatcoat, carrick, stormcoat, parka, puffer, blazer, shacket, hooded coat, hearth hood, cardigan, ritual robe, open robe, cloak, poncho, gilet, field vest, overshirt, over-tunic, overdress, surcoat, gown, apron skirt, over-trousers, chino, cargo |

`tools/garment_studies.py` holds the recipe for each: which study it starts from, how far down the
silhouette the crop runs, whether it is mirrored (a wrap front opens the other way), and how wide it
sits. The crop is not a stand-in for the garment — it *is* the garment: a coat block at 76 cm is that
coat, cut short (which is how the puffer, the blazer and the parka are made from one coat render).

Each proportional class then redraws the study at its own proportion (adult 1.00, child 0.88 × 0.92,
anchored at the hem), because a child's greatcoat is the same greatcoat, narrower and shorter. Fifty
studies × two classes = the sprite's **100 symbols**.

## The sources

Two kinds of source, both real photographic renders (never drawings), both matte'd to true alpha:

1. **`src/assets/icons/<kind>.png`** — the twelve per-block renders the atelier already shipped
   (`tee`, `shirt`, `robe`, `dress`, `vest`, `trousers`, `skirt`, `jumpsuit`, `shorts`, `hoodie`,
   `coat`, `cape`). They stay in the repo because the back-view plates and the sheet still use them.
2. **`raw-icons/<layer>-<slug>.png`** — studies shot for this drawer on a **solid black** ground,
   keyed by `tools/matte.py --key=black`: `inner-undervest`, `inner-field-tee`, `inner-henley`,
   `inner-camisole`, `inner-blouse`, `inner-shirt`, `inner-tunic`, `inner-shift`, `inner-leggings`,
   `inner-stays`, `inner-pinafore`, `inner-chemise`, `inner-waistcoat`, `outer-greatcoat`,
   `outer-carrick`, `outer-poncho`, `outer-field-vest`, `outer-shacket`, and the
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

The result is real geometry, not a raster in a wrapper: **415 kB for fifty symbols at 384 px**
(830 kB for all one hundred), scaled by the browser rather than resampled, and identical at every
size the size bar offers. Two tone levels are what keep it a pencil drawing rather than a silhouette.
`docs/garment-drawer.png` is the QA contact sheet, rendered from the sprite by
`node scripts/sprite-sheet.mjs` — the four rows are adult innerwear, adult outerwear, child
innerwear, child outerwear, so the two proportions can be compared side by side.

## What the glyphs are not

- They are not photographs any more. They are traced from photographs at two tone levels, and the
  grain of the paper went with the trace.
- They are not per body. Ten bodies share two glyphs (adult, child), because the icon shows the
  garment, not the wearer; names, fabrics and drafted numbers still differ per body.
- They are not 500 files. They are 100 symbols, drawn on demand — the board draws the garment's
  own symbol for the beat between the press and the sheet.
- They are not the pattern. The pattern is drafted from the press, at call time; the glyph only has
  to make the garment recognisable as you press it.
- They are not labels. The card is uncaptioned; the names live in the dropdowns, the `aria-label`
  and the sheet's title block.

`npm run smoke` checks the wardrobe as data — 25 garments per body × layer, 500 distinct names, 25
distinct cuts per rack, a sprite of exactly 100 with no missing id, and adult ≠ child for every
study — plus the screen itself: two uncaptioned studies, two dropdowns, and the 50 catalogue names
verbatim, in file order. `npm run flow` presses a real name in the outerwear dropdown and checks
that the card's `<use>` resolves inside the document before the board turns over.
