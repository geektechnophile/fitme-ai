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

export const FIGURE_ICONS = {
  man: figureMan,
  woman: figureWoman,
  boy: figureBoy,
  girl: figureGirl,
};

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

/**
 * The drafting-source picker on the pattern screen: one rendered tile per engine.
 * Icon-only by rule — the engine's name lives in the button's `aria-label`/`title` and in
 * the debug bundle, never on screen.
 */
export const ENGINE_ICONS = {
  atelier: engineAtelier,
  freesewing: engineFreesewing,
  seamly: engineSeamly,
};

export const engineIcon = (id) => ENGINE_ICONS[id] || null;
