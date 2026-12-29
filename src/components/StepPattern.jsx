import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import GarmentSketch from "./art/GarmentSketch.jsx";
import { StepFrame } from "./Chrome.jsx";

function PatternGlyph({ accent, ink }) {
  return (
    <svg viewBox="0 0 120 90" aria-hidden="true" className="glyph">
      <g strokeWidth="3.2" stroke={accent} strokeOpacity="0.32" strokeDasharray="7 5" fill="none">
        <path d="M12 16 L46 10 L52 62 L18 70 Z" />
        <path d="M68 24 L100 18 L106 56 L74 66 Z" />
      </g>
      <g stroke={ink} strokeWidth="1.1" fill="none" strokeOpacity="0.85">
        <path d="M12 16 L46 10 L52 62 L18 70 Z" />
        <path d="M68 24 L100 18 L106 56 L74 66 Z" />
        <line x1="32" y1="22" x2="35" y2="62" strokeDasharray="3 3" strokeOpacity="0.6" />
        <line x1="87" y1="30" x2="90" y2="58" strokeDasharray="3 3" strokeOpacity="0.6" />
      </g>
    </svg>
  );
}

function Tiles({ garment, onOpen }) {
  const tiles = [
    { id: "pattern", label: "Pattern block", note: `${garment.pattern.panels.length} pieces · 1:10`, glyph: <PatternGlyph accent={garment.accent} ink={garment.ink} /> },
    {
      id: "front",
      label: "Front view",
      note: garment.fabric,
      glyph: <GarmentSketch kind={garment.kind} side="front" accent={garment.accent} ink={garment.ink} ghost={false} animate={false} />,
    },
    {
      id: "back",
      label: "Back view",
      note: "construction seams",
      glyph: <GarmentSketch kind={garment.kind} side="back" accent={garment.accent} ink={garment.ink} ghost={false} animate={false} />,
    },
  ];

  return (
    <div className="tiles">
      {tiles.map((tile, i) => (
        <motion.button
          key={tile.id}
          type="button"
          className="tile"
          style={{ "--accent": garment.accent }}
          onClick={() => onOpen(tile.id)}
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.12 + i * 0.08, type: "spring", stiffness: 200, damping: 22 }}
          whileHover={{ y: -6 }}
          whileTap={{ scale: 0.97 }}
          aria-label={`Open ${tile.label}`}
        >
          <span className="tile-frame" />
          <span className="tile-glyph">{tile.glyph}</span>
          <span className="tile-label">{tile.label}</span>
          <span className="tile-note">{tile.note}</span>
          <span className="tile-zoom" aria-hidden="true">
            ⤢
          </span>
        </motion.button>
      ))}
    </div>
  );
}

/**
 * Step 4 — the pay-off: a drafting sheet, the two views, and the debug copy.
 */
export default function StepPattern({ figure, layer, garment, onOpen, onCopy, copyState, ledgerCount, onBack }) {
  const m = garment.measurements;
  return (
    <StepFrame
      step={4}
      kicker={`${figure.label} · ${layer.label} · draft plate`}
      title={garment.name}
      subtitle="The pattern is spread on the table; the front and back sit on the stand. Tap any of the three plates to open it large."
      aside={<span className="pill">{garment.house}</span>}
      onBack={onBack}
      backLabel="Back to the rack"
    >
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
          <div className="sheet-plate">
            <span className="plate-no">PL. IV</span>
            <span className="plate-title">{garment.kind.toUpperCase()} · 1:10</span>
          </div>
          <div className="sheet-scroll">
            <PatternSheet garment={garment} />
          </div>
          <span className="sheet-hint">click to enlarge the drafting sheet</span>
        </motion.div>

        <div className="draft-side">
          <Tiles garment={garment} onOpen={onOpen} />

          <motion.dl
            className="meta"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.3 }}
          >
            <div>
              <dt>House</dt>
              <dd>{garment.house}</dd>
            </div>
            <div>
              <dt>Cloth</dt>
              <dd>
                {garment.fabric} · {garment.gsm} gsm
              </dd>
            </div>
            <div>
              <dt>Ease</dt>
              <dd>{m.ease_cm} cm (draft)</dd>
            </div>
            <div>
              <dt>Bust / chest</dt>
              <dd>{m.bust_cm} cm</dd>
            </div>
            <div>
              <dt>Waist</dt>
              <dd>{m.waist_cm} cm</dd>
            </div>
            <div>
              <dt>Hip</dt>
              <dd>{m.hip_cm} cm</dd>
            </div>
            <div>
              <dt>Length</dt>
              <dd>{m.length_cm} cm</dd>
            </div>
            <div>
              <dt>Cut parts</dt>
              <dd>{garment.pattern.panels.reduce((n, p) => n + p.count, 0)}</dd>
            </div>
          </motion.dl>

          <motion.ul className="notes" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 }}>
            {garment.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </motion.ul>

          <div className="copy-block">
            <motion.button
              type="button"
              className={`copy-btn${copyState === "done" ? " is-done" : ""}`}
              onClick={onCopy}
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.97 }}
            >
              <span className="copy-icon" aria-hidden="true">
                {copyState === "done" ? "✓" : "⧉"}
              </span>
              <span className="copy-text">
                <strong>{copyState === "done" ? "Debug bundle copied" : "Copy debug log"}</strong>
                <small>UI + backend · {ledgerCount} ledger lines</small>
              </span>
            </motion.button>
            {copyState === "error" && <p className="copy-error">Clipboard blocked — the bundle was printed to the console instead.</p>}
          </div>
        </div>
      </div>
    </StepFrame>
  );
}
