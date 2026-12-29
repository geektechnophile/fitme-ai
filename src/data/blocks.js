/**
 * The block room.
 *
 * Every pattern in Loomspire is **drafted in centimetres** from the body measurements in
 * `catalog.js`, and every garment type has its own construction — because a tee and a
 * greatcoat are not the same block at different lengths:
 *
 *   tee      relaxed body, dropped shoulder, banded crew neck, short set-in sleeve
 *   shirt    placket front (cut 2), separate back yoke, leaf collar + stand, cuffed
 *            sleeve with a placket, chest patch pocket
 *   robe     kimono wrap front (long diagonal edge), shawl band, wide sleeve, sash
 *   dress    fitted bodice with side bust dart + waist darts, gathered skirt, cap sleeve
 *   vest     deep V front, pointed hem, shaped armhole, back strap, armhole facing
 *   trousers fly extension + pleat on the front leg, double-darted back leg, waistband,
 *            fly shield, pocket bag, belt loops
 *   skirt    darted panel with a curved waistband
 *   jumpsuit bodice block joined to trouser legs at a waist seam
 *   shorts   short leg with fly, patch pockets, drawcord waistband
 *   hoodie   raglan sleeve (no shoulder seam), two-piece hood, kangaroo pocket, rib bands
 *   coat     lapel front, vented back with half belt, two-piece sleeve, collar, flap
 *   cape     shaped panel with a shoulder dart, hood side + centre panel, clasp tab
 *
 * Everything is pure maths on plain arrays; nothing here touches the DOM.
 */

/* ------------------------------------------------------------------ helpers */

const r1 = (v) => Math.round(v * 10) / 10;

/** Quadratic Bézier sampled into points (necklines, hem sweeps, hip curves). */
function q(a, b, c, n = 10) {
  const out = [];
  for (let i = 1; i <= n; i += 1) {
    const t = i / n;
    const u = 1 - t;
    out.push([r1(u * u * a[0] + 2 * u * t * b[0] + t * t * c[0]), r1(u * u * a[1] + 2 * u * t * b[1] + t * t * c[1])]);
  }
  return out;
}

/** Cubic Bézier sampled into points (armholes, sleeve caps, crotch curves, vents). */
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

/** A curved band: waistbands, cuffs, collars and neck ribs. */
function band(width, height, bow = 0) {
  const w = r1(width);
  const h = r1(height);
  const pts = [];
  pts.push(...q([0, 0], [r1(w / 2), -bow], [w, 0], 8));
  pts.push([w, h]);
  pts.push(...q([w, h], [r1(w / 2), r1(h + bow)], [0, h], 8));
  return { pts, notches: [[0, r1(h * 0.5), 90]], darts: [] };
}

const notch = (x, y, ang = 90) => [r1(x), r1(y), ang];

/* ------------------------------------------------------------- measurements */

/** Everything the blocks need beyond the printed spec. */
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

const quarter = (circ, ease) => r1((circ + ease) / 4);

/* =============================================================== tee / body */

/** Relaxed knit body: dropped shoulder, deep armhole, straight side seam. */
function teeBody(M, front) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 1.4);
  const nw = r1(M.neck_cm / 6 + 1.1);
  const nd = front ? 7.4 : 1.8;
  const sh = r1(M.shoulder_cm / 2 - 0.4);
  const slope = 5.2;
  const ad = r1(M.armhole_cm * 0.9);
  const L = M.length_cm;
  const vent = 2.6;

  const pts = [[0, nd]];
  pts.push(...q([0, nd], [r1(nw * 0.55), r1(nd * 0.62)], [nw, 0.8], 9));
  pts.push([sh, slope]);
  pts.push(...c([sh, slope], [r1(sh + 1.2), r1(ad * 0.62)], [r1(w - 3.4), r1(ad - 1.2)], [w, ad]));
  pts.push([r1(w + 0.9), r1(L - vent)]);
  pts.push([r1(w + 0.4), L]);
  pts.push([0, L]);

  return { pts, darts: [], notches: [notch(w * 0.55, ad, 90)], marks: [] };
}

/** Set-in sleeve: one cap, one seam. Short for the tee, long for a shirt. */
function setInSleeve(M, { length, cap = 0.78, cuff = 12, elbow = false }) {
  const w = r1((M.bust_cm + M.ease_cm) / 3 + 3);
  const ch = r1(M.armhole_cm * cap);
  const tip = r1(w / 2);
  const taper = r1((w - cuff) / 2);

  const pts = [[0, ch]];
  pts.push(...c([0, ch], [r1(w * 0.08), r1(ch * 0.3)], [r1(tip - w * 0.16), 0], [tip, 0]));
  pts.push(...c([tip, 0], [r1(tip + w * 0.16), 0], [r1(w * 0.92), r1(ch * 0.3)], [w, ch]));
  if (elbow) {
    pts.push([r1(w - taper * 0.7), r1(ch + length * 0.62)]);
  }
  pts.push([r1(w - taper), r1(ch + length)]);
  pts.push([taper, r1(ch + length)]);

  return {
    pts,
    darts: [],
    // cap notches: front is single, back is double, so the sleeve can only go on one way
    notches: [notch(tip - w * 0.33, ch * 0.22, 12), notch(tip + w * 0.33, ch * 0.24, 12)],
    marks: [],
  };
}

/* ================================================================== shirt */

