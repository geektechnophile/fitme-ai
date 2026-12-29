/**
 * Photo-real icon registry.
 *
 * Every icon in the UI is a rendered 3D image with a transparent background, matted from
 * the model output by tools/matte.py. Files live in src/assets/icons and are bundled by
 * Vite, so nothing is fetched at runtime.
 *
 * Kinds still waiting on a render fall back to the engraved SVG sketch (see
 * components/art/GarmentSketch.jsx); add the import here once the PNG exists.
 */

import figureMan from "../assets/icons/figure-man.png";
import figureWoman from "../assets/icons/figure-woman.png";
import figureBoy from "../assets/icons/figure-boy.png";
import figureGirl from "../assets/icons/figure-girl.png";

import layerInner from "../assets/icons/layer-inner.png";
import layerOuter from "../assets/icons/layer-outer.png";

import engineAtelier from "../assets/icons/engine-atelier.png";
import engineFreesewing from "../assets/icons/engine-freesewing.png";
import engineSeamly from "../assets/icons/engine-seamly.png";

import backCape from "../assets/icons/back-cape.png";
import backCoat from "../assets/icons/back-coat.png";
import backDress from "../assets/icons/back-dress.png";
import backHoodie from "../assets/icons/back-hoodie.png";
import backJumpsuit from "../assets/icons/back-jumpsuit.png";
import backRobe from "../assets/icons/back-robe.png";
import backSkirt from "../assets/icons/back-skirt.png";
import backTee from "../assets/icons/back-tee.png";
import backTrousers from "../assets/icons/back-trousers.png";
import backVest from "../assets/icons/back-vest.png";
import backShirt from "../assets/icons/back-shirt.png";
import backShorts from "../assets/icons/back-shorts.png";
import cape from "../assets/icons/cape.png";
import coat from "../assets/icons/coat.png";
import dress from "../assets/icons/dress.png";
import hoodie from "../assets/icons/hoodie.png";
import jumpsuit from "../assets/icons/jumpsuit.png";
import robe from "../assets/icons/robe.png";
import shirt from "../assets/icons/shirt.png";
import shorts from "../assets/icons/shorts.png";
import skirt from "../assets/icons/skirt.png";
import tee from "../assets/icons/tee.png";
import trousers from "../assets/icons/trousers.png";
import vest from "../assets/icons/vest.png";

/**
 * Ten bodies, four drawings. The sketch shows a *proportion*, not a person: an infant, a
 * child and a teen are all drawn on the child's study; an adult and a senior on the adult's.
 * The tile scales the drawing by the band so the five ages still read apart at a glance —
 * see FIGURE_SCALE below.
 */
export const FIGURE_ICONS = {
  "infant-boy": figureBoy,
  "infant-girl": figureGirl,
  boy: figureBoy,
  girl: figureGirl,
  "teen-boy": figureBoy,
  "teen-girl": figureGirl,
  man: figureMan,
  woman: figureWoman,
  "senior-man": figureMan,
  "senior-woman": figureWoman,
};

/** How much of the tile the drawing fills: a toddler is small in the frame, a man fills it. */
export const FIGURE_SCALE = {
  "infant-boy": 0.62,
  "infant-girl": 0.62,
  boy: 0.78,
  girl: 0.78,
  "teen-boy": 0.9,
  "teen-girl": 0.9,
  man: 1,
  woman: 1,
  "senior-man": 0.97,
  "senior-woman": 0.97,
};

export const figureIcon = (id) => FIGURE_ICONS[id] || null;

export const LAYER_ICONS = {
  inner: layerInner,
  outer: layerOuter,
};

/**
 * Back poses. The rack shows fronts; the "back view" plate needs an actual back —
 * mirroring the front render is not a back, it is a lie with a seam down the middle.
 * Every kind now has one; the drawing is used only if a kind is ever added without a
 * render (see `garmentBackIcon`).
 */
export const BACK_ICONS = {
  cape: backCape,
  coat: backCoat,
  dress: backDress,
  hoodie: backHoodie,
  jumpsuit: backJumpsuit,
  robe: backRobe,
  shirt: backShirt,
  shorts: backShorts,
  skirt: backSkirt,
  tee: backTee,
  trousers: backTrousers,
  vest: backVest,
};

