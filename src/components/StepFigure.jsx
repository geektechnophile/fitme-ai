import { motion } from "framer-motion";
import { FIGURE_SCALE, SKETCH_FIGURE_ICONS } from "../data/icons.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

/**
 * Step 1 — the ten bodies, as **thumbnail-size graphite studies**.
 *
 * Five age bands × two genders, drawn on four studies: the sketch shows a proportion (child
 * or adult) and the tile scales it by the band, so a toddler is small in the frame and a man
 * fills it. The chooser stays the size of a card in a pattern drawer, not a poster. Nothing
 * is captioned; the name is in the `aria-label`/`title` only.
 */
export default function StepFigure({ figures, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: figures.length, wideCols: 5, narrowCols: 3, zoom, max: 150 });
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
              <img
                src={SKETCH_FIGURE_ICONS[figure.id]}
                alt=""
                draggable="false"
                style={{ transform: `scale(${FIGURE_SCALE[figure.id] ?? 1})` }}
              />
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
