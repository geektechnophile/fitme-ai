/**
 * Stitching: the drafted panels, sewn back up into a garment you can look at.
 *
 * The board shows two drawings of what was cut — front and back — and neither is a picture
 * somebody drew. Both are assembled from the panels the engine actually produced: every outline
 * here is a `pts` array that came out of FreeSewing or Seamly, placed by its own seam allowance
 * and its own cut count, and joined where a sewing machine would join it (centre front, centre
 * back, the armhole, the waistband).
 *
 * Placement is deliberately simple and readable rather than a 3D drape:
 *
 *   * a panel cut **twice** — or laid on the fold — is a half, and one copy is mirrored about
 *     the centre line, because that is what the cutter does with it;
 *   * two differently-named halves (a `frontRight` and a `frontLeft`) stand either side of that
 *     line, each placed by its own centre edge;
 *   * a piece much shorter than its neighbour is an extension — a tailcoat's tail, a jumpsuit's
 *     legs — so it stacks below it instead of standing beside it;
 *   * sleeves hang outboard from the shoulder line, one mirrored from the other;
 *   * a hood sits above the neckline, a waistband above a skirt or a trouser;
 *   * collars, facings, cuffs, pockets and welts are left off: drawn flat they say nothing the
 *     silhouette does not already say.
 *
 * Seams are drawn as dashed joins with stitch ticks across them and folds as a plain line, so
 * the drawing says where the garment closes and where the cloth simply folds — the one thing a
 * flat pattern cannot show by itself.
 */

const lower = (name) => String(name || "").toLowerCase().split(".").pop();

/** What a panel is for, from the name its engine gave it. */
export function roleOf(name) {
  const n = lower(name);
  if (!n) return "detail";
  if (/placket|welt|facing|pocket|cuff|strap|band\b/.test(n) && !/waistband|belt/.test(n)) return "detail";
  if (/front/.test(n)) return "front";
  /* a `back` anywhere a name separates words — `skirt_back`, `carlton.back`, `backRight` — but not
   * the `back` inside a word like "backless", which is not a panel name an engine gives */
  if (/^back|(^|[^a-z])back([^a-z]|$)/.test(n) || n === "tail") return "back";
  if (/sleeve/.test(n)) return /under/.test(n) ? "under-sleeve" : "sleeve";
  if (/collar/.test(n)) return /stand/.test(n) ? "collar-stand" : "collar";
  if (/hood/.test(n)) return "hood";
  if (/waistband|belt/.test(n)) return "band";
  if (/yoke/.test(n)) return "yoke";
  if (/skirt/.test(n)) return "skirt";
  return "detail";
}

const LOW_BODY = new Set(["trousers", "shorts", "skirt"]);

/* ------------------------------------------------------------------ geometry */

const bounds = (pts) => {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  return { x0: Math.min(...xs), y0: Math.min(...ys), x1: Math.max(...xs), y1: Math.max(...ys) };
};

/** A panel moved so its own bounding box starts at 0,0 — its seam allowance included. */
const normalise = (panel) => {
  const b = bounds(panel.pts);
  const pts = panel.pts.map(([x, y]) => [x - b.x0, y - b.y0]);
  return { ...panel, pts, w: b.x1 - b.x0, h: b.y1 - b.y0 };
};

const mirrorX = (pts, axis) => pts.map(([x, y]) => [2 * axis - x, y]);

const toPath = (pts) => `M${pts.map(([x, y]) => `${round(x)} ${round(y)}`).join("L")}Z`;
const round = (v) => Math.round(v * 10) / 10;

const translate = (pts, dx, dy) => pts.map(([x, y]) => [x + dx, y + dy]);

/**
 * Is this outline the same shape as its own mirror image?
 *
 * A whole back — one piece, cut on the fold, drawn once — is. A half is not: its centre edge is
 * straight and its side seam is not, so nothing on one side of the centre line has a partner on
 * the other. That is how a half that the engine forgot to mark "cut twice" is caught.
 */
