/**
 * Engine 3 — Seamly2D, by its own file format.
 *
 * The boundary first, because it is real: **Seamly2D is a desktop Qt/C++ application**
 * (GPL-3.0, <https://github.com/FashionFreedom/Seamly2D>). It has no browser runtime and no
 * JS API, so nothing in a web app can "link against Seamly". What a web app *can* share with
 * it is the thing that actually encodes a pattern in Seamly: the `.val` file and its
 * companion `.smis` measurement file.
 *
 * So this engine does not draw a look-alike. It:
 *
 *   1. writes a `.val` — Valentina's schema, `<draw>` per piece, `<calculation>` points whose
 *      every coordinate is a formula over SeamlyMe measurements and `#increments`
 *      (`src/engines/seamly-patterns.js`);
 *   2. writes the `.smis` those formulas resolve against, for this body;
 *   3. **drafts the sheet by reading the file back** (`val.js`): the formulas are evaluated
 *      against this garment's measurements and its increments — wearing ease, length, sleeve,
 *      hem flare, seam allowance — so the geometry on screen is what those formulas produce
 *      *now*.
 *
 * Change the length, the ease or the body and the `.val` evaluates to different panels. Open
 * the very same file in Seamly2D and it behaves the same way, because the parametric content
 * is in the file, not in this code.
 *
 * Both files are offered for download, so the hand-off runs in the other direction too.
 */

import { draftVal } from "./val.js";
import { SEAMLY_TEMPLATES, seamlyTemplateSource } from "./seamly-patterns.js";
import {
  describeMeasurements,
  describePanels,
  inputFingerprint,
  panelFingerprint,
  startDetail,
  totalArea,
} from "./detail.js";

/* --------------------------------------------------------------- measurements */

/**
 * SeamlyMe measurement names + values for one garment's body.
 * Names follow the application's own vocabulary (`chest_circ`, `hps_to_waist_back`,
 * `trouser_inseam` …), so a tailor's `.smis` and ours are the same dialect.
 */
export function seamlyMeasurements(garment) {
  const m = garment.measurements;
  const bust = m.bust_cm;
  const height = Math.round(bust * 1.72);
  return {
    chest_circ: bust,
    waist_circ: m.waist_cm,
    hip_circ: m.hip_cm,
    neck_circ: Math.round(bust * 0.38 * 10) / 10,
    shoulder_width: m.shoulder_cm,
    hem_circ: m.hem_cm,
    arm_shoulder_tip_to_wrist: m.sleeve_cm,
    arm_shoulder_tip_to_wrist_bent: m.sleeve_cm,
    hps_to_waist_front: Math.round(bust * 0.42),
    hps_to_waist_back: Math.round(bust * 0.42),
    waist_to_hip: Math.round(height * 0.055),
    waist_to_seat: Math.round(height * 0.14),
    trouser_inseam: Math.round(bust * 0.76),
    knee_circ: Math.round(bust * 0.36),
    highbust_circ: Math.round(bust * 0.92),
    bust_span: Math.round(bust * 0.22),
    armhole_circ: Math.round(bust * 0.22 + 1),
    height,
    garment_length: m.length_cm,
  };
}

/**
 * The garment's fit, as Seamly increments. These are the only numbers the template needs to
 * become *this* garment: the formulas do the rest.
 */
export function seamlyIncrements(garment) {
  const m = garment.measurements;
  return {
    ease: m.ease_cm,
    length: m.length_cm,
    sleeve: m.sleeve_cm,
    sa: m.sa_cm,
    /* hem flare: how far a quarter-panel's hem edge stands out past its chest line */
    hem: Math.max(0, Math.round(((m.hem_cm - m.bust_cm - m.ease_cm) / 2) * 10) / 10),
    /* the leg is as long as the garment says: a 100 cm trouser gets a 78 cm inseam, a
     * 45 cm pair of shorts gets 23 cm — the same template, a different increment */
    inseam: Math.max(16, Math.round(m.length_cm - Math.round(m.bust_cm * 1.72 * 0.14))),
  };
}

const esc = (s) =>
  String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/* -------------------------------------------------------------------- writer */

/**
 * SeamlyMe `.smis` — the measurement file the `.val` formulas resolve against.
 * @returns {string} XML
 */
export function toSmis(garment) {
  const table = seamlyMeasurements(garment);
  const rows = Object.entries(table)
    .map(
      ([name, value]) =>
        `        <measurement name="${esc(name)}" value="${value}" description="loomspire ${name}"/>`
    )
    .join("\n");
  return [
    `<?xml version="1.0" encoding="UTF-8"?>`,
    `<measurements>`,
    `    <version>0.3.0</version>`,
    `    <unit>cm</unit>`,
    `    <pm_system>998</pm_system>`,
    `    <body>`,
    `        <name>${esc(`${garment.figureId}-${garment.layerId}`)}</name>`,
    `        <notes>Loomspire ${esc(garment.name)} (${esc(garment.kind)}), drafted by formula</notes>`,
    `    </body>`,
    `    <measurements>`,
    rows,
    `    </measurements>`,
    `</measurements>`,
    ``,
  ].join("\n");
}

