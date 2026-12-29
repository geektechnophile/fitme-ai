/**
 * GarmentCode's component programs, ported panel by panel.
 *
 * One function per published program, named after its source file so a reader can put this beside
 * the Python: `torsoHalf` is `tee.py`, `bodiceHalf` is `bodice.py`, `sleevePanels` is
 * `sleeves.py`, `fittedSkirtHalf` + `panelSkirtHalf` are `skirt_paneled.py`, `circleSkirtHalf` is
 * `circle_skirt.py`, `pantPanel` is `pants.py`, `waistbandPanel` is `bands.py`, `hoodPanel` is
 * `collars.py`. Each returns panels in GarmentCode's own coordinates — centimetres, y **up** —
 * and `garmentcode.js` turns that into the page's panel model.
 *
 * `NECKLINES` is the same idea for `collars.py`'s neckline functions: half a neckline, from the
 * centre front to the neck point, exactly as published.
 *
 * Upstream: https://github.com/maria-korosteleva/GarmentCode @ 3b3c23c (MIT, © Maria Korosteleva).
 */

const D2R = Math.PI / 180;
const r1 = (v) => Math.round(v * 10) / 10;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/* ------------------------------------------------------------------ geometry */

/** A straight edge sampled into `n` spans — a cutting line with points, not just two ends. */
const seg = (a, b, n = 2) => {
  const pts = [];
  for (let i = 0; i <= n; i += 1) {
    const t = i / n;
    pts.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
  }
  return pts;
};

/** Quadratic Bézier — GarmentCode's `CurveEdgeFactory.curve_from_tangents` in the small. */
const quad = (a, c, b, n = 12) => {
  const pts = [];
  for (let i = 0; i <= n; i += 1) {
    const t = i / n;
    const u = 1 - t;
    pts.push([u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]]);
  }
  return pts;
};

/** Circular arc about `c`, from `a0` to `a1` radians. */
const arc = (c, r, a0, a1, n = 26) => {
  const pts = [];
  for (let i = 0; i <= n; i += 1) {
    const t = a0 + ((a1 - a0) * i) / n;
    pts.push([c[0] + r * Math.cos(t), c[1] + r * Math.sin(t)]);
  }
  return pts;
};

/** Join edge point-lists into one outline, dropping the point where two edges meet. */
const join = (...edges) => {
  const pts = [];
  for (const edge of edges) {
    for (const p of edge) {
      const last = pts[pts.length - 1];
      if (!last || Math.hypot(last[0] - p[0], last[1] - p[1]) > 0.05) pts.push([p[0], p[1]]);
    }
  }
  const first = pts[0];
  const last = pts[pts.length - 1];
  if (pts.length > 2 && Math.hypot(first[0] - last[0], first[1] - last[1]) < 0.05) pts.pop();
  return pts;
};

/* ------------------------------------------------------------- the necklines */

/**
 * The collar shapes of `assets/garment_programs/collars.py`, as half-necklines.
 *
 * Every one of them runs from the centre front `(0, 0)` to the neck point `(width / 2, -depth)`,
 * which is exactly how the published functions are written.
 */