const symmetric = (panel) => {
  const pts = normalise(panel).pts;
  const w = Math.max(...pts.map((p) => p[0]));
  return pts.every(([x, y]) =>
    pts.some(([x2, y2]) => Math.abs(x2 - (w - x)) < 0.8 && Math.abs(y2 - y) < 0.8),
  );
};

/* --------------------------------------------------------------------- views */

/**
 * One view (front or back) of the sewn garment.
 *
 * `panels` is what the engine returned; `kind` decides whether a waistband belongs at the top
 * (a skirt, a trouser) or is a belt somewhere in the middle (a coat).
 */
function buildView(panels, kind, side) {
  const byRole = new Map();
  for (const panel of panels) {
    const role = roleOf(panel.name ?? panel.label);
    if (!byRole.has(role)) byRole.set(role, []);
    byRole.get(role).push(panel);
  }
  const take = (role) => (byRole.get(role) || []).map(normalise);

  const bodyRole = side === "front" ? "front" : "back";
  let body = take(bodyRole);
  // a skirt and a bra back are cut from the same piece the front is: fall back, don't invent
  if (!body.length) body = take("skirt");
  if (!body.length) body = take("front");
  if (!body.length) return null;

  const shapes = [];
  const seams = [];
  const folds = [];
  const ticks = [];

  /* the band first: it decides how far down the body starts */
  const band = kind === "skirt" || kind === "trousers" || kind === "shorts" ? take("band")[0] : null;
  const bandH = band ? band.h : 0;
  if (band) {
    shapes.push({ pts: translate(band.pts, -band.w / 2, 0), role: "band" });
    seams.push(line(-band.w / 2, bandH, band.w / 2, bandH));
  }

  /* the body.
   *
   * A panel is a *half* when the engine says it is cut twice, laid on the fold, or when its own
   * outline is not its own mirror image — a centre edge is straight, a side seam is not. A half
   * is placed once and mirrored, because that is what the cutter does with it.
   *
   * Two halves of a similar height stand side by side (a `frontRight` and a `frontLeft`). Two
   * pieces of a similar width but quite different heights stack, because that is how a tailcoat's
   * tail and a jumpsuit's legs are cut. A piece that is neither — a narrow facing strip the
   * engine named like a back — is dropped in favour of the panel that carries the garment.
   */
  const isHalf = (p) => p.count >= 2 || p.onFold === true || !symmetric(p);
  const solid = body.filter((p) => p.w >= 5 && p.h >= 5);
  if (solid.length) body = solid;

  /* the body hangs from under the band */
  const top = bandH;
  let bodyWidth;
  let bodyH;

  const placeAsOne = (one) => {
    if (isHalf(one)) {
      bodyWidth = one.w * 2;
      shapes.push({ pts: translate(one.pts, -one.w, top), role: bodyRole });
      shapes.push({ pts: mirrorX(translate(one.pts, -one.w, top), 0), role: bodyRole, mirrored: true });
    } else {
      bodyWidth = one.w;
      shapes.push({ pts: translate(one.pts, -one.w / 2, top), role: bodyRole });
    }
    bodyH = one.h;
    /* A half that is only a half because it is laid on the fold has no seam down the middle —
     * it has a fold line, and the cloth is continuous across it. The back of such a piece closes
     * where the front folds, so the back view draws the join instead: that is the one difference
     * a plain skirt or a trouser leg actually has between its two sides. */
    const centre = line(0, top, 0, top + one.h);
    if (one.onFold && one.count < 2 && !backIsBorrowed) folds.push(centre);
    else seams.push(centre);
  };

  const backIsBorrowed = side === "back" && !byRole.has("back");

  const widthOf = (p) => (isHalf(p) ? p.w * 2 : p.w);
  if (body.length > 1) {
    // a panel less than half the width of its neighbour is a facing strip or a placket the
    // engine named like a back; the garment is the wider piece
    const widest = Math.max(...body.map(widthOf));
    body = body.filter((p) => widthOf(p) >= widest * 0.4);
  }

  const names = body.map((p) => String(p.name || "").toLowerCase());
  const leftRightPair = names.length === 2 && names.some((n) => /left/.test(n)) && names.some((n) => /right/.test(n));

  if (body.length === 1) {
    placeAsOne(body[0]);
  } else if (leftRightPair) {
    /* two halves, each drafted with its centre edge on the outside: the first fills [-w, 0], the
     * second [0, w], and the two meet on the centre seam. Nothing is mirrored here — the right
     * half of a garment really is the mirror of the left, and each is drawn as drafted. */
    const [left, right] = body;
    shapes.push({ pts: translate(left.pts, -left.w, top), role: bodyRole });
    shapes.push({ pts: translate(right.pts, 0, top), role: bodyRole });
    bodyWidth = left.w + right.w;
    bodyH = Math.max(left.h, right.h);
    seams.push(line(0, top, 0, top + bodyH));
  } else {
    /* an extension piece: the shorter panel sits on top, the longer hangs below it — a tailcoat's
     * tail under its back, a jumpsuit's legs under its body */
    const order = [...body].sort((a, b) => a.h - b.h);
    const widest = Math.max(...order.map(widthOf));
    let y = top;
    for (const panel of order) {
      const w = widthOf(panel);
      if (isHalf(panel)) {
        shapes.push({ pts: translate(panel.pts, -w / 2, y), role: bodyRole });
        shapes.push({ pts: mirrorX(translate(panel.pts, -w / 2, y), 0), role: bodyRole, mirrored: true });
      } else {
        shapes.push({ pts: translate(panel.pts, -w / 2, y), role: bodyRole });
      }
      y += panel.h;
      if (panel !== order[order.length - 1]) seams.push(line(-widest / 2, y, widest / 2, y));
    }
    bodyWidth = widest;
    bodyH = y - top;
  }

  const halfW = bodyWidth / 2;

  /* the yoke: a seam across the top of the back */
  const yoke = side === "back" ? take("yoke")[0] : null;
  if (yoke) seams.push(line(-halfW * 0.92, top + yoke.h, halfW * 0.92, top + yoke.h));

  /* the shoulder is where the body is widest *at the top* — not at the hem. A dress flares below
   * the bust and a cape below the shoulders, so hanging sleeves off the widest point of either
   * leaves them floating in mid air beside the skirt. */
  const shoulderHalf = (() => {
    const line = top + Math.max(1.5, bodyH * 0.12);
    const xs = shapes
      .filter((s) => s.role === bodyRole)
      .flatMap((s) => s.pts)
      .filter(([, y]) => y <= line)
      .map(([x]) => x);
    return xs.length > 2 ? (Math.max(...xs) - Math.min(...xs)) / 2 : halfW;
  })();

  /* the sleeve: outboard of the shoulder, one mirrored from the other */
  const sleeve = take("sleeve")[0] || take("under-sleeve")[0] || null;
  if (sleeve) {
    // place the left sleeve against the armhole, then reflect the placed outline for the right:
    // mirroring the panel first and translating it afterwards lands it on top of the body
    // tuck the sleeve cap into the armhole: butted edge to edge it floats, because the armhole
    // is a curve and the sleeve's cap is the other half of that curve
    const left = translate(sleeve.pts, -shoulderHalf - sleeve.w * 0.86, top + sleeve.h * 0.02);
    shapes.push({ pts: left, role: "sleeve" });
    shapes.push({ pts: mirrorX(left, 0), role: "sleeve", mirrored: true });
    const armhole = Math.min(sleeve.h, bodyH);
    seams.push(line(-shoulderHalf, top, -shoulderHalf, top + armhole));
    seams.push(line(shoulderHalf, top, shoulderHalf, top + armhole));
  }

  /* the hood, above the neckline and centred.
   *
   * A collar and a collar stand are left off on purpose: they are bands that fold over the
   * neckline, so drawn flat they say nothing the neckline does not already say, and a curved
   * stand dropped in above the shoulders reads as a flag rather than as a collar. A hood does
   * change the silhouette, so it is drawn. */
  const collar = take("hood")[0] || null;
  if (collar) {
    /* the hood is drawn as drafted, hung from the neckline: its neck edge is already at the
     * bottom of the piece, so turning it would only tip it over */
    shapes.push({ pts: translate(collar.pts, -collar.w / 2, top - collar.h * 0.92), role: "collar" });
    seams.push(line(-collar.w / 2.6, top, collar.w / 2.6, top));
  }

  /* stitch ticks: short strokes across every seam, the way a cutter marks a join */
  for (const s of seams) {
    const [x1, y1, x2, y2] = s;
    const len = Math.hypot(x2 - x1, y2 - y1);
    const steps = Math.max(1, Math.round(len / 6));
    const nx = -(y2 - y1) / (len || 1);
    const ny = (x2 - x1) / (len || 1);
    for (let i = 1; i < steps; i += 1) {
      const t = i / steps;
      const x = x1 + (x2 - x1) * t;
      const y = y1 + (y2 - y1) * t;
      ticks.push(`M${round(x - nx * 1.1)} ${round(y - ny * 1.1)}L${round(x + nx * 1.1)} ${round(y + ny * 1.1)}`);
    }
  }

  /* the frame: everything drawn, padded a little */
  const all = shapes.flatMap((s) => s.pts);
  const b = bounds(all);
  const pad = Math.max(2, (b.x1 - b.x0) * 0.04);
  return {
    side,
    paths: shapes.map((s) => ({ d: toPath(s.pts), role: s.role, mirrored: Boolean(s.mirrored) })),
    seams: seams.map(([x1, y1, x2, y2]) => `M${round(x1)} ${round(y1)}L${round(x2)} ${round(y2)}`),
    folds: folds.map(([x1, y1, x2, y2]) => `M${round(x1)} ${round(y1)}L${round(x2)} ${round(y2)}`),
    ticks,
    viewBox: `${round(b.x0 - pad)} ${round(b.y0 - pad)} ${round(b.x1 - b.x0 + pad * 2)} ${round(b.y1 - b.y0 + pad * 2)}`,
    width: b.x1 - b.x0,
    height: b.y1 - b.y0,
    panelCount: shapes.length,
  };
}

