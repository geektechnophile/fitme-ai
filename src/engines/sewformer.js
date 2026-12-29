/**
 * Engine 4 — SewFormer: its pattern spec, read.
 *
 * `sail-sg/sewformer` (*Towards Garment Sewing Pattern Reconstruction from a Single Image*, Liu,
 * Xu, Lin, Liang, Yan — SIGGRAPH Asia 2023) is the fourth way to get a pattern onto this page, and
 * it is a very different animal from the other three. FreeSewing drafts from measurements, Seamly
 * from a `.val`, GarmentCode from a design tree. SewFormer **looks at a photograph of a garment and
 * writes the sewing pattern down**: a vision backbone, a DETR-style decoder, and — this is the part
 * that travels — a fixed output format.
 *
 * The boundary, stated plainly because it is real:
 *
 *   * the model is Python/PyTorch, needs a checkpoint from HuggingFace (`liulj/sewformer`), needs
 *     SMPL/RSC-Net body predictions to condition on, and its *simulation* half needs Autodesk Maya
 *     (`SewFactory`, `mayapy`, Windows). None of that runs in a browser, and a 200 MB Pyodide
 *     runtime would still have no weights to load.
 *   * the repository **ships no licence**. So nothing from it is copied here: no code, no template
 *     JSON, no weights. `sw-spec.js` is an independent implementation of the format their
 *     `inference.py` writes, and `sw-templates.js` drafts its own templates in that format for this
 *     page. What is borrowed is the *idea* — the spec schema, the relative-curvature convention,
 *     the parameter/influence mechanism, and the panel vocabulary — all of which the paper
 *     documents and which cannot be copyrighted as such. See `docs/sewformer.md` and `NOTICE`.
 *
 * So this engine runs **the half of SewFormer that is portable**: given a template and a body, it
 * applies the template's parameters exactly as their pattern library does (edge ends moved along
 * the edge's own axis, in the order the template declares), decodes the resulting spec — closed
 * vertex loops, one relative control point per curved edge, a stitch list of `(panel, edge)` pairs —
 * into cut pieces, and hands them to the sheet and to `lib/stitch.js` like any other draft.
 *
 * The photograph is the one thing that cannot happen here, and the trace says so.
 *
 * Upstream: https://github.com/sail-sg/sewformer @ 281202a (no licence published; cited, not copied).
 */

import { applyParameters, decodeSpec } from "./sw-spec.js";
import { KIND_TEMPLATE, TEMPLATES, templateFor } from "./sw-templates.js";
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
const num = (v, fallback) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : fallback);

/* The reference body every template is drafted on — the same 92 cm bust `gc-body.js` calls the mean
 * and `mean_all.yaml` calls `bust`. A garment's own measurements arrive as parameter values. */
const REF = Object.freeze({ bust: 92, waist: 74, hip: 95 });

/** The reference length of each template, in cm, so a garment's length is an additive parameter. */
const REF_LENGTH = Object.freeze({
  tee: 66,
  jacket: 76,
  hoodie: 74,
  dress: 22,
  skirt: 62,
  pants: 92,
  jumpsuit: 92,
  cape: 68,
});

/** The reference sleeve length of each template, in cm. */
const REF_SLEEVE = Object.freeze({ tee: 15, jacket: 17, hoodie: 17, dress: 13, jumpsuit: 14 });

/** Sleeveless kinds: the template keeps its sleeves, the value retires them. */
const SLEEVELESS = new Set(["vest"]);

const LABELS = Object.freeze({
  front: "FRONT HALF",
  back: "BACK HALF",
  front_left: "FRONT LEFT",
  front_right: "FRONT RIGHT",
  top_front: "BODICE FRONT",
  top_back: "BODICE BACK",
  lfsleeve: "SLEEVE LEFT",
  rfsleeve: "SLEEVE RIGHT",
  skirt_front: "SKIRT FRONT",
  skirt_back: "SKIRT BACK",
  cape_front: "CAPE FRONT",
  cape_back: "CAPE BACK",
  pant_front_left: "TROUSER FRONT LEFT",
  pant_front_right: "TROUSER FRONT RIGHT",
  pant_back_left: "TROUSER BACK LEFT",
  pant_back_right: "TROUSER BACK RIGHT",
  jumpsuit_front_left: "JUMPSUIT FRONT LEFT",
  jumpsuit_front_right: "JUMPSUIT FRONT RIGHT",
  jumpsuit_back_left: "JUMPSUIT BACK LEFT",
  jumpsuit_back_right: "JUMPSUIT BACK RIGHT",
  waistband: "WAISTBAND",
  neckband: "NECK BAND",
  Lhood: "HOOD LEFT",
  Rhood: "HOOD RIGHT",
});

