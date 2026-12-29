import { motion } from "framer-motion";
import FigureSketch from "./art/FigureSketch.jsx";
import { StepFrame, stepMotion } from "./Chrome.jsx";

/**
 * Step 1 — the four body blocks. Picking one animates the whole menu out; the parent
 * swaps in step 2 through <AnimatePresence mode="wait">.
 */
export default function StepFigure({ figures, onPick }) {
  return (
    <StepFrame
      step={1}
      kicker="First, the body"
      title="Whose garment shall we cut?"
      subtitle="Four blocks, each drafted from a different shoulder line. Choose the one you will dress — the atelier will do the rest."
      aside={<span className="pill">6 dummy garments per block · no backend</span>}
    >
      <motion.div className="grid grid-4" variants={{ show: { transition: { staggerChildren: 0.08 } } }} initial="hidden" animate="show">
        {figures.map((figure, i) => (
          <motion.button
            key={figure.id}
            type="button"
            className="card figure-card"
            style={{ "--accent": figure.accent, "--ink": figure.ink }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -10 }}
            whileTap={{ scale: 0.975 }}
            onClick={() => onPick(figure)}
            aria-label={`Choose ${figure.label}`}
          >
            <span className="card-glow" />
            <span className="card-index">{["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ"][i]}</span>
            <div className="figure-stage">
              <FigureSketch kind={figure.kind} accent={figure.accent} ink={figure.ink} />
            </div>
            <div className="card-text">
              <p className="card-rank">{figure.rank}</p>
              <h3>{figure.label}</h3>
              <p className="card-blurb">{figure.blurb}</p>
            </div>
            <span className="card-cta">
              Enter the fitting room <span aria-hidden="true">→</span>
            </span>
          </motion.button>
        ))}
      </motion.div>
    </StepFrame>
  );
}
