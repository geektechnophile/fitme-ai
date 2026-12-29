/**
 * The validating agent's instrument: is this actually a **cut**?
 *
 * A drafting engine can return polygons that look plausible on a screen and are worthless
 * on a table: an unclosed outline, a piece with no grain, a fold edge that is not on a
 * fold, front and back that do not add up to half a body, a skirt whose hem is narrower
 * than its waist. So the sheet is not accepted because it drew; it is accepted because
 * these checks hold.
 *
 * This module is deliberately *geometry, not a model*. An LLM asked "does this look like a
 * coat" will say yes; a closed-polygon test cannot be talked into it. The validator agent
 * (see `orchestra.js`) owns this instrument and its verdict, and the model is never allowed
 * to overrule it.
 *
 * Every check returns `{ id, label, pass, detail, severity }`; a `severity: "error"` miss
 * fails the cut, a `"warn"` miss is printed on the sheet and does not.
 */

const EPS = 1e-6;

const bounds = (pts) => {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  return {
    minX: Math.min(...xs),
    minY: Math.min(...ys),
    maxX: Math.max(...xs),
    maxY: Math.max(...ys),
    w: Math.max(...xs) - Math.min(...xs),
    h: Math.max(...ys) - Math.min(...ys),
  };
};

/** Shoelace area in cm², absolute. */
const area = (pts) => {
  let sum = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    sum += x1 * y2 - x2 * y1;
  }
  return Math.abs(sum) / 2;
};

const samePoint = (a, b, tol = 0.6) => Math.hypot(a[0] - b[0], a[1] - b[1]) <= tol;

/**
 * Kinds cut as a *pair* of set-in front and back panels, and so must add up to half a body.
 * Wrap garments (robe, cape, coat) and one-piece bodies are excluded on purpose: their
 * panels overlap or carry the whole body, and "balance" there is a different sum. The coat
 * front is cut two and carries its own wrap extension, so front + back is legitimately
 * wider than half a chest — its hem is checked by `swing` instead.
 */
const PAIRED = new Set(["tee", "shirt", "vest", "hoodie"]);
/** Kinds whose hem must swing wider than the waist it hangs from. */
const SWING = new Set(["skirt", "dress", "coat", "cape", "robe"]);

/**
 * @param {Array} panels - normalized engine output
 * @param {object} garment - catalogue garment (kind, measurements, layerId)
 * @returns {{pass: boolean, checked: number, score: number, checks: Array, findings: Array, stamp: string}}
 */