/** Shirt front: a placket extension past centre front, shirt-tail hem. */
function shirtFront(M) {
  const plate = 1.8; // button stand past CF
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 0.6);
  const nw = r1(M.neck_cm / 6 + 0.5);
  const sh = r1(M.shoulder_cm / 2);
  const ad = M.armhole_cm;
  const L = M.length_cm;
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 0.4);

  const pts = [[plate, 2.6]];
  pts.push(...q([plate, 2.6], [r1(plate + nw * 0.5), 6.6], [r1(plate + nw), 1.6], 8)); // neckline
  pts.push([sh, 4.4]);
  pts.push(...c([sh, 4.4], [r1(sh + 0.6), r1(ad * 0.55)], [r1(w - 3.2), r1(ad - 3.2)], [w, ad]));
  pts.push(...q([w, ad], [r1(waist + 2.4), r1(ad + (M.back_length_cm - ad) * 0.55)], [waist, M.back_length_cm], 8));
  pts.push([r1(waist + 0.8), r1(L - 6)]);
  pts.push(...q([r1(waist + 0.8), r1(L - 6)], [r1(waist * 0.5), r1(L + 1.2)], [0, r1(L - 2)], 8)); // tail
  pts.push([0, 3.4]);

  const marks = [];
  const step = (L - 12) / Math.max(4, Math.round((L - 12) / 9));
  for (let y = 9; y <= L - 6; y += step) marks.push([0.9, r1(y)]);

  return { pts, darts: [], marks, notches: [notch(w * 0.62, ad, 90)] };
}

/** Shirt back below the yoke, with a box pleat at centre back. */
function shirtBack(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 0.4);
  const ad = M.armhole_cm;
  const L = M.length_cm;
  const yokeY = 9.6;

  const pts = [[0, 0], [w - 2.6, 0]];
  pts.push(...c([w - 2.6, 0], [r1(w - 0.6), r1(yokeY * 0.6)], [w, r1(ad * 0.7)], [w, ad]));
  pts.push(...q([w, ad], [r1(w - 1.6), r1(ad + (M.back_length_cm - ad) * 0.55)], [r1(w - 2.4), M.back_length_cm], 8));
  pts.push([r1(w - 1.6), r1(L - 6)]);
  pts.push(...q([r1(w - 1.6), r1(L - 6)], [r1(w * 0.5), r1(L + 1.4)], [0, r1(L - 2)], 8));
  pts.push([0, 0]);

  return {
    pts,
    darts: [],
    marks: [[2.4, r1(yokeY + 8)], [2.4, r1(L - 12)]], // box pleat ticks
    notches: [notch(0, r1(yokeY), 90)],
  };
}

/** Knife-edge shirt collar leaf: two points and a fall. */
function collarLeaf(M) {
  const w = r1(M.neck_cm / 2 + 2.4);
  const fall = 5.4;
  const pts = [[0, 0]];
  pts.push(...q([0, 0], [r1(w * 0.5), -1.4], [w, 0], 10));
  pts.push([w, fall * 0.7]);
  pts.push([r1(w - 0.8), fall * 0.4]);
  pts.push([r1(w * 0.5), fall]);
  pts.push([r1(w * 0.5), fall * 0.62]);
  pts.push([4, fall * 0.3]);
  pts.push([0, fall * 0.5]);
  return { pts, darts: [], marks: [], notches: [notch(w * 0.5, 0, 90)] };
}

/** Tapered barrel cuff. */
function cuffLeaf(M) {
  const w = r1(M.wrist_cm + 3.4);
  const h = 6;
  const pts = [[0, 0]];
  pts.push(...q([0, 0], [r1(w * 0.5), -0.8], [w, 0], 8));
  pts.push([w, r1(h * 0.7)]);
  pts.push(...q([w, r1(h * 0.7)], [r1(w * 0.5), h + 0.6], [0, r1(h * 0.8)], 8));
  return { pts, darts: [], marks: [], notches: [notch(0, h * 0.5, 90)] };
}

/* =================================================================== robe */

/** Kimono wrap front: the front edge runs diagonally across the body. */
function robeFrontEntry(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 2);
  const wrap = r1(w * 0.62); // how far the front crosses over
  const nw = r1(M.neck_cm / 6 + 0.6);
  const sh = r1(M.shoulder_cm / 2 + 1.4); // kimono: shoulder extends into the sleeve
  const ad = r1(M.armhole_cm * 0.86);
  const L = M.length_cm;
  const hem = r1(w + 9);

  const pts = [[0, 2.2]];
  pts.push(...q([0, 2.2], [r1(nw * 0.5), 6.2], [nw, 1.4], 8));
  pts.push([sh, 7.8]); // sleeve seam runs off the shoulder
  pts.push(...q([sh, 7.8], [r1(sh + 3), r1(ad * 0.5)], [r1(w + 4), r1(ad + 2)], 9)); // kimono underarm
  pts.push([r1(hem - 4), r1(L - 10)]);
  pts.push([r1(hem), L]);
  pts.push([r1(wrap), L]); // hem crosses over
  pts.push([0, r1(L * 0.42)]); // the long diagonal wrap edge
  return { pts, darts: [], marks: [], notches: [notch(r1(w + 3), r1(ad + 1), 90)] };
}

function robeBackEntry(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 2);
  const sh = r1(M.shoulder_cm / 2 + 1.4);
  const ad = r1(M.armhole_cm * 0.86);
  const L = M.length_cm;
  const hem = r1(w + 9);
  const pts = [[0, 1.4]];
  pts.push(...q([0, 1.4], [r1(sh * 0.5), 1.2], [sh, 7.4], 8));
  pts.push(...q([sh, 7.4], [r1(sh + 3), r1(ad * 0.5)], [r1(w + 4), r1(ad + 2)], 9));
  pts.push([r1(hem - 4), r1(L - 10)]);
  pts.push([r1(hem), L]);
  pts.push([0, L]);
  return { pts, darts: [], marks: [], notches: [notch(r1(w + 3), r1(ad + 1), 90)] };
}

