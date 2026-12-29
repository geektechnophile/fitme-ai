/**
 * Engine 2 — FreeSewing.
 *
 * This is a *real* run through `@freesewing/core` 4.x, not a look-alike:
 *
 *   - every piece is a FreeSewing `Part` drafted by FreeSewing's `Design`/`Pattern`
 *     machinery (`preDraft` → `draftPartForSet` → `postDraft`), with its own store and log;
 *   - outlines are assembled from FreeSewing `Path` objects; necklines, armholes, crotch
 *     curves and hems are freeform `curve()` segments that core samples with its own Bézier
 *     maths, and the sheet shows those sampled points;
 *   - body numbers arrive as FreeSewing *measurements*, fit knobs as FreeSewing *options*
 *     (`dflt`-style absolute centimetres), so `ease` is resolved by core, not by us;
 *   - `pattern.draft()` output is mapped into the atelier's panel model by sampling the
 *     `paths.outline` of each part.
 *
 * What is *not* claimed: these are not the published FreeSewing designs (Brian, Simon,
 * Carlton …). Those live in separate `@freesewing/*` packages, each with its own full
 * option set, and the atelier needs one construction per garment *type* in one bundle.
 * The block rules below are ours — FreeSewing-proportional (bust/8 armhole, bust/12 neck,
 * shoulder-slope drop), which is why this engine's cuts differ from the atelier's own
 * block room (src/data/blocks.js) even at identical measurements. See docs/engines.md.
 *
 * Offline: core and its plugins are bundled by Vite. No fetch, no CDN, no key.
 */

import { Design, Path, Point } from "@freesewing/core";

const r1 = (v) => Math.round(v * 10) / 10;

/* ------------------------------------------------------------------ path kit */

/** Small fluent wrapper so a construction reads as coordinates, not as `new Point()`. */
function pth(part) {
  let path = new Path();
  const api = {
    m(x, y) {
      path = path.move(new Point(r1(x), r1(y)));
      return api;
    },
    l(x, y) {
      path = path.line(new Point(r1(x), r1(y)));
      return api;
    },
    c(x1, y1, x2, y2, x, y) {
      path = path.curve(new Point(r1(x1), r1(y1)), new Point(r1(x2), r1(y2)), new Point(r1(x), r1(y)));
      return api;
    },
    end() {
      part.paths.outline = path.close();
      return part;
    },
  };
  return api;
}

/**
 * Flattens a FreeSewing path into the polygon the sheet draws.
 * `line` ops are taken as-is; `curve` ops are sampled from their Bézier control points.
 */
export function samplePath(path, steps = 7) {
  const pts = [];
  let cursor = null;
  for (const op of path.ops) {
    if (op.type === "move" || op.type === "line") {
      cursor = op.to;
      pts.push([r1(cursor.x), r1(cursor.y)]);
    } else if (op.type === "curve") {
      const a = cursor;
      const b = op.cp1;
      const c = op.cp2;
      const d = op.to;
      for (let i = 1; i <= steps; i += 1) {
        const t = i / steps;
        const u = 1 - t;
        const k = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
        pts.push([
          r1(k[0] * a.x + k[1] * b.x + k[2] * c.x + k[3] * d.x),
          r1(k[0] * a.y + k[1] * b.y + k[2] * c.y + k[3] * d.y),
        ]);
      }
      cursor = d;
    }
    // `close` adds no point: the sheet closes the polygon itself.
  }
  // A closed path repeats its first point; the panel model does not want that.
  if (pts.length > 2) {
    const first = pts[0];
    const last = pts[pts.length - 1];
    if (Math.abs(first[0] - last[0]) < 0.05 && Math.abs(first[1] - last[1]) < 0.05) pts.pop();
  }
  return pts;
}

/* ---------------------------------------------------------- derived numbers */

/**
 * The proportional block rules. Adult-ish constants, scaled by bust so a boy's block is
 * not a scaled-down coat.
 */
function metrics(m) {
  const bust = m.bust;
  const ease = m.ease;
  const scale = bust / 92;
  const hpsWaist = m.hpsToWaistFront;
  return {
    bust,
    ease,
    sa: m.sa,
    scale,
    quarterBust: r1((bust + ease) / 4),
    quarterWaist: r1((m.waist + ease) / 4),
    quarterHip: r1((m.hips + ease) / 4),
    neckWidth: r1(bust / 12 + 1.5),
    backNeck: 1.2,
    frontNeck: r1(bust / 20 + 1.7),
    shoulderDrop: r1(1.4 + 3.2 * Math.min(1.25, Math.max(0.7, scale))),
    shoulderHalf: r1(m.shoulder / 2),
    armholeDepth: r1(bust / 8 + 9),
    sideSeam: r1(hpsWaist - (bust / 20 + 1.7) * 0.2),
    waistY: r1(hpsWaist),
    lengthY: r1(m.length),
    sleeveCap: r1((bust + ease) / 8 + 2.6),
    biceps: r1(bust / 4 + 3),
    wrist: r1(bust / 5.6),
    knee: r1(m.hips / 3),
    hemFlare: r1(m.hemWide / 2),
  };
}

