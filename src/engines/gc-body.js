/**
 * GarmentCode — the body and the design, before a single stitch is drawn.
 *
 * `maria-korosteleva/GarmentCode` (MIT, pinned at 3b3c23c) is a Python research codebase: it
 * consumes a **body parameter file** (`assets/bodies/mean_all.yaml`) and a **design parameter
 * tree** (`assets/design_params/default.yaml`, `t-shirt.yaml`) and produces a sewing pattern from
 * a library of garment programs (`assets/garment_programs/*.py`: tee, bodice, sleeves,
 * skirt_paneled, pants, bands, collars, circle_skirt …).
 *
 * Neither half can run in a browser. So this file is the *first* half of the port, and it is
 * deliberately mechanical:
 *
 *   * `gcBody()` fills the same 26 keys GarmentCode's `BodyParameters` exposes — the same names,
 *     the same units (cm, and degrees for the three inclinations), and the same `_derived` keys
 *     (`_waist_level`, `_leg_length`, `_bust_line`, `_hip_inclination`, `_armscye_depth`,
 *     `_base_sleeve_balance`) that its components read. The values come from this page's own
 *     four measurements by the proportions in `mean_all.yaml` — a 172 cm / 100 cm-bust body — so
 *     the numbers are ours, the vocabulary is GarmentCode's (see `PROPORTIONS` for each ratio).
 *   * `gcDesign()` is `assets/design_params/*.yaml` transcribed to JSON: the same `{v}` leaves,
 *     the same nesting, only the parameters this port actually reads. `t-shirt.yaml` is included
 *     as published; `default.yaml` is trimmed to the keys used here.
 *
 * What is *not* here: the 3D body mesh, the simulation, and the fittings. Nothing in this page
 * needs a cloth solver to draw a pattern, and pretending otherwise would be the one thing an
 * integration must not do.
 */

/* ------------------------------------------------------------------ proportions */

/**
 * Every ratio is `value / 99.84` (the bust of the reference body in `mean_all.yaml`) or
 * `value / 171.99` (its height), so the comment beside each one is checkable against the file.
 * Angles are in degrees — GarmentCode's components call `np.deg2rad(body['_shoulder_incl'])`.
 */
const PROPORTIONS = Object.freeze({
  height: { of: "bust", ratio: 1.7228 }, // 171.99 / 99.84
  head_l: { of: "height", ratio: 0.1531 }, // 26.33 / 171.99
  waist_line: { of: "height", ratio: 0.2145 }, // 36.89 / 171.99 — hps to waist, back
  hips_line: { of: "height", ratio: 0.1365 }, // 23.48 / 171.99 — waist to hip
  bust_line: { of: "bust", ratio: 0.2573 }, // 25.69 / 99.84
  vert_bust_line: { of: "bust", ratio: 0.2118 }, // 21.14 / 99.84
  underbust: { of: "bust", ratio: 0.8639 }, // 86.25 / 99.84
  back_width: { of: "bust", ratio: 0.4775 }, // 47.68 / 99.84
  waist_back_width: { of: "waist", ratio: 0.4641 }, // 39.14 / 84.33
  hip_back_width: { of: "hips", ratio: 0.5298 }, // 54.82 / 103.48
  neck_w: { of: "bust", ratio: 0.1896 }, // 18.93 / 99.84
  shoulder_w: { of: "bust", ratio: 0.3652 }, // 36.46 / 99.84
  armscye_depth: { of: "bust", ratio: 0.1289 }, // 12.87 / 99.84
  arm_length: { of: "height", ratio: 0.3137 }, // 53.97 / 171.99
  wrist: { of: "bust", ratio: 0.1662 }, // 16.59 / 99.84
  leg_circ: { of: "bust", ratio: 0.6030 }, // 60.20 / 99.84
  crotch_hip_diff: { of: "bust", ratio: 0.0883 }, // 8.81 / 99.84
  bust_points: { of: "bust", ratio: 0.1697 }, // 16.95 / 99.84
  bum_points: { of: "bust", ratio: 0.1826 }, // 18.23 / 99.84
});

/** The three inclinations, in degrees, as `mean_all.yaml` holds them. */
const ANGLES = Object.freeze({
  shoulder_incl: 21.68,
  hip_inclination: 9.86,
  arm_pose_angle: 45.48,
});

const r1 = (v) => Math.round(v * 10) / 10;

