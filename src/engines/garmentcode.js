/**
 * Engine 4 — GarmentCode, by its own component programs.
 *
 * `maria-korosteleva/GarmentCode` (MIT) is the research sewing-pattern codebase behind *Garment
 * Code: Computational Sewing Pattern Design for Non-Experts*: you give it a body parameter file
 * and a design parameter tree, and a library of **garment programs** (`assets/garment_programs/`)
 * composes panels edge by edge, records which edge stitches to which (`Stitches`), and hands the
 * result to a cloth simulator.
 *
 * The boundary, stated plainly because it is real:
 *
 *   * GarmentCode is Python — `numpy`, `scipy`, `shapely`, a SMPL body mesh and a simulation. None
 *     of that runs in a browser, and shipping a 200 MB Pyodide runtime to draw a bodice would be a
 *     worse answer than the pattern.
 *   * What *is* portable is the part that decides the pattern: the body's parameters, the design
 *     tree, and the arithmetic each component applies to them. `gc-body.js` ports the first two,
 *     `gc-panels.js` ports the components, and this file assembles them into a draft.
 *
 * So this is a **port, not a binding**, and it says so where it matters:
 *
 *   * every panel is built from the published formulas (the ratios, the shoulder inclination, the
 *     hip inclination, the rise, the crotch extension, the circle-skirt arcs), with a comment
 *     naming the source function;
 *   * a dart is *drawn* rather than cut out of the outline, because this sheet is a cutter's
 *     drawing and GarmentCode's own SVG export marks darts too;
 *   * the sleeve cap is built from the armhole's own chord and the garment's sleeve angle rather
 *     than by GarmentCode's 3D projection of the armhole onto a cylinder — the projection needs the
 *     mesh it has and we do not.
 *
 * Panels come out in the page's one panel model, so the sheet draws them and `lib/stitch.js` sews
 * them into the front and back views exactly as it does for FreeSewing and Seamly.
 *
 * Upstream: https://github.com/maria-korosteleva/GarmentCode @ 3b3c23c (MIT, © Maria Korosteleva).
 */

import { gcBody, gcDesign } from "./gc-body.js";
import {
  NECKLINES,
  bodiceHalf,
  circleSkirtHalf,
  fittedSkirtHalf,
  hoodPanel,
  panelSkirtHalf,
  pantPanel,
  sleevePanels,
  torsoHalf,
  waistbandPanel,
} from "./gc-panels.js";
import {
  describeMeasurements,
  describePanels,
  inputFingerprint,
  panelFingerprint,
  startDetail,
  totalArea,
} from "./detail.js";

const r1 = (v) => Math.round(v * 10) / 10;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/** The neckline shapes are part of the engine's contract; re-exported for tests and replays. */
export { NECKLINES };

/* -------------------------------------------------------------- the assembly */

/**
 * A GarmentCode draft in the page's panel model.
 *
 * @param {object} garment - catalogue garment (`kind`, `measurements`, `layerId`)
 * @returns {{panels: Array, detail: object, trace: string[], stats: object, meta: object}}
 */
