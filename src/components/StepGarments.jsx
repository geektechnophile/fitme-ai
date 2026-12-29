import { AnimatePresence, motion } from "framer-motion";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { StepFrame, stepMotion } from "./Chrome.jsx";

function Difficulty({ value, accent }) {
  return (
    <span className="pips" title={`Difficulty ${value} of 5`} aria-label={`Difficulty ${value} of 5`}>
      {[1, 2, 3, 4, 5].map((n) => (
        <svg key={n} viewBox="0 0 10 10" className={n <= value ? "pip on" : "pip"} aria-hidden="true">
          <path d="M5 0 L10 5 L5 10 L0 5 Z" fill={n <= value ? accent : "transparent"} stroke={accent} strokeOpacity="0.5" strokeWidth="0.8" />
        </svg>
      ))}
    </span>
  );
}

function LoadingShroud({ figure, layer }) {
  return (
    <motion.div
      className="shroud"
      style={{ "--accent": figure.accent }}
      initial={{ opacity: 0, scale: 0.98 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0, scale: 0.98 }}
      transition={{ duration: 0.3 }}
    >
      <div className="shroud-rings">
        {[0, 1, 2].map((n) => (
          <motion.span
            key={n}
            className="ring"
            animate={{ rotate: n % 2 ? -360 : 360 }}
            transition={{ duration: 6 + n * 3, repeat: Infinity, ease: "linear" }}
            style={{ inset: n * 12 }}
          />
        ))}
        <motion.span className="shroud-core" animate={{ opacity: [0.4, 1, 0.4] }} transition={{ duration: 1.8, repeat: Infinity }}>
          ✦
        </motion.span>
      </div>
      <p className="shroud-title">Waking the rack…</p>
      <p className="shroud-line">
        <code>{`GET /api/garments?figure=${figure.id}&layer=${layer.id}`}</code>
      </p>
      <p className="shroud-note">mocked locally — the resolver answers in a moment</p>
    </motion.div>
  );
}

/**
 * Step 3 — the ten garments for this body + layer. Ten dummy records come back from
 * the in-page resolver; each tile carries its own hand-drawn sketch.
 */
export default function StepGarments({ figure, layer, garments, loading, onPick, onBack }) {
  return (
    <StepFrame
      step={3}
      kicker={`${figure.label} · ${layer.label}`}
      title="Ten garments hang on the rack"
      subtitle="Dummy catalogue, deterministic seed: the same body and layer always return these ten, with the same houses and fabrics behind them."
      aside={<span className="pill">{garments.length || 10} records · seed stable</span>}
      onBack={onBack}
      backLabel="Change the layer"
    >
      <AnimatePresence mode="wait">
        {loading ? (
          <LoadingShroud key="loading" figure={figure} layer={layer} />
        ) : (
          <motion.div
            key="rack"
            className="grid grid-5"
            variants={{ show: { transition: { staggerChildren: 0.045 } } }}
            initial="hidden"
            animate="show"
            exit={{ opacity: 0, y: -20 }}
          >
            {garments.map((garment, i) => (
              <motion.button
                key={garment.id}
                type="button"
                className="card rack-card"
                style={{ "--accent": garment.accent, "--ink": garment.ink }}
                variants={stepMotion.item}
                custom={i}
                whileHover={{ y: -7, rotate: i % 2 ? 0.6 : -0.6 }}
                whileTap={{ scale: 0.98 }}
                onClick={() => onPick(garment)}
                aria-label={`${garment.name}, ${garment.fabric}`}
              >
                <span className="card-glow" />
                <span className="card-index">{String(i + 1).padStart(2, "0")}</span>
                <div className="rack-stage">
                  <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost={false} animate={false} />
                </div>
                <div className="card-text">
                  <h3 className="rack-name">{garment.name}</h3>
                  <p className="rack-house">{garment.house}</p>
                  <p className="rack-fabric">{garment.fabric}</p>
                </div>
                <div className="rack-foot">
                  <Difficulty value={garment.difficulty} accent={garment.accent} />
                  <span className="rack-parts">{garment.pattern.panels.length} pcs</span>
                </div>
              </motion.button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </StepFrame>
  );
}