export const NECKLINES = Object.freeze({
  VNeckHalf: (depth, width) => seg([0, 0], [width / 2, -depth], 5),

  SquareNeckHalf: (depth, width) => join(seg([0, 0], [0, -depth], 3), seg([0, -depth], [width / 2, -depth], 3)),

  TrapezoidNeckHalf: (depth, width, angle = 90) => {
    const rad = angle * D2R;
    const bottomX = Math.abs(Math.sin(rad)) < 1e-3 ? width : (-depth * Math.cos(rad)) / Math.sin(rad);
    if (!(bottomX > 0) || bottomX > width / 2) return NECKLINES.VNeckHalf(depth, width);
    return join(seg([0, 0], [bottomX, -depth], 3), seg([bottomX, -depth], [width / 2, -depth], 3));
  },

  /** `CurveEdge(... [[0.4, 0.3], [0.8, -0.3]])` — the S curve, as a cubic. */
  CurvyNeckHalf: (depth, width, angle, flip = false) => {
    const s = flip ? -1 : 1;
    const p0 = [0, 0];
    const p3 = [width / 2, -depth];
    const c1 = [0.4 * (width / 2), s * 0.3 * depth];
    const c2 = [0.8 * (width / 2), s * -0.3 * depth];
    const pts = [];
    for (let i = 0; i <= 14; i += 1) {
      const t = i / 14;
      const u = 1 - t;
      pts.push([
        u * u * u * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t * t * t * p3[0],
        u * u * u * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t * t * t * p3[1],
      ]);
    }
    return pts;
  },

  /** A circular arc between the two ends; the sagitta is set by the published `angle`. */
  CircleArcNeckHalf: (depth, width, angle = 90) => {
    const chord = Math.hypot(width / 2, depth);
    const theta = clamp(angle, 20, 150) * D2R;
    const sagitta = (chord / 2) * Math.tan(theta / 4);
    const mid = [width / 4, -depth / 2];
    const nx = depth / chord;
    const ny = width / 2 / chord;
    const control = [mid[0] + nx * sagitta * 2, mid[1] + ny * sagitta * 2];
    return quad([0, 0], control, [width / 2, -depth], 14);
  },

  /** The circle through `(0,0)`, `(width,0)` and `(width/2,-depth)`, halved — `CircleNeckHalf`. */
  CircleNeckHalf: (depth, width) => {
    const d = Math.max(0.4, depth);
    const cy = (width * width) / 4 / (2 * d) - d / 2;
    const radius = Math.hypot(width / 2, cy);
    const c = [width / 2, cy];
    const a0 = Math.atan2(0 - cy, 0 - width / 2);
    const a1 = Math.atan2(-d - cy, 0);
    const sweep = (a1 - a0 + 2 * Math.PI) % (2 * Math.PI);
    return arc(c, radius, a0, a0 + sweep, 18);
  },

  Bezier2NeckHalf: (depth, width, angle, flip = false, x = 0.5, y = 0.3) =>
    quad([0, 0], [x * (width / 2), (flip ? 1 : -1) * y * depth], [width / 2, -depth], 14),
});

/** Pick a published neckline by name, with the published fallback to a circle. */
function neckline(shape, depth, width, angle) {
  const fn = NECKLINES[shape] || NECKLINES.CircleNeckHalf;
  return fn(Math.max(0.8, depth), Math.max(2, width), angle);
}

/**
 * Cut the neckline into the top corner of a torso piece.
 *
 * GarmentCode's collar components cut into the panel's `collar_corner` interface; the result on the
 * piece is the same either way. Local frame: the neck runs from the centre front `(0, yCF)` to the
 * neck point on the shoulder line, and the returned points are global `[x, y]` in panel space.
 */
function neckCut({ neckW, depth, shape, angle, yCF, yAt }) {
  const half = neckW / 2;
  const local = neckline(shape, depth, neckW, angle);
  return local.map(([lx, ly]) => [-lx, yAt(-half) + ly]);
}

/* ------------------------------------------------------------------- panels */

/**
 * `tee.py` — one half of a relaxed upper garment (`TorsoFrontHalfPanel` / `TorsoBackHalfPanel`).
 *
 * Width is the bust split by the back width (`front_frac = (bust - back_width) / 2 / bust`), the
 * hem flares by `design.flare`, and the shoulder edge rises by `tan(shoulder_incl) * width` — the
 * three numbers GarmentCode computes before it looks at a single edge.
 */
