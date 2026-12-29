import { motion } from "framer-motion";
import { FIGURE_ICONS } from "../data/icons.js";
import { StepFrame, stepMotion } from "./Chrome.jsx";

/**
 * Step 1 — the four body blocks, as photo-real 3D mannequin renders on transparent
 * ground. No captions: the object is the label. Picking one animates the menu out.
 */
export default function StepFigure({ figures, onPick }) {
  return (
    <StepFrame step={1} label="Choose a body" aside={<span className="pill" aria-hidden="true" />}>
      <motion.div className="grid grid-4" variants={{ show: { transition: { staggerChildren: 0.08 } } }} initial="hidden" animate="show">
        {figures.map((figure, i) => (
          <motion.button
            key={figure.id}
            type="button"
            className="card icon-card figure-card"
            style={{ "--accent": figure.accent }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -10 }}
            whileTap={{ scale: 0.975 }}
            onClick={() => onPick(figure)}
            aria-label={`Choose the ${figure.label} body`}
            title={figure.label}
          >
            <span className="card-glow" />
            <span className="icon-stage">
              <span className="icon-halo" aria-hidden="true" />
              <motion.img
                src={FIGURE_ICONS[figure.id]}
                alt=""
                draggable="false"
                initial={{ opacity: 0, scale: 0.94 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ duration: 0.6, delay: 0.1 + i * 0.06 }}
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
