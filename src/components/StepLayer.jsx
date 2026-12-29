import { motion } from "framer-motion";
import { SKETCH_LAYER_ICONS } from "../data/icons.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/**
 * Step 2 — innerwear or outerwear, as two graphite studies at thumbnail size.
 * Inner is the base layer you actually wear; outer is the mantle over it.
 */
export default function StepLayer({ figure, layers, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: layers.length, wideCols: 2, zoom, max: 236 });
  return (
    <motion.section className="step" aria-label="Choose a layer" {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid thumb-grid"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.08 } } }}
        initial="hidden"
        animate="show"
      >
        {layers.map((layer, i) => (
          <motion.button
            key={layer.id}
            type="button"
            className="card thumb-card layer-thumb"
            style={{ "--accent": figure?.accent || "#a33427" }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -5 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => onPick(layer)}
            aria-label={`Choose the ${layer.label}`}
            title={layer.label}
            data-kind={layer.id}
          >
            <span className="card-glow" />
            <span className="thumb-icon">
              <img src={SKETCH_LAYER_ICONS[layer.id]} alt="" draggable="false" />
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