export function torsoHalf(body, design, side) {
  const front = side === "front";
  const d = design.shirt;
  const mWidth = d.width.v * body.bust;
  const flare = d.flare.v * mWidth;
  const bodyWidth = front ? (body.bust - body.back_width) / 2 : body.back_width / 2;
  const frac = bodyWidth / body.bust;
  const width = frac * mWidth;
  const bottom = frac * flare;

  const shTan = Math.tan(body._shoulder_incl * D2R);
  const shoulderIncl = shTan * width;
  let length = d.length.v * body.waist_line;
  if (front) {
    const fbDiff = (frac - (0.5 - frac)) * body.bust;
    length -= shTan * fbDiff;
  }
  length = clamp(length, 12, body._leg_length);

  /* the shoulder line: C (underarm) → N (neck) is one straight run, `yAt(x)` on it */
  const yAt = (x) => length + shoulderIncl * (1 + x / width);
  const underarm = [-width, length];
  const shoulderX = -Math.min(body.shoulder_w / 2, width * 0.92);
  const shoulder = [shoulderX, yAt(shoulderX)];

  const neckW = body.neck_w * 0.55; // the neck opening, not the neck girth
  const depth = (front ? design.collar.fc_depth.v : Math.max(0.12, design.collar.bc_depth.v)) * body.neck_w;
  const yCF = length + shoulderIncl;
  const neck = neckCut({
    neckW,
    depth,
    shape: front ? design.collar.f_collar.v : design.collar.b_collar.v,
    angle: front ? design.collar.fc_angle.v : design.collar.bc_angle.v,
    yCF,
    yAt,
  });

  const pts = join(
    seg([0, 0], [-bottom, 0], 2), // hem, centre front to side seam
    seg([-bottom, 0], underarm, 2), // side seam
    seg(underarm, shoulder, 2), // underarm to shoulder point
    seg(shoulder, neck[0], 2), // shoulder point to the neckline
    neck, // the neck opening itself
    seg(neck[neck.length - 1], [0, 0], 3) // centre front, down to the hem
  );

  return {
    panel: {
      name: side,
      label: front ? "BODICE FRONT" : "BODICE BACK",
      count: 2,
      onFold: false,
      pts,
      darts: [],
      marks: [],
      notches: [
        [-width * 0.98, length * 0.62, 90],
        [shoulderX * 0.98, shoulder[1] * 0.999, 12],
      ],
    },
    armhole: {
      chord: Math.hypot(shoulder[0] - underarm[0], shoulder[1] - underarm[1]),
      length: Math.hypot(shoulder[0] - underarm[0], shoulder[1] - underarm[1]) + body._armscye_depth * 0.55,
    },
  };
}

/**
 * `bodice.py` — one half of a fitted bodice (`BodiceFrontHalf` / `BodiceBackHalf`).
 *
 * The front carries a bust dart let into the side seam and a waist dart; the back carries two waist
 * darts and a curved centre-back waist. The reductions come straight from the published arithmetic:
 * `front_frac`, the `2/3` share of the waist difference, `0.75 * (width - bust_point)`.
 */
export function bodiceHalf(body, design, side) {
  const front = side === "front";
  const shTan = Math.tan(body._shoulder_incl * D2R);
  const bustPoint = body.bust_points / 2;
  const bustFromWaist = Math.max(6, body.waist_line - body._bust_line);

  let width;
  let waistHalf;
  let length;
  let shoulderIncl;
  if (front) {
    const frontFrac = (body.bust - body.back_width) / 2 / body.bust;
    width = frontFrac * body.bust;
    waistHalf = (body.waist - body.waist_back_width) / 2;
    shoulderIncl = shTan * width;
    const adjustment = shTan * (width - body.shoulder_w / 2);
    length = Math.max(16, body.waist_over_bust_line - adjustment);
  } else {
    width = body.back_width / 2;
    waistHalf = body.waist_back_width / 2;
    shoulderIncl = shTan * width;
    const backAdjustment = shTan * (width - body.shoulder_w / 2);
    length = Math.max(16, body.waist_line - backAdjustment);
  }

  const waistDiff = Math.max(0, width - waistHalf);
  const bottomDartWidth = front ? (waistDiff * 2) / 3 : waistDiff / 2;
  const sideDart = front
    ? { width: Math.max(1, (length - (body.waist_line - shTan * (0.5 - (body.bust - body.back_width) / 2 / body.bust) * body.bust)) || 1), depth: 0.75 * (width - bustPoint) }
    : null;

  const yAt = (x) => length + shoulderIncl * (1 + x / width);
  const underarm = [-width, length];
  const shoulderX = -Math.min(body.shoulder_w / 2, width * 0.92);
  const shoulder = [shoulderX, yAt(shoulderX)];
  const neckW = body.neck_w * 0.55;
  const depth =
    (front ? design.collar.fc_depth.v : Math.max(0.12, design.collar.bc_depth.v)) * body.neck_w * (front ? 1 : 0.7);
  const neck = neckCut({
    neckW,
    depth,
    shape: front ? design.collar.f_collar.v : design.collar.b_collar.v,
    angle: front ? design.collar.fc_angle.v : design.collar.bc_angle.v,
    yAt,
  });

  const darts = [];

  /* the bust dart: let into the side seam at the bust line (`side_d_depth`) */
  if (front && sideDart) {
    const w = clamp(sideDart.width, 1.5, 6);
    const centre = bustFromWaist;
    darts.push({
      apex: [-width + clamp(sideDart.depth, 2, width * 0.6), centre],
      a: [-width + 0.2, centre - w / 2],
      b: [-width + 0.2, centre + w / 2],
    });
  }

  /* the waist darts: from the hem edge up (`bottom_d_width`, `0.9 * bust_line` deep) */
  const waistDartCount = front ? 1 : 2;
  for (let i = 0; i < waistDartCount; i += 1) {
    const room = width - waistHalf;
    if (room < 1.5) break;
    const w = clamp(bottomDartWidth, 1.2, 5);
    const spread = front ? 0.45 : 0.3;
    const centre = -(bustPoint + spread * width * 0.5 + i * width * 0.42);
    darts.push({
      apex: [centre, Math.min(length * 0.55, 0.9 * bustFromWaist)],
      a: [centre + w / 2, 0],
      b: [centre - w / 2, 0],
    });
  }

  const hemX = -(waistHalf + (front ? bottomDartWidth : bottomDartWidth * 1.4));
  const pts = join(
    seg([0, 0], [hemX, 0], 3), // waist
    seg([hemX, 0], underarm, 2), // side seam
    seg(underarm, shoulder, 2),
    seg(shoulder, neck[0], 2),
    neck,
    seg(neck[neck.length - 1], [0, front ? 0 : shoulderIncl / 4], 4) // centre line
  );

  return {
    panel: {
      name: side,
      label: front ? "BODICE FRONT" : "BODICE BACK",
      count: 2,
      onFold: false,
      pts,
      darts,
      marks: [],
      notches: [
        [-width * 0.98, bustFromWaist, 90],
        [shoulderX * 0.98, shoulder[1] * 0.999, 12],
      ],
    },
    armhole: {
      chord: Math.hypot(shoulder[0] - underarm[0], shoulder[1] - underarm[1]),
      length: Math.hypot(shoulder[0] - underarm[0], shoulder[1] - underarm[1]) + body._armscye_depth * 0.55,
    },
  };
}

