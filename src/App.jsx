import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FIGURES, LAYERS, racksFor } from "./data/catalog.js";
import { apiAgentPlan, buildDebugReport, copyText, createSession, record, state, ui } from "./lib/atelier.js";
import { DEFAULT_ENGINE, downloadPanels, engineById } from "./engines/index.js";
import { runStudio } from "./agents/orchestra.js";
import { createPlanner, describePlanner } from "./agents/llm.js";
import AvatarRail from "./components/AvatarRail.jsx";
import TopBar from "./components/TopBar.jsx";
import WardrobeBar from "./components/WardrobeBar.jsx";
import Board from "./components/Board.jsx";
import SewformerWorkspace from "./components/SewformerWorkspace.jsx";
import Modal from "./components/Modal.jsx";
import PatternSheet from "./components/art/PatternSheet.jsx";
import { IconCheck } from "./components/Icons.jsx";
import { notice } from "./lib/log.js";
import { OFFERED_ENGINES } from "./engines/index.js";

function WorkspaceTabs({ value, onChange }) {
  const tabs = [
    ["draft", "Drafting board"],
    ["sewformer", "SewFormer studio"],
  ];
  const keyDown = (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const current = tabs.findIndex(([id]) => id === value);
    const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    onChange(tabs[next][0]);
    event.currentTarget.parentElement?.querySelectorAll('[role="tab"]')[next]?.focus();
  };
  return (
    <div className="workspace-tabs" role="tablist" aria-label="Main page workspace" onKeyDown={keyDown}>
      {tabs.map(([id, label]) => (
        <button
          type="button"
          role="tab"
          id={`workspace-tab-${id}`}
          key={id}
          className={value === id ? "is-on" : ""}
          aria-selected={value === id}
          aria-controls={id === "draft" ? "main-workspace" : "sewformer-workspace"}
          tabIndex={value === id ? 0 : -1}
          onClick={() => onChange(id)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/**
 * Loomspire — one board, four edges:
 *
 *   left    the bodies, ten small sketches in a rail that never scrolls
 *   bottom  the wardrobe: an innerwear dropdown and an outerwear dropdown, no icons
 *   top     the source (FreeSewing or Seamly Lite) and the generate press
 *   middle  what the press produced: the 2D pattern, and the garment front and back
 *
 * The brief is the rail plus the wardrobe: a body and one garment, which names its own layer.
 * Generate runs the studio (`src/agents/orchestra.js`) — supervisor plan, drafting agent,
 * validator, release — and the board fills with the panels those agents actually produced.
 * Nothing is captured until the press, so changing the body or the garment clears the sheet
 * rather than leaving a stale one on the table.
 */
export default function App({ planner: injectedPlanner } = {}) {
  const session = useRef(null);
  if (!session.current) session.current = createSession();

  // live planner when the build carries VITE_PLANNER_URL (the local service or the edge
  // function), otherwise the deterministic in-browser planner; request() never throws
  const planner = useRef(null);
  if (!planner.current) planner.current = injectedPlanner || createPlanner();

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
  const [workspace, setWorkspace] = useState("draft");

  const booted = useRef(false);

  /* ------------------------------------------------------------------- boot */
  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    const s = session.current;
    record(s, "state", "session opened", { id: s.id, app: "loomspire" });
    record(s, "ui", "App mounted · the board · ten body sketches in the rail", {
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
    setStages([]);
    state(s, "the wardrobe filled for " + picked.id, {
      innerwear: racksFor(picked.id).inner.length,
      outerwear: racksFor(picked.id).outer.length,
    });
  }, []);

  /**
   * The wardrobe's press. This is the choice the studio drafts: the garment carries its own
   * construction block and its own measurements, so nothing upstream has to guess what the
   * user wanted cut.
   */
  const pickGarment = useCallback(
    (picked) => {
      const s = session.current;
      const lay = LAYERS.find((l) => l.id === picked.layerId) || null;
      ui(s, `garment selected → ${picked.name} [${picked.kind}] · ${picked.slug}`, {
        layer: picked.layerId,
        length: picked.measurements.length_cm,
        sleeve: picked.measurements.sleeve_cm,
        pieces: picked.pattern.panels.length,
        nudge: picked.nudge || 0,
      });
      setLayer(lay);
      setGarment(picked);
      // a sheet on the table belongs to the garment that was pressed with it
      setStudio(null);
      setStages([]);
      state(s, `wardrobe → ${picked.slug} (${picked.layerId}); no sheet until generate`);
    },
    []
  );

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

  /** The generate press: the armed source drafts the chosen garment on the chosen body. */
  const generate = useCallback(() => {
    if (!figure || !garment || running) return;
    state(session.current, `generate pressed · ${engineById(engineId).label} · ${garment.slug}`);
    runDrafting(engineId, figure, layer, garment);
  }, [figure, garment, layer, engineId, running, runDrafting]);

  const pickEngine = useCallback((next) => {
    setEngineId(next);
    ui(session.current, `source armed → ${next}`);
    // the sheet on the table was drafted by the source that was armed when it was made
    setStudio(null);
    setStages([]);
  }, []);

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
      screen: "board",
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
    // the clipboard refused: print the bundle so it can still be selected by hand
    if (!result.ok) notice("debug bundle", "clipboard copy failed — copy the report below", report);
    setTimeout(() => setCopyState("idle"), 2600);
  }, [figure, layer, garment, popup, studio, engineId]);

  const changeZoom = useCallback((next) => {
    setZoom(next);
    ui(session.current, `image size → ${Math.round(next * 100)}%`, { zoom: next });
  }, []);

  const drafted = studio?.garment || null;
  const racks = figure ? racksFor(figure.id) : null;
  const ambientAccent = figure?.accent || "#a33427";

  const chosen = figure && garment ? garment : null;
  const hasFiles = Boolean(studio?.files);

  return (
    <div className="atelier" style={{ "--accent": ambientAccent, "--ink": figure?.ink || "#241b12", "--zoom": zoom }}>

      <AvatarRail figures={FIGURES} value={figure} onPick={pickFigure} />

      <div className={`platen ${workspace === "sewformer" ? "is-sewformer" : "has-workspace-tabs"}`} id="main-workspace">
        <WorkspaceTabs value={workspace} onChange={setWorkspace} />
        {workspace === "draft" ? (
          <>
            <TopBar
              engines={OFFERED_ENGINES.map((id) => engineById(id))}
              engineId={engineId}
              onEngine={pickEngine}
              onGenerate={generate}
              canGenerate={Boolean(figure && garment)}
              running={running}
              stages={stages}
              draft={studio}
            />

            <Board garment={chosen} draft={studio} running={running} onOpen={openPopup} />

            <WardrobeBar
              layers={LAYERS}
              racks={racks}
              value={chosen}
              onPick={(layer, id) => pickGarment((racks?.[layer.id] || []).find((g) => g.id === id))}
              onCopy={copyBundle}
              copyState={copyState}
              onSave={saveFiles}
              hasFiles={hasFiles}
              zoom={zoom}
              onZoom={changeZoom}
            />
          </>
        ) : (
          <SewformerWorkspace />
        )}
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