/** Robe skirt: a plain flared panel gathered onto the robe's waist seam. */
function robeSkirtPanel(M) {
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 2);
  const hip = r1(quarter(M.hip_cm, M.ease_cm) + 2);
  const L = r1(M.length_cm * 0.44);
  const hem = r1(hip * 1.5);
  const pts = [[0, 0], [waist, 0]];
  pts.push(...q([waist, 0], [r1(hip + 1.2), r1(L * 0.42)], [hem, L], 10));
  pts.push([0, L]);
  return {
    pts,
    darts: [{ a: [r1(waist * 0.5), 0], b: [r1(waist * 0.5 + 2.4), 0], apex: [r1(waist * 0.52), 13] }],
    marks: [],
    notches: [notch(waist, 0, 90)],
  };
}

/** Shawl band: the wide collar that runs from the back neck down both fronts. */
function shawlBand(M) {
  const w = r1(M.back_length_cm * 1.5);
  const h = 9;
  const pts = [];
  pts.push(...q([0, 0], [r1(w * 0.5), -4.2], [w, 0], 12));
  pts.push([w, h * 0.5]);
  pts.push(...q([w, h * 0.5], [r1(w * 0.5), r1(h * 1.1)], [0, h], 12));
  return { pts, darts: [], marks: [], notches: [notch(w * 0.5, 0, 90)] };
}

/* ============================================================ fitted bodice */

/** Bodice for the dress and jumpsuit: side bust dart plus waist darts. */
function fittedBodice(M, front) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 0.2);
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 1.6);
  const nw = r1(M.neck_cm / 6 + 0.3);
  const nd = front ? r1(nw + 2.6) : 2.8;
  const sh = r1(M.shoulder_cm / 2);
  const ad = M.armhole_cm;
  const L = M.back_length_cm + 1;
  const armscye = r1(ad + 6); // where the bust dart opens on the side seam

  const pts = [[0, nd]];
  pts.push(...q([0, nd], [r1(nw * 0.5), r1(nd * 0.8)], [nw, 0.4], 8));
  pts.push([sh, front ? 4.4 : 3.6]);
  pts.push(...c([sh, front ? 4.4 : 3.6], [r1(sh + 0.6), r1(ad * 0.6)], [r1(w - 3.6), r1(ad - 3.8)], [w, ad]));
  pts.push([w, armscye]);
  pts.push([r1(w - 2.2), armscye]); // dart intake on the side seam
  pts.push([r1(w - 0.2), r1(armscye + 5.4)]);
  pts.push(...q([r1(w - 0.2), r1(armscye + 5.4)], [r1(w - 1), r1(ad + (L - ad) * 0.62)], [waist, L], 7));
  pts.push([0, L]);

  const darts = [
    // bust dart: from the side seam to the bust point
    { a: [w, armscye], b: [r1(w - 2.2), armscye], apex: [r1(w - 9.6), r1(armscye + 1.6)] },
    // waist dart under the bust
    { a: [r1(waist * 0.52), L], b: [r1(waist * 0.52 + 2.2), L], apex: [r1(waist * 0.55), r1(L - 12)] },
  ];

  return { pts, darts, marks: [], notches: [notch(r1(w - 1.4), r1(ad + 1), 90)] };
}

/* =================================================================== vest */

/** Waistcoat front: deep V, pointed hem, armhole cut away to a narrow strap. */
function vestFront(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) - 0.4);
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 0.6);
  const L = M.length_cm;
  const nw = r1(M.neck_cm / 6 + 0.2);
  const sh = r1(M.shoulder_cm / 2 - 1);
  const ad = r1(M.armhole_cm);
  const vDepth = r1(L * 0.62);
  const pointDrop = 5.5;

  const pts = [[0, 1.6]];
  pts.push([nw, 3.2]);
  pts.push([sh, 4.6]);
  pts.push(...c([sh, 4.6], [r1(sh + 0.4), r1(ad * 0.6)], [r1(w - 3.4), r1(ad - 3.2)], [w, ad]));
  pts.push(...q([w, ad], [r1(w - 0.4), r1(ad + 6)], [waist, r1(L - pointDrop)], 8));
  pts.push([r1(w * 0.82), r1(L + pointDrop)]); // the point
  pts.push([r1(w * 0.28), L - 1]);
  pts.push([0, vDepth]); // V neckline, straight back to the shoulder-neck
  pts.push([0, 1.6]);

  const marks = [];
  const step = (L - 18) / 4;
  for (let i = 1; i <= 3; i += 1) marks.push([1.6, r1(12 + i * step)]);

  return { pts, darts: [{ a: [r1(waist * 0.5), L - 1], b: [r1(waist * 0.5 + 2), L - 1], apex: [r1(waist * 0.52), r1(L - 14)] }], marks, notches: [notch(r1(w - 0.6), r1(ad + 4), 90)] };
}