/**
 * This page's four measurements → GarmentCode's body dictionary.
 *
 * @param {object} M - `{ bust_cm, waist_cm, hip_cm, length_cm, sleeve_cm, shoulder_cm, … }`
 * @returns {Readonly<object>} the 26 published keys plus GarmentCode's six derived ones
 */
export function gcBody(M = {}) {
  const bust = Number(M.bust_cm) || 92;
  const waist = Number(M.waist_cm) || Math.round(bust * 0.8);
  const hips = Number(M.hip_cm) || Math.round(bust * 1.03);
  const height = r1(bust * PROPORTIONS.height.ratio);
  const waistLine = r1(height * PROPORTIONS.waist_line.ratio);
  const hipsLine = r1(height * PROPORTIONS.hips_line.ratio);
  const bustLine = r1(bust * PROPORTIONS.bust_line.ratio);
  const vertBustLine = r1(bust * PROPORTIONS.vert_bust_line.ratio);
  const headL = r1(height * PROPORTIONS.head_l.ratio);
  const shoulderW = r1(Number(M.shoulder_cm) || bust * PROPORTIONS.shoulder_w.ratio);

  const body = {
    /* the measurements themselves */
    height,
    head_l: headL,
    bust,
    underbust: r1(bust * PROPORTIONS.underbust.ratio),
    waist,
    hips,
    back_width: r1(bust * PROPORTIONS.back_width.ratio),
    waist_back_width: r1(waist * PROPORTIONS.waist_back_width.ratio),
    hip_back_width: r1(hips * PROPORTIONS.hip_back_width.ratio),
    neck_w: r1(bust * PROPORTIONS.neck_w.ratio),
    shoulder_w: shoulderW,
    armscye_depth: r1(bust * PROPORTIONS.armscye_depth.ratio),
    arm_length: r1(height * PROPORTIONS.arm_length.ratio),
    wrist: r1(bust * PROPORTIONS.wrist.ratio),
    leg_circ: r1(bust * PROPORTIONS.leg_circ.ratio),
    crotch_hip_diff: r1(bust * PROPORTIONS.crotch_hip_diff.ratio),
    bust_points: r1(bust * PROPORTIONS.bust_points.ratio),
    bum_points: r1(bust * PROPORTIONS.bum_points.ratio),
    waist_line: waistLine,
    waist_over_bust_line: r1(waistLine + 3.7),
    hips_line: hipsLine,
    bust_line: bustLine,
    vert_bust_line: vertBustLine,
    /* the three inclinations, in degrees */
    shoulder_incl: ANGLES.shoulder_incl,
    hip_inclination: ANGLES.hip_inclination,
    arm_pose_angle: ANGLES.arm_pose_angle,
  };

  /* `BodyParameters.eval_dependencies`, verbatim in effect — same names, same arithmetic. */
  const derived = {
    _waist_level: r1(body.height - body.head_l - body.waist_line),
    _bust_line: r1((1 - 1 / 3) * vertBustLine + (1 / 3) * bustLine),
    _hip_inclination: body.hip_inclination / 2,
    _shoulder_incl: body.shoulder_incl,
    _armscye_depth: r1(body.armscye_depth + 2.5),
    _base_sleeve_balance: r1(shoulderW - 2),
  };
  derived._leg_length = r1(derived._waist_level - body.hips_line);

  return Object.freeze({ ...body, ...derived });
}

/* ---------------------------------------------------------------------- design */

/**
 * `assets/design_params/default.yaml` as JSON, restricted to the leaves this port reads.
 *
 * A leaf is `{ v }`, exactly as GarmentCode writes it, so a design can be patched by the same
 * `design['sleeve']['length']['v']` path that the Python components use.
 */
