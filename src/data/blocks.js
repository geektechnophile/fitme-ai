/**
 * The block room: every pattern in Loomspire is *drafted*, not drawn.
 *
 * Pieces are built in centimetres from the body measurements in `catalog.js`, using
 * the same arithmetic a pattern cutter uses — bust/4 with ease, a neck drop of
 * neck/6 + 18 mm, an armhole depth derived from the bust, waist darts folded into
 * the waistline, a sleeve cap that matches the armhole depth. That means every
 * number printed on the sheet is the number the geometry was built from, and the
 * sheet can be measured with a ruler.
 *
 * Nothing here touches the DOM: the whole room is pure maths on plain arrays.
 */

/* ------------------------------------------------------------------ helpers */

const r1 = (v) => Math.round(v * 10) / 10;
const lerp = (a, b, t) => a + (b - a) * t;

/** Quadratic Bézier sampled into points (armholes, necklines, hem sweeps). */
function q(a, b, c, n = 10) {
  const out = [];
  for (let i = 1; i <= n; i += 1) {
    const t = i / n;
    const u = 1 - t;
    out.push([r1(u * u * a[0] + 2 * u * t * b[0] + t * t * c[0]), r1(u * u * a[1] + 2 * u * t * b[1] + t * t * c[1])]);
  }
  return out;
}

/** Cubic Bézier sampled into points (sleeve caps, hip curves, crotch curves). */
function c(a, b, cc, d, n = 14) {
  const out = [];
  for (let i = 1; i <= n; i += 1) {
    const t = i / n;
    const u = 1 - t;
    const k = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
    out.push([
      r1(k[0] * a[0] + k[1] * b[0] + k[2] * cc[0] + k[3] * d[0]),
      r1(k[0] * a[1] + k[1] * b[1] + k[2] * cc[1] + k[3] * d[1]),
    ]);
  }
  return out;
}

const rect = (w, h) => [[0, 0], [w, 0], [w, h], [0, h]];

/* ------------------------------------------------------------------- blocks */

/** Body measurements the blocks need beyond the spec list. */
export function blockMetrics(m) {
  const bust = m.bust_cm;
  return {
    ...m,
    neck_cm: Math.round(bust * 0.38),
    armhole_cm: Math.round(bust * 0.22 + 1),
    back_length_cm: Math.round(bust * 0.42),
    wrist_cm: Math.round(bust * 0.19),
    inseam_cm: Math.round(bust * 0.76),
    knee_cm: Math.round(bust * 0.36),
  };
}

/**
 * Torso front or back. One function, because the two differ only in neckline,
 * shoulder slope, dart placement and where the closure sits.
 */
function torso(M, { front = true, length, flare = 1, waistSeam = true, buttons = false }) {
  const bustQ = (M.bust_cm + M.ease_cm) / 4;
  const waistQ = (M.waist_cm + M.ease_cm) / 4;
  const hipQ = (M.hip_cm + M.ease_cm) / 4;
  const nw = r1(M.neck_cm / 6 + 0.3);
  const nd = front ? r1(nw + 1.8) : 2.4;
  const sh = r1(M.shoulder_cm / 2);
  const slope = front ? 4.2 : 3.4;
  const ad = M.armhole_cm;
  const L = length;
  const waistY = Math.min(L, M.back_length_cm);
  const hemQ = Math.max(hipQ, waistQ) * flare;

  // waist dart folded into the seam: the outline has to carry the V
  const dartX = r1(waistQ * (front ? 0.6 : 0.52));
  const dartW = front ? 2.6 : 2.2;
  const dartApex = [r1(dartX - 0.6), r1(ad + (waistY - ad) * 0.55)];

  const pts = [[0, nd]];
  pts.push(...q([0, nd], [nw * 0.5, r1(nd * 0.82)], [nw, 0.5])); // neckline
  pts.push([sh, slope]); // shoulder
  // armhole: hollow under the shoulder point, straightening into the side seam
  pts.push(...c([sh, slope], [r1(bustQ - 4.2), r1(slope + 1)], [r1(bustQ - 1.2), r1(ad - 4.4)], [bustQ, ad]));
  // side seam: underarm → waist → hem
  pts.push(...q([bustQ, ad], [r1(waistQ + 2.6), r1(ad + (waistY - ad) * 0.5)], [r1(waistQ + 1.4), waistY], 8));
  if (L > waistY + 1) {
    pts.push([r1(hemQ), L]);
  }
  // hem / waist edge, with the dart folded in
  if (waistSeam && L <= waistY + 1) {
    pts.push([r1(dartX + dartW / 2), waistY]);
    pts.push(dartApex);
    pts.push([r1(dartX - dartW / 2), waistY]);
    pts.push([0, waistY]);
  } else {
    pts.push([0, L]);
  }

  // buttonholes march down the centre front, the way a cutter marks them
  const marks = [];
  if (buttons) {
    const step = (L - 14) / Math.max(3, Math.round((L - 14) / 9));
    for (let y = 9; y <= L - 5; y += step) marks.push([1.6, r1(y)]);
  }

  return {
    pts,
    holes: [[dartApex[0], dartApex[1]]],
    marks,
    notches: [
      [r1(bustQ - 1.6), r1(ad - 3.2), 34],
      [r1(dartX + dartW / 2 + 1.4), waistY, 90],
    ],
  };
}