/** Waistcoat back: high armhole, straight neck, adjuster strap marked on. */
function vestBack(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) - 0.2);
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 0.4);
  const L = M.length_cm;
  const ad = r1(M.armhole_cm * 0.94);

  const pts = [[0, 1.2], [r1(w * 0.55), 1.2]];
  pts.push(...c([r1(w * 0.55), 1.2], [r1(w - 1.6), 1.8], [r1(w - 0.6), r1(ad * 0.6)], [w, ad]));
  pts.push(...q([w, ad], [r1(w - 1.2), r1(ad + 8)], [waist, r1(L - 2)], 8));
  pts.push([r1(w * 0.5), L]);
  pts.push([0, L]);
  return { pts, darts: [], marks: [[r1(w * 0.4), r1(L - 12)], [r1(w * 0.62), r1(L - 12)]], notches: [notch(0, r1(ad + 4), 90)] };
}

/* ================================================================ trousers */

/** Trouser front leg: fly extension, front pleat, slanted pocket opening. */
function trouserFront(M, { fly = true, length } = {}) {
  const waist = r1(quarter(M.waist_cm, M.ease_cm));
  const hip = r1(quarter(M.hip_cm, M.ease_cm));
  const rise = r1(M.hip_cm * 0.26);
  const crotch = r1(M.hip_cm / 16);
  const L = r1((length ?? M.inseam_cm) + rise);
  const hemW = r1(M.knee_cm * 0.6);
  const ext = fly ? 3.2 : 0; // fly extension past CF

  const pts = [[0, 0], [r1(waist + ext), 0]];
  pts.push(...c([r1(waist + ext), 0], [r1(hip + 1.4), r1(rise * 0.4)], [r1(hip + 2), r1(rise)], [r1(hip + 1.4), r1(rise + 2)]));
  pts.push([r1(hip + 2.4), L]);
  pts.push([r1(hip + 2.4 - hemW), L]);
  pts.push(...c([r1(hip + 2.4 - hemW), L], [r1(crotch + 4), r1(rise + (L - rise) * 0.4)], [crotch, rise], [crotch, r1(rise - 1)]));
  pts.push(...q([crotch, r1(rise - 1)], [r1(crotch * 0.4), r1(rise * 0.45)], [0, 0], 8));

  return {
    pts,
    darts: [],
    marks: [
      [r1(2 + 1.6), 0], // pleat tick at the waist
      [r1(hip * 0.9), r1(rise + 9)], // pocket opening
    ],
    notches: [notch(r1(hip + 2), r1(rise + 2), 90), notch(r1(hip + 2.4 - hemW / 2), L, 90)],
  };
}

/** Trouser back leg: deeper rise, two waist darts, back pocket. */
function trouserBack(M, { length, darts = 2 } = {}) {
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 0.4);
  const hip = r1(quarter(M.hip_cm, M.ease_cm) + 2.2);
  const rise = r1(M.hip_cm * 0.32);
  const crotch = r1(M.hip_cm / 16 + 1.6);
  const L = r1((length ?? M.inseam_cm) + rise);
  const hemW = r1(M.knee_cm * 0.64);

  const pts = [[0, 0], [waist, 0]];
  pts.push(...c([waist, 0], [r1(hip + 2.4), r1(rise * 0.42)], [r1(hip + 3), r1(rise * 0.92)], [r1(hip + 2.2), r1(rise + 3)]));
  pts.push([r1(hip + 3.2), L]);
  pts.push([r1(hip + 3.2 - hemW), L]);
  pts.push(...c([r1(hip + 3.2 - hemW), L], [r1(crotch + 5), r1(rise + (L - rise) * 0.42)], [crotch, r1(rise * 0.9)], [crotch, rise]));
  pts.push(...q([crotch, rise], [r1(crotch * 0.3), r1(rise * 0.4)], [0, 0], 8));

  const dartMarks = [];
  for (let i = 0; i < darts; i += 1) {
    const x = waist * (darts === 1 ? 0.5 : 0.34 + i * 0.3);
    dartMarks.push({ a: [r1(x), 0], b: [r1(x + 2.2), 0], apex: [r1(x + 1.1), 11] });
  }

  return {
    pts,
    darts: dartMarks,
    marks: [[r1(hip * 0.5), r1(rise + 6)], [r1(hip * 0.5 + 6), r1(rise + 6)]],
    notches: [notch(r1(hip + 2.6), r1(rise + 3), 90)],
  };
}

/* ================================================================== hoodie */

/**
 * Raglan sleeve: one long seam from the underarm to the neck point, so there is no
 * shoulder seam at all — that is what makes a hoodie's cut different from a shirt's.
 */
function raglanSleeve(M, { length }) {
  const w = r1((M.bust_cm + M.ease_cm) / 3 + 5);
  const ad = r1(M.armhole_cm * 1.02);
  const neck = r1(M.neck_cm / 6 + 1.2);

  const pts = [[0, ad]];
  // raglan seam: underarm → neck point, eased through the hollow of the shoulder
  pts.push(...c([0, ad], [r1(w * 0.16), r1(ad * 0.72)], [r1(w * 0.56), r1(neck * 1.6)], [r1(w * 0.78), r1(neck * 0.4)], 12));
  pts.push([r1(w * 0.84), 0]);
  // neck edge, then the back of the raglan seam
  pts.push(...q([r1(w * 0.84), 0], [r1(w * 0.95), 0], [w, r1(ad * 0.24)], 6));
  pts.push(...q([w, r1(ad * 0.24)], [r1(w * 1.03), r1(ad * 0.62)], [r1(w - 1.2), ad], 6));
  pts.push([r1(w - 2.4), r1(ad + length)]);
  pts.push([4, r1(ad + length)]);

  return { pts, darts: [], marks: [], notches: [notch(r1(w * 0.7), r1(neck * 2.4), 36), notch(r1(w * 0.9), r1(ad * 0.3), 90)] };
}

