import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FIGURES, LAYERS, garmentsFor } from "./data/catalog.js";
import { garmentIcon } from "./data/icons.js";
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
import { IconCheck, IconLedger, IconReset } from "./components/Icons.jsx";

const STEPS = [
  { n: 1, title: "Body" },
  { n: 2, title: "Layer" },
  { n: 3, title: "Garment" },
  { n: 4, title: "Draft" },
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
        state(s, "rack request failed");
      }
    },
    [figure]
  );

  const pickGarment = useCallback(async (picked) => {
    const s = session.current;
    ui(s, `garment selected → ${picked.name} [${picked.id}]`, { index: picked.index, kind: picked.kind });
    const response = await apiGetPattern(s, { garmentId: picked.id, name: picked.name, resolve: () => picked });
    if (!response.ok) {
      state(s, "draft request failed");
      return;
    }
    setGarment(response.data);
    setStep(4);
    state(s, "step 3 → 4 · drafting sheet laid out");
    setLedgerCount(s.entries.length);
  }, []);

  const openPopup = useCallback(
    (kind) => {
      const s = session.current;
      ui(s, `popup opened → ${kind}`, { garment: garment?.id });
      if (kind === "front" || kind === "back") setPopupSide(kind);
      setPopup(kind);
    },
    [garment]
  );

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
  const popupGarmentIcon = garment ? garmentIcon(garment.kind) : null;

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
          <StepTrail steps={STEPS} current={step} onJump={goBack} />
          <div className="masthead-actions">
            <span className="status-dot" aria-hidden="true" />
            <button
              type="button"
              className="icon-btn"
              onClick={() => setLedgerOpen(true)}
              aria-label={`Open the session ledger (${ledgerCount} lines)`}
              title="Ledger"
            >
              <IconLedger />
              <i className="ledger-dot" aria-hidden="true" />
            </button>
            <button type="button" className="icon-btn" onClick={reset} disabled={step === 1} aria-label="Start again" title="Start again">
              <IconReset />
            </button>
          </div>
        </div>
      </motion.header>

      <main className="stage">
        <AnimatePresence mode="wait">
          {step === 1 && <StepFigure key="step-1" figures={FIGURES} onPick={pickFigure} />}
          {step === 2 && figure && <StepLayer key="step-2" figure={figure} layers={LAYERS} onPick={pickLayer} onBack={() => goBack(1)} />}
          {step === 3 && figure && layer && (
            <StepGarments key="step-3" figure={figure} layer={layer} garments={garments} loading={loading} onPick={pickGarment} onBack={() => goBack(2)} />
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
              onBack={() => goBack(3)}
            />
          )}
        </AnimatePresence>
      </main>

      <footer className="footer">
        <Ornament flip />
        <div className="footer-row">
          <button
            type="button"
            className={`icon-btn${ledgerOpen ? " is-open" : ""}`}
            onClick={() => setLedgerOpen(true)}
            aria-label={`Open the session ledger (${ledgerCount} lines)`}
            title="Ledger"
          >
            <IconLedger />
            <i className="ledger-dot" aria-hidden="true" />
          </button>
          <span className="footer-mark" aria-hidden="true">
            <i />
          </span>
        </div>
      </footer>

      {/* ------------------------------------------------------------ popups */}
      <Modal
        open={popup === "pattern"}
        onClose={closePopup}
        label={garment ? `${garment.name} pattern block` : "Pattern block"}
        accent={garment?.accent}
        wide
      >
        {garment && (
          <div className="popup-sheet">
            <PatternSheet garment={garment} />
          </div>
        )}
      </Modal>

      <Modal
        open={popup === "front" || popup === "back"}
        onClose={closePopup}
        label={garment ? `${garment.name} ${popupSide} view` : "Garment view"}
        accent={garment?.accent}
      >
        {garment && (
          <div className={`popup-view side-${popupSide}`}>
            <div className="popup-figure" style={{ "--accent": garment.accent }}>
              {popupGarmentIcon ? (
                <img src={popupGarmentIcon} alt="" draggable="false" className={popupSide === "back" ? "mirrored" : undefined} />
              ) : (
                <GarmentSketch kind={garment.kind} side={popupSide} accent={garment.accent} ink={garment.ink} ghost />
              )}
            </div>
            <div className="popup-plot">
              <GarmentSketch
                kind={garment.kind}
                side={popupSide}
                accent={garment.accent}
                ink={garment.ink}
                ghost={false}
              />
            </div>
          </div>
        )}
      </Modal>

      <Ledger open={ledgerOpen} onClose={() => setLedgerOpen(false)} entries={entries} onCopy={copyBundle} copyState={copyState} />

      <AnimatePresence>
        {copyState !== "idle" && (
          <motion.div
            className={`flash${copyState === "done" ? " is-done" : " is-error"}`}
            initial={{ opacity: 0, scale: 0.8, y: 18 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.9, y: 10 }}
            transition={{ type: "spring", stiffness: 260, damping: 22 }}
            role="status"
            aria-label={copyState === "done" ? "Debug bundle copied" : "Copy failed, bundle printed to the console"}
          >
            <IconCheck />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