/**
 * `sleeves.py` — one sleeve (`SleevePanel`).
 *
 * The cap is as wide as the armhole it has to fit, as tall as `sleeve_angle` makes it, and the
 * sleeve runs `design.length * (arm_length - opening)`, as published. The cuff band is
 * `bands.py`'s `CuffBand`.
 */
export function sleevePanels(body, design, armhole) {
  if (design.sleeve.sleeveless.v) return [];

  const capChord = clamp(armhole.chord, 8, body.bust * 0.42);
  const angle = Math.max(design.sleeve.sleeve_angle.v, body._shoulder_incl) * D2R;
  /* a cap stands as tall as the sleeve angle asks: `tan(angle) / 2` on the armhole's chord is the
   * published relationship between `sleeve_angle` and how much the cap rises above the underarm */
  const capHeight = clamp(capChord * Math.tan(angle) * 0.72, capChord * 0.24, capChord * 0.62);
  const capHalf = capChord / 2;
  /* `end_width` is a fraction of the opening; a long sleeve also has to reach the wrist, so the
   * narrower of the two wins — that is what `max(end_width, wrist / 2)` does upstream */
  const opening = design.sleeve.end_width.v * capChord;
  const endWidth = Math.max(Math.min(opening, body.wrist * 1.15), body.wrist * 0.62);
  const length = Math.max(5, design.sleeve.length.v * (body.arm_length - capChord));

  const underarmL = [-capHalf, length];
  const underarmR = [capHalf, length];
  const apex = [0, length + capHeight];

  const pts = join(
    quad(underarmL, [-capHalf * 0.62, length + capHeight * 0.86], apex, 12), // cap, back side
    quad(apex, [capHalf * 0.62, length + capHeight * 0.86], underarmR, 12), // cap, front side
    seg(underarmR, [endWidth / 2, 0], 3), // side seam
    seg([endWidth / 2, 0], [-endWidth / 2, 0], 2), // hem
    seg([-endWidth / 2, 0], underarmL, 3)
  );

  const panels = [
    {
      name: "sleeve",
      label: "SLEEVE",
      count: 2,
      onFold: false,
      pts,
      darts: [],
      marks: [],
      notches: [
        [0, length + capHeight - 0.6, 0],
        [0, 0, 0],
      ],
    },
  ];

  if (design.sleeve.cuff.type.v) {
    const cuffLen = Math.max(2, design.sleeve.cuff.cuff_len.v * body.arm_length);
    panels.push({
      name: "cuff",
      label: "SLEEVE CUFF",
      count: 2,
      onFold: false,
      pts: join(
        seg([-endWidth / 2, 0], [-endWidth / 2, cuffLen], 2),
        seg([-endWidth / 2, cuffLen], [endWidth / 2, cuffLen], 3),
        seg([endWidth / 2, cuffLen], [endWidth / 2, 0], 2),
        seg([endWidth / 2, 0], [-endWidth / 2, 0], 3)
      ),
      darts: [],
      marks: [],
      notches: [[0, cuffLen, 0]],
    });
  }

  return panels;
}

