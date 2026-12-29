import { useMemo } from "react";
import { motion } from "framer-motion";
import PatternSheet from "./art/PatternSheet.jsx";
import StitchView from "./art/StitchView.jsx";
import { stitchViews } from "../lib/stitch.js";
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
 * Right: **the garment itself, front and back** — the panels sewn back up into a garment by
 * `stitchViews()`, front and back. Neither view is a drawing somebody made: both are assembled
 * from the drafted panels, so the tailcoat's tail hangs under its back, the trouser legs stand
 * beside each other, the sleeve caps meet the armholes, and the centre line is a fold where the
 * cloth folds and a seam where it closes. The two views share one frame, so the back is not
 * blown up to the size of the front. The numbers behind the drawing are in the pane's
 * accessible name, not printed on the paper — the sheet is where numbers live.
 *
 * Both panes wait for the press: a garment cannot be sewn from a pattern that has not been
 * drafted yet, so before the press the board is a hatched plate with a compass on it.
 */
export default function Board({ garment, draft, running, onOpen }) {
  const views = useMemo(() => {
    if (!draft?.panels?.length || !garment) return null;
    return stitchViews(draft.panels, { kind: garment.kind });
  }, [draft, garment]);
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
            {views?.front || views?.back ? (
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
                    <StitchView view={views[side]} box={views.viewBox} accent={garment.accent} />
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
        </>
      )}
    </main>
  );
}
