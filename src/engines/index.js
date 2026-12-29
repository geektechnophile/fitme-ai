/**
 * The drafting-source registry.
 *
 * Four engines, one shape. Each returns the same panel model the sheet already draws:
 *
 *   { code, name, label, count, onFold, pts: [[x, y], …], darts, marks, notches, saCm? }
 *
 * so `components/art/PatternSheet.jsx` does not care where a cut came from — which is the
 * whole point of the picker on the drafting screen.
 *
 *   atelier   the atelier's own block room (src/data/blocks.js) — default, offline, 11
 *             hand-built constructions, one per garment type
 *   freesewing the **published** FreeSewing designs — @freesewing/teagan for a tee, simon
 *             for a shirt, bella for a dress, carlton for a coat, huey, sandy, titan, brian,
 *             aaron — instantiated with this body's measurements and this garment's fit and
 *             drafted through FreeSewing's own pipeline on every render
 *   seamly    a Seamly2D `.val` (+ SeamlyMe `.smis`) written for this garment and then read
 *             back and evaluated by formula — a file-level hand-off, because Seamly itself
 *             is a desktop Qt application
 *   garmentcode  the garment programs of GarmentCode (MIT), ported to JavaScript — the same
 *             body parameters, the same design tree, the same panel arithmetic; the Python
 *             package itself needs numpy, a body mesh and a cloth solver, so what runs here is
 *             its construction, not its simulator (see src/engines/garmentcode.js)
 *   sewformer the pattern spec SewFormer predicts — a template drafted for this page in that
 *             format, its parameter influences applied the way its pattern library applies
 *             them, and the result decoded into pieces; the model that writes the spec from a
 *             photograph is PyTorch + a checkpoint + SMPL and stays upstream (src/engines/sewformer.js)
 *
 * Nothing here touches the network. FreeSewing core is the one heavy dependency, so it is
 * loaded by dynamic `import()` — the page paints and drafts its first sheet without it,
 * and the chunk only arrives when the FreeSewing tile is pressed.
 */

import { draft as atelierDraft } from "../data/blocks.js";
import { draftSeamly } from "./seamly.js";
import { draftGarmentCode } from "./garmentcode.js";
import { draftSewformer } from "./sewformer.js";
import {
  describeMeasurements,
  describePanels,
  diffMeasurements,
  inputFingerprint,
  panelFingerprint,
} from "./detail.js";

/* ---------------------------------------------------------------- atelier leg */

function draftAtelier(garment) {
  const raw = atelierDraft(garment.kind, garment.measurements);
  const trace = raw.map((p) => `${p.name}: ${p.pts.length} pts · darts ${(p.darts || []).length} · cut ${p.count}`);
  return {
    panels: raw,
    trace,
    stats: {
      engine: "atelier block room",
      version: "e1",
      parts: raw.length,
      points: raw.reduce((n, p) => n + p.pts.length, 0),
      darts: raw.reduce((n, p) => n + (p.darts || []).length, 0),
    },
  };
}

/* ------------------------------------------------------------------ normalize */

const CODE = (i) => String.fromCharCode(65 + i);

/** Guards every engine's output: codes in order, numbers finite, ≥3 points per piece. */
function normalize(result, engineId) {
  const panels = (result.panels || [])
    .filter((p) => p && Array.isArray(p.pts) && p.pts.length >= 3)
    .map((p, i) => ({
      code: p.code || CODE(i),
      name: p.name || `piece${i}`,
      label: String(p.label || p.name || `PIECE ${i + 1}`).toUpperCase(),
      count: Number.isFinite(p.count) ? p.count : 1,
      onFold: Boolean(p.onFold),
      pts: p.pts.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10]),
      darts: p.darts || [],
      marks: p.marks || [],
      notches: p.notches || [],
      saCm: p.saCm,
    }));
  return {
    engineId,
    panels,
    trace: result.trace || [],
    stats: result.stats || {},
    files: result.files || null,
    /* what the engine says about the draft itself: which design / which .val drafted it */
    meta: result.meta || null,
  };
}

/* ------------------------------------------------------------------- registry */