/** Which template family cuts which kind. */
export function templateFor(kind) {
  if (["skirt", "cape"].includes(kind)) return "skirt";
  if (["trousers", "shorts"].includes(kind)) return "trouser";
  return "bodice";
}

/** True when the garment has a sleeve to draft. */
const hasSleeve = (garment) => garment.kind !== "vest" && garment.measurements.sleeve_cm >= 6;

/**
 * The pattern file for one garment: the template's formulas with this garment's increments.
 * @returns {string} `.val` XML
 */
export function toVal(garment) {
  return seamlyTemplateSource(templateFor(garment.kind), garment.kind, seamlyIncrements(garment), {
    sleeve: hasSleeve(garment),
  });
}

export const smisName = (garment) => `loomspire-${garment.figureId}-${garment.layerId}.smis`;
export const valName = (garment) => `loomspire-${garment.kind}-${garment.figureId}-${garment.layerId}.val`;

/* -------------------------------------------------------------------- draft */

/**
 * Drafts the garment by evaluating its own `.val`.
 * @param {object} garment
 * @returns {{panels: Array, trace: string[], stats: object, files: object}}
 */
export function draftSeamly(garment) {
  const detail = startDetail("seamly", garment);
  const template = templateFor(garment.kind);
  const increments = seamlyIncrements(garment);
  const measurements = seamlyMeasurements(garment);
  const val = toVal(garment);

  detail.phase(
    "template",
    `${SEAMLY_TEMPLATES[template].file} written for this garment · ${(val.match(/<draw /g) || []).length} draw(s) · ${
      (val.match(/<point /g) || []).length
    } points · ${(val.match(/<spline /g) || []).length} spline(s) · ${val.length} bytes`,
    { file: SEAMLY_TEMPLATES[template].file, bytes: val.length }
  );
  detail.phase(
    "measurements",
    `${Object.keys(measurements).length} SeamlyMe measurements · ${describeMeasurements(garment.measurements)}`,
    { measurements }
  );
  detail.phase(
    "increments",
    Object.entries(increments)
      .map(([k, v]) => `#${k} ${v}`)
      .join(" · "),
    { increments }
  );

  const drafted = draftVal(val, measurements);
  for (const draw of drafted.drawStats) {
    detail.phase(
      `eval ${draw.name}`,
      `${draw.points} points · ${draw.lines} line(s) · ${draw.splines} spline(s) · ${draw.notches} notch(es) · ${draw.formulas} formula(s) → ${draw.pts} points`,
      { kind: "draw", draw: draw.name, formulas: draw.formulas, pts: draw.pts, ms: draw.ms }
    );
  }

  const panels = drafted.panels.map((panel) => ({
    ...panel,
    saCm: increments.sa,
  }));

  const formulas = panels.reduce((n, p) => n + (p.formulas || 0), 0);
  const trace = [
    `Loomspire ${SEAMLY_TEMPLATES[template].file} (Valentina schema 0.2.4) — read back and evaluated for this body`,
    `${panels.length} draw${panels.length === 1 ? "" : "s"} · ${formulas} formula${formulas === 1 ? "" : "s"} resolved · ${
      Object.keys(measurements).length
    } SeamlyMe measurements · ${Object.entries(drafted.increments)
      .map(([k, v]) => `#${k} ${Math.round(v * 10) / 10}`)
      .join(" · ")}`,
    `increments from the garment: ease ${increments.ease} cm · length ${increments.length} cm · sleeve ${increments.sleeve} cm · hem flare ${increments.hem} cm · allowance ${increments.sa} cm`,
    `Seamly2D is desktop-only (Qt/C++, GPL-3.0): the file is the interface — open this .val with the .smis beside it and it drafts the same pieces.`,
  ];

  const record = detail.finish({
    inputHash: inputFingerprint(garment),
    fingerprint: panelFingerprint(panels),
    panelLines: describePanels(panels),
    file: SEAMLY_TEMPLATES[template].file,
    bytes: val.length,
    draws: drafted.drawStats,
    increments,
    formulas,
    measurementsUsed: Object.keys(measurements).length,
    panels: panels.length,
    points: panels.reduce((n, p) => n + p.pts.length, 0),
    notches: panels.reduce((n, p) => n + (p.notches || []).length, 0),
    area: totalArea(panels),
  });

  return {
    panels,
    detail: record,
    trace,
    stats: {
      engine: "Seamly2D .val",
      version: "0.2.4",
      file: SEAMLY_TEMPLATES[template].file,
      parts: panels.length,
      points: panels.reduce((n, p) => n + p.pts.length, 0),
      darts: 0,
      notches: panels.reduce((n, p) => n + (p.notches || []).length, 0),
      formulas,
      increments: drafted.increments,
      measurements: Object.keys(measurements).length,
    },
    files: {
      val,
      smis: toSmis(garment),
      names: { val: valName(garment), smis: smisName(garment) },
    },
    meta: {
      stamp: `drafted from .val · seamly 0.2.4 · ${SEAMLY_TEMPLATES[template].file}`,
    },
  };
}
