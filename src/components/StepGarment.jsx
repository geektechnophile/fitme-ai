import { motion } from "framer-motion";
import { LAYER_NAMES } from "../data/garments.js";
import { garmentSymbol } from "../data/icons.js";
import GarmentGlyph from "./GarmentGlyph.jsx";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/**
 * Step 3 — the drawer.
 *
 * Twenty garments, chosen for the body and the layer that were pressed before it: twenty
 * small garments drawn from one sprite, five to a row, so the whole rack is on screen at
 * once. Nothing is captioned — the garment's name is in the `aria-label`/`title`
 * and on the sheet it produces.
 *
 * The press matters: it is the *garment* that decides what gets cut. The studio's
 * supervisor reads the garment's block and numbers from this choice, and the twenty
 * patterns behind these twenty icons are twenty distinct cuts.
 */
export default function StepGarment({ figure, layer, garments, onPick, zoom = 1 }) {
  // five to a row on a board, four on a phone: the whole rack stays visible
  const { ref, style } = useFitTiles({ count: garments.length, wideCols: 5, narrowCols: 4, zoom, max: 150, min: 40 });
  const layerName = LAYER_NAMES[layer?.id] || "garment";

  return (
    <motion.section className="step" aria-label={`Choose a ${layerName}`} {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid thumb-grid garment-grid"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.025 } } }}
        initial="hidden"
        animate="show"
      >
        {garments.map((garment, i) => (
          <motion.button
            key={garment.id}
            type="button"
            className="card thumb-card garment-thumb"
            style={{ "--accent": figure?.accent || "#a33427" }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -4 }}
            whileTap={{ scale: 0.96 }}
            onClick={() => onPick(garment)}
            aria-label={`Choose the ${garment.name}`}
            title={garment.name}
            data-garment={garment.slug}
            data-kind={garment.kind}
            data-layer={layer?.id}
          >
            <span className="card-glow" />
            <span className="thumb-icon">
              <GarmentGlyph symbol={garmentSymbol(garment.figureId, garment.layerId, garment.glyph)} />
            </span>
            <span className="pick-mark" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
          </motion.button>
        ))}
      </motion.div>
    </motion.section>
  );
}
