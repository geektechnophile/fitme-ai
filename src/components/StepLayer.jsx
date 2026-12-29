import { motion } from "framer-motion";
import { LAYER_ICONS } from "../data/icons.js";
import { StepFrame, stepMotion } from "./Chrome.jsx";

/**
 * Step 2 — inner or outer, as two renders: a folded stack of base layers and a heavy
 * hooded mantle. The choice changes the block rules downstream.
 */
export default function StepLayer({ figure, layers, onPick, onBack }) {
  return (
    <StepFrame step={2} label="Choose a layer" onBack={onBack} aside={<span className="pill" aria-hidden="true" />}>
      <motion.div className="grid grid-2" variants={{ show: { transition: { staggerChildren: 0.1 } } }} initial="hidden" animate="show">
        {layers.map((layer, i) => (
          <motion.button
            key={layer.id}
            type="button"
            className="card icon-card layer-card"
            style={{ "--accent": figure?.accent || "#c9a227" }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -8 }}
            whileTap={{ scale: 0.98 }}
            onClick={() => onPick(layer)}
            aria-label={`Choose the ${layer.label}`}
            title={layer.label}
          >
            <span className="card-glow" />
            <span className="icon-stage wide">
              <span className="icon-halo" aria-hidden="true" />
              <motion.img
                src={LAYER_ICONS[layer.id]}
                alt=""
                draggable="false"
                initial={{ opacity: 0, scale: 0.94 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.6, delay: 0.1 + i * 0.08 }}
              />
            </span>
            <span className="card-cta" aria-hidden="true">
              <i />
            </span>
          </motion.button>
        ))}
      </motion.div>
    </StepFrame>
  );
}