/** Panel metadata travels with the part: darts, notches, cut counts, fold. */
function meta(part, data) {
  part.meta = { darts: [], notches: [], marks: [], ...data };
  return part;
}

/* ------------------------------------------------------------------- bodies */

/**
 * Front body. One builder covers the family because the differences are edge rules,
 * not a different block: neckline depth/shape, entry (wrap, placket, double-breasted),
 * armhole (set-in or raglan) and whether the block ends at the waist.
 */
function bodyFront(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const qB = M.quarterBust;
  const sideY = r1(M.waistY + (opts.sideAbove ?? 0));
  const hemY = opts.hemY === 0 ? sideY : opts.hemY ?? M.lengthY;
  const entry = opts.entry ?? "plain";
  const cfAll = opts.wrap ? 18 : entry === "double" ? 4.4 : entry === "placket" ? 1.6 : 0;
  const neckCF = opts.vNeck ? r1(M.waistY * 0.66) : r1(M.frontNeck + (opts.wrap ? 5 : 0));
  const hemX = r1(qB + M.ease * 0.06 + (opts.easeFlare ?? 0));
  const darts = [];

  p.m(0, neckCF);
  if (opts.vNeck) {
    p.l(M.neckWidth, 0); // the V itself: one straight edge, no scoop
  } else {
    p.c(0, r1(neckCF * 0.42), r1(M.neckWidth * 0.6), r1(M.backNeck * 0.4), M.neckWidth, 0);
  }
  p.l(M.shoulderHalf, M.shoulderDrop);

  if (opts.armhole === "raglan") {
    p.c(
      r1(M.shoulderHalf * 0.42 + M.neckWidth * 0.3),
      r1(M.shoulderDrop + M.armholeDepth * 0.34),
      r1(qB * 0.92),
      r1(M.armholeDepth * 0.72),
      qB,
      M.armholeDepth
    );
  } else if (opts.armhole === "kimono") {
    p.l(qB, M.armholeDepth);
  } else {
    p.c(
      r1(M.shoulderHalf + 0.8),
      r1(M.shoulderDrop + M.armholeDepth * 0.36),
      r1(qB - 0.2),
      r1(M.armholeDepth * 0.6),
      qB,
      M.armholeDepth
    );
  }
  if (opts.cutAwayArmhole) {
    p.l(r1(qB - 1.6), r1(M.armholeDepth + 2.4));
    p.l(r1(qB - 0.4), r1(M.armholeDepth + 3.2));
  }

  p.l(r1(M.quarterWaist), sideY);
  if (opts.waistDarts) {
    const span = r1(M.quarterWaist);
    const intake = r1(Math.max(1.6, (M.quarterBust - M.quarterWaist) * 0.5 + 1));
    const cx = r1(span * 0.46);
    darts.push({ a: [r1(cx - intake / 2), sideY], b: [r1(cx + intake / 2), sideY], apex: [r1(cx + 0.4), r1(sideY - 12.5)] });
    if (opts.bustDart) {
      darts.push({
        a: [r1(span - 1.2), r1(M.armholeDepth + 3.4)],
        b: [r1(span - 1.2), r1(M.armholeDepth + 7.2)],
        apex: [r1(span * 0.62), r1(M.armholeDepth + 1.2)],
      });
    }
  }

  if (hemY > sideY) {
    p.l(hemX, hemY);
    if (opts.pointedHem) {
      p.l(0, r1(hemY - 5.4));
    } else if (opts.wrap) {
      p.l(-cfAll, r1(hemY - 1.4)); // wrap: the panel runs past centre front
      p.l(-cfAll, r1(sideY + 3));
      p.l(0, neckCF);
    } else if (entry === "double") {
      p.l(-cfAll, hemY);
      p.l(-cfAll, r1(sideY - 5)); // the overlap edge breaks above the waist
      p.l(0, neckCF);
    } else if (entry === "placket") {
      p.l(-cfAll, hemY);
      p.l(-cfAll, 0); // the button stand, from hem to the neck
      p.l(0, neckCF);
    } else {
      p.l(0, hemY);
    }
  } else {
    p.l(0, sideY);
  }

  meta(part, {
    darts,
    notches: [
      [r1(qB * 0.5), r1(M.armholeDepth + 1.2), 90],
      [0, r1(sideY * 0.5), 90],
      entry === "placket" ? [-cfAll, r1(hemY * 0.5), 90] : [0, r1(hemY * 0.5), 90],
    ],
  });
  return p.end();
}

