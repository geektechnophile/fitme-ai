import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FIGURES, LAYERS, garmentsFor } from "./data/catalog.js";
import { LAYER_NAMES } from "./data/garments.js";
import { apiAgentPlan, buildDebugReport, copyText, createSession, record, state, ui } from "./lib/atelier.js";
import { DEFAULT_ENGINE, downloadPanels, engineById } from "./engines/index.js";
import { runStudio } from "./agents/orchestra.js";
import { createPlanner, describePlanner } from "./agents/llm.js";
import StepFigure from "./components/StepFigure.jsx";
import StepLayer from "./components/StepLayer.jsx";
import StepGarment from "./components/StepGarment.jsx";
import StepEngine from "./components/StepEngine.jsx";
import StepStudio from "./components/StepStudio.jsx";
import GarmentSprite from "./components/GarmentSprite.jsx";
import Modal from "./components/Modal.jsx";
import SizeBar from "./components/SizeBar.jsx";
import PatternSheet from "./components/art/PatternSheet.jsx";
import { IconBack, IconCheck } from "./components/Icons.jsx";

const STEP_NAMES = { 1: "choose a body", 2: "choose a layer", 3: "choose a garment", 4: "choose a source", 5: "studio" };

/**
 * Loomspire — one page, five steps:
 *
 *   1  body      four graphite thumbnails
 *   2  layer     innerwear garment or outerwear garment, graphite thumbnails
 *   3  garment   twenty graphite studies of the garments on that body's rack
 *   4  source    FreeSewing or Seamly Lite
 *   5  studio    the agents draft it; the output icon opens the production sheet
 *
 * The three choices are the brief: a body, a layer and **a garment**. The garment is the one
 * that decides what gets cut — its block and its numbers are what the drafting agents
 * receive. A press on a source icon then starts the multi-agent studio
 * (`src/agents/orchestra.js`): a supervisor plan, one drafting agent per engine, a
 * validator, a release. The screen shows their stations lighting up, then the sheet they
 * produced.
 */
