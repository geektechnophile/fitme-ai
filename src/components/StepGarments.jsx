import { AnimatePresence, motion } from "framer-motion";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { garmentIcon } from "../data/icons.js";
import { StepFrame, stepMotion } from "./Chrome.jsx";

function LoadingShroud({ figure }) {
  return (
    <motion.div
      className="shroud"
      style={{ "--accent": figure?.accent || "#c9a227" }}
      role="status"
      aria-label="Fetching the rack"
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
        <motion.span className="shroud-core" animate={{ opacity: [0.4, 1, 0.4] }} transition={{ duration: 1.8, repeat: Infinity }} aria-hidden="true">
          ✦
        </motion.span>
      </div>
    </motion.div>
  );
}

/**
 * Step 3 — the ten garments for this body + layer, each a photo-real render standing on
 * its own plinth. Nothing is written on the tile; the object carries the meaning.
 */
export default function StepGarments({ figure, layer, garments, loading, onPick, onBack }) {
  return (
    <StepFrame step={3} label="Choose a garment" onBack={onBack} aside={<span className="pill" aria-hidden="true" />}>
      <AnimatePresence mode="wait">
        {loading ? (
          <LoadingShroud key="loading" figure={figure} />
        ) : (
          <motion.div
            key="rack"
            className="grid grid-5"
            variants={{ show: { transition: { staggerChildren: 0.045 } } }}
            initial="hidden"
            animate="show"
            exit={{ opacity: 0, y: -20 }}
          >
            {garments.map((garment, i) => {
              const icon = garmentIcon(garment.kind);
              return (
                <motion.button
                  key={garment.id}
                  type="button"
                  className="card icon-card rack-card"
                  style={{ "--accent": garment.accent }}
                  variants={stepMotion.item}
                  custom={i}
                  whileHover={{ y: -7, rotate: i % 2 ? 0.6 : -0.6 }}
                  whileTap={{ scale: 0.98 }}
                  onClick={() => onPick(garment)}
                  aria-label={`${garment.name} — ${garment.fabric}, ${garment.house}`}
                  title={garment.name}
                >
                  <span className="card-glow" />
                  <span className="icon-stage rack">
                    <span className="icon-halo" aria-hidden="true" />
                    {icon ? (
                      <img src={icon} alt="" draggable="false" />
                    ) : (
                      <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost={false} animate={false} />
                    )}
                  </span>
                </motion.button>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </StepFrame>
  );
}
