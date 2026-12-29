import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FIGURES, LAYERS, garmentsFor } from "./data/catalog.js";
import {
  apiGetGarments,
  apiGetPattern,
  buildDebugReport,
  copyText,
  createSession,
  record,
  state,
  ui,
} from "./lib/atelier.js";
import { Crest, Ornament, StepTrail } from "./components/Chrome.jsx";
import StepFigure from "./components/StepFigure.jsx";
import StepLayer from "./components/StepLayer.jsx";
import StepGarments from "./components/StepGarments.jsx";
import StepPattern from "./components/StepPattern.jsx";
import Modal from "./components/Modal.jsx";
import Ledger from "./components/Ledger.jsx";
import PatternSheet from "./components/art/PatternSheet.jsx";
import GarmentSketch from "./components/art/GarmentSketch.jsx";

const STEPS = [
  { n: 1, sigil: "Ⅰ", title: "Body" },
  { n: 2, sigil: "Ⅱ", title: "Layer" },
  { n: 3, sigil: "Ⅲ", title: "Garment" },
  { n: 4, sigil: "Ⅳ", title: "Draft" },
];

const STEP_NAMES = { 1: "choose a body", 2: "choose a layer", 3: "choose a garment", 4: "read the draft" };

export default function App() {
  const session = useRef(null);
  if (!session.current) session.current = createSession();

  const [step, setStep] = useState(1);
  const [figure, setFigure] = useState(null);
  const [layer, setLayer] = useState(null);
  const [garments, setGarments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [garment, setGarment] = useState(null);
  const [popup, setPopup] = useState(null);
  const [popupSide, setPopupSide] = useState("front");
  const [copyState, setCopyState] = useState("idle");
  const [ledgerOpen, setLedgerOpen] = useState(false);
  const [ledgerCount, setLedgerCount] = useState(0);
  const [toast, setToast] = useState(null);

  const booted = useRef(false);

  /* ------------------------------------------------------------------- boot */
  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    const s = session.current;
    record(s, "state", "session opened", { id: s.id, app: "loomspire" });
    record(s, "ui", "App mounted · step 1 · four body blocks offered", {
      viewport: `${window.innerWidth}x${window.innerHeight}`,
      dpr: window.devicePixelRatio,
      reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    });
    setLedgerCount(s.entries.length);
  }, []);

  // Keep the ledger badge honest without threading a setter through every mock call.
  useEffect(() => {
    const timer = setInterval(() => setLedgerCount(session.current.entries.length), 350);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 2600);
    return () => clearTimeout(timer);
  }, [toast]);

  /* --------------------------------------------------------------- handlers */
  const pickFigure = useCallback((picked) => {
    const s = session.current;
    ui(s, `figure selected → ${picked.id} (${picked.label})`, { accent: picked.accent });
    setFigure(picked);
    setLayer(null);
    setGarments([]);
    setGarment(null);
    setStep(2);
    state(s, "step 1 → 2 · layer menu shown for " + picked.id);
  }, []);

  const pickLayer = useCallback(
    async (picked) => {
      const s = session.current;
      ui(s, `layer selected → ${picked.id} (${picked.label})`);
      setLayer(picked);
      setStep(3);
      setLoading(true);
      setGarments([]);
      state(s, "step 2 → 3 · requesting the rack");
      const response = await apiGetGarments(s, {
        figureId: figure?.id,
        layerId: picked.id,
        resolve: () => garmentsFor(figure.id, picked.id),
      });
      setLoading(false);
      if (response.ok) {
        setGarments(response.data);
        setLedgerCount(s.entries.length);
        state(s, "rack loaded · 10 records ready");
      } else {
        setToast("The stack refused the request — see the ledger.");
      }
    },
    [figure]
  );

  const pickGarment = useCallback(
    async (picked) => {
      const s = session.current;
      ui(s, `garment selected → ${picked.name} [${picked.id}]`, { index: picked.index, kind: picked.kind });
      const response = await apiGetPattern(s, {
        garmentId: picked.id,
        name: picked.name,
        resolve: () => picked,
      });
      if (!response.ok) {
        setToast("No draft came back — see the ledger.");
        return;
      }
      setGarment(response.data);
      setStep(4);
      state(s, "step 3 → 4 · drafting sheet laid out");
      setLedgerCount(s.entries.length);
    },
    []
  );

  const openPopup = useCallback((kind) => {
    const s = session.current;
    ui(s, `popup opened → ${kind}`, { garment: garment?.id });
    if (kind === "front" || kind === "back") setPopupSide(kind);
    setPopup(kind);
  }, [garment]);

  const closePopup = useCallback(() => {
    ui(session.current, `popup closed → ${popup}`);
    setPopup(null);
  }, [popup]);

  const copyBundle = useCallback(async () => {
    const s = session.current;
    ui(s, "copy requested · building debug bundle");
    const report = buildDebugReport(s, {
      step,
      stepName: STEP_NAMES[step],
      figure,
      layer,
      garment,
      popup: popup || "none",
    });
    const result = await copyText(s, report);
    setCopyState(result.ok ? "done" : "error");
    state(s, `copy ${result.ok ? "succeeded" : "failed"} · ${result.method} · ${result.size}`);
    setLedgerCount(s.entries.length);
    setToast(result.ok ? `Debug bundle copied (${result.size})` : "Clipboard refused — logged to console");
    if (!result.ok) console.info(report);
    setTimeout(() => setCopyState("idle"), 3200);
  }, [garment, layer, figure, popup, step]);

  const goBack = useCallback((target) => {
    const s = session.current;
    if (target === 1) {
      ui(s, "returned to the body menu");
      setFigure(null);
      setLayer(null);
      setGarments([]);
      setGarment(null);
      setStep(1);
    } else if (target === 2) {
      ui(s, "returned to the layer menu");
      setLayer(null);
      setGarments([]);
      setGarment(null);
      setStep(2);
    } else if (target === 3) {
      ui(s, "returned to the rack");
      setGarment(null);
      setStep(3);
    }
    state(s, `step → ${target}`);
  }, []);

  const reset = useCallback(() => {
    ui(session.current, "session reset · back to step 1");
    goBack(1);
  }, [goBack]);

  const ambientAccent = figure?.accent || "#c9a227";
  const entries = session.current.entries;
  const stepTitle = useMemo(() => STEPS.find((s) => s.n === step)?.title ?? "", [step]);

  return (
    <div className="atelier" style={{ "--accent": ambientAccent, "--ink": figure?.ink || "#241b12" }}>
      {/* atmosphere */}
      <div className="atmos" aria-hidden="true">
        <div className="atmos-glow" />
        <div className="atmos-runes" />
        <div className="atmos-grain" />
        <div className="atmos-vignette" />
        {Array.from({ length: 14 }).map((_, i) => (
          <motion.span
            key={i}
            className="ember"
            initial={{ opacity: 0 }}
            animate={{ opacity: [0, 0.7, 0], y: [0, -120 - i * 6], x: [0, (i % 2 ? 1 : -1) * (10 + i * 3)] }}
            transition={{ duration: 12 + (i % 5) * 3, repeat: Infinity, delay: i * 0.9, ease: "easeInOut" }}
            style={{ left: `${(i * 100) / 14 + 3}%`, bottom: `${8 + (i % 4) * 12}%` }}
          />
        ))}
      </div>

      <motion.header
        className="masthead"
        initial={{ opacity: 0, y: -24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.8, ease: [0.22, 0.7, 0.2, 1] }}
      >
        <div className="masthead-top">
          <Crest />
          <div className="wordmark">
            <h1>Loomspire</h1>
            <p className="tagline">the garment atelier · draft, cut, conjure</p>
          </div>
          <div className="masthead-actions">
            <span className="status-dot" aria-hidden="true" />
            <span className="status-text">mock backend · offline</span>
            <button type="button" className="ghost-btn tight" onClick={reset} disabled={step === 1}>
              Begin again
            </button>
          </div>
        </div>
        <StepTrail steps={STEPS} current={step} onJump={goBack} />
      </motion.header>

      <main className="stage">
        <AnimatePresence mode="wait">
          {step === 1 && <StepFigure key="step-1" figures={FIGURES} onPick={pickFigure} />}
          {step === 2 && figure && <StepLayer key="step-2" figure={figure} layers={LAYERS} onPick={pickLayer} onBack={() => goBack(1)} />}
          {step === 3 && figure && layer && (
            <StepGarments
              key="step-3"
              figure={figure}
              layer={layer}
              garments={garments}
              loading={loading}
              onPick={pickGarment}
              onBack={() => goBack(2)}
            />
          )}
          {step === 4 && garment && (
            <StepPattern
              key="step-4"
              figure={figure}
              layer={layer}
              garment={garment}
              onOpen={openPopup}
              onCopy={copyBundle}
              copyState={copyState}
              ledgerCount={ledgerCount}
              onBack={() => goBack(3)}
            />
          )}
        </AnimatePresence>
      </main>

      <footer className="footer">
        <Ornament flip />
        <div className="footer-row">
          <button type="button" className={`ledger-toggle${ledgerOpen ? " is-open" : ""}`} onClick={() => setLedgerOpen((v) => !v)}>
            <span aria-hidden="true">⟐</span> ledger
            <span className="ledger-badge">{ledgerCount}</span>
          </button>
          <p className="footer-hint">
            Step {step} of 4 · {stepTitle} · every figure, garment and pattern on this page is dummy data drawn from a
            fixed seed
          </p>
          <span className="footer-mark">MMXXVI</span>
        </div>
      </footer>

      {/* ------------------------------------------------------------ popups */}
      <Modal
        open={popup === "pattern"}
        onClose={closePopup}
        title={garment ? `${garment.name} — pattern block` : ""}
        kicker={garment ? `${garment.pattern.panels.length} pieces · 1:10 grading` : ""}
        accent={garment?.accent}
        wide
      >
        {garment && (
          <div className="popup-split">
            <div className="popup-sheet">
              <PatternSheet garment={garment} />
            </div>
            <ul className="popup-list">
              {garment.pattern.panels.map((panel) => (
                <li key={panel.name}>
                  <strong>{panel.label}</strong>
                  <span>
                    ×{panel.count}
                    {panel.onFold ? " · cut on fold" : " · mirrored pair"}
                  </span>
                </li>
              ))}
              <li className="popup-note">
                <strong>Allowance</strong>
                <span>1.0 cm seams · 0.2 cm dev · 3.0 cm hem</span>
              </li>
            </ul>
          </div>
        )}
      </Modal>

      <Modal
        open={popup === "front" || popup === "back"}
        onClose={closePopup}
        title={garment ? `${garment.name} — ${popupSide === "front" ? "front view" : "back view"}` : ""}
        kicker={garment ? `${garment.house} · ${garment.fabric}` : ""}
        accent={garment?.accent}
      >
        {garment && (
          <div className="popup-view">
            <div className="popup-figure" style={{ "--accent": garment.accent }}>
              <GarmentSketch kind={garment.kind} side={popupSide} accent={garment.accent} ink={garment.ink} ghost />
            </div>
            <div className="popup-specs">
              <p className="popup-lede">
                {popupSide === "front"
                  ? "The face of the garment: closure, neckline and the piece that greets the world."
                  : "Where the structure lives — yoke seam, centre-back line and the ease the back needs."}
              </p>
              <dl className="meta tight">
                <div>
                  <dt>Cloth</dt>
                  <dd>{garment.fabric}</dd>
                </div>
                <div>
                  <dt>Weight</dt>
                  <dd>{garment.gsm} gsm</dd>
                </div>
                <div>
                  <dt>Stretch</dt>
                  <dd>{garment.stretch}%</dd>
                </div>
                <div>
                  <dt>Ease</dt>
                  <dd>{garment.measurements.ease_cm} cm</dd>
                </div>
                <div>
                  <dt>Length</dt>
                  <dd>{garment.measurements.length_cm} cm</dd>
                </div>
                <div>
                  <dt>Difficulty</dt>
                  <dd>{"◆".repeat(garment.difficulty)}</dd>
                </div>
              </dl>
              <ul className="popup-list compact">
                {garment.notes.map((note) => (
                  <li key={note}>
                    <span>{note}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </Modal>

      <Ledger open={ledgerOpen} onClose={() => setLedgerOpen(false)} entries={entries} onCopy={copyBundle} copyState={copyState} />

      <AnimatePresence>
        {toast && (
          <motion.div
            className="toast"
            initial={{ opacity: 0, y: 24, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 260, damping: 24 }}
            role="status"
          >
            {toast}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