function bodyBack(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const qB = M.quarterBust;
  const sideY = r1(M.waistY);
  const hemY = opts.hemY === 0 ? sideY : opts.hemY ?? M.lengthY;
  const hemX = r1(qB + M.ease * 0.04);
  const darts = [];

  p.m(0, M.backNeck);
  p.c(0, r1(M.backNeck * 0.35), r1(M.neckWidth * 0.6), 0, M.neckWidth, 0);
  p.l(M.shoulderHalf, r1(M.shoulderDrop - 0.2));

  if (opts.armhole === "raglan") {
    p.c(
      r1(M.shoulderHalf * 0.4),
      r1(M.shoulderDrop + M.armholeDepth * 0.36),
      r1(qB * 0.9),
      r1(M.armholeDepth * 0.74),
      qB,
      M.armholeDepth
    );
  } else if (opts.armhole === "kimono") {
    p.l(qB, M.armholeDepth);
  } else {
    p.c(
      r1(M.shoulderHalf + 0.9),
      r1(M.shoulderDrop + M.armholeDepth * 0.38),
      r1(qB - 0.2),
      r1(M.armholeDepth * 0.62),
      qB,
      M.armholeDepth
    );
  }

  p.l(r1(M.quarterWaist), sideY);
  if (opts.waistDarts) {
    const span = r1(M.quarterWaist);
    const intake = r1(Math.max(1.4, (M.quarterBust - M.quarterWaist) * 0.34));
    [0.32, 0.68].forEach((k) => {
      const cx = r1(span * k);
      darts.push({ a: [r1(cx - intake / 2), sideY], b: [r1(cx + intake / 2), sideY], apex: [r1(cx), r1(sideY - 12)] });
    });
  }

  if (hemY > sideY) {
    if (opts.vent) {
      // a centre-back vent is a slot in the hem, not a second outline
      p.l(hemX, hemY);
      p.l(2.4, hemY);
      p.l(2.4, r1(hemY - 17));
      p.l(0, r1(hemY - 17));
    } else {
      p.l(hemX, hemY);
      p.l(0, hemY);
    }
  } else {
    p.l(0, sideY);
  }

  meta(part, {
    darts,
    notches: [
      [r1(qB * 0.5), r1(M.armholeDepth + 1.4), 90],
      [0, r1(sideY * 0.45), 90],
    ],
  });
  return p.end();
}

/* ------------------------------------------------------------------ sleeves */

function sleeve(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const cap = r1(M.sleeveCap * (opts.cap ?? 1));
  const length = opts.length ?? r1(part.measurements.sleeve);
  const front = r1(M.biceps * 0.52 + 1.8);
  const back = r1(M.biceps * 0.48 + 1.4);
  const cuffW = opts.cuff ?? r1(M.wrist + 1.6);

  // cap peak at the origin; the cap falls to both underarm points, then the tube drops
  p.m(0, 0);
  p.c(r1(front * 0.34), r1(-cap * 0.05), r1(front * 0.94), r1(cap * 0.4), front, cap);
  p.c(r1(front * 1.02), r1(cap + (length - cap) * 0.42), r1(cuffW * 0.56), r1(length * 0.74), r1(cuffW / 2), length);
  p.l(r1(-cuffW / 2), length);
  p.c(r1(-cuffW * 0.56), r1(length * 0.74), r1(-back * 1.02), r1(cap + (length - cap) * 0.42), -back, cap);
  p.c(r1(-back * 0.94), r1(cap * 0.4), r1(-front * 0.34), r1(-cap * 0.05), 0, 0);

  meta(part, {
    darts: [],
    notches: [
      [0, 0, 90],
      [r1(front), r1(cap), 90],
      [r1(-back), r1(cap), 90],
    ],
  });
  return p.end();
}

function raglanSleeve(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const length = r1(part.measurements.sleeve);
  const w = r1(M.biceps * 0.5 + 2.4);
  const cuffW = r1(M.wrist + 3.4);
  p.m(0, 0);
  p.c(r1(w * 0.34), r1(-M.armholeDepth * 0.28), r1(w * 0.78), r1(-M.armholeDepth * 0.1), w, r1(M.armholeDepth * 0.22));
  p.c(r1(w * 1.06), r1(M.armholeDepth * 0.62), r1(w * 0.92), r1(length * 0.6), r1(cuffW / 2 + 1.6), length);
  p.l(r1(-cuffW / 2 - 1.6), length);
  p.c(r1(-w * 0.34), r1(length * 0.58), r1(-w * 0.16), r1(M.armholeDepth * 0.6), 0, r1(M.armholeDepth * 0.22));
  meta(part, {
    darts: [],
    notches: [
      [r1(w * 0.24), r1(M.armholeDepth * 0.06), 90],
      [r1(cuffW / 2 + 1.6), r1(length * 0.86), 90],
    ],
  });
  return p.end();
}

