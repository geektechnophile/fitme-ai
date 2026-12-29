/**
 * One garment, drawn from the sprite.
 *
 * `symbol` is `g-<layer>-<slug>-<adult|child>` — the sprite's 100 symbols are 50 studies at
 * its own two proportions, so a `<use>` is all a tile needs. Nothing is fetched: the paths
 * are already in the page (see `GarmentSprite`), and the viewBox matches the traced canvas.
 */
export default function GarmentGlyph({ symbol, className = "garment-glyph" }) {
  return (
    <svg className={className} viewBox="0 0 384 384" aria-hidden="true" focusable="false">
      <use href={`#${symbol}`} />
    </svg>
  );
}
