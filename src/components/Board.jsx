import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import GarmentSketch, { sketchFit } from "./art/GarmentSketch.jsx";
import { IconCompass, IconZoom } from "./Icons.jsx";

/** Front and back, marked by one stroke and two — a sigil, not a word. */
const SIGIL = { front: 1, back: 2 };

/**
 * The board: the result of the press.
 *
 * Left, large: **the 2D pattern** the agents drafted — cut lines, seam lines, grain, notches,
 * dimensions — drawn from the panels that actually came out of FreeSewing or Seamly, not from a
 * picture of them. Pressing it opens the full production sheet.
 *
 * Right: **the garment itself, front and back** — a technical flat of what those pieces sew up
 * into. The two views are drawn differently (placket and buttons in front, yoke and centre-back
 * in back), and both are stretched by the garment's own length and swing, so a cropped jacket and
 * a floor-length robe are not the same drawing twice. The numbers behind the drawing are in the
 * pane's accessible name, not printed on the paper — the sheet is where numbers live.
 *
 * Before the press the board is a hatched plate with a compass on it; once a garment is chosen
 * its flats are already drawn, so the choice is visible before the work starts.
 */
export default function Board({ garment, draft, running, onOpen }) {
  const fit = garment ? sketchFit(garment) : null;
  const m = draft?.garment?.measurements || garment?.measurements || null;
  const numbers = m
    ? `bust ${Math.round(m.bust_cm)} cm, length ${Math.round(m.length_cm)} cm, sleeve ${Math.round(m.sleeve_cm)} cm, ease +${m.ease_cm} cm`
    : "no garment chosen";

  return (
    <main className="board" aria-label="The 2D pattern and the garment it sews up into">
      {!garment ? (
        <div className="pane pane-idle pane-empty">
          <span className="idle-mark" aria-hidden="true">
            <IconCompass />
          </span>
        </div>
      ) : (
        <>
          <section className="pane pane-pattern" aria-label={draft ? `The drafted 2D pattern — ${garment.name}` : `No pattern yet — ${garment.name}`}>
            {draft ? (
              <motion.button
                type="button"
                className="sheet-tile is-ready"
                onClick={() => onOpen("pattern")}
                initial={{ opacity: 0, y: 14 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.34, ease: [0.2, 0.8, 0.2, 1] }}
                whileHover={{ y: -4 }}
                whileTap={{ scale: 0.99 }}
                aria-label={`Open the ${garment.name} production sheet — ${draft.verdict?.stamp ?? "stamped"}`}
                title="Open the production sheet"
              >
                <span className="sheet-frame">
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
                    stamp={draft.verdict?.stamp}
                    released={draft.verdict?.pass && draft?.audit?.pass}
                    checks={draft.verdict?.checks}
                    instant
                  />
                </span>
                <span className="tile-zoom" aria-hidden="true">
                  <IconZoom />
                </span>
              </motion.button>
            ) : (
              <div className={`pane-idle${running ? " is-running" : ""}`} aria-hidden="true">
                {running ? (
                  <span className="output-scan">
                    {Array.from({ length: 12 }, (_, i) => (
                      <i key={i} style={{ animationDelay: `${i * 90}ms` }} />
                    ))}
                  </span>
                ) : (
                  <span className="idle-mark">
                    <IconCompass />
                  </span>
                )}
              </div>
            )}
          </section>

          <section className="pane pane-garment" aria-label={`The garment, front and back — ${numbers}`}>
            <div className="flats">
              {["front", "back"].map((side) => (
                <motion.figure
                  key={side}
                  className="flat"
                  data-flat={side}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: side === "back" ? 0.08 : 0, duration: 0.34 }}
                >
                  <GarmentSketch kind={garment.kind} side={side} accent={garment.accent} fit={fit} animate={false} />
                  <figcaption className="flat-sigil" aria-hidden="true">
                    <svg viewBox="0 0 16 10" focusable="false">
                      {Array.from({ length: SIGIL[side] }, (_, i) => (
                        <line key={i} x1={5 + i * 4} y1="1" x2={5 + i * 4} y2="9" stroke="currentColor" strokeWidth="1.2" />
                      ))}
                    </svg>
                  </figcaption>
                </motion.figure>
              ))}
            </div>
          </section>
        </>
      )}
    </main>
  );
}
