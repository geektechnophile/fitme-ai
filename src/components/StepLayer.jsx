import { motion } from "framer-motion";
import LayerSketch from "./art/LayerSketch.jsx";
import { StepFrame, stepMotion } from "./Chrome.jsx";

/**
 * Step 2 — inner or outer. The layer decides the block rules downstream, so it is
 * asked before the garment list is fetched.
 */
export default function StepLayer({ figure, layers, onPick, onBack }) {
  return (
    <StepFrame
      step={2}
      kicker={`Dressing the ${figure.label.toLowerCase()}`}
      title="Which layer sits on the body?"
      subtitle="Inner layers keep close to the skin with a small allowance. Outer layers are drafted over a block, with room to move and a wider seam."
      aside={<span className="pill">{figure.label} · {figure.rank}</span>}
      onBack={onBack}
      backLabel="Change the body"
    >
      <motion.div className="grid grid-2" variants={{ show: { transition: { staggerChildren: 0.1 } } }} initial="hidden" animate="show">
        {layers.map((layer, i) => (
          <motion.button
            key={layer.id}
            type="button"
            className="card layer-card"
            style={{ "--accent": figure.accent, "--ink": figure.ink }}
            variants={stepMotion.item}
            custom={i}
            whileHover={{ y: -8 }}
            whileTap={{ scale: 0.98 }}
            onClick={() => onPick(layer)}
            aria-label={`Choose ${layer.label}`}
          >
            <span className="card-glow" />
            <div className="layer-stage">
              <LayerSketch layer={layer.id} accent={figure.accent} ink={figure.ink} active />
            </div>
            <div className="card-text">
              <p className="card-rank">
                <span className="layer-sigil">{layer.sigil}</span> Layer {i + 1}
              </p>
              <h3>{layer.label}</h3>
              <p className="card-blurb">{layer.blurb}</p>
              <p className="card-hint">{layer.hint}</p>
            </div>
            <span className="card-cta">
              Open the ten <span aria-hidden="true">→</span>
            </span>
          </motion.button>
        ))}
      </motion.div>
    </StepFrame>
  );
}
