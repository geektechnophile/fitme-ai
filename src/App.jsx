import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FIGURES, LAYERS, garmentsFor } from "./data/catalog.js";
import { garmentBackIcon, garmentIcon } from "./data/icons.js";
import {
  apiAgentPlan,
  apiGetGarments,
  apiGetPattern,
  buildDebugReport,
  copyText,
  createSession,
  record,
  state,
  ui,
} from "./lib/atelier.js";
import { DEFAULT_ENGINE, downloadPanels, engineById } from "./engines/index.js";
import { runPatternAgent } from "./agents/patternAgent.js";
import { createPlanner, describePlanner } from "./agents/llm.js";
import StepFigure from "./components/StepFigure.jsx";
import StepLayer from "./components/StepLayer.jsx";
import StepGarments from "./components/StepGarments.jsx";
import StepPattern from "./components/StepPattern.jsx";
import Modal from "./components/Modal.jsx";
import SizeBar from "./components/SizeBar.jsx";
import PatternSheet from "./components/art/PatternSheet.jsx";
import GarmentSketch from "./components/art/GarmentSketch.jsx";
import { IconBack, IconCheck } from "./components/Icons.jsx";

const STEP_NAMES = { 1: "choose a body", 2: "choose a layer", 3: "choose a garment", 4: "read the draft" };