/**
 * `skirt_paneled.py` — a fitted skirt half (`FittedSkirtPanel`), used by the pencil skirt.
 *
 * Waist → hip → hem with the hip inclination taking `hw_shift` out of the side, a flare carried on
 * the hem only, and the waist difference gathered into one dart at the front and two at the back,
 * which is what `dart_frac` and `double_dart` mean upstream.
 */
export function fittedSkirtHalf(body, design, side) {
  const front = side === "front";
  const d = design["pencil-skirt"];
  const waistHalf = front ? (body.waist - body.waist_back_width) / 2 : body.waist_back_width / 2;
  const hipsHalf = front ? (body.hips - body.hip_back_width) / 2 : body.hip_back_width / 2;
  const hiplineExt = front ? 1 : 1.05;
  const hipsDepth = Math.max(6, body.hips_line) * hiplineExt;
  const flare = d.flare.v;
  const lowWidth = (body.hips * (flare - 1)) / 4 + hipsHalf;
  const length = Math.max(hipsDepth + 6, hipsDepth + d.length.v * body._leg_length + (design.skirt.length.v - 0.2) * body._leg_length);

  const wDiff = Math.max(0, hipsHalf - waistHalf);
  const hwShift = Math.min(Math.tan(body._hip_inclination * D2R) * hipsDepth, wDiff);

  const hemOut = [-lowWidth, 0];
  const hipOut = [-hipsHalf, hipsDepth];
  const waistOut = [-(Math.max(waistHalf, 1)), length];

  const darts = [];
  const dartDepth = clamp(hipsDepth * (front ? 0.8 : 0.85), 4, length * 0.5);
  const dartWidth = clamp(wDiff * (front ? 0.55 : 0.32), 1.4, 6);
  const centres = front
    ? [-(body.bust_points / 2 + waistHalf * 0.35)]
    : [-(body.bum_points / 2 + waistHalf * 0.2), -(waistHalf * 0.72)];
  for (const centre of centres) {
    if (wDiff < 1.2) break;
    darts.push({
      apex: [centre, length - dartDepth],
      a: [centre + dartWidth / 2, length],
      b: [centre - dartWidth / 2, length],
    });
  }

  const pts = join(
    seg([0, 0], hemOut, 2), // hem
    quad(hemOut, [-lowWidth, hipsDepth * 0.55], hipOut, 12), // side seam, below the hip
    quad(hipOut, [-hipsHalf + hwShift * 0.35, (hipsDepth + length) / 2], waistOut, 12), // above the hip
    seg(waistOut, [0, length], 2), // waist
    seg([0, length], [0, 0], 4) // centre line
  );

  return {
    name: front ? "skirt_front" : "skirt_back",
    label: front ? "SKIRT FRONT" : "SKIRT BACK",
    count: 2,
    onFold: false,
    pts,
    darts,
    marks: [],
    notches: [[-hipsHalf * 0.98, hipsDepth, 90], [0, length * 0.5, 0]],
  };
}