/**
 * Two-piece hood: a side panel (which carries the shape around the ear) and a centre
 * panel cut on the fold. That pair is why a hood draws as two different pieces.
 */
function hoodSidePanel(M) {
  const len = r1(M.neck_cm / 2 + 9);
  const depth = r1(len * 1.15);
  const pts = [[0, depth]];
  pts.push(...c([0, depth], [r1(len * 0.1), r1(depth * 0.55)], [r1(len * 0.34), r1(depth * 0.14)], [r1(len * 0.72), 0], 12));
  pts.push(...q([r1(len * 0.72), 0], [r1(len * 0.95), 2.4], [len, r1(depth * 0.22)], 6));
  pts.push(...c([len, r1(depth * 0.22)], [r1(len * 0.94), r1(depth * 0.62)], [r1(len * 0.62), r1(depth * 0.94)], [r1(len * 0.3), depth], 12));
  return { pts, darts: [], marks: [], notches: [notch(0, r1(depth * 0.88), 90), notch(r1(len * 0.72), 0, 90)] };
}

function hoodCentrePanel(M) {
  const len = r1(M.neck_cm / 2 + 8);
  const depth = r1(len * 1.25);
  const pts = [[0, 0]];
  pts.push(...c([0, 0], [r1(len * 0.5), r1(depth * 0.12)], [len, r1(depth * 0.3)], [len, r1(depth * 0.52)], 12));
  pts.push(...c([len, r1(depth * 0.52)], [len, r1(depth * 0.86)], [r1(len * 0.55), r1(depth * 0.98)], [0, depth], 12));
  return { pts, darts: [], marks: [], notches: [notch(r1(len * 0.55), 0, 90)] };
}

/** Kangaroo pocket: a wide trapezoid with slanted openings. */
function kangarooPocket(M) {
  const w = r1(M.hip_cm * 0.52);
  const h = r1(w * 0.4);
  const pts = [[0, 0], [w, 0], [r1(w * 0.86), h], [r1(w * 0.14), h]];
  return { pts, darts: [], marks: [], notches: [notch(r1(w * 0.5), h, 90)] };
}

/* ==================================================================== coat */

/** Coat front with a cut-away armhole and a lapel roll line. */
function coatFront(M) {
  const plate = 2.4;
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 2.6);
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 4);
  const nw = r1(M.neck_cm / 6 + 0.8);
  const sh = r1(M.shoulder_cm / 2 + 0.8);
  const ad = r1(M.armhole_cm * 1.06);
  const L = M.length_cm;
  const hem = r1(w * 1.16);

  const pts = [[plate, 8]];
  pts.push(...q([plate, 8], [r1(plate + nw * 0.6), 3.4], [r1(plate + nw), 0.8], 8));
  pts.push([sh, 4.2]);
  pts.push(...c([sh, 4.2], [r1(sh + 1), r1(ad * 0.6)], [r1(w - 3), r1(ad - 4.4)], [w, ad]));
  pts.push(...q([w, ad], [r1(w + 2.2), r1(ad + 12)], [waist, r1(L * 0.62)], 8));
  pts.push([hem, L]);
  pts.push([0, r1(L * 0.94)]);
  pts.push([0, r1(L * 0.4)]);

  const marks = [];
  const step = (L - 22) / 5;
  for (let i = 0; i < 4; i += 1) marks.push([1.1, r1(14 + i * step)]);

  return { pts, darts: [], marks, notches: [notch(r1(w - 1.2), r1(ad + 2), 90)] };
}

/** Coat back: centre-back seam and a deep inverted vent. */
function coatBack(M) {
  const w = r1(quarter(M.bust_cm, M.ease_cm) + 2.6);
  const waist = r1(quarter(M.waist_cm, M.ease_cm) + 4);
  const ad = r1(M.armhole_cm * 1.04);
  const L = M.length_cm;
  const vent = r1(L * 0.3);
  const hem = r1(w * 1.16);

  const pts = [[0, 1.2], [r1(w * 0.5), 0.6]];
  pts.push(...c([r1(w * 0.5), 0.6], [r1(w - 0.8), 1.6], [r1(w - 0.6), r1(ad * 0.6)], [w, ad]));
  pts.push(...q([w, ad], [r1(w + 2), r1(ad + 12)], [waist, r1(L * 0.62)], 8));
  pts.push([hem, r1(L - vent)]);
  pts.push([r1(hem * 0.86), L]); // vent opening
  pts.push([r1(hem * 0.12), L]);
  pts.push([0, r1(L - vent)]);

  return { pts, darts: [], marks: [[0.9, r1(L - vent * 0.5)]], notches: [notch(0, r1(ad + 8), 90)] };
}

/** Two-piece coat sleeve: a shaped upper and a narrow under sleeve. */
function coatSleeveUpper(M, { length }) {
  const w = r1((M.bust_cm + M.ease_cm) / 3 + 5);
  const ch = r1(M.armhole_cm * 0.92);
  const tip = r1(w / 2);
  const pts = [[0, ch]];
  pts.push(...c([0, ch], [r1(w * 0.1), r1(ch * 0.32)], [r1(tip - w * 0.18), 0], [tip, 0]));
  pts.push(...c([tip, 0], [r1(tip + w * 0.18), 0], [r1(w * 0.9), r1(ch * 0.32)], [w, ch]));
  pts.push([r1(w - 3), r1(ch + length * 0.52)]);
  pts.push([r1(w - 6.4), r1(ch + length)]);
  pts.push([r1(tip), r1(ch + length)]);
  return { pts, darts: [], marks: [], notches: [notch(tip - w * 0.3, ch * 0.2, 14)] };
}

