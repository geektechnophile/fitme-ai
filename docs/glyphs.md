# The drawer: 160 garment studies

The third screen offers **twenty garments per body per layer** — 4 × 2 × 20 = **160** — and
every one of them is a graphite study, not an engraving and not a glyph. This file is the
provenance of those 160 files, so the drawer can be rebuilt rather than guessed at.

```
npm run dev                     # step 1 body → step 2 layer → step 3 the drawer
python3 tools/garment-icons.py --size 320 --sheet   # rebuild all 160 + docs/garment-drawer.png
```

## What a garment is here

A garment is **a construction block plus numbers** (`src/data/garments.js`): which block in
`blocks.js` cuts it, how long the body is, how long the sleeve, how wide the hem, how much room
over the bare chest. Two garments may share a block — the greatcoat, the storm coat and the
carrick really are the coat block at three lengths — but no two may draft the same panels;
`npm run smoke` fails if any two of a rack collide.

That fact decides how the art is made. There are **forty base studies**, and the twenty icons on
a rack are forty-block studies drawn at that garment's length, sleeve and proportion:

| layer | studies |
| --- | --- |
| innerwear | undervest, field tee, henley, camisole, blouse, shirt, tunic, shift, gown, circle skirt, trousers, leggings, shorts, suit, waistcoat, hood, robe, stays, pinafore, chemise |
| outerwear | greatcoat, carrick, stormcoat, cloak, mantle, ritual robe, open robe, gilet, field vest, hooded coat, hearth hood, overshirt, shacket, coverall, over-trousers, overdress, surcoat, apron skirt, poncho, over-tunic |

`tools/garment-icons.py` holds the recipe for each: which study it starts from, how far down the
silhouette the crop runs, whether it is mirrored (a wrap front opens the other way), and how wide
it sits. The crop is not a stand-in for the garment — it *is* the garment: a coat block at 88 cm
is that coat, cut short.

Each of the four bodies then redraws the study at its own proportion (man 1.00, woman 0.94,
boy 0.88 × 0.92, girl 0.85 × 0.90, anchored at the hem), because a boy's greatcoat is the same
greatcoat, narrower and shorter. That is why there are 160 files and not 40.

## The sources

Two kinds of source, both real photographic renders (never drawings), both matte'd to true alpha:

1. **`src/assets/icons/<kind>.png`** — the twelve per-block renders the atelier already shipped
   (`tee`, `shirt`, `robe`, `dress`, `vest`, `trousers`, `skirt`, `jumpsuit`, `shorts`, `hoodie`,
   `coat`, `cape`). They stay in the repo because the back-view plates and the sheet still use
   them.
2. **`raw-icons/<layer>-<slug>.png`** — nine studies shot for this round on a **solid black**
   ground, keyed by `tools/matte.py --key=black`: `inner-undervest`, `inner-field-tee`,
   `inner-henley`, `inner-camisole`, `inner-blouse`, `inner-tunic`, `inner-shift`,
   `outer-greatcoat`, and the folded `layer-inner` stack the layer tile is drawn from.
   `raw-icons/` is git-ignored (the files are large); the prompts below are the source of record.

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
| `outer-greatcoat` | full-length double-breasted greatcoat, wide lapels, back vent, pale oatmeal wool |

## The drawing

`tools/sketch.py` is the only hand in the drawer, exactly as for the bodies, the two layers and
the two sources: luminance → tone map, Sobel → contour, paper tooth, one warm black ink, alpha
multiplied by ink density. Every study is first stretched into one tonal band inside its own
silhouette (`normalize()` in `tools/garment-icons.py`), so a navy robe and a bone tunic read as
the same pencil rather than as a photograph and a smudge.

Thumbnails are **320 px** square with transparent ground — the drawer caps a tile at 150 px, so
they are sharp at 2× and small enough to ship 160 of them (about 13 MB of PNG in total, all
bundled by Vite; nothing is fetched at runtime).

## What the icons are not

- They are not 160 separately photographed garments. They are forty studies redrawn — crop,
  mirror, proportion — and the README says so plainly.
- They are not the pattern. The pattern is drafted from the garment's own numbers at the moment
  you press a source; the icon only has to make the garment recognisable in a five-by-four grid.
- They are not labelled. The name lives in `aria-label`/`title` and on the sheet's title block.

`npm run smoke` checks the drawer as data: twenty garments per body × layer, twenty distinct
names, twenty distinct cuts, twenty distinct study files, 160 files resolved by
`src/data/icons.js`, and a different cut for the same garment on a different body.