/** `skirt_paneled.py` — one panel of a panel skirt (`SkirtPanel`): a trapezoid, ruffled at the waist. */
export function panelSkirtHalf(body, design, side) {
  const front = side === "front";
  const d = design.skirt;
  const waistLength = front ? body.waist - body.waist_back_width : body.waist_back_width;
  const topWidth = waistLength * d.ruffle.v;
  const lowWidth = topWidth + 2 * d.flare.v;
  const length = Math.max(10, body.hips_line + d.length.v * body._leg_length);
  const xShift = (lowWidth - topWidth) / 2;

  const pts = join(
    seg([0, 0], [xShift, length], 3), // side seam, hem to waist
    seg([xShift, length], [xShift + topWidth, length], 4), // waist
    seg([xShift + topWidth, length], [lowWidth, 0], 3), // side seam, waist to hem
    seg([lowWidth, 0], [0, 0], 4) // hem
  );

  return {
    name: front ? "skirt_front" : "skirt_back",
    label: front ? "SKIRT FRONT" : "SKIRT BACK",
    count: 2,
    onFold: false,
    pts,
    darts: [],
    marks: [],
    notches: [[xShift, length, 0], [2 * xShift, 0, 0]],
  };
}

/**
 * `circle_skirt.py` — one arc panel of a circle skirt (`CircleArcPanel`), which is also how a cape
 * is drafted here: a full circle of cloth gathered onto a small opening, in two halves.
 */
export function circleSkirtHalf(body, design, side, { opening, length, arcFraction }) {
  /* `f` of a full circle, cut as two panels: the inner arc of the *pair* must be the opening, so
   * the radius is `opening / (f * 2π)` and each panel spans `f * π` — i.e. a half circle each on a
   * full-circle skirt, which is how GarmentCode's `CircleArcPanel.from_w_length_suns` reads too */
  const f = clamp(arcFraction / (2 * Math.PI), 0.3, 1);
  const halfArc = (f * Math.PI) / 2;
  const radius = opening / (f * 2 * Math.PI);

  const inner = [];
  const outer = [];
  for (let i = 0; i <= 18; i += 1) {
    const t = -halfArc + (2 * halfArc * i) / 18;
    /* y up, and the cloth hangs *below* the opening: the waist arc is the small one at the top,
     * the hem the long one at the bottom, dipping lower on the centre line than at the seams */
    inner.push([radius * Math.sin(t), radius - radius * Math.cos(t)]);
    outer.push([(radius + length) * Math.sin(t), radius - (radius + length) * Math.cos(t)]);
  }

  const pts = join(outer, inner.reverse());

  return {
    name: side === "front" ? "front" : "back",
    label: side === "front" ? "CAPE FRONT" : "CAPE BACK",
    /* a whole front (or back) cut once: the two panels of a circle garment are symmetric about
     * their own centre, so `lib/stitch.js` draws each once rather than mirroring a half */
    count: 1,
    onFold: false,
    pts,
    darts: [],
    marks: [],
    notches: [[0, 0.1, 0], [0, -length, 0]],
  };
}

/**
 * `pants.py` — one pant panel (`PantPanel`), front and back, cut twice per side.
 *
 * The crotch extension is `leg_circ - hips / 2 + 5` scaled by `design.pants.width` (the pattern-
 * making book's 2 inch ease), split into a front quarter and the rest at the back; the inside leg
 * stops at the crotch depth on a short pair and runs the full leg on a long one.
 */
