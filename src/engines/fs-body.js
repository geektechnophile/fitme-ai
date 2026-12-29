/**
 * The body model FreeSewing drafts from.
 *
 * The atelier works with nine garment numbers — bust, waist, hip, length, sleeve, shoulder,
 * hem, ease, allowance (see `data/garments.js`). FreeSewing's published designs work with
 * its own vocabulary of 38 *body* measurements (`chest`, `seat`, `hpsToWaistBack`,
 * `crossSeam`, …). Something has to bridge the two, and it has to be the *body*, not the
 * garment: a tee and a shirt on the same figure must draft from the same shoulders.
 *
 * So this file is anthropometry, not patternmaking. Each derived number is a standard
 * body proportion of height or bust — documented inline — and it is computed once per
 * draft, at render time, from the garment's own measurements. Nothing is tabulated for a
 * size: change the bust in the planner and every one of the 38 numbers moves with it.
 *
 * The drafting maths downstream is FreeSewing's, untouched.
 */

const r2 = (v) => Math.round(v * 100) / 100;

/**
 * Height is the one number the atelier never asked for, and almost every vertical body
 * measurement is a fraction of it. Adult height scales with chest roughly to the 0.45
 * power (a 92 cm bust is a ~168 cm adult); that keeps a child's 60 cm block at ~133 cm
 * and a barrel chest from being drafted as a giant.
 */
function heightOf(bust) {
  return 168 * (bust / 92) ** 0.45;
}

/**
 * All 38 FreeSewing measurements, in centimetres, from the garment's nine numbers.
 * @param {object} m - garment measurements (bust_cm, waist_cm, hip_cm, shoulder_cm, …)
 * @returns {object} FreeSewing measurement table
 */
export function fsMeasurements(m) {
  const bust = m.bust_cm;
  const waist = m.waist_cm;
  const hip = m.hip_cm;
  const H = heightOf(bust);

  const hpsToWaistBack = r2(H * 0.245); // nape to waist, back
  const shoulderToWrist = r2(H * 0.36); // armspan proportion
  const waistToFloor = r2(H * 0.6);
  const waistToSeat = r2(H * 0.14);
  const seat = hip;
  const crossSeam = r2(seat * 0.62); // front + back crotch seam, the way Titan wants it

  const body = {
    /* verticals off the nape */
    hpsToWaistBack,
    hpsToWaistFront: r2(hpsToWaistBack + 2),
    hpsToBust: r2(hpsToWaistBack * 0.55),
    waistToArmpit: r2(hpsToWaistBack * 0.3),
    waistToHips: r2(H * 0.055),
    /* waist down */
    waistToSeat,
    waistToUpperLeg: r2(H * 0.13),
    waistToKnee: r2(H * 0.33),
    waistToFloor,
    crotchDepth: r2(waistToSeat + 2),
    inseam: r2(waistToFloor - (waistToSeat + 2)),
    /* circumference */
    neck: r2(bust * 0.38),
    chest: bust,
    waist,
    waistBack: r2(waist / 2 + 1),
    hips: hip,
    seat,
    seatBack: r2(seat / 2 + 1.5),
    underbust: r2(bust - 10),
    highBust: r2(bust - 4),
    highBustFront: r2((bust - 4) / 4 + 2),
    bustFront: r2(bust / 4 + 2.5),
    bustSpan: r2(bust * 0.2),
    bustPointToUnderbust: 9,
    /* legs + arms */
    crossSeam,
    crossSeamFront: r2(crossSeam * 0.36),
    upperLeg: r2(seat * 0.6),
    knee: r2(seat * 0.38),
    ankle: r2(seat * 0.24),
    heel: 7,
    shoulderToShoulder: m.shoulder_cm,
    shoulderSlope: 9, // degrees; FreeSewing's degree measurements
    shoulderToElbow: r2(shoulderToWrist * 0.62),
    shoulderToWrist,
    biceps: r2(bust * 0.2 + 10),
    wrist: r2(H * 0.1),
    head: r2(H * 0.33),
  };

  return body;
}

/** The handful of numbers worth printing on the sheet, in the order a tailor reads them. */
export const FS_PRINTOUT = [
  "chest",
  "waist",
  "seat",
  "neck",
  "shoulderToShoulder",
  "shoulderSlope",
  "hpsToWaistBack",
  "shoulderToWrist",
  "waistToSeat",
  "waistToFloor",
  "crossSeam",
  "biceps",
  "wrist",
  "head",
];