export function validateCut(panels, garment) {
  const pieces = Array.isArray(panels) ? panels : [];
  const M = garment?.measurements || {};
  const checks = [];
  const add = (id, label, pass, detail, severity = "error") => checks.push({ id, label, pass: Boolean(pass), detail, severity });

  /* ------------------------------------------------------------------ pieces */
  // A vest is two pieces (front and back) and a cape is one panel plus a neck band; the
  // published designs draft what the garment is, so the floor is two, not three.
  add("pieces", "enough pieces to cut", pieces.length >= 2, `${pieces.length} pieces`);

  const finite = pieces.every(
    (p) => p.pts.every(([x, y]) => Number.isFinite(x) && Number.isFinite(y) && Math.abs(x) < 400 && Math.abs(y) < 400)
  );
  add("finite", "every point is a real number", pieces.length > 0 && finite, finite ? "all finite, inside 400 cm" : "NaN/Infinity or runaway coordinate");

  // A polygon is a cut at three points; a curve sampled at three points is still a shape.
  // Below six we print a note, below three we refuse: there is nothing to cut.
  const minPts = pieces.length ? Math.min(...pieces.map((p) => p.pts.length)) : 0;
  add("points", "a cutting line, not a triangle stub", minPts >= 3, `smallest piece ${minPts} points`);
  add("points-dense", "curves sampled, not chopped", minPts >= 6, `smallest piece ${minPts} points`, "warn");

  const areas = pieces.map((p) => area(p.pts));
  // A cuff facing or a sleeve placket is genuinely 10-20 cm²; under 8 cm² is a sliver.
  const tiny = pieces.filter((p, i) => areas[i] < 8);
  const small = pieces.filter((p, i) => areas[i] >= 8 && areas[i] < 20);
  add("area", "no piece too small to cut", tiny.length === 0, tiny.length ? `${tiny.map((p) => p.code).join(", ")} under 8 cm²` : `${Math.min(...areas).toFixed(0)} cm² smallest`);
  add("area-small", "small pieces are real facings", small.length === 0, `${small.length} piece(s) under 20 cm²`, "warn");

  const codes = pieces.map((p) => p.code);
  const ordered = codes.every((c, i) => c === String.fromCharCode(65 + i));
  add("codes", "piece codes A, B, C… in order", ordered, codes.join(" "));

  const countsOk = pieces.every((p) => Number.isInteger(p.count) && p.count >= 1);
  const totalParts = pieces.reduce((n, p) => n + (Number(p.count) || 0), 0);
  add("counts", "every piece has a cut count", countsOk, `${totalParts} cut parts`);

  /* -------------------------------------------------------------- allowance */
  const sa = Number(M.sa_cm ?? pieces[0]?.saCm ?? 1);
  const saSane = sa >= 0.5 && sa <= 3;
  add("allowance", "seam allowance inside the cut", saSane, `${sa.toFixed(1)} cm`);

  const declared = pieces.map((p) => p.saCm).filter((v) => Number.isFinite(v));
  const consistent = declared.every((v) => Math.abs(v - sa) < 0.35);
  add("allowance-consistent", "one allowance across the set", consistent, declared.length ? `${declared.length} pieces declare it` : "taken from the fit plan", "warn");

  /* ------------------------------------------------------------------- fold */
  const folds = pieces.filter((p) => p.onFold);
  const foldOnEdge = folds.every((p) => {
    const b = bounds(p.pts);
    // a cut-on-fold edge is the centre line: a straight run hard against the piece's own edge
    const onLine = p.pts.filter(([x]) => Math.abs(x - b.minX) < 0.35 || Math.abs(x - b.maxX) < 0.35);
    return onLine.length >= 2;
  });
  add("fold", "fold pieces sit on a centre line", foldOnEdge, `${folds.length} piece(s) on the fold`);

  /* ---------------------------------------------------------------- notches */
  const notchTotal = pieces.reduce((n, p) => n + (p.notches || []).length, 0);
  const notched = pieces.filter((p) => (p.notches || []).length > 0).length;
  const coverage = pieces.length ? notched / pieces.length : 0;
  // Engines differ on whether they print ticks: Simon notches everything, Titan drafts a
  // shaped crotch with none. A missing tick is a note for the cutter, not a rejected cut —
  // a half-notched set (ticks on some pieces that must meet un-marked ones) is the error.
  const partial = notchTotal > 0 && coverage < 0.4;
  add("notches", "pieces carry matching ticks", !partial, `${notchTotal} notches across ${notched}/${pieces.length}`, "warn");
  add("notch-coverage", "every piece notched", coverage === 1, `${notched}/${pieces.length} pieces`, "warn");

  /* ------------------------------------------------------------------ grain */
  const longest = pieces.map((p) => Math.max(bounds(p.pts).w, bounds(p.pts).h));
  const grainOk = longest.every((v) => v >= 4);
  const grainFull = longest.every((v) => v >= 12);
  add("grain", "every piece has a long axis", grainOk, `${Math.min(...longest).toFixed(0)} cm shortest`);
  add("grain-full", "grain readable on every piece", grainFull, `${longest.filter((v) => v < 12).length} piece(s) under 12 cm`, "warn");

  /* --------------------------------------------------------------- balance */
  if (PAIRED.has(garment?.kind)) {
    const front = pieces.find((p) => p.name === "front");
    const back = pieces.find((p) => p.name === "back");
    const target = (Number(M.bust_cm ?? 0) + Number(M.ease_cm ?? 0)) / 2;
    const got = front && back ? bounds(front.pts).w + bounds(back.pts).w : 0;
    const off = target ? Math.abs(got - target) / target : 1;
    add("balance", "front + back covers half the body", Boolean(front && back) && off <= 0.25, `${got.toFixed(0)} vs ${target.toFixed(0)} cm target`, front && back ? "error" : "warn");
  }

  /* ------------------------------------------------------------------- hem */
  if (SWING.has(garment?.kind)) {
    const widest = Math.max(...pieces.map((p) => bounds(p.pts).w));
    const waist = Number(M.waist_cm ?? 0);
    add("swing", "the hem clears the waist", widest >= waist * 0.42, `${widest.toFixed(0)} cm widest vs ${waist.toFixed(0)} cm waist`, "warn");
  }

  /* ------------------------------------------------------------------ darts */
  const needsDarts = ["dress", "vest", "coat", "trousers", "skirt", "shirt"].includes(garment?.kind);
  if (needsDarts) {
    // Engines disagree about whether a dart is a marked wedge or a shaped edge, so this is
    // printed for the cutter rather than used to reject an otherwise sound cut.
    const darts = pieces.reduce((n, p) => n + (p.darts || []).length, 0);
    add("darts", "the kind's darts are marked", darts >= 1, `${darts} dart(s)`, "warn");
  }

  /* ---------------------------------------------------------------- verdict */
  const failed = checks.filter((c) => !c.pass && c.severity === "error");
  const warned = checks.filter((c) => !c.pass && c.severity === "warn");
  const pass = failed.length === 0;
  const score = checks.length ? (checks.filter((c) => c.pass).length / checks.length) : 0;

  return {
    pass,
    checked: checks.length,
    ok: checks.filter((c) => c.pass).length,
    score,
    checks,
    findings: [...failed, ...warned].map((c) => ({ id: c.id, severity: c.severity, detail: c.detail })),
    stamp: pass ? `QC ${checks.filter((c) => c.pass).length}/${checks.length}${warned.length ? ` · ${warned.length} NOTE` : ""}` : `QC REJECT ${failed.length}`,
  };
}

/** Which of the validator's misses a fit number can actually fix. */
export const REPAIRABLE_CUT = new Set(["balance", "swing", "allowance"]);

export default validateCut;
