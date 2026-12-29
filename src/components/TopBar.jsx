import { motion } from "framer-motion";
import { SKETCH_ENGINE_ICONS } from "../data/icons.js";
import { AGENTS } from "../agents/orchestra.js";
import { IconCheck, IconGenerate } from "./Icons.jsx";

/**
 * The top bar: which source drafts it, and the press that drafts.
 *
 * Two source studies (FreeSewing's compass, Seamly Lite's rolled pattern) behave as a radio
 * group — one is always armed — and the generate icon runs the studio with the armed one.
 *
 * The four stations ride along in the bar rather than taking a screen of their own: the board
 * is the result, and the department only needs to be legible while it works. Each node is a
 * dot that lights, ticks, and stays ticked, so a run can be watched from the corner of the eye.
 */
export default function TopBar({ engines, engineId, onEngine, onGenerate, canGenerate, running, stages = [], draft = null }) {
  const statusOf = (id) => stages.find((s) => s.id === id)?.status || "idle";
  const ready = canGenerate && !running;

  return (
    <header className="bar bar-top">
      <div className="sources" role="radiogroup" aria-label="Drafting source">
        {engines.map((engine) => {
          const on = engine.id === engineId;
          return (
            <motion.button
              key={engine.id}
              type="button"
              role="radio"
              aria-checked={on}
              className={`source${on ? " is-on" : ""}`}
              data-engine={engine.id}
              aria-label={`Draft with ${engine.label}${on ? " (armed)" : ""}`}
              title={engine.label}
              onClick={() => onEngine(engine.id)}
              whileHover={{ y: -2 }}
              whileTap={{ scale: 0.96 }}
            >
              <img src={SKETCH_ENGINE_ICONS[engine.id]} alt="" draggable="false" />
            </motion.button>
          );
        })}
      </div>

      <motion.button
        type="button"
        className={`generate${running ? " is-running" : ""}${ready ? " is-ready" : ""}`}
        onClick={onGenerate}
        disabled={!ready}
        aria-label={running ? "Drafting — the studio is working" : canGenerate ? "Generate the 2D pattern" : "Choose a garment first"}
        title={running ? "Drafting…" : "Generate"}
        whileHover={ready ? { y: -2 } : undefined}
        whileTap={ready ? { scale: 0.95 } : undefined}
      >
        <span className="generate-icon" aria-hidden="true">
          <IconGenerate />
        </span>
        <span className="generate-rule" aria-hidden="true" />
      </motion.button>

      <ol className={`chain${running ? " is-live" : ""}`} aria-hidden="true">
        {AGENTS.map((agent) => {
          const status = statusOf(agent.id);
          const done = status === "done" || (draft && status === "idle");
          return (
            <li key={agent.id} className={`chain-node is-${status === "done" ? "done" : status === "idle" ? "idle" : "busy"}`}>
              <span className="chain-dot">{done && status === "done" ? <IconCheck /> : null}</span>
              <span className="chain-line" />
            </li>
          );
        })}
      </ol>
    </header>
  );
}