/** One-piece sleeve with a cap that matches the block's armhole depth. */
function sleeve(M, { length, capDepth = 0.8, cuff = 12 }) {
  const w = r1((M.bust_cm + M.ease_cm) / 3 + 3.4);
  const ch = r1(M.armhole_cm * capDepth);
  const tip = r1(w / 2);
  const taper = r1((w - cuff) / 2);

  const pts = [[0, ch]];
  pts.push(...c([0, ch], [r1(w * 0.1), r1(ch * 0.34)], [r1(tip - w * 0.18), 0], [tip, 0]));
  pts.push(...c([tip, 0], [r1(tip + w * 0.18), 0], [r1(w * 0.9), r1(ch * 0.34)], [w, ch]));
  pts.push([r1(w - taper), r1(ch + length)]);
  pts.push([taper, r1(ch + length)]);

  return {
    pts,
    notches: [
      [r1(tip - w * 0.34), r1(ch * 0.2), 10],
      [r1(tip + w * 0.34), r1(ch * 0.2), 10],
    ],
  };
}

/** Skirt panel with its waist darts; `flare` opens the hem past the hip. */
function skirt(M, { length, flare = 1.15, front = true }) {
  const waistQ = (M.waist_cm + M.ease_cm) / 4;
  const hipQ = (M.hip_cm + M.ease_cm) / 4 + 1;
  const hipDepth = 19;
  const L = length;
  const hemQ = r1(hipQ * flare);
  const dartX = r1(waistQ * (front ? 0.62 : 0.55));
  const dartW = front ? 2.4 : 2.8;
  const apexY = r1(hipDepth - 3);

  const pts = [[0, 0], [r1(dartX - dartW / 2), 0], [r1(dartX - 0.4), apexY], [r1(dartX + dartW / 2), 0], [waistQ, 0]];
  pts.push(...q([waistQ, 0], [r1(hipQ), r1(hipDepth * 0.55)], [hipQ, hipDepth], 8));
  pts.push([hemQ, L]);
  pts.push([0, L]);

  return {
    pts,
    holes: [[r1(dartX - 0.4), apexY]],
    notches: [
      [r1(hipQ * 0.55), hipDepth, 90],
      [r1(dartX + dartW / 2 + 1.2), 0, 90],
    ],
  };
}

/** Trousers / shorts leg. Front has the fly, back has the deeper rise. */
function leg(M, { front = true, length, hem = 22 }) {
  const waistQ = (M.waist_cm + M.ease_cm) / 4 - (front ? 0.5 : 0.5);
  const hipQ = (M.hip_cm + M.ease_cm) / 4 + (front ? 0 : 1.6);
  const rise = front ? r1(M.hip_cm * 0.26) : r1(M.hip_cm * 0.32);
  const crotch = r1(M.hip_cm / 16 + (front ? 0 : 1.4));
  const L = r1(length + rise);
  const hemW = hem;
  const outer = r1(waistQ + 2.4);

  const pts = [[0, 0], [r1(waistQ), 0]];
  pts.push(...q([r1(waistQ), 0], [r1(hipQ + 0.6), r1(rise * 0.45)], [r1(outer), rise], 8));
  pts.push([r1(outer + 1), L]);
  pts.push([r1(outer + 1 - hemW), L]);
  pts.push(...q([r1(outer + 1 - hemW), L], [r1(crotch + 3), r1(rise + (L - rise) * 0.45)], [crotch, rise], 10));
  pts.push(...q([crotch, rise], [r1(crotch * 0.45), r1(rise * 0.5)], [0, 0], 8));

  // dart in the waist edge
  return {
    pts,
    holes: [[r1(waistQ * 0.55), r1(rise * 0.55)]],
    notches: [
      [r1(outer), rise, 90],
      [r1(outer + 1 - hemW / 2), L, 90],
    ],
  };
}