export const GARMENTCODE_DESIGN = Object.freeze({
  meta: {
    upper: { v: "Shirt" }, // FittedShirt | Shirt | null
    bottom: { v: null }, // Skirt2 | PencilSkirt | Pants | SkirtCircle | null
    wb: { v: null }, // StraightWB | null
    hood: { v: false }, // the Hood2Panels component, as a flag
  },
  shirt: {
    strapless: { v: false },
    length: { v: 1.2 },
    width: { v: 1.05 },
    flare: { v: 1.0 },
  },
  collar: {
    f_collar: { v: "CircleNeckHalf" },
    b_collar: { v: "CircleNeckHalf" },
    width: { v: 0.2 },
    fc_depth: { v: 0.4 },
    bc_depth: { v: 0.0 },
    fc_angle: { v: 95 },
    bc_angle: { v: 95 },
    component: { hood_depth: { v: 1 }, hood_length: { v: 1 } },
  },
  sleeve: {
    sleeveless: { v: false },
    armhole_shape: { v: "ArmholeCurve" },
    length: { v: 0.3 },
    connecting_width: { v: 0.2 },
    end_width: { v: 1.0 },
    sleeve_angle: { v: 10 },
    cuff: { type: { v: null }, cuff_len: { v: 0.1 }, top_ruffle: { v: 1 } },
  },
  waistband: {
    waist: { v: 1.0 },
    width: { v: 0.2 },
  },
  skirt: {
    length: { v: 0.2 },
    rise: { v: 1.0 },
    ruffle: { v: 1.0 },
    flare: { v: 0 },
    bottom_cut: { v: 0 },
  },
  "pencil-skirt": {
    length: { v: 0.4 },
    rise: { v: 1.0 },
    flare: { v: 1.0 },
    low_angle: { v: 0 },
    front_slit: { v: 0 },
    back_slit: { v: 0 },
  },
  pants: {
    length: { v: 0.3 },
    width: { v: 1.0 },
    flare: { v: 1.0 },
    rise: { v: 1.0 },
  },
  "flare-skirt": {
    suns: { v: 0.75 },
  },
});

/** `t-shirt.yaml` as published, trimmed the same way: the relaxed tee. */
export const GARMENTCODE_TSHIRT = Object.freeze({
  meta: { upper: { v: "Shirt" }, bottom: { v: null }, wb: { v: null }, hood: { v: false } },
  shirt: { length: { v: 1.2 }, width: { v: 1.05 }, flare: { v: 1.0 } },
  sleeve: { length: { v: 0.3 }, end_width: { v: 1.0 }, sleeve_angle: { v: 10 }, sleeveless: { v: false } },
  collar: { f_collar: { v: "CircleNeckHalf" }, b_collar: { v: "CircleNeckHalf" }, fc_depth: { v: 0.4 }, bc_depth: { v: 0.0 } },
});

/** Deep-merge a patch tree over a base design — `{...base[k], ...patch[k]}` at leaf level. */
export function patchDesign(base, patch) {
  const out = JSON.parse(JSON.stringify(base));
  const walk = (target, source) => {
    for (const [key, value] of Object.entries(source)) {
      const leaf = value && typeof value === "object" && "v" in value;
      if (leaf) {
        target[key] = { ...(target[key] || {}), ...value };
      } else if (value && typeof value === "object") {
        target[key] = target[key] || {};
        walk(target[key], value);
      } else {
        target[key] = value;
      }
    }
  };
  walk(out, patch);
  return out;
}

/**
 * The garment classes this port composes from GarmentCode's programs, and what each one is.
 *
 * GarmentCode's own `MetaGarment` picks an upper (`Shirt`/`FittedShirt`), a bottom
 * (`Skirt2`/`PencilSkirt`/`Pants`/`SkirtCircle`) and a waistband from its `meta` leaves, and every
 * component below is one of its programs. A cape is the one class GarmentCode does not have; the
 * nearest construction in its library is the circle skirt — a full circle of cloth gathered onto a
 * small opening — so that is what a cape is drafted as, and the trace says so out loud.
 */
export const KIND_PROGRAM = Object.freeze({
  tee: { upper: "Shirt", sleeve: "short" },
  shirt: { upper: "FittedShirt", sleeve: "long", cuff: true },
  dress: { upper: "FittedShirt", bottom: "Skirt2", sleeve: "short" },
  skirt: { bottom: "Skirt2", wb: "StraightWB" },
  trousers: { bottom: "Pants", wb: "StraightWB" },
  shorts: { bottom: "Pants", wb: "StraightWB" },
  jumpsuit: { upper: "FittedShirt", bottom: "Pants", sleeve: "long" },
  hoodie: { upper: "Shirt", hood: true, sleeve: "long" },
  vest: { upper: "FittedShirt", sleeve: "none" },
  coat: { upper: "FittedShirt", sleeve: "long", cuff: true },
  robe: { upper: "Shirt", sleeve: "long" },
  cape: { bottom: "SkirtCircle", wb: "StraightWB" },
});