export function draftGarmentCode(garment) {
  const detail = startDetail("garmentcode", garment);
  const M = garment?.measurements || {};
  const body = gcBody(M);
  const { design, program, parts, name: designName } = gcDesign(garment);

  detail.phase(
    "body",
    `GarmentCode BodyParameters · ${Object.keys(body).length} keys · bust ${body.bust} · waist ${body.waist} · hips ${body.hips} cm · height ${body.height} cm`,
    { body: { bust: body.bust, waist: body.waist, hips: body.hips, height: body.height } }
  );
  detail.phase(
    "design",
    `design tree · ${parts.join(" · ")} · ${describeMeasurements(M)}`,
    { parts, name: designName }
  );

  const panels = [];
  const rules = [];
  let armholes = [];

  if (program.upper) {
    const builder = program.upper === "FittedShirt" ? bodiceHalf : torsoHalf;
    const front = builder(body, design, "front");
    const back = builder(body, design, "back");
    panels.push(front.panel, back.panel);
    armholes = [front.armhole, back.armhole];
    rules.push(["centre front (fold)", "front"], ["centre back (fold)", "back"]);
    detail.phase(
      program.upper === "FittedShirt" ? "bodice" : "tee",
      `${program.upper}: front + back halves · ${front.panel.pts.length}+${back.panel.pts.length} points · ` +
        `${front.panel.darts.length + back.panel.darts.length} dart(s) · armhole ${r1(front.armhole.chord)} cm`,
      { parts: 2, darts: front.panel.darts.length + back.panel.darts.length }
    );

    const sleeves = sleevePanels(
      body,
      design,
      {
        chord: (armholes[0].chord + armholes[1].chord) / 2,
        length: (armholes[0].length + armholes[1].length) / 2,
      }
    );
    sleeves.forEach((panel) => panels.push(panel));
    if (sleeves.length) {
      rules.push(["armhole", "sleeve"]);
      detail.phase(
        "sleeve",
        `${design.sleeve.sleeveless.v ? "sleeveless" : `cap ${r1((armholes[0].chord + armholes[1].chord) / 2)} cm wide at ${design.sleeve.sleeve_angle.v}°`} · ` +
          `${sleeves.length} piece(s) · length ${design.sleeve.length.v}`,
        { pieces: sleeves.length }
      );
    }

    if (program.hood) {
      panels.push(hoodPanel(body, design));
      rules.push(["neckline", "hood"]);
      detail.phase("hood", `Hood2Panels · one half, cut twice · crown ${r1(body.head_l * 1.25)} cm`, { pieces: 1 });
    }
  }

  if (program.bottom === "Skirt2") {
    panels.push(panelSkirtHalf(body, design, "front"), panelSkirtHalf(body, design, "back"));
    rules.push(["waist", "skirt"]);
    detail.phase(
      "skirt",
      `Skirt2 · front + back panels · waist edge ${r1(body.waist - body.waist_back_width)} cm · flare ${design.skirt.flare.v} cm`,
      { pieces: 2 }
    );
  } else if (program.bottom === "PencilSkirt") {
    panels.push(fittedSkirtHalf(body, design, "front"), fittedSkirtHalf(body, design, "back"));
    rules.push(["waist", "skirt"]);
    detail.phase("skirt", `PencilSkirt · fitted panels · flare ${design["pencil-skirt"].flare.v}`, { pieces: 2 });
  } else if (program.bottom === "Pants") {
    panels.push(pantPanel(body, design, "front"), pantPanel(body, design, "back"));
    rules.push(["crotch", "front+back"], ["outseam", "front+back"]);
    detail.phase(
      "pants",
      `Pants · front + back · leg ${r1(design.pants.length.v * body._leg_length)} cm · crotch extension ${r1(
        Math.max(1.5, body.leg_circ - body.hips / 2 + 5) * design.pants.width.v
      )} cm`,
      { pieces: 2 }
    );
  } else if (program.bottom === "SkirtCircle") {
    /* a cape: the nearest construction GarmentCode has — a circle of cloth on a small opening */
    const opening = body.neck_w + 10;
    const length = clamp(M.length_cm || 90, 50, 130);
    const arcFraction = clamp(design["flare-skirt"].suns.v * 2, 0.5, 2 * Math.PI);
    panels.push(
      circleSkirtHalf(body, design, "front", { opening, length, arcFraction }),
      circleSkirtHalf(body, design, "back", { opening, length, arcFraction })
    );
    detail.phase(
      "circle",
      `SkirtCircle as a cape · opening ${r1(opening)} cm · length ${r1(length)} cm · ${r1((arcFraction / (2 * Math.PI)) * 100)}% of a circle, in two panels`,
      { pieces: 2, opening, length }
    );
  }

  if (program.wb) {
    panels.push(waistbandPanel(body, design));
    rules.push(["waistband", "waist"]);
    detail.phase("waistband", `StraightWB · ${r1(design.waistband.width.v * body.hips_line)} cm band`, { pieces: 1 });
  }

  /* GarmentCode keeps y up; this page draws y down. Flip each piece inside its own height, so the
   * shoulder and the waist end up at the top where a cutter expects them. */
  const emitted = panels.map((panel, index) => {
    const ys = panel.pts.map(([, y]) => y);
    const top = Math.max(...ys);
    const flip = ([x, y]) => [r1(x), r1(top - y)];
    const pts = panel.pts.map(flip);
    return {
      code: String.fromCharCode(65 + index),
      name: panel.name,
      label: panel.label,
      count: panel.count,
      onFold: panel.onFold,
      pts,
      darts: (panel.darts || []).map((dart) => ({
        apex: flip(dart.apex),
        a: flip(dart.a),
        b: flip(dart.b),
      })),
      marks: (panel.marks || []).map(flip),
      notches: (panel.notches || []).map(([x, y, ang]) => {
        const [fx, fy] = flip([x, y]);
        return [fx, fy, ang];
      }),
      saCm: Number(M.sa_cm) || 1,
    };
  });

  const notches = emitted.reduce((n, p) => n + p.notches.length, 0);
  const darts = emitted.reduce((n, p) => n + p.darts.length, 0);
  const points = emitted.reduce((n, p) => n + p.pts.length, 0);

  const trace = [
    `GarmentCode (MIT, upstream 3b3c23c) — its garment programs, re-implemented in JavaScript`,
    `${parts.join(" · ")} · ${emitted.length} panels · ${points} points · ${darts} dart(s) · ${notches} notch(es)`,
    `body: bust ${body.bust} · waist ${body.waist} · hips ${body.hips} · shoulder ${body.shoulder_w} · ` +
      `shoulder inclination ${body.shoulder_incl}° · hip inclination ${body.hip_inclination}°`,
    `design: width ×${design.shirt.width.v} · flare ×${design.shirt.flare.v} · length ×${design.shirt.length.v} · ` +
      `sleeve ${design.sleeve.sleeve_angle.v}° · ${design.sleeve.length.v} of the arm`,
    `stitching intent: ${rules.map(([a, b]) => `${a} ↔ ${b}`).join(" · ")}`,
    `the Python package cannot run in a browser (numpy/scipy/SMPL/cloth simulation): this is its component ` +
      `arithmetic, not a binding — darts are drawn rather than cut out, and the sleeve cap is built from the ` +
      `armhole's chord rather than by projecting it onto a cylinder.`,
  ];

  const record = detail.finish({
    inputHash: inputFingerprint(garment),
    fingerprint: panelFingerprint(emitted),
    panelLines: describePanels(emitted),
    design: designName,
    parts,
    panels: emitted.length,
    points,
    darts,
    notches,
    area: totalArea(emitted),
    body: {
      bust: body.bust,
      waist: body.waist,
      hips: body.hips,
      shoulder: body.shoulder_w,
      shoulderIncl: body.shoulder_incl,
      hipIncl: body.hip_inclination,
    },
    rules: rules.map(([a, b]) => `${a} ↔ ${b}`),
  });

  return {
    panels: emitted,
    detail: record,
    trace,
    stats: {
      engine: "GarmentCode (JS port)",
      version: "0.1.0",
      design: designName,
      parts: emitted.length,
      points,
      darts,
      notches,
      body: body.bust,
    },
    meta: {
      stamp: `drafted live · garmentcode 3b3c23c (port) · ${parts.join(" + ")}`,
    },
  };
}

export default draftGarmentCode;
