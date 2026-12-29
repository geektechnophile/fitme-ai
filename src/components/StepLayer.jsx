import { motion } from "framer-motion";
import { LAYER_ICONS } from "../data/icons.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/** Step 2 — inner or outer, as two renders. */
export default function StepLayer({ figure, layers, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: layers.length, wideCols: 2, zoom });
  return (
    <motion.section className="step" aria-label="Choose a layer" {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.08 } } }}
        initial="hidden"
        animate="show"
      >
        {layers.map((layer, i) => (
          <motion.button
            key={layer.id}
            type="button"
            className="card layer-card"
            style={{ "--accent": figure?.accent || "#ffd23f" }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -6 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => onPick(layer)}
            aria-label={`Choose the ${layer.label}`}
            title={layer.label}
          >
            <span className="card-glow" />
            <span className="stage-icon">
              <img src={LAYER_ICONS[layer.id]} alt="" draggable="false" />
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