function coatSleeveUnder(M, { length }) {
  const w = r1((M.bust_cm + M.ease_cm) / 5 + 2);
  const ch = r1(M.armhole_cm * 0.7);
  const pts = [[0, ch]];
  pts.push(...c([0, ch], [r1(w * 0.45), r1(ch * 0.4)], [r1(w * 0.9), r1(ch * 0.55)], [w, ch]));
  pts.push([r1(w + 1.6), r1(ch + length * 0.5)]);
  pts.push([r1(w + 0.4), r1(ch + length)]);
  pts.push([r1(w * 0.2), r1(ch + length)]);
  return { pts, darts: [], marks: [], notches: [notch(r1(w * 0.7), r1(ch), 90)] };
}

/** Coat collar: a wide fall that sits on the neckline. */
function coatCollar(M) {
  const w = r1(M.neck_cm / 2 + 5);
  const h = 9.5;
  const pts = [];
  pts.push(...q([0, 0], [r1(w * 0.5), -2.6], [w, 0], 12));
  pts.push([w, r1(h * 0.7)]);
  pts.push([r1(w * 0.5), h]);
  pts.push([0, r1(h * 0.45)]);
  return { pts, darts: [], marks: [], notches: [notch(w * 0.5, 0, 90)] };
}

/* ==================================================================== cape */

/** One shoulder's quarter of the cape, with a shoulder dart. */
function capeQuarter(M, { length }) {
  const neck = r1(M.neck_cm / 2);
  const sweep = r1((M.hem_cm || M.bust_cm * 2) / 4 + 14);
  const pts = [[0, 0]];
  pts.push(...q([0, 0], [r1(neck * 0.6), 3.4], [neck, r1(neck * 0.55)], 8));
  pts.push(...c([neck, r1(neck * 0.55)], [r1(sweep * 0.7), r1(length * 0.32)], [r1(sweep * 0.96), r1(length * 0.74)], [sweep, length]));
  pts.push(...q([sweep, length], [r1(sweep * 0.45), r1(length * 0.95)], [0, length], 8));
  return {
    pts,
    darts: [{ a: [0, length * 0.34], b: [0, length * 0.46], apex: [r1(neck * 0.75), r1(length * 0.26)] }],
    marks: [],
    notches: [notch(0, r1(length * 0.7), 90)],
  };
}

/* ================================================================== pieces */

const piece = (code, name, label, count, onFold, geo, extra = {}) => ({
  code,
  name,
  label,
  count,
  onFold,
  pts: geo.pts,
  darts: geo.darts || [],
  marks: geo.marks || [],
  notches: geo.notches || [],
  ...extra,
});

/* =================================================================== draft */