/**
 * This garment's design, in GarmentCode's own tree.
 *
 * The *structure* (which component, in what order) comes from `KIND_PROGRAM`; the *numbers* come
 * from the garment's measurements, so a re-draft with a different body lands on different pieces —
 * which is the property the pattern check holds every source to.
 *
 * @param {object} garment - catalogue garment
 * @returns {{design: object, program: object, name: string, parts: string[]}}
 */
export function gcDesign(garment) {
  const M = garment?.measurements || {};
  const body = gcBody(M);
  const program = KIND_PROGRAM[garment?.kind] || KIND_PROGRAM.tee;

  const bust = Number(M.bust_cm) || body.bust;
  const ease = Number(M.ease_cm) || 0;
  /* the wearing ease enters exactly where GarmentCode's design puts it: a multiplier on the
   * body's own width, so `front + back` stays half of `bust + ease` and the validator's balance
   * check is hitting the same number the cutter would. */
  const width = 1 + ease / bust;
  const sweep = (Number(M.hem_cm) || bust * 1.04) / bust;
  const lengthFrac = Math.max(0.35, Math.min(3.6, (Number(M.length_cm) || 70) / body.waist_line));
  const sleeveFrac = Math.max(0.08, Math.min(1.15, (Number(M.sleeve_cm) || 20) / body.arm_length));
  const legFrac = Math.max(0.1, Math.min(1, ((Number(M.length_cm) || 100) - (body.hips_line + body.crotch_hip_diff)) / body._leg_length));

  const patch = {
    meta: {
      upper: { v: program.upper || null },
      bottom: { v: program.bottom || null },
      wb: { v: program.wb || null },
      hood: { v: Boolean(program.hood) },
    },
    shirt: {
      width: { v: Math.round(width * 1000) / 1000 },
      flare: { v: Math.max(0.9, Math.min(1.7, sweep)) },
      length: { v: Math.round(lengthFrac * 100) / 100 },
    },
    sleeve: {
      sleeveless: { v: program.sleeve === "none" },
      length: { v: Math.round(sleeveFrac * 100) / 100 },
      end_width: { v: program.sleeve === "long" ? 1.05 : 1.35 },
      sleeve_angle: { v: program.sleeve === "long" ? 24 : 18 },
      cuff: { type: { v: program.cuff ? "CuffBand" : null } },
    },
    collar: {
      fc_depth: { v: garment?.kind === "coat" || garment?.kind === "robe" ? 0.7 : 0.4 },
      bc_depth: { v: garment?.kind === "coat" ? 0.2 : 0 },
      f_collar: { v: garment?.kind === "vest" ? "VNeckHalf" : "CircleNeckHalf" },
    },
    skirt: {
      length: { v: Math.max(-0.2, Math.min(0.95, (Number(M.length_cm) || 70) / body._leg_length - 0.25)) },
      /* panel skirt flare is in centimetres, as the published design's `flare: 0..20` is */
      flare: { v: Math.max(0, Math.min(20, Math.round(((Number(M.hem_cm) || bust) - (Number(M.waist_cm) || bust * 0.8)) / 2))) },
      ruffle: { v: 1 },
    },
    "pencil-skirt": {
      flare: { v: Math.max(0.6, Math.min(1.6, sweep)) },
      low_angle: { v: garment?.kind === "skirt" ? -6 : 0 },
    },
    pants: {
      length: { v: Math.round(legFrac * 100) / 100 },
      flare: { v: Math.max(0.6, Math.min(1.4, sweep)) },
    },
    /* the circle skirt's own `suns` (fraction of a full turn) — a cape wants a wide sweep */
    "flare-skirt": { suns: { v: Math.max(0.5, Math.min(1, sweep * 0.32)) } },
  };

  const design = patchDesign(GARMENTCODE_DESIGN, patch);
  const parts = [
    program.upper ? `upper:${program.upper}` : null,
    program.bottom ? `bottom:${program.bottom}` : null,
    program.wb ? `wb:${program.wb}` : null,
    program.hood ? "hood:Hood2Panels" : null,
    program.sleeve && program.sleeve !== "none" ? `sleeve:${program.sleeve}` : "sleeve:none",
  ].filter(Boolean);

  return {
    design,
    body,
    program,
    parts,
    name: `garmentcode:${parts.join("+")}`,
  };
}

export default gcDesign;
