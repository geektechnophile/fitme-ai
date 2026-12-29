import { motion } from "framer-motion";
import { FIGURE_ICONS } from "../data/icons.js";
import { stepMotion } from "./motion.js";

/**
 * Step 1 — four body blocks as photo-real renders. Full-bleed grid, no chrome:
 * no title bar, no captions, no navigation. The whole image always fits the screen.
 */
export default function StepFigure({ figures, onPick }) {
  return (
    <motion.section className="step" aria-label="Choose a body" {...stepMotion.step}>
      <motion.div className="grid grid-4" variants={{ show: { transition: { staggerChildren: 0.06 } } }} initial="hidden" animate="show">
        {figures.map((figure, i) => (
          <motion.button
            key={figure.id}
            type="button"
            className="card figure-card"
            style={{ "--accent": figure.accent }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -6 }}
            whileTap={{ scale: 0.97 }}
            onClick={() => onPick(figure)}
            aria-label={`Choose the ${figure.label} body`}
            title={figure.label}
          >
            <span className="card-glow" />
            <span className="stage-icon">
              <span className="dither" aria-hidden="true" />
              <img src={FIGURE_ICONS[figure.id]} alt="" draggable="false" />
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
