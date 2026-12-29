/**
 * Photo-real icon registry.
 *
 * Every icon in the UI is a rendered 3D image with a transparent background, matted from
 * the model output by tools/matte.py. Files live in src/assets/icons and are bundled by
 * Vite, so nothing is fetched at runtime.
 *
 * Bodies carry no picture at all: the rail names them in two letters (see AvatarRail).
 */

import layerInner from "../assets/icons/layer-inner.png";
import layerOuter from "../assets/icons/layer-outer.png";

import engineAtelier from "../assets/icons/engine-atelier.png";
import engineFreesewing from "../assets/icons/engine-freesewing.png";
import engineSeamly from "../assets/icons/engine-seamly.png";
import engineGarmentcode from "../assets/icons/engine-garmentcode.png";
import engineSewformer from "../assets/icons/engine-sewformer.png";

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
import sketchLayerInner from "../assets/icons/sketch-layer-inner.png";
import sketchLayerOuter from "../assets/icons/sketch-layer-outer.png";
import sketchEngineFreesewing from "../assets/icons/sketch-engine-freesewing.png";
import sketchEngineSeamly from "../assets/icons/sketch-engine-seamly.png";

export const SKETCH_LAYER_ICONS = {
  inner: sketchLayerInner,
  outer: sketchLayerOuter,
};

export const SKETCH_ENGINE_ICONS = {
  freesewing: sketchEngineFreesewing,
  seamly: sketchEngineSeamly,
  garmentcode: engineGarmentcode,
  sewformer: engineSewformer,
};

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
