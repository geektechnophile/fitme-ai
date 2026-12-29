import { motion } from "framer-motion";
import { SKETCH_FIGURE_ICONS } from "../data/icons.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/**
 * Step 1 — the four bodies, as **thumbnail-size graphite studies**.
 *
 * The chooser is deliberately small on the page: these are the size of a card in a pattern
 * drawer, not posters. Nothing is captioned; the name is in the `aria-label`/`title` only.
 */
export default function StepFigure({ figures, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: figures.length, wideCols: 4, zoom, max: 168 });
  return (
    <motion.section className="step" aria-label="Choose a body" {...stepMotion.step}>
      <motion.div
        ref={ref}
        className="grid thumb-grid"
        style={style}
        variants={{ show: { transition: { staggerChildren: 0.06 } } }}
        initial="hidden"
        animate="show"
      >
        {figures.map((figure, i) => (
          <motion.button
            key={figure.id}
            type="button"
            className="card thumb-card figure-thumb"
            style={{ "--accent": figure.accent }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -5 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => onPick(figure)}
            aria-label={`Choose the ${figure.label} body`}
            title={figure.label}
            data-kind={figure.id}
          >
            <span className="card-glow" />
            <span className="thumb-icon">
              <img src={SKETCH_FIGURE_ICONS[figure.id]} alt="" draggable="false" />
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
