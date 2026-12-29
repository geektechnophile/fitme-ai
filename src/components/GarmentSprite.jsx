import { GARMENT_SPRITE } from "../data/icons.js";

/**
 * The drawer's sprite.
 *
 * One file — `src/assets/garment-sprite.svg`, 80 traced symbols — inlined once into the page.
 * It has to be inline: `<use href="#id">` is resolved inside the document, so an external
 * `sprite.svg#id` reference silently draws nothing in every current browser. The sprite is
 * `width="0" height="0"` and `aria-hidden`, so it costs no layout and no words.
 *
 * See `src/components/GarmentGlyph.jsx` for the tile-sized reference.
 */
export default function GarmentSprite() {
  return (
    <div className="garment-sprite" aria-hidden="true" dangerouslySetInnerHTML={{ __html: GARMENT_SPRITE }} />
  );
}