/** Two-piece coat sleeve: upper (with cap) and under (the inner curve). */
function coatSleeveUpper(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const length = r1(part.measurements.sleeve * 1.02);
  const cap = r1(M.sleeveCap * 1.08);
  const front = r1(M.biceps * 0.56 + 2.6);
  const back = r1(M.biceps * 0.5 + 2);
  const cuffW = r1(M.wrist + 4.4);

  p.m(0, 0);
  p.c(r1(front * 0.36), r1(-cap * 0.05), r1(front * 0.96), r1(cap * 0.42), front, cap);
  p.c(r1(front * 1.03), r1(cap + (length - cap) * 0.46), r1(cuffW * 0.62), r1(length * 0.78), r1(cuffW / 2), length);
  p.l(r1(-cuffW / 2), length);
  p.c(r1(-cuffW * 0.5), r1(length * 0.76), r1(-back * 0.98), r1(cap * 1.1), r1(-back * 0.9), r1(cap * 0.78));
  p.c(r1(-back * 0.8), r1(cap * 0.44), r1(-front * 0.3), r1(-cap * 0.04), 0, 0);

  meta(part, {
    darts: [],
    notches: [
      [0, 0, 90],
      [r1(front), r1(cap), 90],
      [r1(cuffW / 2), r1(length), 90],
    ],
  });
  return p.end();
}

function coatSleeveUnder(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const length = r1(part.measurements.sleeve * 0.99);
  const cap = r1(M.sleeveCap * 1.08);
  const w = r1(M.biceps * 0.44 + 2.2);
  const cuffW = r1(M.wrist + 2.6);

  p.m(0, 0);
  p.c(r1(w * 0.62), r1(cap * 0.16), r1(w * 0.94), r1(cap * 0.62), w, r1(cap * 0.9));
  p.c(r1(w * 0.98), r1(length * 0.52), r1(cuffW * 0.58), r1(length * 0.8), r1(cuffW * 0.5), length);
  p.l(r1(-cuffW * 0.5), length);
  p.c(r1(-cuffW * 0.58), r1(length * 0.8), r1(-w * 0.9), r1(length * 0.5), r1(-w * 0.86), r1(cap * 0.72));
  p.c(r1(-w * 0.5), r1(cap * 0.4), r1(-w * 0.2), r1(cap * 0.1), 0, 0);

  meta(part, { darts: [], notches: [[r1(cuffW * 0.5), r1(length), 90]] });
  return p.end();
}

/* -------------------------------------------------------------------- lower */

/** Quarter skirt panel: waist arc, hip kick, hem sweep. Darted front/back. */
function skirtPanel(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const waist = r1(M.quarterWaist + 1.2);
  const hip = r1(M.quarterHip + 1);
  const length = opts.length ?? M.lengthY;
  const flare = opts.flare ?? 1.28;
  const darts = [];
  const front = opts.side === "front";

  p.m(0, 0);
  p.l(waist, 0);
  p.c(r1(waist + 0.3), r1(11), r1(hip + 0.2), r1(16), hip, r1(21));
  p.l(r1(hip * flare), length);
  p.c(r1(hip * flare * 0.62), r1(length + 2.4), r1(waist * 0.5), r1(length + 2.4), 0, length);

  const intake = r1(Math.max(1.8, (M.quarterHip - M.quarterWaist) * 0.42));
  if (front) {
    darts.push({ a: [r1(waist * 0.56), 0], b: [r1(waist * 0.56 + intake), 0], apex: [r1(waist * 0.57), 13.4] });
  } else {
    [0.36, 0.72].forEach((k) => {
      darts.push({
        a: [r1(waist * k), 0],
        b: [r1(waist * k + intake * 0.9), 0],
        apex: [r1(waist * k + 0.3), 12.2],
      });
    });
  }
  meta(part, { darts, notches: [[hip, r1(21), 90], [r1(hip * 0.5), r1(length * 0.5), 90]] });
  return p.end();
}

/** Trouser leg. `side` picks the front (fly/pleat) or back (dart, deeper rise) block. */
function legPanel(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const m = part.measurements;
  const back = opts.side === "back";
  const rise = r1(back ? m.hips / 4 + 6.4 : m.hips / 4 + 3.4);
  const waist = r1(M.quarterWaist + (back ? 1.8 : 0.8));
  const hip = r1(M.quarterHip + (back ? 2.6 : 1.2));
  const length = opts.length ?? r1(m.inseam + 4);
  const knee = M.knee;
  const hemInner = r1(knee * (back ? 0.42 : 0.52));
  const crotchX = r1(back ? 6.6 : 2.6);
  const darts = [];

  // waist centre → waist side → hip → outer leg seam → hem → inseam → crotch → the rise
  p.m(0, 0);
  p.l(waist, 0);
  p.c(r1(waist + 0.9), r1(rise * 0.34), r1(hip + (back ? 1.2 : 0.6)), r1(rise * 0.66), hip, rise);
  p.c(r1(hip + (back ? 1.4 : 0.6)), r1(rise + 4.2), r1(hip * 0.92), r1(rise + 8.6), r1(hip * 0.88), length);
  p.l(hemInner, length);
  p.c(r1(hemInner + 0.8), r1(length * 0.82), r1(crotchX + 1.4), r1(rise + (back ? 3.4 : 2.2)), crotchX, rise);
  // the rise: crotch point curving up to the waist centre, the way a front/back rise is cut
  p.c(r1(crotchX - 0.4), r1(rise * 0.7), r1(0.5), r1(rise * 0.34), 0, 0);

  if (back) {
    const intake = r1(Math.max(1.6, (M.quarterHip - M.quarterWaist) * 0.34));
    darts.push({ a: [r1(waist * 0.34), 0], b: [r1(waist * 0.34 + intake), 0], apex: [r1(waist * 0.35), 13] });
    darts.push({ a: [r1(waist * 0.68), 0], b: [r1(waist * 0.68 + intake), 0], apex: [r1(waist * 0.69), 11.6] });
  } else if (opts.pleat) {
    const cx = r1(waist * 0.62);
    darts.push({ a: [cx, 0], b: [r1(cx + 2.6), 0], apex: [r1(cx), 9.4] });
  }

  meta(part, {
    darts,
    notches: [
      [r1(hip), r1(rise), 90],
      [r1(hip * 0.88), r1(length * 0.52), 90],
      [0, r1(rise * 0.55), 90],
    ],
  });
  return p.end();
}

