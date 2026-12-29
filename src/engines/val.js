/**
 * A Seamly2D / Valentina `.val` reader that actually drafts.
 *
 * Seamly2D is a desktop Qt/C++ application (GPL-3.0): there is no wasm build and no JS API,
 * so nothing here "runs Seamly". What a browser *can* do — and what this file does — is read
 * the application's own pattern format and execute it: every `<point>`, `<line>` and
 * `<spline>` in a `.val` is a *formula* over a measurement set and a set of increments
 * (`#ease`, `#length`, …), so a pattern file is a program, not a picture.
 *
 * Executing it means the sheet is drafted from the file each time it is asked for, for this
 * body and this garment's fit. Change the waist in the planner and the `.val` re-flows;
 * change the length increment and the hem moves. That is Seamly's model, honoured.
 *
 * Supported calculation vocabulary (the subset the atelier's own templates use, plus the
 * plain forms Seamly writes for straight-line work):
 *
 *   point   single           x, y                       as printed coordinates or formulas
 *           endLine          basePoint, angle, length   polar from a point (degrees, CCW)
 *           alongLine        firstPoint, secondPoint, length
 *           midpoint         firstPoint, secondPoint
 *           pointOfIntersection  firstPoint…fourthPoint  two segments crossing
 *   line    firstPoint, secondPoint
 *   spline  pathPoint[]      point, angle, k            cubic through the points
 *   detail  nodes[]          idObject order             the cut outline
 *
 * Angles are degrees counter-clockwise from +x with *y down* (Valentina's canvas), so
 * `angle 270` goes up the sheet — the convention the shipped patterns are written in.
 *
 * Unsupported node types are reported, never guessed: a `.val` that uses a node this reader
 * does not implement fails loudly with the node's name, so a half-drawn panel cannot be
 * mistaken for a draft.
 */

import { evaluate } from "./formula.js";

const r1 = (v) => Math.round(v * 10) / 10;

/* ----------------------------------------------------------------- XML reader */

/** Tiny tag walker: enough for a `.val`, no DOM, so it runs in Node and in the browser. */
export function parseXml(source) {
  const xml = String(source)
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<\?[\s\S]*?\?>/g, "");
  const roots = [];
  const stack = [];
  const tagRe = /<(\/?)([A-Za-z_][\w:.-]*)((?:[^>"']|"[^"]*"|'[^']*')*?)(\/?)>/g;
  let match;
  while ((match = tagRe.exec(xml))) {
    const [, closing, name, rawAttrs, selfClose] = match;
    if (closing) {
      stack.pop();
      continue;
    }
    const attrs = {};
    const attrRe = /([\w:.-]+)\s*=\s*"([^"]*)"/g;
    let a;
    while ((a = attrRe.exec(rawAttrs))) attrs[a[1]] = a[2];
    const node = { name, attrs, children: [] };
    if (stack.length) stack[stack.length - 1].children.push(node);
    else roots.push(node);
    if (!selfClose) stack.push(node);
  }
  return roots[0] || { name: "pattern", attrs: {}, children: [] };
}

const kids = (node, name) => node.children.filter((c) => c.name === name);
const kid = (node, name) => node.children.find((c) => c.name === name);

/* ------------------------------------------------------------------ calcs */

const isFormula = (v) => v !== undefined && v !== null && v !== "" && !/^-?\d*\.?\d+(?:e[-+]?\d+)?$/i.test(String(v).trim());

/**
 * Reads a `.val` into its parts, without evaluating anything yet.
 * @param {string} xml
 */
export function readVal(xml) {
  const root = parseXml(xml);
  const unit = kid(root, "unit")?.children?.[0]?.name || root.attrs.unit || "cm";
  const measurements = {};
  for (const m of kids(kid(root, "measurements") || root, "measurement")) {
    measurements[m.attrs.name] = Number(m.attrs.value);
  }
  const increments = {};
  for (const inc of kids(kid(root, "increments") || root, "increment")) {
    increments[inc.attrs.name] = inc.attrs.formula ?? inc.attrs.value ?? "0";
  }
  const draws = kids(root, "draw").map((draw) => ({
    name: draw.attrs.name || "piece",
    calcs: [...kids(kid(draw, "calculation") || draw, "point"), ...kids(kid(draw, "calculation") || draw, "line"), ...kids(kid(draw, "calculation") || draw, "spline"), ...kids(kid(draw, "calculation") || draw, "arc")],
    details: kids(kid(draw, "details") || draw, "detail"),
    notches: kids(kid(draw, "calculation") || draw, "notch"),
    modeling: kids(kid(draw, "modeling") || draw, "point").concat(
      kids(kid(draw, "modeling") || draw, "line"),
      kids(kid(draw, "modeling") || draw, "spline")
    ),
  }));
  return { unit, measurements, increments, draws, root };
}

/* --------------------------------------------------------------- evaluation */

const dir = (angle) => [Math.cos((angle * Math.PI) / 180), -Math.sin((angle * Math.PI) / 180)];