/**
 * Which published FreeSewing design drafts which atelier block.
 *
 * This is the whole point of the round: the sheet is not the atelier's own block wearing a
 * FreeSewing badge, it is `@freesewing/teagan` (or simon, carlton, titan …) running its own
 * published construction on this body. Where a garment has no exact published counterpart
 * (a cape, a jumpsuit) the closest construction is named in `note` — a cape is genuinely a
 * circle skirt lifted to the neck, so Sandy drafts it; a jumpsuit is a Teagan bodice and a
 * Titan leg, so both run.
 *
 * `mirrored` says whether the design drafts half a piece (the factory cuts two) or a whole
 * one. `drop` removes parts the atelier's reading of the garment does not have — a vest
 * keeps Brian's body and loses its sleeve.
 */
export const FS_BLOCKS = {
  tee: {
    designs: (m) => (m.sleeve_cm < 10 ? ["aaron"] : ["teagan"]),
    note: "Teagan drafts the tee; a sleeveless tee is Aaron, the tank",
    mirrored: true,
  },
  shirt: { designs: () => ["simon"], note: "Simon drafts the shirt, collar and all", mirrored: true },
  vest: {
    designs: () => ["brian"],
    note: "Brian drafts the body block; the sleeve is dropped, so a vest comes off it",
    mirrored: true,
    drop: [/sleeve/i],
  },
  dress: { designs: () => ["bella"], note: "Bella drafts the fitted dress on a bodice", mirrored: true },
  robe: {
    designs: () => ["carlton"],
    note: "Carlton drafts the robe as a long coat with a wrap front",
    mirrored: true,
  },
  hoodie: { designs: () => ["huey"], note: "Huey drafts the hooded top, hood included", mirrored: true },
  coat: { designs: () => ["carlton"], note: "Carlton drafts the coat", mirrored: true },
  cape: {
    designs: () => ["carlton"],
    note: "a cape is a sleeveless coat: Carlton drafts the body, the sleeve is dropped",
    mirrored: true,
    drop: [/sleeve/i],
    cape: true,
  },
  skirt: {
    designs: () => ["sandy"],
    note: "Sandy drafts the skirt as a circle, panels set by the hem",
    mirrored: false,
  },
  trousers: { designs: () => ["titan"], note: "Titan drafts the trousers", mirrored: true },
  shorts: {
    designs: () => ["titan"],
    note: "Titan drafts the trousers; the leg is cut at the knee for shorts",
    mirrored: true,
    shorts: true,
  },
  jumpsuit: {
    designs: () => ["teagan", "titan"],
    note: "a jumpsuit is two blocks sewn at the waist — Teagan bodice, Titan leg",
    mirrored: true,
  },
};

/** Designs are loaded lazily: pressing FreeSewing should not ship nine pattern packages. */
export const FS_LOADERS = {
  aaron: () => import("@freesewing/aaron"),
  bella: () => import("@freesewing/bella"),
  brian: () => import("@freesewing/brian"),
  carlton: () => import("@freesewing/carlton"),
  huey: () => import("@freesewing/huey"),
  sandy: () => import("@freesewing/sandy"),
  simon: () => import("@freesewing/simon"),
  teagan: () => import("@freesewing/teagan"),
  titan: () => import("@freesewing/titan"),
};

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/**
 * The garment's fit, in each design's own option vocabulary.
 *
 * FreeSewing options are percentages of a body measurement, so they are derived from the
 * garment's *ratios*: 6 cm of ease on a 104 cm chest is `chestEase: 0.06`; a 66 cm tee on a
 * 44 cm back is `lengthBonus: 0.5`. Every value is clamped to the range the design itself
 * declares, because a plan that asks for a 90 % length bonus should hit a ceiling, not
 * throw inside the draft.
 */