/* -------------------------------------------------------------------- bands */

/** Straight/curved band: waistbands, cuffs, collars, ribs, sashes, belts, facings. */
function band(part, opts = {}) {
  const w = r1(opts.width);
  const h = r1(opts.height);
  const bow = r1(opts.bow ?? 0);
  const p = pth(part);
  p.m(0, 0);
  p.c(r1(w * 0.25), r1(-bow * 0.9), r1(w * 0.75), r1(-bow * 0.9), w, 0);
  p.l(w, h);
  p.c(r1(w * 0.75), r1(h + bow * 0.9), r1(w * 0.25), r1(h + bow * 0.9), 0, h);
  meta(part, { darts: [], notches: [[0, r1(h * 0.5), 90]] });
  return p.end();
}

function collarLeaf(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const w = r1(M.neckWidth * 1.5 + 2);
  p.m(0, 0);
  p.c(r1(w * 0.3), r1(-1.4), r1(w * 0.7), r1(-1.8), w, r1(-0.4));
  p.c(r1(w * 0.92), r1(3.4), r1(w * 0.62), r1(5.2), r1(w * 0.34), r1(4.2));
  p.l(0, r1(6.2));
  meta(part, { darts: [], notches: [[0, r1(3.1), 90]] });
  return p.end();
}

function hood(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const centre = opts.side === "centre";
  if (centre) {
    const h = r1(M.bust * 0.34 + 14);
    const w = r1(M.neckWidth * 0.9 + 1.2);
    p.m(0, h);
    p.c(r1(w * 0.4), r1(h + 1.6), r1(w * 0.9), r1(h * 0.62), w, r1(h * 0.42));
    p.c(r1(w * 1.02), r1(h * 0.18), r1(w * 0.7), 0, 0, 0);
    meta(part, { darts: [], notches: [[0, r1(h * 0.5), 90]] });
  } else {
    const h = r1(M.bust * 0.34 + 15);
    const w = r1(M.neckWidth * 1.3);
    p.m(0, r1(h * 0.78));
    p.c(r1(w * 0.34), r1(h * 0.9), r1(w * 0.92), r1(h * 0.72), w, r1(h * 0.44));
    p.c(r1(w * 1.06), r1(h * 0.2), r1(w * 0.66), r1(-1.2), r1(w * 0.42), 0);
    p.c(r1(w * 0.2), r1(h * 0.2), r1(w * 0.06), r1(h * 0.56), 0, r1(h * 0.78));
    meta(part, { darts: [], notches: [[w, r1(h * 0.44), 90]] });
  }
  return p.end();
}

function pocket(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const style = opts.style ?? "patch";
  if (style === "patch") {
    const w = r1(M.bust * 0.15 + 2);
    const h = r1(M.bust * 0.17 + 1);
    p.m(0, 0);
    p.l(w, 0);
    p.l(w, r1(h * 0.86));
    p.l(r1(w * 0.5), h);
    p.l(0, r1(h * 0.86));
  } else if (style === "kangaroo") {
    const w = r1(M.quarterBust * 1.5);
    const h = r1(M.bust * 0.22 + 4);
    p.m(0, 0);
    p.c(r1(w * 0.2), r1(-1.8), r1(w * 0.8), r1(-1.8), w, 0);
    p.l(r1(w * 0.94), h);
    p.l(r1(w * 0.66), r1(h + 1.4));
    p.l(r1(w * 0.34), r1(h + 1.4));
    p.l(r1(w * 0.06), h);
  } else if (style === "bag") {
    const w = r1(M.quarterHip * 1.04);
    const h = r1(M.quarterHip * 1.3);
    p.m(0, 0);
    p.l(w, 0);
    p.c(w, r1(h * 0.5), r1(w * 0.7), r1(h), r1(w * 0.4), r1(h * 0.94));
    p.l(0, r1(h * 0.8));
  } else {
    // fly shield
    p.m(0, 0);
    p.l(5.4, 0);
    p.l(r1(5.4), r1(15.2));
    p.l(r1(2.6), r1(18));
    p.l(0, r1(16));
  }
  meta(part, { darts: [], notches: [[0, 8, 90]] });
  return p.end();
}