export function draft(kind, rawM) {
  const M = blockMetrics(rawM);
  const outer = rawM.ease_cm >= 10;

  switch (kind) {
    /* ------------------------------------------------------------- knitwear */
    case "tee": {
      // The knit body takes its sleeve from the garment's own number: an undervest asks for
      // 3 cm and is cut with an armhole binding, a henley asks for a full sleeve. One block,
      // three garments — and the cut ticket says which one is on the table.
      const sleeve = r1(Math.max(6, Math.min(58, M.sleeve_cm || 19)));
      const label = sleeve < 10 ? "ARMHOLE BIND" : sleeve > 34 ? "LONG SLEEVE" : "SHORT SLEEVE";
      return [
        piece("A", "front", "TEE FRONT", 1, true, teeBody(M, true)),
        piece("B", "back", "TEE BACK", 1, true, teeBody(M, false)),
        piece("C", "sleeve", label, 2, false, setInSleeve(M, { length: sleeve, cap: 0.72, cuff: sleeve > 34 ? M.wrist_cm + 3 : 21 })),
        piece("D", "neck", "NECK RIB", 1, true, band(r1(M.neck_cm / 2 + 1.4), 3.2, 1.4)),
      ];
    }

    /* --------------------------------------------------------------- shirt */
    case "shirt":
      return [
        piece("A", "front", "SHIRT FRONT", 2, false, shirtFront(M)),
        piece("B", "yoke", "BACK YOKE", 1, true, {
          pts: [
            [0, 0],
            [r1(quarter(M.bust_cm, M.ease_cm) + 0.4), 0],
            [r1(quarter(M.bust_cm, M.ease_cm) - 0.4), 10.4],
            [0, 9.6],
          ],
          darts: [],
          marks: [[2.4, 6]],
          notches: [notch(0, 6, 90)],
        }),
        piece("C", "back", "SHIRT BACK", 1, true, shirtBack(M)),
        piece("D", "sleeve", "SLEEVE", 2, false, setInSleeve(M, { length: M.sleeve_cm, cap: 0.82, cuff: M.wrist_cm + 2, elbow: true })),
        piece("E", "collar", "COLLAR", 2, false, collarLeaf(M)),
        piece("F", "stand", "COLLAR STAND", 2, false, band(r1(M.neck_cm / 2 + 1.2), 3.6)),
        piece("G", "cuff", "CUFF", 2, false, cuffLeaf(M)),
        piece("H", "pocket", "CHEST POCKET", 1, false, {
          pts: [
            [0, 0],
            [r1(M.bust_cm * 0.14 + 2), 0],
            [r1(M.bust_cm * 0.14 + 2), r1(M.bust_cm * 0.16)],
            [r1(M.bust_cm * 0.07 + 1), r1(M.bust_cm * 0.19 + 1)],
            [0, r1(M.bust_cm * 0.16)],
          ],
          darts: [],
          marks: [],
          notches: [notch(0, 6, 90)],
        }),
      ];

    /* ---------------------------------------------------------------- robe */
    case "robe":
      return [
        piece("A", "front", "ROBE FRONT", 2, false, robeFrontEntry(M)),
        piece("B", "back", "ROBE BACK", 1, true, robeBackEntry(M)),
        piece("C", "band", "SHAWL BAND", 2, false, shawlBand(M)),
        piece("D", "sleeve", "KIMONO SLEEVE", 2, false, setInSleeve(M, { length: r1(M.sleeve_cm * 0.56), cap: 0.5, cuff: r1(M.wrist_cm + 22) })),
        piece("E", "skirt", "SKIRT PANEL", 2, false, robeSkirtPanel(M)),
        piece("F", "sash", "SASH", 1, true, band(r1(M.waist_cm / 2 + 12), 9)),
      ];

    /* --------------------------------------------------------------- dress */
    case "dress":
      return [
        piece("A", "bodicef", "BODICE FRONT", 1, true, fittedBodice(M, true)),
        piece("B", "bodiceb", "BODICE BACK", 1, true, fittedBodice(M, false)),
        piece("C", "skirtf", "SKIRT FRONT", 1, true, {
          pts: [
            [0, 0],
            [r1(quarter(M.waist_cm, M.ease_cm) + 8), 0],
            [r1(quarter(M.hip_cm, M.ease_cm) * 2.1), r1(M.length_cm * 0.6)],
            [0, r1(M.length_cm * 0.6)],
          ],
          darts: [],
          marks: [],
          notches: [notch(0, 8, 90)],
        }),
        piece("D", "skirtb", "SKIRT BACK", 1, true, {
          pts: [
            [0, 0],
            [r1(quarter(M.waist_cm, M.ease_cm) + 8), 0],
            [r1(quarter(M.hip_cm, M.ease_cm) * 2.1), r1(M.length_cm * 0.6)],
            [0, r1(M.length_cm * 0.6)],
          ],
          darts: [],
          marks: [],
          notches: [notch(0, 8, 90)],
        }),
        // the sleeve a dress asks for: none on a pinafore, a cap on a shift, a short sleeve
        // on an over-dress — the block drafts what the garment's measurement says
        piece("E", "sleeve", M.sleeve_cm < 4 ? "SLEEVE HEAD" : "CAP SLEEVE", 2, false,
          setInSleeve(M, { length: r1(Math.max(6, Math.min(22, M.sleeve_cm || 8))), cap: 0.68, cuff: r1((M.bust_cm + 4) / 3) })),
      ];

    /* ---------------------------------------------------------------- vest */
    case "vest":
      return [
        piece("A", "front", "VEST FRONT", 2, false, vestFront(M)),
        piece("B", "back", "VEST BACK", 1, true, vestBack(M)),
        piece("C", "facing", "ARMHOLE FACING", 2, false, {
          pts: [
            [0, 4],
            [3.4, 0.6],
            [8.4, 0],
            [9.4, 3.4],
            [7.6, r1(M.armhole_cm * 0.8)],
            [2.4, r1(M.armhole_cm * 0.72)],
            [0, r1(M.armhole_cm * 0.6)],
          ],
          darts: [],
          marks: [],
          notches: [notch(0, 12, 90)],
        }),
        piece("D", "strap", "BACK STRAP", 1, false, band(r1(quarter(M.waist_cm, M.ease_cm) * 2.2), 4.5)),
      ];

    /* ------------------------------------------------------------ trousers */
    case "trousers":
      return [
        piece("A", "legf", "LEG FRONT", 2, false, trouserFront(M, { fly: true })),
        piece("B", "legb", "LEG BACK", 2, false, trouserBack(M)),
        piece("C", "waist", "WAISTBAND", 2, true, band(r1(quarter(M.waist_cm, M.ease_cm) + 2), 4)),
        piece("D", "fly", "FLY SHIELD", 1, false, {
          pts: [[0, 0], [5.6, 0], [5.6, 15.5], [2.6, 18], [0, 16]],
          darts: [],
          marks: [],
          notches: [notch(0, 9, 90)],
        }),
        piece("E", "pocket", "POCKET BAG", 2, false, {
          pts: [[0, 0], [r1(M.hip_cm * 0.24), 0], [r1(M.hip_cm * 0.24), r1(M.hip_cm * 0.3)], [0, r1(M.hip_cm * 0.24)]],
          darts: [],
          marks: [],
          notches: [notch(0, 8, 90)],
        }),
        piece("F", "loop", "BELT LOOP", 6, false, { pts: [[0, 0], [4.6, 0], [4.6, 8], [0, 8]], darts: [], marks: [], notches: [] }),
      ];

    /* --------------------------------------------------------------- skirt */
    case "skirt": {
      const panel = (front) => {
        const waist = r1(quarter(M.waist_cm, M.ease_cm) + 1.4);
        const hip = r1(quarter(M.hip_cm, M.ease_cm) + 1);
        const L = M.length_cm;
        const pts = [[0, 0], [waist, 0]];
        pts.push(...q([waist, 0], [r1(hip + 0.4), 9], [hip, 17], 8));
        pts.push([r1(hip * 1.34), L]);
        pts.push([0, L]);
        const darts =
          front === true
            ? [{ a: [r1(waist * 0.55), 0], b: [r1(waist * 0.55 + 2.4), 0], apex: [r1(waist * 0.57), 14] }]
            : [
                { a: [r1(waist * 0.38), 0], b: [r1(waist * 0.38 + 2.2), 0], apex: [r1(waist * 0.39), 13] },
                { a: [r1(waist * 0.72), 0], b: [r1(waist * 0.72 + 2), 0], apex: [r1(waist * 0.73), 12] },
              ];
        return { pts, darts, marks: [], notches: [notch(hip, 17, 90)] };
      };
      return [
        piece("A", "front", "SKIRT FRONT", 1, true, panel(true)),
        piece("B", "back", "SKIRT BACK", 1, true, panel(false)),
        piece("C", "waist", "WAISTBAND", 2, true, band(r1(quarter(M.waist_cm, M.ease_cm) + 1.6), 4, 1.2)),
      ];
    }

    /* ------------------------------------------------------------ jumpsuit */
    case "jumpsuit":
      return [
        piece("A", "bodicef", "BODICE FRONT", 1, true, fittedBodice(M, true)),
        piece("B", "bodiceb", "BODICE BACK", 1, true, fittedBodice(M, false)),
        piece("C", "legf", "LEG FRONT", 2, false, trouserFront(M, { fly: false })),
        piece("D", "legb", "LEG BACK", 2, false, trouserBack(M, { darts: 1 })),
        piece("E", "sleeve", "SLEEVE", 2, false, setInSleeve(M, { length: M.sleeve_cm, cap: 0.8, cuff: M.wrist_cm + 2 })),
        piece("F", "waist", "WAISTBAND", 1, true, band(r1(quarter(M.waist_cm, M.ease_cm) + 1.4), 4)),
      ];

    /* -------------------------------------------------------------- shorts */
    case "shorts": {
      const L = r1(M.length_cm * 0.66);
      return [
        piece("A", "legf", "SHORT FRONT", 2, false, trouserFront(M, { fly: true, length: L })),
        piece("B", "legb", "SHORT BACK", 2, false, trouserBack(M, { length: L, darts: 1 })),
        piece("C", "waist", "DRAWCORD BAND", 2, true, band(r1(quarter(M.waist_cm, M.ease_cm) + 2), 3.6)),
        piece("D", "pocket", "PATCH POCKET", 2, false, {
          pts: [[0, 0], [r1(M.hip_cm * 0.2 + 3), 0], [r1(M.hip_cm * 0.2 + 3), r1(M.hip_cm * 0.24)], [0, r1(M.hip_cm * 0.22)]],
          darts: [],
          marks: [],
          notches: [notch(0, 8, 90)],
        }),
      ];
    }

    /* -------------------------------------------------------------- hoodie */
    case "hoodie":
      return [
        piece("A", "front", "HOODIE FRONT", 1, true, teeBody(M, true)),
        piece("B", "back", "HOODIE BACK", 1, true, teeBody(M, false)),
        piece("C", "sleeve", "RAGLAN SLEEVE", 2, false, raglanSleeve(M, { length: M.sleeve_cm })),
        piece("D", "hoodside", "HOOD SIDE", 2, false, hoodSidePanel(M)),
        piece("E", "hoodcentre", "HOOD CENTRE", 1, true, hoodCentrePanel(M)),
        piece("F", "pocket", "KANGAROO POCKET", 1, false, kangarooPocket(M)),
        piece("G", "cuff", "RIB CUFF", 2, false, band(M.wrist_cm + 2, 6.5)),
        piece("H", "hem", "RIB HEM BAND", 1, true, band(r1((M.hip_cm + M.ease_cm) / 2), 7)),
      ];

    /* ---------------------------------------------------------------- coat */
    case "coat":
      return [
        piece("A", "front", "COAT FRONT", 2, false, coatFront(M)),
        piece("B", "back", "COAT BACK", 1, true, coatBack(M)),
        piece("C", "lapel", "LAPEL", 2, false, {
          pts: [
            [0, 0],
            [11, 2.4],
            [15, r1(M.back_length_cm * 0.34)],
            [10.4, r1(M.back_length_cm * 0.6)],
            [5.6, r1(M.back_length_cm * 0.8)],
            [0, r1(M.back_length_cm * 0.74)],
          ],
          darts: [],
          marks: [],
          notches: [notch(0, r1(M.back_length_cm * 0.4), 90)],
        }),
        piece("D", "sleeveU", "SLEEVE UPPER", 2, false, coatSleeveUpper(M, { length: r1(M.sleeve_cm * 1.02) })),
        piece("E", "sleeveL", "SLEEVE UNDER", 2, false, coatSleeveUnder(M, { length: r1(M.sleeve_cm * 1.02) })),
        piece("F", "collar", "COLLAR", 2, false, coatCollar(M)),
        piece("G", "flap", "POCKET FLAP", 2, false, band(r1(M.hip_cm * 0.2), 5.4)),
        piece("H", "belt", "BELT", 1, false, band(r1(M.waist_cm / 2 + 8), 6)),
        ...(outer ? [piece("I", "facing", "FRONT FACING", 2, false, band(r1(M.back_length_cm * 0.9), 7))] : []),
      ];

    /* ---------------------------------------------------------------- cape */
    case "cape":
    default:
      return [
        piece("A", "panel", "CAPE PANEL", 2, false, capeQuarter(M, { length: M.length_cm })),
        piece("B", "hoodside", "HOOD SIDE", 2, false, hoodSidePanel(M)),
        piece("C", "hoodcentre", "HOOD CENTRE", 1, true, hoodCentrePanel(M)),
        piece("D", "clasp", "CLASP TAB", 2, false, band(9, 3.6)),
      ];
  }
}