/** Segment intersection; `null` when parallel. */
function intersect(a, b, c, d) {
  const r = [b[0] - a[0], b[1] - a[1]];
  const s = [d[0] - c[0], d[1] - c[1]];
  const den = r[0] * s[1] - r[1] * s[0];
  if (Math.abs(den) < 1e-9) return null;
  const t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den;
  return [a[0] + t * r[0], a[1] + t * r[1]];
}

const dist = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);

/**
 * Evaluates one `<draw>` into a polygon.
 * @param {object} draw - from readVal
 * @param {object} scope - measurement names, plus `increments`
 */
export function draftDraw(draw, scope) {
  const points = {};
  const objects = {};
  const uses = [];
  const num = (raw, what) => {
    if (raw === undefined || raw === null || raw === "") throw new Error(`${draw.name}: ${what} has no value`);
    if (!isFormula(raw)) return Number(raw);
    uses.push(String(raw));
    return evaluate(String(raw), scope);
  };
  const point = (ref, what) => {
    const p = points[ref];
    if (!p) throw new Error(`${draw.name}: ${what} refers to unknown point \`${ref}\``);
    return p;
  };

  for (const calc of draw.calcs) {
    const { type, id, name } = calc.attrs;
    const key = id || name;
    try {
      if (calc.name === "point") {
        let p;
        if (type === "single" || type === undefined) {
          p = [num(calc.attrs.x, "x"), num(calc.attrs.y, "y")];
        } else if (type === "endLine") {
          const base = point(calc.attrs.basePoint, "endLine");
          const angle = num(calc.attrs.angle, "angle");
          const length = num(calc.attrs.length, "length");
          const [dx, dy] = dir(angle);
          p = [base[0] + dx * length, base[1] + dy * length];
        } else if (type === "alongLine") {
          const a = point(calc.attrs.firstPoint, "alongLine");
          const b = point(calc.attrs.secondPoint, "alongLine");
          const length = num(calc.attrs.length, "length");
          const d = dist(a, b) || 1;
          p = [a[0] + ((b[0] - a[0]) / d) * length, a[1] + ((b[1] - a[1]) / d) * length];
        } else if (type === "midpoint") {
          const a = point(calc.attrs.firstPoint, "midpoint");
          const b = point(calc.attrs.secondPoint, "midpoint");
          p = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        } else if (type === "pointOfIntersection") {
          const a = point(calc.attrs.firstPoint, "pointOfIntersection");
          const b = point(calc.attrs.secondPoint, "pointOfIntersection");
          const c = point(calc.attrs.thirdPoint, "pointOfIntersection");
          const d = point(calc.attrs.fourthPoint, "pointOfIntersection");
          p = intersect(a, b, c, d);
          if (!p) throw new Error(`${draw.name}: point \`${name || id}\` — the two lines are parallel`);
        } else {
          throw new Error(`${draw.name}: unsupported point type \`${type}\` (point \`${name || id}\`)`);
        }
        points[key] = p;
        if (name) points[name] = p;
        objects[calc.attrs.id || name] = { kind: "point", at: p };
      } else if (calc.name === "line") {
        objects[calc.attrs.id || name] = {
          kind: "line",
          from: calc.attrs.firstPoint,
          to: calc.attrs.secondPoint,
        };
      } else if (calc.name === "spline") {
        const nodes = kids(calc, "pathPoint").map((pp) => ({
          point: pp.attrs.point || pp.attrs.pSpline,
          angle: pp.attrs.angle,
          k: pp.attrs.k ?? pp.attrs.kAsm1 ?? "0.55",
        }));
        objects[calc.attrs.id || name] = { kind: "spline", nodes };
      } else {
        throw new Error(`${draw.name}: unsupported node \`${calc.name}\``);
      }
    } catch (err) {
      throw new Error(err.message.startsWith(draw.name) ? err.message : `${draw.name}: ${err.message}`);
    }
  }

  /* line lengths are themselves variables in Seamly: Line_A_B, AngleLine_A_B */
  for (const [id, obj] of Object.entries(objects)) {
    if (obj.kind !== "line") continue;
    const a = points[obj.from];
    const b = points[obj.to];
    if (!a || !b) continue;
    scope[`Line_${obj.from}_${obj.to}`] = dist(a, b);
    scope[`AngleLine_${obj.from}_${obj.to}`] = (Math.atan2(-(b[1] - a[1]), b[0] - a[0]) * 180) / Math.PI;
  }

  /* ------------------------------------------------------------- the outline */
  const order = [];
  const nodesOf = (detail) => kids(kid(detail, "nodes") || detail, "node").map((n) => n.attrs.idObject || n.attrs.id);
  const detail = draw.details[0];
  const refs = detail ? nodesOf(detail) : draw.modeling.length ? draw.modeling.map((n) => n.attrs.idObject || n.attrs.id) : Object.keys(objects);

  for (const ref of refs) {
    const obj = objects[ref];
    if (!obj) {
      // a modeling node can name a point directly
      if (points[ref]) {
        order.push(points[ref]);
        continue;
      }
      throw new Error(`${draw.name}: outline refers to unknown object \`${ref}\``);
    }
    if (obj.kind === "point") order.push(obj.at);
    else if (obj.kind === "line") {
      const b = points[obj.to];
      if (!b) throw new Error(`${draw.name}: line ${ref} ends at an unknown point`);
      order.push(b);
    } else if (obj.kind === "spline") {
      order.push(...sampleSpline(obj, points, scope));
    }
  }

  /* notches: named points a cutter matches across seams */
  const notches = (draw.notches || []).map((node) => {
    const p = points[node.attrs.point];
    if (!p) throw new Error(`${draw.name}: notch refers to unknown point \`${node.attrs.point}\``);
    return [r1(p[0]), r1(p[1]), node.attrs.angle !== undefined ? evaluate(String(node.attrs.angle), scope) : 90];
  });

  if (order.length < 3) throw new Error(`${draw.name}: outline has ${order.length} point(s)`);

  const pts = [];
  for (const p of order) {
    const last = pts[pts.length - 1];
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 0.4) pts.push([r1(p[0]), r1(p[1])]);
  }
  if (pts.length > 3 && Math.hypot(pts[0][0] - pts[pts.length - 1][0], pts[0][1] - pts[pts.length - 1][1]) < 0.4) pts.pop();

  return {
    pts,
    notches,
    name: draw.name,
    label: String(detail?.attrs.name || draw.name).toUpperCase(),
    count: Number(detail?.attrs.quantity ?? 1) || 1,
    onFold: /^(true|yes|1)$/i.test(detail?.attrs.onFold || ""),
    uses,
  };
}