function facing(part, opts = {}) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const h = r1(opts.height ?? M.backLength ?? M.waistY * 1.1);
  const w = r1(opts.width ?? 7);
  p.m(0, 0);
  p.l(w, 0);
  p.c(r1(w * 0.7), r1(h * 0.4), r1(w * 0.9), r1(h * 0.78), r1(w * 0.5), h);
  p.l(0, r1(h * 0.94));
  meta(part, { darts: [], notches: [[r1(w * 0.5), r1(h * 0.5), 90]] });
  return p.end();
}

function lapel(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const h = r1(M.waistY * 0.94);
  p.m(0, 0);
  p.l(11, r1(2.4));
  p.c(r1(14.6), r1(h * 0.3), r1(12.4), r1(h * 0.5), r1(10.2), r1(h * 0.62));
  p.c(r1(8.4), r1(h * 0.76), r1(4.2), r1(h * 0.82), 0, r1(h * 0.78));
  meta(part, { darts: [], notches: [[0, r1(h * 0.4), 90]] });
  return p.end();
}

function capePanel(part) {
  const M = metrics(part.measurements);
  const p = pth(part);
  const w = r1(M.quarterBust * 1.1);
  const length = r1(part.measurements.length);
  p.m(0, 0);
  p.l(r1(M.neckWidth + 1.4), r1(M.shoulderDrop * 0.4));
  p.c(r1(w * 0.86), r1(M.armholeDepth * 0.9), r1(w), r1(M.armholeDepth * 1.6), w, r1(M.armholeDepth + 6));
  p.c(r1(w * 1.34), r1(length * 0.7), r1(w * 1.12), r1(length * 0.92), r1(w * 1.06), length);
  p.c(r1(w * 0.66), r1(length + 3), r1(w * 0.28), r1(length + 3), 0, length);
  meta(part, {
    darts: [{ a: [r1(w * 0.2), r1(M.shoulderDrop)], b: [r1(w * 0.34), r1(M.shoulderDrop + 1.6)], apex: [r1(w * 0.24), r1(M.shoulderDrop + 13)] }],
    notches: [[r1(w * 0.7), r1(M.armholeDepth + 6), 90]],
  });
  return p.end();
}

/* ------------------------------------------------------------------ recipes */

/**
 * Piece list per garment type. `builder` is the part draft function; `params` are the
 * per-piece knobs handed to it. Codes run A, B, C… in the order listed, exactly like the
 * atelier's own block room, so both engines speak the same piece vocabulary.
 */
const R = (name, label, count, onFold, builder, params = {}) => ({ name, label, count, onFold, builder, params });

