import { AnimatePresence, motion } from "framer-motion";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { garmentIcon } from "../data/icons.js";
import { stepMotion } from "./motion.js";
import { useFitTiles } from "./useFitTiles.js";

function Loading({ accent }) {
  return (
    <motion.div className="loading" style={{ "--accent": accent }} role="status" aria-label="Fetching the rack" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      {[0, 1, 2, 3].map((n) => (
        <motion.span
          key={n}
          className="load-cell"
          animate={{ opacity: [0.2, 1, 0.2] }}
          transition={{ duration: 1.1, repeat: Infinity, delay: n * 0.14, ease: "linear" }}
        />
      ))}
    </motion.div>
  );
}

/** Step 3 — ten garments, five by two, sized to the viewport. */
export default function StepGarments({ figure, layer, garments, loading, onPick, zoom = 1 }) {
  const { ref, style } = useFitTiles({ count: garments.length || 10, wideCols: 5, zoom });
  return (
    <motion.section className="step" aria-label="Choose a garment" {...stepMotion.step}>
      <AnimatePresence mode="wait">
        {loading ? (
          <Loading key="loading" accent={figure?.accent} />
        ) : (
          <motion.div
            key="rack"
            ref={ref}
            className="grid"
            style={style}
            variants={{ show: { transition: { staggerChildren: 0.035 } } }}
            initial="hidden"
            animate="show"
            exit={{ opacity: 0 }}
          >
            {garments.map((garment, i) => {
              const icon = garmentIcon(garment.kind);
              return (
                <motion.button
                  key={garment.id}
                  type="button"
                  className="card rack-card"
                  style={{ "--accent": garment.accent }}
                  variants={stepMotion.item}
                  custom={i}
                  whileHover={{ y: -5 }}
                  whileTap={{ scale: 0.97 }}
                  onClick={() => onPick(garment)}
                  aria-label={`${garment.name} — ${garment.fabric}, ${garment.house}`}
                  title={garment.name}
                >
                  <span className="card-glow" />
                  <span className="stage-icon">
                          {icon ? <img src={icon} alt="" draggable="false" /> : <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost={false} animate={false} />}
                  </span>
                  <span className="pick-mark" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                </motion.button>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </motion.section>
  );
}
