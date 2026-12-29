import { motion } from "framer-motion";
import { SKETCH_ENGINE_ICONS } from "../data/icons.js";
import { OFFERED_ENGINES, engineById } from "../engines/index.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/**
 * Step 3 — who drafts it.
 *
 * Two icons, nothing else: the brass compass is **FreeSewing**, the rolled pattern tied with
 * twine is **Seamly Lite**. Pressing one hands the body and the layer to the studio, which
 * sends the matching agent to do the work.
 */
export default function StepEngine({ figure, layer, onPick, zoom = 1 }) {
  const engines = OFFERED_ENGINES.map((id) => engineById(id));
  const { ref, style } = useFitTiles({ count: engines.length, wideCols: 2, zoom, max: 250 });

  return (
    <motion.section className="step" aria-label="Choose a drafting source" {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid thumb-grid"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.1 } } }}
        initial="hidden"
        animate="show"
      >
        {engines.map((engine, i) => (
          <motion.button
            key={engine.id}
            type="button"
            className="card thumb-card engine-thumb"
            style={{ "--accent": figure?.accent || "#a33427" }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -5 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => onPick(engine.id)}
            aria-label={`Draft with ${engine.label}${layer ? ` for the ${layer.label}` : ""}`}
            title={engine.label}
            data-engine={engine.id}
          >
            <span className="card-glow" />
            <span className="thumb-icon">
              <img src={SKETCH_ENGINE_ICONS[engine.id]} alt="" draggable="false" />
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
