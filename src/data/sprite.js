/**
 * The garment sprite — the traced studies behind `docs/garment-drawer.png`.
 *
 * `src/assets/garment-sprite.svg` is 100 symbols (25 innerwear + 25 outerwear, each at the two
 * body proportions the drawer used), 650 kB of traced paths. It is **not** part of the page: the
 * board's front and back are sewn from the drafted panels (`src/lib/stitch.js`), so shipping the
 * sprite to the browser only cost bytes. It lives here, imported by the checks and the QA sheet
 * (`scripts/sprite-sheet.mjs`), and by nothing the app loads.
 *
 * The symbol name is `g-<layer>-<glyph>-<adult|child>`: the catalogue has 500 garments and the
 * wardrobe 50 studies per proportion, so a glyph names the *block* a garment is cut from, not
 * the SKU.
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