const labelFor = (name) => LABELS[name] || String(name).replace(/[_-]+/g, " ").toUpperCase();

/* --------------------------------------------------------------- the parameters */

/**
 * This garment → SewFormer parameter values.
 *
 * Every value is a *number the template understands*: `wideness` is a multiplier on the panel's own
 * width, `length` is centimetres added to the hem, `collar_wide` a multiplier on the neck. They are
 * derived from the same nine measurements the other engines read, so the same garment drafted by
 * all four sources is the same garment.
 *
 * @param {object} garment
 * @param {object} template - one of `TEMPLATES`
 * @returns {object} `{ name: value }`
 */
export function sfParameters(garment, template) {
  const M = garment?.measurements || {};
  const kind = garment?.kind || "tee";
  const name = template?.name || "tee";

  const bust = num(M.bust_cm, REF.bust);
  const waist = num(M.waist_cm, Math.round(bust * 0.8));
  const hip = num(M.hip_cm, Math.round(bust * 1.03));
  const hem = num(M.hem_cm, Math.round(bust * 1.04));
  const lengthCm = num(M.length_cm, 70);
  const sleeveCm = num(M.sleeve_cm, 20);
  const ease = Number(M.ease_cm) || 0;

  /* the template is drafted on a 92 cm bust with a little ease already in it, so the multiplier is
   * the body plus its ease over that reference: a tee cut this way adds up to half a body, which is
   * what the cut validator's balance check asks a front and a back to do */
  const bustRatio = (bust + ease) / REF.bust;
  const waistRatio = waist / REF.waist;
  const hipRatio = hip / REF.hip;
  const sweep = hem / hip;

  const values = {};
  const lower = ["skirt", "trousers", "shorts"].includes(kind);

  /* width: a top follows the bust, a bottom the hip, a skirt its own sweep */
  if (name === "cape") values.wideness = clamp(0.55 + sweep * 0.4, 0.6, 1.6);
  else if (lower) values.wideness = clamp(hipRatio, 0.6, 3);
  else values.wideness = clamp(bustRatio, 0.55, 1.9);

  /* length: an addition to the hem, in cm, against the template's own reference length */
  const refLength = REF_LENGTH[name] ?? 70;
  const target = clamp(lengthCm, 24, 165);
  if (name === "pants" || name === "jumpsuit") values.length = clamp(target - refLength, -60, 24);
  else if (name === "skirt" || name === "cape") values.skirt_length = clamp(target - refLength, -30, 80);
  else values.length = clamp(target - refLength, -30, 70);
  if (name === "dress") values.top_length = clamp((target - 90) * 0.25, -12, 24);

  /* sleeve: how much longer than the template's own sleeve, and how much wider than the bust's */
  const refSleeve = REF_SLEEVE[name] ?? 15;
  values.sllength = SLEEVELESS.has(kind) ? 0 : clamp(sleeveCm - refSleeve, -12, 40);
  values.sleeve_wide = clamp(1 + (bustRatio - 1) * 0.6 + ease / 220, 0.7, 1.7);

  /* neck: a wider body has a wider neck; a coat's front opening is deeper than a tee's */
  values.collar_wide = clamp(Math.pow(bustRatio, 0.5), 0.7, 1.7);
  values.fcollar_depth = clamp(kind === "vest" ? 3 : kind === "coat" || kind === "robe" ? 2.2 : kind === "shirt" ? 1.4 : 1, 0.4, 4);
  values.bcollar_depth = clamp(kind === "coat" ? 1.6 : 1, 0.5, 3);
  values.sldepth = clamp(1 + ease / 36, 0.6, 1.9);

  /* waist and legs */
  values.waist_wideness = clamp(waistRatio, 0.7, 2.2);
  values.skirt_wideness = clamp(0.6 + sweep * 0.5, 0.7, 2.4);
  values.trouser_wideness = clamp(hipRatio, 0.7, 1.8);
  values.crotch_depth = clamp((hipRatio - 1) * 8, -8, 6);

  /* Keep only what this template declares, and keep it inside the range the template declares:
   * the body is unbounded, the template is not, and a parameter handed a value it never promised to
   * accept would be clamped a step later with a note nobody asked for. */
  const declared = template?.spec?.parameters || {};
  const out = {};
  for (const [key, parameter] of Object.entries(declared)) {
    const raw = Number(values[key]);
    const [lo, hi] = parameter.range || [-Infinity, Infinity];
    const value = Number.isFinite(raw) ? clamp(raw, lo, hi) : clamp(0, lo, hi);
    out[key] = Math.round(value * 100) / 100;
  }
  return out;
}