export default function App({ planner: injectedPlanner } = {}) {
  const session = useRef(null);
  if (!session.current) session.current = createSession();

  // live planner when the build carries VITE_PLANNER_URL (the local service or the edge
  // function), otherwise the deterministic in-browser planner; request() never throws
  const planner = useRef(null);
  if (!planner.current) planner.current = injectedPlanner || createPlanner();

  const [step, setStep] = useState(1);
  const [figure, setFigure] = useState(null);
  const [layer, setLayer] = useState(null);
  const [garment, setGarment] = useState(null);
  const [engineId, setEngineId] = useState(DEFAULT_ENGINE);
  const [studio, setStudio] = useState(null);
  const [stages, setStages] = useState([]);
  const [running, setRunning] = useState(false);
  const [popup, setPopup] = useState(null);
  const [copyState, setCopyState] = useState("idle");
  const [zoom, setZoom] = useState(1);

  const booted = useRef(false);

  /* ------------------------------------------------------------------- boot */
  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    const s = session.current;
    record(s, "state", "session opened", { id: s.id, app: "loomspire" });
    record(s, "ui", "App mounted · step 1 · four body sketches offered", {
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
    setGarment(null);
    setStudio(null);
    setStep(2);
    state(s, "step 1 → 2 · layer sketches shown for " + picked.id);
  }, []);

  const pickLayer = useCallback((picked) => {
    const s = session.current;
    ui(s, `layer selected → ${picked.id} (${picked.label})`);
    setLayer(picked);
    setGarment(null);
    setStudio(null);
    setStep(3);
    state(s, `step 2 → 3 · twenty ${LAYER_NAMES[picked.id] || "garment"} sketches shown`);
  }, []);

  /**
   * The drawer's press. This is the choice the studio drafts: the garment carries its own
   * construction block and its own measurements, so nothing upstream has to guess what the
   * user wanted cut.
   */
  const pickGarment = useCallback((picked) => {
    const s = session.current;
    ui(s, `garment selected → ${picked.name} [${picked.kind}] · ${picked.slug}`, {
      length: picked.measurements.length_cm,
      sleeve: picked.measurements.sleeve_cm,
      pieces: picked.pattern.panels.length,
    });
    setGarment(picked);
    setStudio(null);
    setStep(4);
    state(s, `step 3 → 4 · drafting sources offered for ${picked.slug}`);
  }, []);

  /**
   * Runs the studio for one body + layer + source. Every line an agent writes lands in the
   * session log under `agent:`, so the copied bundle shows the whole department: the plan,
   * the drafting pass, the validator's findings and the release stamp.
   */
  const runDrafting = useCallback(async (nextEngine, fig, lay, garm) => {
    const s = session.current;
    setRunning(true);
    setStages([]);
    setStudio(null);
    ui(s, `studio invoked · ${engineById(nextEngine).label}`, {
      figure: fig?.id,
      layer: lay?.id,
      garment: garm?.slug,
      kind: garm?.kind,
      engine: nextEngine,
      planner: planner.current.label,
      mode: planner.current.mode,
    });
    try {
      const report = await runStudio({
        figure: fig,
        layer: lay,
        garment: garm,
        engineId: nextEngine,
        log: (message, meta) => record(s, "agent", message, meta),
        draftLog: (message, meta) => record(s, "pattern", message, meta),
        onDraft: (record) => s.drafts.push(record),
        request: (prompt) => apiAgentPlan(s, { prompt, planner: planner.current }),
        onStage: ({ stages: live }) => setStages(live),
      });
      setStudio(report);
      setStages(report.stages);
      state(
        s,
        `studio released · ${report.engine.code} · ${report.panels.length} pieces · ${report.attempts} pass(es) · ${report.verdict.stamp}`,
        { ease: report.garment.measurements.ease_cm, sa: report.garment.measurements.sa_cm, released: report.released }
      );
    } catch (error) {
      state(s, `studio failed · ${String(error)}`);
      setStudio(null);
    } finally {
      setRunning(false);
    }
  }, []);

  const pickEngine = useCallback(
    (next) => {
      setEngineId(next);
      setStep(5);
      state(session.current, `step 4 → 5 · studio opened · ${garment?.slug} on the table`);
      runDrafting(next, figure, layer, garment);
    },
    [figure, layer, garment, runDrafting]
  );

  /** Seamly hand-off: the .val + .smis pair, straight out of the draft on the table. */
  const saveFiles = useCallback(() => {
    const s = session.current;
    if (!studio?.files) {
      state(s, "no Seamly files on this draft");
      return;
    }
    const written = downloadPanels(studio.files, typeof document === "undefined" ? null : document);
    ui(s, `saved ${written.map((f) => f.name).join(" + ")}`, { bytes: studio.files.val.length + studio.files.smis.length });
  }, [studio]);

  const openPopup = useCallback((kind) => {
    ui(session.current, `popup opened → ${kind}`, { garment: studio?.garment?.id });
    setPopup(kind);
  }, [studio]);

  const closePopup = useCallback(() => {
    ui(session.current, `popup closed → ${popup}`);
    setPopup(null);
  }, [popup]);

  const copyBundle = useCallback(async () => {
    const s = session.current;
    ui(s, "copy requested · building debug bundle");
    const picked = studio?.garment || garment;
    const report = buildDebugReport(s, {
      step,
      stepName: STEP_NAMES[step],
      figure,
      layer,
      garment: picked,
      popup: popup || "none",
      engine: studio?.engine || engineById(engineId),
      planner: describePlanner(planner.current),
      draft: studio,
      agent: studio
        ? {
            provider: studio.usage.provider,
            model: studio.usage.model,
            fallback: studio.usage.fallback,
            prompt: studio.usage.prompt,
            completion: studio.usage.completion,
            hash: studio.usage.hash,
            passes: studio.attempts,
            audit: `${studio.audit.checks.filter((c) => c.pass).length}/${studio.audit.checks.length}`,
            verdict: studio.verdict.stamp,
            released: studio.released,
          }
        : null,
    });
    const result = await copyText(s, report);
    setCopyState(result.ok ? "done" : "error");
    state(s, `copy ${result.ok ? "succeeded" : "failed"} · ${result.method} · ${result.size}`);
    if (!result.ok) console.info(report);
    setTimeout(() => setCopyState("idle"), 2600);
  }, [figure, layer, garment, popup, step, studio, engineId]);

  const goBack = useCallback(() => {
    const s = session.current;
    if (step === 5) {
      ui(s, "returned to the sources");
      setStudio(null);
      setStages([]);
      setStep(4);
    } else if (step === 4) {
      ui(s, "returned to the garments");
      setGarment(null);
      setStep(3);
    } else if (step === 3) {
      ui(s, "returned to the layers");
      setLayer(null);
      setGarment(null);
      setStep(2);
    } else if (step === 2) {
      ui(s, "returned to the bodies");
      setFigure(null);
      setLayer(null);
      setGarment(null);
      setStep(1);
    }
    state(s, `step → ${Math.max(1, step - 1)}`);
  }, [step]);

  const changeZoom = useCallback((next) => {
    setZoom(next);
    ui(session.current, `image size → ${Math.round(next * 100)}%`, { zoom: next });
  }, []);

  const drafted = studio?.garment || null;
  const rack = figure && layer ? garmentsFor(figure.id, layer.id) : [];
  const ambientAccent = figure?.accent || "#a33427";

  return (
    <div
      className={`atelier step-${step}`}
      style={{ "--accent": ambientAccent, "--ink": figure?.ink || "#241b12", "--zoom": zoom }}
    >
      <GarmentSprite />

      <main className="stage">
        <AnimatePresence mode="wait">
          {step === 1 && <StepFigure key="step-1" figures={FIGURES} onPick={pickFigure} zoom={zoom} />}
          {step === 2 && figure && (
            <StepLayer key="step-2" figure={figure} layers={LAYERS} onPick={pickLayer} zoom={zoom} />
          )}
          {step === 3 && figure && layer && (
            <StepGarment key="step-3" figure={figure} layer={layer} garments={rack} onPick={pickGarment} zoom={zoom} />
          )}
          {step === 4 && figure && layer && garment && (
            <StepEngine key="step-4" figure={figure} layer={layer} onPick={pickEngine} zoom={zoom} />
          )}
          {step === 5 && figure && layer && garment && (
            <StepStudio
              key="step-5"
              garment={drafted || garment}
              draft={studio}
              stages={stages}
              running={running}
              onOpen={openPopup}
              onCopy={copyBundle}
              copyState={copyState}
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

      {/* -------------------------------------------------------- the sheet */}
      <Modal
        open={popup === "pattern"}
        onClose={closePopup}
        label={drafted ? `${drafted.name} production sheet` : "Production sheet"}
        accent={drafted?.accent}
        wide
      >
        {drafted && (
          <div className="popup-sheet">
            <PatternSheet
              garment={drafted}
              panels={studio?.panels}
              measurements={studio?.garment?.measurements}
              source={studio?.engine?.code}
              draftNote={studio?.meta?.stamp}
              agent={
                studio
                  ? {
                      passes: studio.attempts,
                      checks: `${studio.audit.checks.filter((c) => c.pass).length}/${studio.audit.checks.length}`,
                    }
                  : null
              }
              stamp={studio?.verdict?.stamp}
              released={studio?.released}
              checks={studio?.verdict?.checks}
              figure={figure}
              layer={layer}
              production
            />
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