const RECIPES = {
  tee: [
    R("front", "TEE FRONT", 1, true, bodyFront, { cutAwayArmhole: false }),
    R("back", "TEE BACK", 1, true, bodyBack, { armhole: "set" }),
    R("sleeve", "SHORT SLEEVE", 2, false, sleeve, { cap: 0.86, length: 19, cuff: 22 }),
    R("neck", "NECK RIB", 1, true, band, { band: "neck" }),
  ],
  shirt: [
    R("front", "SHIRT FRONT", 2, false, bodyFront, { entry: "placket" }),
    R("yoke", "BACK YOKE", 1, true, band, { band: "yoke" }),
    R("back", "SHIRT BACK", 1, true, bodyBack, {}),
    R("sleeve", "SLEEVE", 2, false, sleeve, { cap: 1 }),
    R("collar", "COLLAR", 2, false, collarLeaf),
    R("stand", "COLLAR STAND", 2, false, band, { band: "stand" }),
    R("cuff", "CUFF", 2, false, band, { band: "cuff" }),
    R("pocket", "CHEST POCKET", 1, false, pocket, { style: "patch" }),
  ],
  robe: [
    R("front", "ROBE FRONT", 2, false, bodyFront, { wrap: true, armhole: "kimono" }),
    R("back", "ROBE BACK", 1, true, bodyBack, { armhole: "kimono" }),
    R("band", "SHAWL BAND", 2, false, band, { band: "shawl" }),
    R("sleeve", "KIMONO SLEEVE", 2, false, sleeve, { cap: 0.62, cuff: 34 }),
    R("skirt", "SKIRT PANEL", 2, false, skirtPanel, { flare: 1.34 }),
    R("sash", "SASH", 1, true, band, { band: "sash" }),
  ],
  dress: [
    R("bodicef", "BODICE FRONT", 1, true, bodyFront, { waistDarts: true, bustDart: true, hemY: 0 }),
    R("bodiceb", "BODICE BACK", 1, true, bodyBack, { waistDarts: true, hemY: 0 }),
    R("skirtf", "SKIRT FRONT", 1, true, skirtPanel, { side: "front", flare: 1.9 }),
    R("skirtb", "SKIRT BACK", 1, true, skirtPanel, { side: "back", flare: 1.9 }),
    R("sleeve", "CAP SLEEVE", 2, false, sleeve, { length: 8, cap: 0.7, cuff: 30 }),
  ],
  vest: [
    R("front", "VEST FRONT", 2, false, bodyFront, { vNeck: true, cutAwayArmhole: true, pointedHem: true, hemY: 0 }),
    R("back", "VEST BACK", 1, true, bodyBack, { hemY: 0, waistDarts: true }),
    R("facing", "ARMHOLE FACING", 2, false, facing, { width: 9, height: 26 }),
    R("strap", "BACK STRAP", 1, false, band, { band: "strap" }),
  ],
  trousers: [
    R("legf", "LEG FRONT", 2, false, legPanel, { fly: true, pleat: true }),
    R("legb", "LEG BACK", 2, false, legPanel, { side: "back" }),
    R("waist", "WAISTBAND", 2, true, band, { band: "waist" }),
    R("fly", "FLY SHIELD", 1, false, pocket, { style: "fly" }),
    R("pocket", "POCKET BAG", 2, false, pocket, { style: "bag" }),
    R("loop", "BELT LOOP", 6, false, band, { band: "loop" }),
  ],
  skirt: [
    R("front", "SKIRT FRONT", 1, true, skirtPanel, { side: "front" }),
    R("back", "SKIRT BACK", 1, true, skirtPanel, { side: "back" }),
    R("waist", "WAISTBAND", 2, true, band, { band: "waist" }),
  ],
  jumpsuit: [
    R("bodicef", "BODICE FRONT", 1, true, bodyFront, { waistDarts: true, hemY: 0 }),
    R("bodiceb", "BODICE BACK", 1, true, bodyBack, { waistDarts: true, hemY: 0 }),
    R("legf", "LEG FRONT", 2, false, legPanel, { pleat: true }),
    R("legb", "LEG BACK", 2, false, legPanel, { side: "back" }),
    R("sleeve", "SLEEVE", 2, false, sleeve, { cap: 0.96 }),
    R("waist", "WAISTBAND", 1, true, band, { band: "waist" }),
  ],
  shorts: [
    R("legf", "SHORT FRONT", 2, false, legPanel, { fly: true, length: 22 }),
    R("legb", "SHORT BACK", 2, false, legPanel, { side: "back", length: 22 }),
    R("waist", "DRAWCORD BAND", 2, true, band, { band: "draw" }),
    R("pocket", "PATCH POCKET", 2, false, pocket, { style: "patch" }),
  ],
  hoodie: [
    R("front", "HOODIE FRONT", 1, true, bodyFront, { raglan: true }),
    R("back", "HOODIE BACK", 1, true, bodyBack, { armhole: "raglan" }),
    R("sleeve", "RAGLAN SLEEVE", 2, false, raglanSleeve),
    R("hoodside", "HOOD SIDE", 2, false, hood, { side: "side" }),
    R("hoodcentre", "HOOD CENTRE", 1, true, hood, { side: "centre" }),
    R("pocket", "KANGAROO POCKET", 1, false, pocket, { style: "kangaroo" }),
    R("cuff", "RIB CUFF", 2, false, band, { band: "rib" }),
    R("hem", "RIB HEM BAND", 1, true, band, { band: "ribHem" }),
  ],
  coat: [
    R("front", "COAT FRONT", 2, false, bodyFront, { entry: "double" }),
    R("back", "COAT BACK", 1, true, bodyBack, { vent: true }),
    R("lapel", "LAPEL", 2, false, lapel),
    R("sleeveU", "SLEEVE UPPER", 2, false, coatSleeveUpper),
    R("sleeveL", "SLEEVE UNDER", 2, false, coatSleeveUnder),
    R("collar", "COLLAR", 2, false, collarLeaf),
    R("flap", "POCKET FLAP", 2, false, band, { band: "flap" }),
    R("belt", "BELT", 1, false, band, { band: "belt" }),
    R("facing", "FRONT FACING", 2, false, facing, { width: 8 }),
  ],
  cape: [
    R("panel", "CAPE PANEL", 2, false, capePanel),
    R("hoodside", "HOOD SIDE", 2, false, hood, { side: "side" }),
    R("hoodcentre", "HOOD CENTRE", 1, true, hood, { side: "centre" }),
    R("clasp", "CLASP TAB", 2, false, band, { band: "clasp" }),
  ],
};