export const ENGINES = [
  {
    id: "atelier",
    code: "ATELIER",
    label: "Atelier block room",
    hint: "the house's own cut, drafted from its block room",
    draft: draftAtelier,
  },
  {
    id: "freesewing",
    code: "FS-CORE",
    label: "FreeSewing",
    hint: "the published FreeSewing design for this garment, drafted live",
    load: async (garment) => {
      const mod = await import("./freesewing.js");
      return mod.draftFreesewing(garment);
    },
  },
  {
    id: "seamly",
    code: "SEAMLY",
    label: "Seamly Lite",
    hint: "a Seamly2D .val written for this garment and evaluated by formula",
    draft: draftSeamly,
  },
  {
    id: "garmentcode",
    code: "GC-JS",
    label: "GarmentCode",
    hint: "the GarmentCode garment programs, ported and drafted from its design tree",
    draft: draftGarmentCode,
  },
  {
    id: "sewformer",
    code: "SF-2D",
    label: "SewFormer",
    hint: "a SewFormer pattern spec — template, parameter influences and decoder — drafted live",
    draft: draftSewformer,
  },
];

export const ENGINE_IDS = ENGINES.map((e) => e.id);

/**
 * What the chooser actually offers. The atelier block room is still the house's own cut and
 * still drafts the start sheet and every catalogue thumbnail, but it is not a *choice* on
 * the drafting screen any more: the studio is asked for a FreeSewing cut or a Seamly one,
 * and each of those is produced by its own agent.
 */
export const OFFERED_ENGINES = ["freesewing", "seamly", "garmentcode", "sewformer"];
export const DEFAULT_ENGINE = "freesewing";

export function engineById(id) {
  return ENGINES.find((e) => e.id === id) || ENGINES[0];
}

/* ------------------------------------------------------- the draft's own log */

/**
 * What this page has already drafted, so the log can answer the question the sheet cannot:
 * *is this generated every time, or is it being read from somewhere?*
 *
 * Keyed by source + garment. A re-draft with the same numbers must reproduce the same
 * fingerprint (that is what "deterministic" means, and it is how we prove nothing is cached:
 * every phase ran again). A re-draft with different numbers must **not** reproduce it.
 */
const LAST_DRAFT = new Map();
let draftSeq = 0;

/** Clears the memory between runs (tests, replays). */
export function resetDraftMemory() {
  LAST_DRAFT.clear();
  draftSeq = 0;
}

const totalPoints = (panels) => panels.reduce((n, p) => n + p.pts.length, 0);

/**
 * Drafts a garment with one engine, and narrates how the sheet was made.
 *
 * @param {string} engineId
 * @param {object} garment
 * @param {object} [options]
 * @param {(message: string, meta?: object) => void} [options.log] - one line per step, for the
 *   copied bundle (the `pattern` channel). Without it the draft is silent and nothing changes.
 * @param {(record: object) => void} [options.onRecord] - the compact record per draft, for the
 *   bundle's summary table.
 * @returns {Promise<{engineId, engine, panels, trace, stats, files, meta, detail, fingerprint, inputHash, elapsed}>}
 */