export default function App({ planner: injectedPlanner } = {}) {
  const session = useRef(null);
  if (!session.current) session.current = createSession();

  // live planner when the build carries VITE_PLANNER_URL/KEY, otherwise the deterministic
  // in-browser model; either way `request()` never throws and records any fallback
  const planner = useRef(null);
  if (!planner.current) planner.current = injectedPlanner || createPlanner();

  const [step, setStep] = useState(1);
  const [figure, setFigure] = useState(null);
  const [layer, setLayer] = useState(null);
  const [garments, setGarments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [garment, setGarment] = useState(null);
  const [popup, setPopup] = useState(null);
  const [popupSide, setPopupSide] = useState("front");
  const [copyState, setCopyState] = useState("idle");
  const [zoom, setZoom] = useState(1);
  const [engineId, setEngineId] = useState(DEFAULT_ENGINE);
  const [draft, setDraft] = useState(null);
  const [planning, setPlanning] = useState(false);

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
        state(s, "rack loaded · 10 records ready");
      } else {
        state(s, "rack request failed");
      }
    },
    [figure]
  );

  /**
   * Runs the planner → engine → audit loop for one garment and engine, and puts the
   * result on the table. Every agent line lands in the session log under `agent:`, so the
   * copied debug bundle shows the plan, the tool calls, the audit and any repair.
   */
  const runDraft = useCallback(async (target, engine, pass = 0) => {
    const s = session.current;
    setPlanning(true);
    ui(s, `planner invoked · ${engineById(engine).label}`, {
      garment: target.id,
      engine,
      planner: planner.current.label,
      mode: planner.current.mode,
    });
    try {
      const report = await runPatternAgent({
        garment: target,
        engineId: engine,
        log: (message, meta) => record(s, "agent", message, meta),
        request: (prompt) => apiAgentPlan(s, { prompt, planner: planner.current, pass }),
      });
      setDraft(report);
      state(
        s,
        `draft ready · ${report.engine.code} · ${report.panels.length} pieces · ${report.attempts} pass(es) · audit ${report.audit.pass ? "clean" : "best effort"}`,
        { ease: report.garment.measurements.ease_cm, sa: report.garment.measurements.sa_cm }
      );
    } catch (error) {
      state(s, `planner failed · ${String(error)}`);
      setDraft(null);
    } finally {
      setPlanning(false);
    }
  }, []);

  const pickGarment = useCallback(
    async (picked) => {
      const s = session.current;
      ui(s, `garment selected → ${picked.name} [${picked.id}]`, { index: picked.index, kind: picked.kind });
      setDraft(null);
      const response = await apiGetPattern(s, { garmentId: picked.id, name: picked.name, resolve: () => picked });
      if (!response.ok) {
        state(s, "draft request failed");
        return;
      }
      setGarment(response.data);
      setStep(4);
      state(s, "step 3 → 4 · drafting sheet laid out");
      await runDraft(response.data, engineId);
    },
    [engineId, runDraft]
  );

  /** The picker on the drafting screen: same garment, other drafting source. */
  const pickEngine = useCallback(
    (next) => {
      if (next === engineId || !garment) return;
      const s = session.current;
      ui(s, `drafting source → ${engineById(next).label}`, { from: engineId, to: next });
      setEngineId(next);
      runDraft(garment, next);
    },
    [engineId, garment, runDraft]
  );

  /** Seamly2D hand-off: the .val + .smis pair, straight out of the draft on the table. */
  const saveFiles = useCallback(() => {
    const s = session.current;
    if (!draft?.files) {
      state(s, "no Seamly2D files on this draft");
      return;
    }
    const written = downloadPanels(draft.files, typeof document === "undefined" ? null : document);
    ui(s, `saved ${written.map((f) => f.name).join(" + ")}`, { bytes: draft.files.val.length + draft.files.smis.length });
  }, [draft]);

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
      engine: draft?.engine || engineById(engineId),
      planner: describePlanner(planner.current),
      draft,
      agent: draft
        ? {
            provider: draft.usage.provider,
            model: draft.usage.model,
            fallback: draft.usage.fallback,
            prompt: draft.usage.prompt,
            completion: draft.usage.completion,
            hash: draft.usage.hash,
            passes: draft.attempts,
            audit: `${draft.audit.checks.filter((c) => c.pass).length}/${draft.audit.checks.length}`,
          }
        : null,
    });
    const result = await copyText(s, report);
    setCopyState(result.ok ? "done" : "error");
    state(s, `copy ${result.ok ? "succeeded" : "failed"} · ${result.method} · ${result.size}`);
    if (!result.ok) console.info(report);
    setTimeout(() => setCopyState("idle"), 2600);
  }, [garment, layer, figure, popup, step, draft, engineId]);

  const goBack = useCallback(() => {
    const s = session.current;
    if (step === 4) {
      ui(s, "returned to the rack");
      setGarment(null);
      setDraft(null);
      setStep(3);
    } else if (step === 3) {
      ui(s, "returned to the layer menu");
      setLayer(null);
      setGarments([]);
      setStep(2);
    } else if (step === 2) {
      ui(s, "returned to the body menu");
      setFigure(null);
      setLayer(null);
      setStep(1);
    }
    state(s, `step → ${Math.max(1, step - 1)}`);
  }, [step]);

  const changeZoom = useCallback((next) => {
    setZoom(next);
    ui(session.current, `image size → ${Math.round(next * 100)}%`, { zoom: next });
  }, []);

  const ambientAccent = figure?.accent || "#a33427";
  const popupGarmentIcon = garment
    ? popupSide === "back"
      ? garmentBackIcon(garment.kind)
      : garmentIcon(garment.kind)
    : null;

  return (
    <div className={`atelier step-${step}`} style={{ "--accent": ambientAccent, "--ink": figure?.ink || "#241b12", "--zoom": zoom }}>
      <main className="stage">
        <AnimatePresence mode="wait">
          {step === 1 && <StepFigure key="step-1" figures={FIGURES} onPick={pickFigure} zoom={zoom} />}
          {step === 2 && figure && <StepLayer key="step-2" figure={figure} layers={LAYERS} onPick={pickLayer} zoom={zoom} />}
          {step === 3 && figure && layer && (
            <StepGarments
              key="step-3"
              figure={figure}
              layer={layer}
              garments={garments}
              loading={loading}
              onPick={pickGarment}
              zoom={zoom}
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
              engineId={engineId}
              onEngine={pickEngine}
              busy={planning}
              draft={draft}
              onSave={saveFiles}
            />
          )}
        </AnimatePresence>
      </main>

      {/* the platen: carriage-return lever on the left, size rule on the right */}
      <div className="hud">
        <AnimatePresence>
          {step > 1 && (
            <motion.button
              key="back"
              type="button"
              className="hud-back"
              onClick={goBack}
              aria-label="Go back one step"
              title="Back"
              initial={{ opacity: 0, x: -10 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: -10 }}
              whileTap={{ scale: 0.9 }}
            >
              <IconBack />
            </motion.button>
          )}
        </AnimatePresence>
        <SizeBar value={zoom} onChange={changeZoom} />
      </div>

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
            <PatternSheet
              garment={garment}
              panels={draft?.panels}
              measurements={draft?.garment?.measurements}
              source={draft?.engine?.code}
              agent={
                draft
                  ? {
                      passes: draft.attempts,
                      checks: `${draft.audit.checks.filter((c) => c.pass).length}/${draft.audit.checks.length}`,
                    }
                  : null
              }
            />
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
                <img src={popupGarmentIcon} alt="" draggable="false" />
              ) : (
                <GarmentSketch kind={garment.kind} side={popupSide} accent={garment.accent} ink={garment.ink} ghost />
              )}
            </div>
            <div className="popup-plot">
              <GarmentSketch kind={garment.kind} side={popupSide} accent={garment.accent} ink={garment.ink} ghost={false} />
            </div>
          </div>
        )}
      </Modal>

      <AnimatePresence>
        {copyState !== "idle" && (
          <motion.div
            className={`flash${copyState === "done" ? " is-done" : " is-error"}`}
            initial={{ opacity: 0, scale: 0.7, y: 18 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.85, y: 10 }}
            transition={{ type: "spring", stiffness: 320, damping: 22 }}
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