/** Hood, cut as two halves joined at the centre line. */
function hood(M) {
  const len = r1(M.neck_cm / 2 + 7);
  const depth = r1(len * 0.92);
  const pts = [[0, depth]];
  pts.push(...c([0, depth], [r1(len * 0.25), r1(depth * 0.55)], [r1(len * 0.62), r1(depth * 0.18)], [len, 0]));
  pts.push([r1(len * 1.04), r1(depth * 0.42)]);
  pts.push(...q([r1(len * 1.04), r1(depth * 0.42)], [r1(len * 0.86), r1(depth * 0.86)], [r1(len * 0.6), depth], 8));
  pts.push([0, depth]);
  return { pts, notches: [[0, r1(depth * 0.86), 90]] };
}

/** A quarter cape: one shoulder's worth, cut twice. */
function capePanel(M, { length }) {
  const neck = r1(M.neck_cm / 2);
  const sweep = r1((M.hem_cm || M.bust_cm * 2) / 4 + 12);
  const pts = [[0, 0]];
  pts.push(...q([0, 0], [r1(neck * 0.6), 3.2], [neck, r1(neck * 0.5)], 8));
  pts.push(...c([neck, r1(neck * 0.5)], [r1(sweep * 0.72), r1(length * 0.3)], [r1(sweep * 0.95), r1(length * 0.72)], [sweep, length]));
  pts.push(...q([sweep, length], [r1(sweep * 0.45), r1(length * 0.94)], [0, length], 8));
  return { pts, notches: [[0, r1(length * 0.5), 90]] };
}

/** A shaped band: collar, cuff, waistband, sash, belt, neck rib. */
function band(width, height, bow = 0) {
  const w = r1(width);
  const h = r1(height);
  const pts = [];
  pts.push(...q([0, 0], [r1(w / 2), -bow], [w, 0], 8)); // outer edge, gently curved
  pts.push([w, h]);
  pts.push(...q([w, h], [r1(w / 2), r1(h + bow)], [0, h], 8)); // inner edge
  return { pts, notches: [[0, r1(h * 0.5), 90]] };
}

/** Lapel: the folded front edge of a coat. */
function lapel(height) {
  const pts = [[0, 0], [12, 2.6], [15.5, r1(height * 0.36)], [10, r1(height * 0.62)], [6.4, height], [0, r1(height * 0.9)]];
  return { pts, notches: [[0, r1(height * 0.5), 90]] };
}

/** Armhole facing: a crescent that follows the armhole seam. */
function facing(M) {
  const w = 5.2;
  const h = r1(M.armhole_cm * 1.1);
  const pts = [[0, h * 0.28]];
  pts.push(...q([0, h * 0.28], [3.4, 0], [r1(w + 3), 0], 8));
  pts.push(...q([r1(w + 3), 0], [r1(w + 1.6), r1(h * 0.55)], [w, h], 10));
  pts.push(...q([w, h], [r1(w - 2.4), r1(h * 0.5)], [0, r1(h * 0.72)], 8));
  return { pts, notches: [[0, r1(h * 0.5), 90]] };
}

/** Pocket bag / patch pocket. */
function pocket(M, { patch = true }) {
  // a chest patch pocket is small; a hip pocket bag is not
  const w = patch ? r1(M.bust_cm * 0.13 + 2) : r1(M.hip_cm * 0.22 + 2);
  const h = patch ? r1(w * 1.05) : r1(w * 1.35);
  const pts = patch ? [[0, 0], [w, 0], [w, r1(h * 0.86)], [r1(w / 2), h], [0, r1(h * 0.86)]] : [[0, 0], [w, 0], [w, h], [r1(w * 0.35), h], [0, r1(h * 0.7)]];
  return { pts, notches: [[0, r1(h * 0.4), 90]] };
}

/* ---------------------------------------------------------------- the draft */

const piece = (name, label, count, onFold, geo, extra = {}) => ({
  name,
  label,
  count,
  onFold,
  pts: geo.pts,
  holes: geo.holes || [],
  marks: geo.marks || [],
  notches: geo.notches || [],
  ...extra,
});

/**
 * Draft the pieces for one garment kind.
 * `M` is the block measurement set (cm), `layer` decides the allowances and how
 * much the outer layer is cut oversized.
 */
