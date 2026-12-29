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

import cape from "../assets/icons/cape.png";
import coat from "../assets/icons/coat.png";
import dress from "../assets/icons/dress.png";
import hoodie from "../assets/icons/hoodie.png";
import jumpsuit from "../assets/icons/jumpsuit.png";
import robe from "../assets/icons/robe.png";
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

// TODO: shirt — its render came back with the checkerboard bleeding through the cloth;
// it is being re-rendered on solid black (tools/matte.py --key=black). Until then the
// shirt falls back to the vector drawing.
export const GARMENT_ICONS = {
  cape,
  coat,
  dress,
  hoodie,
  jumpsuit,
  robe,
  shorts,
  skirt,
  tee,
  trousers,
  vest,
};

export const garmentIcon = (kind) => GARMENT_ICONS[kind] || null;