export function pantPanel(body, design, side) {
  const front = side === "front";
  const d = design.pants;
  const hipWidth = (body.hips - body.hip_back_width) / 2;
  const backHipWidth = body.hip_back_width / 2;
  const waistHalf = front ? (body.waist - body.waist_back_width) / 2 : body.waist_back_width / 2;
  const hipsHalf = front ? hipWidth : backHipWidth;

  const hiplineExt = front ? 1 : 1.1;
  const hipsDepth = Math.max(6, body.hips_line * d.rise.v) * hiplineExt;
  const legLength = Math.max(8, d.length.v * body._leg_length);

  const crotchExt = Math.max(1.5, body.leg_circ - body.hips / 2 + 5) * d.width.v;
  const frontExt = hipWidth / 4;
  const extension = front ? frontExt : Math.max(2, crotchExt - frontExt);
  const flare = (body.leg_circ * (d.flare.v - 1)) / 4;

  const hipSide = Math.tan(body._hip_inclination * D2R) * hipsDepth;
  const wDiff = Math.max(0, hipsHalf - waistHalf);
  const hwShift = Math.min(hipSide, wDiff);
  const crotchDiff = body.crotch_hip_diff;

  const hem = [-flare, 0];
  const waistSide = [0, legLength];
  const hipSidePoint = [hwShift, legLength + hipsDepth];
  const waistTop = [Math.max(wDiff + waistHalf, waistHalf + 1), legLength + hipsDepth];
  const crotchTop = [hipsHalf, legLength + 0.45 * hipsDepth];
  const crotchBottom = [hipsHalf + extension, legLength - crotchDiff];
  const inseamLow = [crotchBottom[0] - 2 + flare, Math.min(0, legLength - crotchDiff * 1.5)];
  const legLow = Math.max(0, inseamLow[1]);

  /* the waist darts, let in from the waist edge — inside the piece, along the edge that carries
   * the waist: the panel's own x runs from the outseam (≈0) to the crotch (+hips) */
  const darts = [];
  if (wDiff >= 1.5) {
    const width = clamp(wDiff * (front ? 0.5 : 0.3), 1.4, 5);
    const waistY = legLength + hipsDepth;
    const edgeFrom = Math.max(hipSidePoint[0], 0) + 1;
    const edgeTo = waistTop[0];
    const centres = front
      ? [edgeTo - waistHalf * 0.45]
      : [edgeTo - waistHalf * 0.35, edgeTo - waistHalf * 0.8];
    for (const centre of centres) {
      if (centre - width / 2 < edgeFrom) break;
      darts.push({
        apex: [centre, waistY - clamp(hipsDepth * (front ? 0.8 : 0.7), 5, legLength * 0.5)],
        a: [centre + width / 2, waistY],
        b: [centre - width / 2, waistY],
      });
    }
  }

  const pts = join(
    seg(hem, waistSide, 4), // outseam, hem to waist
    quad(waistSide, [hwShift * 0.4, legLength + hipsDepth * 0.6], hipSidePoint, 10),
    seg(hipSidePoint, waistTop, 2), // waist
    seg(waistTop, crotchTop, 2), // the back/front rise over the seat
    quad(crotchTop, [hipsHalf, legLength - crotchDiff * 0.15], crotchBottom, 12), // crotch curve
    quad(crotchBottom, [crotchBottom[0] - 2, crotchBottom[1] * 0.45], inseamLow, 12), // inside leg
    seg(inseamLow, [legLow, 0], 2), // down to the hem
    seg([legLow, 0], hem, 3) // hem
  );

  return {
    name: side === "front" ? "front" : "back",
    label: front ? "TROUSER FRONT" : "TROUSER BACK",
    count: 2,
    onFold: false,
    pts,
    darts,
    marks: [],
    notches: [[hipsHalf, legLength - crotchDiff, 90], [0, legLength * 0.55, 90]],
  };
}

/** `bands.py` — the straight waistband (`StraightBandPanel`), in one piece. */
export function waistbandPanel(body, design) {
  const width = Math.max(body.waist, body.hips * 0.8) * design.waistband.waist.v;
  const depth = Math.max(3, design.waistband.width.v * body.hips_line);
  return {
    name: "waistband",
    label: "WAISTBAND",
    count: 1,
    onFold: false,
    pts: join(
      seg([0, 0], [0, depth], 2),
      seg([0, depth], [width, depth], 5),
      seg([width, depth], [width, 0], 2),
      seg([width, 0], [0, 0], 5)
    ),
    darts: [],
    marks: [],
    notches: [[width / 4, 0, 0], [width * 0.75, 0, 0]],
  };
}

/** `collars.py` — one half of a two-panel hood (`HoodPanel`), cut twice. */
export function hoodPanel(body, design) {
  const d = design.collar.component;
  const height = clamp(body.head_l * 1.25 * (d.hood_depth.v || 1), 22, 45) * (d.hood_length.v || 1);
  const width = Math.max(14, body.neck_w * 1.15);
  const pts = join(
    seg([0, 0], [0, height * 0.55], 3), // centre back seam
    quad([0, height * 0.55], [width * 0.35, height * 0.92], [width * 0.66, height], 10), // crown
    quad([width * 0.66, height], [width * 0.98, height * 0.72], [width, height * 0.3], 10), // face opening
    seg([width, height * 0.3], [width * 0.86, 0], 3), // neck edge
    seg([width * 0.86, 0], [0, 0], 3)
  );
  return {
    name: "hood",
    label: "HOOD",
    count: 2,
    onFold: false,
    pts,
    darts: [],
    marks: [],
    notches: [[0, height * 0.55, 0]],
  };
}
