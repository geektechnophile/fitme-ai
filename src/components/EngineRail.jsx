/**
 * The drafting-source picker.
 *
 * Three rendered tiles, no words: the atelier's own block room, FreeSewing core, and the
 * Seamly2D file path. Each is a real button with `aria-pressed`, so the choice is
 * announced and testable even though nothing on screen is labelled.
 *
 * It sits on the drafting screen only — no header, no menu, no progress trail.
 */

import { motion } from "framer-motion";
import { ENGINES } from "../engines/index.js";
import { engineIcon } from "../data/icons.js";
import { IconCompass } from "./Icons.jsx";

export default function EngineRail({ engineId, onPick, busy = false }) {
  return (
    <motion.div
      className="engine-rail"
      role="group"
      aria-label="Drafting source"
      data-engine-rail="3"
      initial={false}
      animate={{ x: 0 }}
      transition={{ duration: 0.3 }}
    >
      {ENGINES.map((engine, i) => {
        const icon = engineIcon(engine.id);
        const active = engine.id === engineId;
        return (
          <motion.button
            key={engine.id}
            type="button"
            className={`engine-tile${active ? " is-active" : ""}`}
            aria-pressed={active}
            aria-label={`Draft with ${engine.label}`}
            title={engine.label}
            onClick={() => onPick(engine.id)}
            data-engine={engine.id}
            initial={false}
            animate={{ y: 0 }}
            transition={{ duration: 0.28, delay: 0.05 + i * 0.05 }}
            whileHover={{ y: -3 }}
            whileTap={{ scale: 0.94 }}
          >
            {icon ? <img src={icon} alt="" draggable="false" /> : <IconCompass />}
            <span className="engine-tick" aria-hidden="true" />
          </motion.button>
        );
      })}
      <span className={`engine-busy${busy ? " is-on" : ""}`} aria-hidden="true">
        <IconCompass />
      </span>
    </motion.div>
  );
}