export const GARMENT_ICONS = {
  cape,
  coat,
  dress,
  hoodie,
  jumpsuit,
  robe,
  shorts,
  shirt,
  skirt,
  tee,
  trousers,
  vest,
};

export const garmentIcon = (kind) => GARMENT_ICONS[kind] || null;

/** The back pose for a kind, or null when only the drawing exists. */
export const garmentBackIcon = (kind) => BACK_ICONS[kind] || null;

/* ------------------------------------------------------------------- sketch */

/**
 * The chooser icons are **graphite**: every body, layer and engine offered in steps 1–3 is
 * the photo-real render reduced to a pencil study by `tools/sketch.py` — one ink, real
 * transparency, the contour kept and the colour thrown away. The chooser speaks one
 * medium; the drafting sheet speaks another (line and dimension).
 */
import sketchFigureMan from "../assets/icons/sketch-figure-man.png";
import sketchFigureWoman from "../assets/icons/sketch-figure-woman.png";
import sketchFigureBoy from "../assets/icons/sketch-figure-boy.png";
import sketchFigureGirl from "../assets/icons/sketch-figure-girl.png";
import sketchLayerInner from "../assets/icons/sketch-layer-inner.png";
import sketchLayerOuter from "../assets/icons/sketch-layer-outer.png";
import sketchEngineFreesewing from "../assets/icons/sketch-engine-freesewing.png";
import sketchEngineSeamly from "../assets/icons/sketch-engine-seamly.png";

export const SKETCH_FIGURE_ICONS = {
  "infant-boy": sketchFigureBoy,
  "infant-girl": sketchFigureGirl,
  boy: sketchFigureBoy,
  girl: sketchFigureGirl,
  "teen-boy": sketchFigureBoy,
  "teen-girl": sketchFigureGirl,
  man: sketchFigureMan,
  woman: sketchFigureWoman,
  "senior-man": sketchFigureMan,
  "senior-woman": sketchFigureWoman,
};

export const SKETCH_LAYER_ICONS = {
  inner: sketchLayerInner,
  outer: sketchLayerOuter,
};

export const SKETCH_ENGINE_ICONS = {
  freesewing: sketchEngineFreesewing,
  seamly: sketchEngineSeamly,
};

/**
 * The drafting-source picker on the pattern screen: one rendered tile per engine.
 * Icon-only by rule — the engine's name lives in the button's `aria-label`/`title` and in
 * the debug bundle, never on screen.
 */
/* ---------------------------------------------------------- garments (80) */

/**
 * The garment drawer's glyphs live in **one** SVG sprite: `src/assets/garment-sprite.svg`,
 * 100 traced symbols — 25 innerwear + 25 outerwear, each drawn at the two body proportions
 * the drawer uses (adult, child). No per-garment images, no base64: every glyph is two
 * traced paths filled with the atelier's ink (see `tools/garment-sprite.py`). The catalogue
 * has 500 garments and the wardrobe 50 drawings per proportion, so a glyph names the *block*
 * a garment is cut from, not the SKU — `garments.js` picks the study per rack.
 *
 * The sprite is imported as raw source and inlined once by `GarmentSprite`, because a
 * `<use href="#id">` only resolves inside its own document — an external `.svg#id`
 * reference is not supported by browsers.
 */
import spriteSource from "../assets/garment-sprite.svg?raw";
import { BODY_CLASS } from "./garments.js";

export const GARMENT_SPRITE = spriteSource;

/** How many symbols the sprite carries — the docs and the smoke test quote this. */
export const GARMENT_SYMBOL_COUNT = (spriteSource.match(/<symbol /g) || []).length;

/** The symbol for one garment on one body: ten bodies share two proportions, so they share a glyph. */
export const garmentSymbol = (figureId, layerId, glyph) =>
  `g-${layerId}-${glyph}-${BODY_CLASS[figureId] || "adult"}`;

/** Does the sprite actually carry that symbol? Used by the tests. */
export const hasGarmentSymbol = (symbol) => spriteSource.includes(`id="${symbol}"`);

export const ENGINE_ICONS = {
  atelier: engineAtelier,
  freesewing: engineFreesewing,
  seamly: engineSeamly,
};

export const engineIcon = (id) => ENGINE_ICONS[id] || null;