/** Cubic through the listed points, each with its own tangent angle and factor. */
function sampleSpline(obj, points, scope, steps = 8) {
  const nodes = obj.nodes.map((node) => {
    const p = points[node.point];
    if (!p) throw new Error(`spline refers to unknown point \`${node.point}\``);
    const angle = node.angle !== undefined ? evaluate(String(node.angle), scope) : 0;
    const k = node.k !== undefined ? evaluate(String(node.k), scope) : 0.55;
    return { p, angle, k };
  });
  if (nodes.length < 2) return nodes.map((n) => n.p);
  const out = [nodes[0].p];
  for (let i = 1; i < nodes.length; i += 1) {
    const a = nodes[i - 1];
    const b = nodes[i];
    const d = dist(a.p, b.p) || 1;
    const [dax, day] = dir(a.angle);
    const [dbx, dby] = dir(b.angle + 180);
    const cp1 = [a.p[0] + dax * a.k * d, a.p[1] + day * a.k * d];
    const cp2 = [b.p[0] + dbx * b.k * d, b.p[1] + dby * b.k * d];
    for (let s = 1; s <= steps; s += 1) {
      const t = s / steps;
      const u = 1 - t;
      out.push([
        u * u * u * a.p[0] + 3 * u * u * t * cp1[0] + 3 * u * t * t * cp2[0] + t * t * t * b.p[0],
        u * u * u * a.p[1] + 3 * u * u * t * cp1[1] + 3 * u * t * t * cp2[1] + t * t * t * b.p[1],
      ]);
    }
  }
  return out;
}

/**
 * Drafts a whole `.val` file against a measurement set.
 * @param {string} xml - the pattern file
 * @param {object} measurements - measurement table (SeamlyMe names)
 * @param {object} increments - `#name` → number (Seamly spells them with the hash)
 * @returns {{panels: Array, draws: Array, increments: object, unit: string}}
 */
export function draftVal(xml, measurements = {}, increments = {}) {
  const doc = readVal(xml);
  const scope = { ...doc.measurements, ...measurements, increments: {} };
  for (const [name, formula] of Object.entries(doc.increments)) {
    scope.increments[name.replace(/^#/, "")] = isFormula(formula) ? evaluate(String(formula), scope) : Number(formula);
  }
  for (const [name, value] of Object.entries(increments)) {
    scope.increments[name.replace(/^#/, "")] = value;
  }

  const drawStats = [];
  const panels = doc.draws.map((draw, index) => {
    const started = Date.now();
    const drafted = draftDraw(draw, scope);
    const kinds = { points: 0, lines: 0, splines: 0, notches: (draw.notches || []).length };
    for (const calc of draw.calcs) {
      if (calc.name === "point") kinds.points += 1;
      else if (calc.name === "line") kinds.lines += 1;
      else if (calc.name === "spline") kinds.splines += 1;
    }
    drawStats.push({
      name: drafted.name,
      ms: Date.now() - started,
      formulas: drafted.uses.length,
      pts: drafted.pts.length,
      ...kinds,
    });
    return {
      code: String.fromCharCode(65 + index),
      name: drafted.name,
      label: drafted.label,
      count: drafted.count,
      onFold: drafted.onFold,
      pts: drafted.pts,
      darts: [],
      marks: [],
      notches: drafted.notches,
      saCm: scope.increments.sa,
      formulas: [...new Set(drafted.uses)].length,
    };
  });

  return {
    panels,
    draws: doc.draws,
    drawStats,
    increments: scope.increments,
    unit: doc.unit,
    measurements: doc.measurements,
    formulaCount: panels.reduce((n, p) => n + (p.formulas || 0), 0),
  };
}