/* ------------------------------------------------------------------- the draft */

/**
 * A SewFormer draft in the page's panel model.
 *
 * @param {object} garment - catalogue garment (`kind`, `measurements`)
 * @returns {{panels: Array, detail: object, trace: string[], stats: object, meta: object}}
 */
export function draftSewformer(garment) {
  const detail = startDetail("sewformer", garment);
  const M = garment?.measurements || {};
  const template = templateFor(garment?.kind);
  const values = sfParameters(garment, template);
  const { spec, clamped } = applyParameters(template.spec, values);

  /* a vest keeps the tee's armscye and loses its sleeves: the panels go, the stitches that named
   * them go with them, because a spec whose stitch list points at a missing panel is not a spec */
  const sleeveless = SLEEVELESS.has(garment?.kind);
  if (sleeveless) {
    for (const name of Object.keys(spec.pattern.panels)) {
      if (/sleeve/.test(name)) delete spec.pattern.panels[name];
    }
    spec.pattern.stitches = spec.pattern.stitches.filter((pair) => pair.every((side) => spec.pattern.panels[side.panel]));
    delete spec.parameters.sllength;
    delete spec.parameters.sleeve_wide;
  }

  const decoded = decodeSpec(spec);

  detail.phase(
    "template",
    `SewFactory-style template \`${template.name}\` · ${decoded.panels.length} panels · ` +
      `${decoded.panels.reduce((n, p) => n + p.edges, 0)} edges, ${decoded.panels.reduce((n, p) => n + p.curved, 0)} curved · ` +
      `${decoded.stitches.length} stitch pair(s) · ${template.note}`,
    { template: template.name, panels: decoded.panels.length, stitches: decoded.stitches.length }
  );

  detail.phase(
    "parameters",
    `${Object.keys(values).length} parameter(s) → ${Object.entries(values)
      .map(([k, v]) => `${k} ${v}`)
      .join(", ")}${clamped.length ? ` · ${clamped.map((c) => `${c.name} clamped ${c.asked}→${c.used}`).join(", ")}` : ""}`,
    { values, clamped: clamped.map((c) => c.name) }
  );

  /* the spec is y-up in centimetres, with the panels placed on the body; the sheet is y-down, one
   * piece per box, so each panel is flipped inside its own height */
  const emitted = decoded.panels.map((panel, index) => {
    const top = Math.max(...panel.pts.map(([, y]) => y));
    const right = Math.max(...panel.pts.map(([x]) => x));
    /* y up → y down, and the centre line carried to the right edge: `lib/stitch.js` places a half
     * by mirroring it about x = 0 after shifting it left by its own width, so a half is expected to
     * arrive with its fold/centre edge on the right, exactly as the other three engines emit it */
    const flip = ([x, y]) => [r1(right - x), r1(top - y)];
    const pts = panel.pts.map(flip);
    const cut = template.cut?.[panel.name] ?? 1;

    /* a notch at the two ends of every stitch edge: the cutter's marks, and the sheet's proof that
     * the spec's stitch list reached the paper */
    const edges = template.spec.pattern.panels[panel.name]?.edges || [];
    const stitched = new Set(
      decoded.stitches.filter((pair) => pair.some((side) => side.panel === panel.name)).flatMap((pair) => pair.filter((s) => s.panel === panel.name).map((s) => s.edge))
    );
    const notches = [...stitched]
      .map((id) => edges[id]?.endpoints?.[0])
      .filter((v) => v !== undefined)
      .map((v) => {
        const [x, y] = template.spec.pattern.panels[panel.name].vertices[v];
        const [fx, fy] = flip([x, y]);
        return [fx, fy, 90];
      });

    /* one mark on the centre line of every piece that is cut on the fold: the grain arrow's place */
    const marks = template.fold?.includes(panel.name)
      ? [[r1(pts.reduce((n, p) => n + p[0], 0) / pts.length), r1(top)]]
      : [];

    return {
      code: String.fromCharCode(65 + index),
      name: panel.name,
      label: labelFor(panel.name),
      count: cut,
      onFold: Boolean(template.fold?.includes(panel.name)),
      pts,
      darts: [],
      marks,
      notches,
      saCm: Number(M.sa_cm) || 1,
    };
  });

  const points = emitted.reduce((n, p) => n + p.pts.length, 0);
  const notches = emitted.reduce((n, p) => n + p.notches.length, 0);
  const curved = decoded.panels.reduce((n, p) => n + p.curved, 0);

  const seams = decoded.stitches.map(
    ([a, b]) => `${a.panel}[${template.spec.pattern.panels[a.panel].edges[a.edge] ? "" : "?"}${a.edge}] ↔ ${b.panel}[${b.edge}]`
  );

  detail.phase(
    "decode",
    `${decoded.panels.length} panel outlines · ${points} points · ${curved} bowed edge(s) sampled from one relative ` +
      `control point each · ${notches} notch(es) at the stitch ends · cut counts ${emitted.map((p) => p.count).join("+")}`,
    { points, curved, notches }
  );
  detail.phase(
    "stitch map",
    `${decoded.stitches.length} sewn pairs read from the spec: ${seams.join(" · ")}`,
    { seams: decoded.stitches.length }
  );

  const kindNote = KIND_TEMPLATE[garment?.kind] ? `${garment.kind} → \`${template.name}\`` : `unknown kind → \`${template.name}\``;

  const trace = [
    `SewFormer (upstream 281202a, no licence published — format re-implemented, nothing copied)`,
    `${kindNote} · ${emitted.length} panels · ${points} points · ${curved} curved edges · ${notches} notch(es) · ` +
      `${decoded.stitches.length} stitch pair(s)`,
    `body: bust ${r1(num(M.bust_cm, REF.bust))} · waist ${r1(num(M.waist_cm, REF.waist))} · hip ${r1(num(M.hip_cm, REF.hip))} cm · ` +
      `${describeMeasurements(M)}`,
    `parameters: ${Object.entries(values).map(([k, v]) => `${k} ${v}`).join(" · ")}`,
    `spec: vertices in cm, curvature relative (along the edge / across it, both as fractions of its length), ` +
      `panels translated onto the body (front z > 0, back z < 0)`,
    `the photograph-to-pattern half is Python/PyTorch + a HuggingFace checkpoint + SMPL, and its simulator needs Maya: ` +
      `what runs here is its spec — the template, the parameter influences and the decoder — not the model.`,
  ];

  const area = totalArea(emitted);
  const record = detail.finish({
    inputHash: inputFingerprint(garment),
    fingerprint: panelFingerprint(emitted),
    panelLines: describePanels(emitted),
    design: template.name,
    panels: emitted.length,
    points,
    darts: 0,
    notches,
    area,
    template: template.name,
    parameters: values,
    stitches: decoded.stitches.length,
    body: {
      bust: r1(num(M.bust_cm, REF.bust)),
      waist: r1(num(M.waist_cm, REF.waist)),
      hip: r1(num(M.hip_cm, REF.hip)),
    },
    rules: seams,
  });

  return {
    panels: emitted,
    detail: record,
    trace,
    stats: {
      engine: "SewFormer (spec, re-implemented)",
      version: "0.1.0",
      design: template.name,
      parts: emitted.length,
      points,
      darts: 0,
      notches,
      stitches: decoded.stitches.length,
      body: r1(num(M.bust_cm, REF.bust)),
    },
    meta: {
      /* the sheet's plate is 44 characters wide, so what it says has to fit: the upstream commit,
       * the fact that only the spec ran, and which template drafted it */
      stamp: `sewformer 281202a (spec) · template ${template.name}`,
    },
  };
}

/** Every template, for tests, replays and the docs. */
export const SF_TEMPLATES = TEMPLATES;

export default draftSewformer;