export function draft(kind, rawM) {
  const M = blockMetrics(rawM);
  const outer = rawM.ease_cm >= 10;

  switch (kind) {
    case "tee": {
      const L = M.length_cm;
      return [
        piece("front", "TEE FRONT", 1, true, torso(M, { front: true, length: L, waistSeam: false, flare: 1.1 })),
        piece("back", "TEE BACK", 1, true, torso(M, { front: false, length: L, waistSeam: false, flare: 1.1 })),
        piece("sleeve", "SHORT SLEEVE", 2, false, sleeve(M, { length: 19, capDepth: 0.74, cuff: 20 })),
        piece("neck", "NECK RIB", 1, true, band(r1(M.neck_cm / 2 + 1), 3)),
      ];
    }
    case "shirt": {
      const L = M.length_cm;
      return [
        piece("front", "SHIRT FRONT", 2, false, torso(M, { front: true, length: L, waistSeam: false, flare: 1.04, buttons: true })),
        piece("back", "SHIRT BACK", 1, true, torso(M, { front: false, length: L, waistSeam: false, flare: 1.04 })),
        piece("yoke", "BACK YOKE", 1, true, { pts: [[0, 0], [r1((M.bust_cm + M.ease_cm) / 4 + 0.8), 0], [r1((M.bust_cm + M.ease_cm) / 4 + 0.8), 11], [0, 9]], notches: [[0, 5, 90]] }),
        piece("sleeve", "SLEEVE", 2, false, sleeve(M, { length: M.sleeve_cm, capDepth: 0.82, cuff: M.wrist_cm + 2 })),
        piece("collar", "COLLAR", 2, false, band(r1(M.neck_cm / 2 + 1.6), 7.5, 1.2)),
        piece("stand", "COLLAR STAND", 2, false, band(r1(M.neck_cm / 2 + 1.2), 3.6)),
        piece("cuff", "CUFF", 2, false, band(r1(M.wrist_cm + 2.6), 5.5)),
        piece("pocket", "CHEST POCKET", 1, false, pocket(M, { patch: true })),
      ];
    }
    case "robe": {
      const L = M.length_cm;
      return [
        piece("front", "ROBE FRONT", 2, false, torso(M, { front: true, length: r1(L * 0.62), waistSeam: false, flare: 1.2, buttons: true })),
        piece("back", "ROBE BACK", 1, true, torso(M, { front: false, length: r1(L * 0.62), waistSeam: false, flare: 1.2 })),
        piece("skirtf", "SKIRT FRONT", 2, false, skirt(M, { length: r1(L * 0.42), flare: 1.3, front: true })),
        piece("skirtb", "SKIRT BACK", 2, false, skirt(M, { length: r1(L * 0.42), flare: 1.3, front: false })),
        piece("sleeve", "WIDE SLEEVE", 2, false, sleeve(M, { length: M.sleeve_cm, capDepth: 0.72, cuff: r1(M.wrist_cm * 2.1) })),
        piece("sash", "SASH", 1, true, band(r1(M.waist_cm / 2 + 12), 9)),
      ];
    }
    case "dress": {
      return [
        piece("bodicef", "BODICE FRONT", 1, true, torso(M, { front: true, length: M.back_length_cm + 1, waistSeam: true })),
        piece("bodiceb", "BODICE BACK", 1, true, torso(M, { front: false, length: M.back_length_cm + 1, waistSeam: true })),
        piece("skirtf", "SKIRT FRONT", 1, true, skirt(M, { length: r1(M.length_cm * 0.62), flare: 1.9, front: true })),
        piece("skirtb", "SKIRT BACK", 1, true, skirt(M, { length: r1(M.length_cm * 0.62), flare: 1.9, front: false })),
        piece("sleeve", "CAP SLEEVE", 2, false, sleeve(M, { length: 9, capDepth: 0.7, cuff: r1((M.bust_cm + 4) / 3) })),
      ];
    }
    case "vest": {
      const L = M.length_cm;
      return [
        piece("front", "VEST FRONT", 2, false, torso(M, { front: true, length: L, waistSeam: true, flare: 0.98, buttons: true })),
        piece("back", "VEST BACK", 1, true, torso(M, { front: false, length: L, waistSeam: true, flare: 0.98 })),
        piece("facing", "ARMHOLE FACING", 2, false, facing(M)),
        piece("strap", "BACK STRAP", 1, false, band(r1((M.waist_cm + M.ease_cm) / 4), 4.5)),
      ];
    }
    case "trousers": {
      return [
        piece("legf", "LEG FRONT", 2, false, leg(M, { front: true, length: M.inseam_cm, hem: r1(M.knee_cm * 0.62) })),
        piece("legb", "LEG BACK", 2, false, leg(M, { front: false, length: M.inseam_cm, hem: r1(M.knee_cm * 0.66) })),
        piece("waist", "WAISTBAND", 2, true, band(r1((M.waist_cm + M.ease_cm) / 4 + 1.5), 4)),
        piece("fly", "FLY SHIELD", 1, false, { pts: [[0, 0], [5.5, 0], [5.5, 15], [0.6, 17]], notches: [[0, 9, 90]] }),
        piece("pocket", "POCKET BAG", 2, false, pocket(M, { patch: false })),
      ];
    }
    case "skirt":
      return [
        piece("front", "SKIRT FRONT", 1, true, skirt(M, { length: M.length_cm, flare: 1.42, front: true })),
        piece("back", "SKIRT BACK", 1, true, skirt(M, { length: M.length_cm, flare: 1.42, front: false })),
        piece("waist", "WAISTBAND", 2, true, band(r1((M.waist_cm + M.ease_cm) / 4 + 1.2), 4)),
      ];
    case "jumpsuit": {
      return [
        piece("bodicef", "BODICE FRONT", 1, true, torso(M, { front: true, length: M.back_length_cm + 1, waistSeam: true })),
        piece("bodiceb", "BODICE BACK", 1, true, torso(M, { front: false, length: M.back_length_cm + 1, waistSeam: true })),
        piece("legf", "LEG FRONT", 2, false, leg(M, { front: true, length: M.inseam_cm, hem: r1(M.knee_cm * 0.6) })),
        piece("legb", "LEG BACK", 2, false, leg(M, { front: false, length: M.inseam_cm, hem: r1(M.knee_cm * 0.64) })),
        piece("sleeve", "SLEEVE", 2, false, sleeve(M, { length: M.sleeve_cm, capDepth: 0.8, cuff: M.wrist_cm + 2 })),
        piece("waist", "WAISTBAND", 1, true, band(r1((M.waist_cm + M.ease_cm) / 4 + 1.2), 4)),
      ];
    }
    case "shorts": {
      const L = r1(M.length_cm * 0.72);
      return [
        piece("legf", "SHORT FRONT", 2, false, leg(M, { front: true, length: L, hem: 25 })),
        piece("legb", "SHORT BACK", 2, false, leg(M, { front: false, length: L, hem: 25.6 })),
        piece("waist", "WAISTBAND", 2, true, band(r1((M.waist_cm + M.ease_cm) / 4 + 1.2), 3.6)),
        piece("pocket", "POCKET BAG", 2, false, pocket(M, { patch: true })),
      ];
    }
    case "hoodie": {
      const L = M.length_cm;
      return [
        piece("front", "HOODIE FRONT", 1, true, torso(M, { front: true, length: L, waistSeam: false, flare: 1.06 })),
        piece("back", "HOODIE BACK", 1, true, torso(M, { front: false, length: L, waistSeam: false, flare: 1.06 })),
        piece("hood", "HOOD HALF", 2, false, hood(M)),
        piece("sleeve", "SLEEVE", 2, false, sleeve(M, { length: M.sleeve_cm, capDepth: 0.8, cuff: M.wrist_cm + 2 })),
        piece("cuff", "CUFF", 2, false, band(M.wrist_cm + 2, 6)),
        piece("hem", "HEM BAND", 1, true, band(r1((M.hip_cm + M.ease_cm) / 2), 7)),
      ];
    }
    case "coat": {
      const L = M.length_cm;
      return [
        piece("front", "COAT FRONT", 2, false, torso(M, { front: true, length: L, waistSeam: false, flare: outer ? 1.14 : 1.06, buttons: true })),
        piece("back", "COAT BACK", 1, true, torso(M, { front: false, length: L, waistSeam: false, flare: outer ? 1.14 : 1.06 })),
        piece("lapel", "LAPEL", 2, false, lapel(r1(M.back_length_cm * 0.78))),
        piece("sleeve", "COAT SLEEVE", 2, false, sleeve(M, { length: r1(M.sleeve_cm * 1.02), capDepth: 0.86, cuff: M.wrist_cm + 4 })),
        piece("belt", "BELT", 1, false, band(r1(M.waist_cm / 2 + 8), 6)),
        piece("pocket", "WELT POCKET", 2, false, pocket(M, { patch: false })),
      ];
    }
    case "cape":
    default: {
      return [
        piece("panel", "CAPE PANEL", 2, false, capePanel(M, { length: M.length_cm })),
        piece("hood", "HOOD HALF", 2, false, hood(M)),
        piece("clasp", "CLASP TAB", 2, false, band(9, 3.6)),
      ];
    }
  }
}
