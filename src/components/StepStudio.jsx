import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import { IconCheck, IconCopy, IconSave, IconZoom } from "./Icons.jsx";
import { AGENTS } from "../agents/orchestra.js";
import { stepMotion } from "./motion.js";

/**
 * Step 4 — the studio.
 *
 * Top: the department, four stations in order (supervisor → drafting agent → validator →
 * release). Each lights as its agent works; the sheet is not offered until the validator
 * has stamped it.
 *
 * Bottom: **the output icon** — a live miniature of the drafted sheet, drawn from the
 * panels the agents actually produced. Pressing it opens the production sheet at full
 * size. Nothing on this screen is captioned: the chain is glyphs, the output is the
 * drawing, and the garment's name lives in the `aria-label` and the sheet's title block.
 */
export default function StepStudio({
  garment,
  draft,
  stages = [],
  running = false,
  onOpen,
  onCopy,
  copyState,
  onSave,
}) {
  const statusOf = (id) => stages.find((s) => s.id === id)?.status || "idle";
  const verdict = draft?.verdict;
  const label = garment
    ? `${garment.name} · ${draft ? `${verdict?.stamp ?? "draft"}` : running ? "in the studio" : "no draft"}`
    : "Studio";

  return (
    <motion.section className="step studio" aria-label="Studio output" {...stepMotion.step}>
      <ol className="chain" aria-hidden="true">
        {AGENTS.map((agent) => {
          const status = statusOf(agent.id);
          const done = status === "done";
          return (
            <li key={agent.id} className={`chain-node is-${done ? "done" : status === "idle" ? "idle" : "busy"}`}>
              <span className="chain-dot">{done ? <IconCheck /> : null}</span>
              <span className="chain-line" />
            </li>
          );
        })}
      </ol>

      <div className="output-wrap">
        <motion.button
          type="button"
          className={`output-tile${draft ? " is-ready" : ""}`}
          onClick={() => draft && onOpen("pattern")}
          disabled={!draft}
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.32, ease: (t) => Math.min(1, Math.floor(t * 6) / 6) }}
          whileHover={draft ? { y: -5 } : undefined}
          whileTap={draft ? { scale: 0.985 } : undefined}
          aria-label={draft ? `Open the ${garment?.name} production sheet — ${verdict?.stamp ?? "stamped"}` : label}
          title={draft ? "Open the production sheet" : "Drafting"}
        >
          {draft ? (
            <span className="output-sheet">
              <PatternSheet
                garment={garment}
                panels={draft.panels}
                measurements={draft.garment?.measurements}
                source={draft.engine?.code}
                draftNote={draft.meta?.stamp}
                agent={{
                  passes: draft.attempts,
                  checks: `${draft.audit.checks.filter((c) => c.pass).length}/${draft.audit.checks.length}`,
                }}
                stamp={verdict?.stamp}
                released={verdict?.pass && draft?.audit?.pass}
                checks={verdict?.checks}
                instant
              />
            </span>
          ) : (
            <span className="output-scan" aria-hidden="true">
              {Array.from({ length: 12 }, (_, i) => (
                <i key={i} style={{ animationDelay: `${i * 90}ms` }} />
              ))}
            </span>
          )}
          {draft && (
            <span className="tile-zoom" aria-hidden="true">
              <IconZoom />
            </span>
          )}
        </motion.button>

        <div className="studio-seals">
          {draft?.files && (
            <button
              type="button"
              className="copy-seal save-seal"
              onClick={onSave}
              aria-label="Save the Seamly .val and .smis files"
              title="Save the Seamly files"
            >
              <span className="seal-icon" aria-hidden="true">
                <IconSave />
              </span>
            </button>
          )}
          <button
            type="button"
            className={`copy-seal${copyState === "done" ? " is-done" : ""}`}
            onClick={onCopy}
            aria-label={copyState === "done" ? "Debug bundle copied" : "Copy debug log"}
            title="Copy debug log"
          >
            <span className="seal-icon" aria-hidden="true">
              {copyState === "done" ? <IconCheck /> : <IconCopy />}
            </span>
          </button>
        </div>
      </div>
    </motion.section>
  );
}