export function fsOptions(slug, garment, body) {
  const m = garment.measurements;
  const opts = {};
  const set = (name, value) => {
    opts[name] = value;
  };

  const chestEase = m.ease_cm / m.bust_cm;
  const lengthBonus = clamp((m.length_cm - body.hpsToWaistBack) / body.hpsToWaistBack, -0.04, 0.6);
  const sleeveSpan = Math.max(1, body.shoulderToWrist - body.shoulderToElbow);
  const sleeveFraction = clamp(m.sleeve_cm / body.shoulderToWrist, 0.1, 1);
  const sleeveBonus = clamp((m.sleeve_cm - body.shoulderToElbow) / sleeveSpan, 0, 1);

  switch (slug) {
    case "teagan":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("sleeveLength", sleeveFraction);
      set("hipsEase", m.ease_cm / m.hip_cm);
      set("sleeveEase", 0.05);
      break;
    case "aaron":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("hipsEase", m.ease_cm / m.hip_cm);
      set("armholeDrop", 0.06);
      break;
    case "brian":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("sleeveLengthBonus", sleeveBonus);
      set("bicepsEase", 0.1);
      break;
    case "simon":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("sleeveLengthBonus", sleeveBonus);
      set("hipsEase", m.ease_cm / m.hip_cm);
      set("waistEase", m.ease_cm / m.waist_cm);
      /* a shirt placket is a button stand, not a sliver: 1 cm is FreeSewing's minimum */
      set("sleevePlacketWidth", 2.6);
      set("buttonPlacketWidth", 3.2);
      break;
    case "bella":
      set("chestEase", chestEase * 0.7);
      set("waistEase", (m.ease_cm * 0.6) / m.waist_cm);
      set("shoulderToShoulderEase", 0.02);
      set("bicepsEase", 0.1);
      break;
    case "carlton":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("waistEase", m.ease_cm / m.waist_cm);
      set("seatEase", m.ease_cm / m.hip_cm);
      set("frontOverlap", 0.12);
      break;
    case "huey":
      set("chestEase", chestEase);
      set("lengthBonus", lengthBonus);
      set("hipsEase", m.ease_cm / m.hip_cm);
      set("sleeveLengthBonus", sleeveBonus);
      set("ribbing", true);
      break;
    case "titan":
      set("waistEase", m.ease_cm / m.waist_cm);
      set("seatEase", m.ease_cm / m.hip_cm);
      set("kneeEase", 0.06);
      set("lengthBonus", clamp(lengthBonus, 0, 0.2));
      break;
    case "sandy": {
      // Sandy's length is a fraction of waist-to-floor; the atelier's is a hem number, so
      // the two are reconciled here: a short skirt is a small circle, a cape opens wide.
      const target = garment.measurements.length_cm;
      set("lengthBonus", clamp((target - 40) / 60, 0, 0.5));
      set("panels", garment.kind === "cape" ? 1 : target > 75 ? 4 : 2);
      set("waistbandWidth", 3.5);
      set("circleRatio", garment.kind === "cape" ? 0.5 : 0.75);
      break;
    }
    default:
      set("chestEase", chestEase);
  }

  return Object.fromEntries(Object.entries(opts).map(([k, v]) => [k, typeof v === "number" ? r2(v) : v]));
}

/**
 * Measurements a design needs that the atelier's body model should hand over differently.
 * A cape's "waist" is its neck opening; a skirt's waist-to-floor is its own length.
 */
export function fsMeasureOverrides(block, garment, body) {
  /* a trouser's leg is as long as the garment says: shorts stop at the knee, over-trousers
   * run past it. Titan drafts from waist-to-floor, so that is the number to move. */
  if (garment.kind === "trousers" || garment.kind === "shorts") {
    return {
      waistToFloor: Math.max(body.waistToSeat + 12, Math.min(body.waistToFloor, garment.measurements.length_cm)),
    };
  }
  if (!block.cape && garment.kind !== "skirt") return {};
  if (block.cape) {
    return {
      waist: r2(body.neck + garment.measurements.ease_cm),
      hips: r2(body.neck + garment.measurements.ease_cm * 2),
      waistToFloor: garment.measurements.length_cm,
    };
  }
  return {
    waistToFloor: garment.measurements.length_cm + body.waistToSeat,
    hips: garment.measurements.hip_cm,
  };
}

/** Only the measurements a design actually declares are passed in — FreeSewing logs the rest. */
export function pickMeasurements(pattern, table) {
  const wanted = Object.values(pattern.getConfig().measurements || {})
    .map((entry) => (typeof entry === "string" ? entry : entry?.name))
    .filter(Boolean);
  const out = {};
  for (const name of wanted.length ? wanted : Object.keys(table)) {
    if (typeof table[name] === "number" && Number.isFinite(table[name])) out[name] = table[name];
  }
  return out;
}

/** Clamp the drafted options to the ranges the design declares, so no plan can throw. */
export function clampToDesign(pattern, options) {
  const declared = pattern.getConfig().options || {};
  const out = {};
  for (const [name, value] of Object.entries(options)) {
    const spec = declared[name];
    if (!spec) continue;
    if (typeof value !== "number") {
      out[name] = value;
      continue;
    }
    const lo = typeof spec.min === "number" ? spec.min : -Infinity;
    const hi = typeof spec.max === "number" ? spec.max : Infinity;
    const isPct = typeof spec.pct !== "undefined";
    out[name] = isPct ? clamp(value, lo / 100, hi / 100) : clamp(value, lo, hi);
  }
  return out;
}