const line = (x1, y1, x2, y2) => [x1, y1, x2, y2];

/**
 * Both views, from one draft. Returns `{ front, back }`, either of which may be null when the
 * engine drafted no panel for that side (a cape has no back seam, a bra has no sleeve).
 */
export function stitchViews(panels, { kind = "tee" } = {}) {
  const usable = (panels || []).filter((p) => Array.isArray(p.pts) && p.pts.length >= 3);
  const front = buildView(usable, kind, "front");
  const back = buildView(usable, kind, "back");

  /* One frame for both views. Each view has its own bounds, and drawing each in its own frame
   * would scale a narrow back up until it matched a wide front — the same garment twice, at two
   * sizes. The union keeps them to scale with one another. */
  const frames = [front, back].filter(Boolean).map((v) => v.viewBox.split(" ").map(Number));
  let viewBox = front?.viewBox ?? back?.viewBox ?? null;
  if (frames.length === 2) {
    const x0 = Math.min(...frames.map((f) => f[0]));
    const y0 = Math.min(...frames.map((f) => f[1]));
    const x1 = Math.max(...frames.map((f) => f[0] + f[2]));
    const y1 = Math.max(...frames.map((f) => f[1] + f[3]));
    viewBox = `${round(x0)} ${round(y0)} ${round(x1 - x0)} ${round(y1 - y0)}`;
  }
  return { front, back, viewBox };
}
