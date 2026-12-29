import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { IconCheck, IconCopy, IconZoom } from "./Icons.jsx";
import { garmentIcon } from "../data/icons.js";
import { StepFrame } from "./Chrome.jsx";

/**
 * Step 4 — the drafting sheet, and three plates that each open their own popup:
 * the pattern block, the front view, the back view. The copy seal hands over the
 * debug bundle. Every control is an icon; nothing is captioned.
 */
export default function StepPattern({ figure, garment, onOpen, onCopy, copyState, onBack }) {
  const icon = garmentIcon(garment.kind);

  const plates = [
    {
      id: "pattern",
      caption: "Pattern block",
      body: <PatternSheet garment={garment} compact />,
    },
    {
      id: "front",
      caption: "Front view",
      body: icon ? <img src={icon} alt="" draggable="false" /> : <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost animate={false} />,
    },
    {
      id: "back",
      caption: "Back view",
      body: icon ? (
        <img src={icon} alt="" draggable="false" className="mirrored" />
      ) : (
        <GarmentSketch kind={garment.kind} side="back" accent={garment.accent} ink={garment.ink} ghost animate={false} />
      ),
    },
  ];

  return (
    <StepFrame step={4} label="Read the draft" onBack={onBack} aside={<span className="pill" aria-hidden="true" />}>
      <div className="draft-layout">
        <motion.div
          className="sheet-card"
          style={{ "--accent": garment.accent }}
          initial={{ opacity: 0, rotate: -1.2, y: 24 }}
          animate={{ opacity: 1, rotate: 0, y: 0 }}
          transition={{ type: "spring", stiffness: 140, damping: 20 }}
          onClick={() => onOpen("pattern")}
          role="button"
          tabIndex={0}
          onKeyDown={(event) => (event.key === "Enter" || event.key === " ") && onOpen("pattern")}
          aria-label="Open the pattern sheet"
        >
          <div className="sheet-scroll">
            <PatternSheet garment={garment} />
          </div>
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
                initial={{ opacity: 0, y: 18 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.12 + i * 0.08, type: "spring", stiffness: 200, damping: 22 }}
                whileHover={{ y: -6 }}
                whileTap={{ scale: 0.97 }}
                aria-label={`Open the ${plate.caption}`}
                title={plate.caption}
              >
                <span className="tile-frame" />
                <span className="tile-glyph">{plate.body}</span>
                <span className="tile-zoom" aria-hidden="true">
                  <IconZoom />
                </span>
              </motion.button>
            ))}
          </div>

          <div className="copy-block">
            <motion.button
              type="button"
              className={`copy-seal${copyState === "done" ? " is-done" : ""}`}
              onClick={onCopy}
              aria-label={copyState === "done" ? "Debug bundle copied" : "Copy debug log"}
              title="Copy debug log"
              whileHover={{ scale: 1.04, rotate: 2 }}
              whileTap={{ scale: 0.96 }}
            >
              <motion.span className="seal-ring" animate={copyState === "done" ? { scale: [1, 1.18, 1] } : { scale: 1 }} transition={{ duration: 0.6 }} aria-hidden="true" />
              <span className="seal-icon" aria-hidden="true">
                {copyState === "done" ? <IconCheck /> : <IconCopy />}
              </span>
              <motion.span
                className="seal-glow"
                aria-hidden="true"
                animate={copyState === "done" ? { opacity: [0.9, 0.2, 0.9] } : { opacity: [0.25, 0.6, 0.25] }}
                transition={{ duration: copyState === "done" ? 0.9 : 3.4, repeat: copyState === "done" ? 2 : Infinity, ease: "easeInOut" }}
              />
            </motion.button>
          </div>
        </div>
      </div>
    </StepFrame>
  );
}
