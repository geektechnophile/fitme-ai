import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { IconCheck, IconCopy, IconSave, IconZoom } from "./Icons.jsx";
import EngineRail from "./EngineRail.jsx";
import { garmentBackIcon, garmentIcon } from "../data/icons.js";
import { stepMotion } from "./motion.js";

/**
 * Step 4 — the drafting sheet and three plates (pattern, front, back) that each open
 * their own popup, plus the copy seal. Sized so the sheet and the plates share the
 * viewport instead of scrolling.
 */
export default function StepPattern({
  garment,
  onOpen,
  onCopy,
  copyState,
  engineId,
  onEngine,
  busy = false,
  draft = null,
  onSave,
}) {
  const icon = garmentIcon(garment.kind);
  const backIcon = garmentBackIcon(garment.kind);

  const panels = draft?.panels || null;
  const fit = draft?.garment?.measurements || null;
  const sourceCode = draft?.engine?.code || "ATELIER";
  const agentNote = draft
    ? { passes: draft.attempts, checks: `${draft.audit.checks.filter((c) => c.pass).length}/${draft.audit.checks.length}` }
    : null;

  const plates = [
    {
      id: "pattern",
      caption: "Pattern block",
      body: <PatternSheet garment={garment} panels={panels} source={sourceCode} agent={agentNote} measurements={fit} instant />,
    },
    {
      id: "front",
      caption: "Front view",
      body: icon ? (
        <img src={icon} alt="" draggable="false" />
      ) : (
        <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost animate={false} />
      ),
    },
    {
      id: "back",
      caption: "Back view",
      body: backIcon ? (
        <img src={backIcon} alt="" draggable="false" />
      ) : (
        <GarmentSketch kind={garment.kind} side="back" accent={garment.accent} ink={garment.ink} ghost animate={false} />
      ),
    },
  ];

  return (
    <motion.section className="step" aria-label="Read the draft" {...stepMotion.step}>
      <div className="draft-layout">
        <EngineRail engineId={engineId} onPick={onEngine} busy={busy} />

        <motion.div
          className="sheet-card"
          style={{ "--accent": garment.accent }}
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.35, ease: (t) => Math.min(1, Math.floor(t * 6) / 6) }}
          onClick={() => onOpen("pattern")}
          role="button"
          tabIndex={0}
          onKeyDown={(event) => (event.key === "Enter" || event.key === " ") && onOpen("pattern")}
          aria-label="Open the pattern sheet"
        >
          <PatternSheet garment={garment} panels={panels} source={sourceCode} agent={agentNote} measurements={fit} />
          <span className="sheet-zoom" aria-hidden="true">
            <IconZoom />
          </span>
        </motion.div>

        <div className="draft-side">
          <div className="tiles">
            {plates.map((plate, i) => (
              <motion.button
                key={plate.id}
                type="button"
                className="tile"
                style={{ "--accent": garment.accent }}
                onClick={() => onOpen(plate.id)}
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.32, delay: 0.08 + i * 0.06, ease: (t) => Math.min(1, Math.floor(t * 6) / 6) }}
                whileHover={{ y: -5 }}
                whileTap={{ scale: 0.97 }}
                aria-label={`Open the ${plate.caption}`}
                title={plate.caption}
              >
                <span className="tile-glyph">{plate.body}</span>
                <span className="tile-zoom" aria-hidden="true">
                  <IconZoom />
                </span>
              </motion.button>
            ))}
          </div>

          {draft?.files && (
            <button
              type="button"
              className="copy-seal save-seal"
              onClick={onSave}
              aria-label="Save the Seamly2D .val and .smis files"
              title="Save the Seamly2D pattern files"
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