export async function draftWith(engineId, garment, options = {}) {
  const log = typeof options.log === "function" ? options.log : () => {};
  const onRecord = typeof options.onRecord === "function" ? options.onRecord : () => {};
  const engine = engineById(engineId);
  const started = Date.now();
  const key = `${engine.id}:${garment.id}`;
  const previous = LAST_DRAFT.get(key) || null;
  const inputHash = inputFingerprint(garment);
  draftSeq += 1;
  const serial = draftSeq;

  log(`draft #${serial} requested · ${engine.code} · ${garment.kind} “${garment.name}” · ${garment.figureId}/${garment.layerId}`, {
    engine: engine.id,
    kind: garment.kind,
    garment: garment.id,
    inputs: inputHash,
    measurements: describeMeasurements(garment.measurements),
  });

  let result;
  try {
    result = engine.load ? await engine.load(garment) : engine.draft(garment);
  } catch (error) {
    log(`draft #${serial} FAILED · ${engine.code} · ${error.message}`, { engine: engine.id, error: String(error.message || error) });
    throw error;
  }

  const normalized = normalize(result, engine.id);
  const elapsed = Date.now() - started;
  const detail = result.detail || null;
  const fingerprint = detail?.fingerprint || panelFingerprint(normalized.panels);
  const phases = detail?.phases || [];

  phases.forEach((phase, index) => {
    const meta = {};
    if (phase.clamped?.length) meta.clamped = phase.clamped.join(", ");
    if (phase.cold !== undefined) meta.package = phase.cold ? "fetched now" : "already loaded";
    log(`step ${index + 1}/${phases.length} · ${phase.name} · ${phase.ms} ms · ${phase.note}`, Object.keys(meta).length ? meta : undefined);
  });

  if (normalized.files) {
    log(
      `files written · ${normalized.files.names.val} (${normalized.files.val.length} B) + ${normalized.files.names.smis} (${normalized.files.smis.length} B)`,
      { val: normalized.files.names.val, smis: normalized.files.names.smis }
    );
  }

  describePanels(normalized.panels).forEach((line) => log(`piece · ${line}`));

  log(
    `geometry · ${normalized.panels.length} panels · ${totalPoints(normalized.panels)} points · ${normalized.stats.notches || 0} notches · ${
      detail?.area ? `${detail.area} cm²` : "area n/a"
    } · hash ${fingerprint}`,
    { hash: fingerprint, panels: normalized.panels.length, points: totalPoints(normalized.panels) }
  );

  /* ------------------------------------ the verdict: drafted, or served from somewhere? */
  let verdict = "first";
  if (previous) {
    const sameInputs = previous.inputHash === inputHash;
    const sameGeometry = previous.fingerprint === fingerprint;
    const moved = diffMeasurements(previous.measurements, garment.measurements);
    if (!sameInputs && !sameGeometry) {
      verdict = "dynamic";
      log(
        `DYNAMIC ✓ inputs changed (${moved || "garment changed"}) → new geometry ${fingerprint} (was ${previous.fingerprint}) · every step above ran again`,
        { verdict, from: previous.fingerprint, to: fingerprint, changed: moved }
      );
    } else if (sameInputs && sameGeometry) {
      verdict = "repeat";
      log(
        `REPEAT · identical inputs → identical geometry ${fingerprint} · drafted again from scratch (no cache: ${phases.length} steps re-ran)`,
        { verdict, hash: fingerprint, steps: phases.length }
      );
    } else if (!sameInputs && sameGeometry) {
      verdict = "clamped";
      log(
        `CHECK ⚠ inputs changed (${moved}) but the geometry hash did not move — a fit knob is outside the design's range and was clamped`,
        { verdict, hash: fingerprint, changed: moved }
      );
    } else {
      verdict = "noise";
      log(
        `CHECK ⚠ identical inputs produced a different hash (${previous.fingerprint} → ${fingerprint}) — the draft is not deterministic here`,
        { verdict, from: previous.fingerprint, to: fingerprint }
      );
    }
  } else {
    log(`first draft of this garment with ${engine.code} in this session · hash ${fingerprint} · nothing was read from disk`, {
      verdict,
      hash: fingerprint,
    });
  }

  LAST_DRAFT.set(key, {
    fingerprint,
    inputHash,
    measurements: { ...garment.measurements },
    at: Date.now(),
    serial,
  });
  log(`draft #${serial} finished · ${engine.code} · ${elapsed} ms · ${normalized.panels.length} panels · ${verdict}`, {
    engine: engine.id,
    ms: elapsed,
    verdict,
    hash: fingerprint,
  });

  onRecord({
    serial,
    engine: engine.id,
    code: engine.code,
    garment: garment.id,
    name: garment.name,
    kind: garment.kind,
    figure: garment.figureId,
    layer: garment.layerId,
    panels: normalized.panels.length,
    points: totalPoints(normalized.panels),
    notches: normalized.stats.notches || 0,
    area: detail?.area || null,
    hash: fingerprint,
    inputHash,
    verdict,
    elapsed,
    steps: phases.length,
    source: detail?.designs
      ? detail.designs.map((d) => `@freesewing/${d.slug}@${d.version}`).join(" + ")
      : detail?.file || normalized.stats.engine || engine.code,
    clamped: phases.flatMap((p) => p.clamped || []),
  });

  return {
    ...normalized,
    engine,
    elapsed,
    detail,
    fingerprint,
    inputHash,
    verdict,
    serial,
  };
}

/** Textual pieces → real files, for the download the seamly engine offers. */
export function downloadPanels(files, doc) {
  if (!files) return null;
  const out = [
    { name: files.names.val, type: "application/xml", body: files.val },
    { name: files.names.smis, type: "application/xml", body: files.smis },
  ];
  if (!doc) return out;
  for (const file of out) {
    const blob = new Blob([file.body], { type: file.type });
    const url = URL.createObjectURL(blob);
    const a = doc.createElement("a");
    a.href = url;
    a.download = file.name;
    doc.body.appendChild(a);
    a.click();
    doc.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }
  return out;
}
