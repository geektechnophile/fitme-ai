/**
 * The drafting-source registry.
 *
 * Three engines, one shape. Each returns the same panel model the sheet already draws:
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
 *
 * Nothing here touches the network. FreeSewing core is the one heavy dependency, so it is
 * loaded by dynamic `import()` — the page paints and drafts its first sheet without it,
 * and the chunk only arrives when the FreeSewing tile is pressed.
 */

import { draft as atelierDraft } from "../data/blocks.js";
import { draftSeamly } from "./seamly.js";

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
];

export const ENGINE_IDS = ENGINES.map((e) => e.id);

/**
 * What the chooser actually offers. The atelier block room is still the house's own cut and
 * still drafts the start sheet and every catalogue thumbnail, but it is not a *choice* on
 * the drafting screen any more: the studio is asked for a FreeSewing cut or a Seamly one,
 * and each of those is produced by its own agent.
 */
export const OFFERED_ENGINES = ["freesewing", "seamly"];
export const DEFAULT_ENGINE = "freesewing";

export function engineById(id) {
  return ENGINES.find((e) => e.id === id) || ENGINES[0];
}

/**
 * Drafts a garment with one engine.
 * @param {string} engineId
 * @param {object} garment
 * @returns {{engineId: string, engine: object, panels: Array, trace: string[], stats: object, files: object|null}}
 */
export async function draftWith(engineId, garment) {
  const engine = engineById(engineId);
  const started = Date.now();
  const result = engine.load ? await engine.load(garment) : engine.draft(garment);
  return {
    ...normalize(result, engine.id),
    engine,
    elapsed: Date.now() - started,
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