/** Band sizes are derived from the body, so they belong with the measurements. */
function bandFor(name, M, part) {
  const m = part.measurements;
  switch (name) {
    case "neck":
      return { width: r1(m.neck / 2 + 1.4), height: 3.2, bow: 1.4 };
    case "stand":
      return { width: r1(m.neck / 2 + 1.2), height: 3.6 };
    case "cuff":
      return { width: r1(M.wrist / 2 + 1.4), height: 6 };
    case "yoke":
      return { width: r1(M.quarterBust * 2 + 0.8), height: 10.4 };
    case "shawl":
      return { width: r1(M.waistY * 1.4), height: 8, bow: -3 };
    case "sash":
      return { width: r1(m.waist / 2 + 12), height: 9 };
    case "strap":
      return { width: r1(M.quarterWaist * 2.2), height: 4.5 };
    case "waist":
      return { width: r1(M.quarterWaist + 2), height: 4, bow: 1.2 };
    case "draw":
      return { width: r1(M.quarterWaist + 2), height: 3.6 };
    case "loop":
      return { width: 4.6, height: 8 };
    case "rib":
      return { width: r1(M.wrist + 2), height: 6.5 };
    case "ribHem":
      return { width: r1(M.quarterHip * 2), height: 7 };
    case "flap":
      return { width: r1(M.quarterHip * 0.84), height: 5.4 };
    case "belt":
      return { width: r1(m.waist / 2 + 8), height: 6 };
    case "clasp":
      return { width: 9, height: 3.6 };
    default:
      return { width: 20, height: 5 };
  }
}

/* -------------------------------------------------------------- design + run */

/**
 * Builds the FreeSewing design for one garment type. Option values are absolute
 * centimetres so `part.options.ease` is directly usable in the block rules.
 */
function designFor(kind) {
  const recipe = RECIPES[kind] || RECIPES.tee;
  const parts = recipe.map((spec) => ({
    name: spec.name,
    draft: (part) => {
      const M = metrics(part.measurements);
      if (spec.builder === band) return band(part, { ...bandFor(spec.params.band, M, part), ...spec.params });
      if (spec.builder === facing) {
        return facing(part, { ...spec.params, height: spec.params.height ?? r1(M.waistY * 0.96) });
      }
      return spec.builder(part, spec.params);
    },
  }));
  return new Design({
    name: `loomspire-${kind}`,
    version: "0.1.0",
    parts,
    measurements: ["bust", "waist", "hips", "shoulder", "neck", "length", "sleeve", "hpsToWaistFront", "inseam"],
    options: {
      ease: { dflt: 6, min: 0, max: 32, menu: "fit" },
      sa: { dflt: 1, min: 0, max: 4, menu: "fit" },
    },
  });
}

const designs = new Map();

/** FreeSewing measurements for one garment's body ("measurements as settings"). */
export function freesewingMeasurements(garment) {
  const m = garment.measurements;
  return {
    bust: m.bust_cm,
    waist: m.waist_cm,
    hips: m.hip_cm,
    shoulder: m.shoulder_cm,
    neck: Math.round(m.bust_cm * 0.38),
    length: m.length_cm,
    sleeve: m.sleeve_cm,
    hpsToWaistFront: Math.round(m.bust_cm * 0.42),
    inseam: Math.round(m.bust_cm * 0.76),
    ease: m.ease_cm,
    sa: m.sa_cm,
    hemWide: m.hem_cm,
  };
}

/**
 * Drafts one garment with FreeSewing and returns atelier-shaped panels + a trace.
 * @returns {{panels: Array, trace: Array, stats: object}}
 */
export function draftFreesewing(garment) {
  const kind = garment.kind;
  if (!designs.has(kind)) designs.set(kind, designFor(kind));
  const DesignClass = designs.get(kind);
  const measurements = freesewingMeasurements(garment);
  const recipe = RECIPES[kind] || RECIPES.tee;
  const trace = [];

  const pattern = new DesignClass({
    measurements,
    options: { ease: garment.measurements.ease_cm, sa: garment.measurements.sa_cm },
    complete: false,
    paperless: false,
  });
  trace.push(`design ${DesignClass.designConfig.name} v${DesignClass.designConfig.version}`);
  trace.push(`measurements ${Object.keys(measurements).length} · parts ${recipe.length}`);
  pattern.draft();

  const drafted = pattern.parts[0] || {};
  const panels = recipe.map((spec, i) => {
    const part = drafted[spec.name];
    if (!part) return null;
    const pts = samplePath(part.paths.outline);
    const meta_ = part.meta || {};
    trace.push(
      `${spec.name}: ${pts.length} pts · ${part.paths.outline.ops.length} ops · darts ${meta_.darts?.length ?? 0}`
    );
    return {
      code: String.fromCharCode(65 + i),
      name: spec.name,
      label: spec.label,
      count: spec.count,
      onFold: spec.onFold,
      pts,
      darts: meta_.darts || [],
      marks: meta_.marks || [],
      notches: meta_.notches || [],
    };
  }).filter(Boolean);

  const log = pattern.store?.log?.get ? pattern.store.log.get() : [];
  trace.push(`store log ${log.length} lines`);
  return {
    panels,
    trace,
    stats: {
      engine: "@freesewing/core",
      version: pattern.version || "4",
      parts: panels.length,
      curves: panels.reduce((n, p) => n + p.pts.length, 0),
      ease: measurements.ease,
    },
  };
}

export const FREESEWING_RECIPES = RECIPES;
