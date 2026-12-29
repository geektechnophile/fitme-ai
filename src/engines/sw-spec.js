/**
 * SewFormer's pattern specification, read and decoded.
 *
 * `sail-sg/sewformer` (*Towards Garment Sewing Pattern Reconstruction from a Single Image*, Liu et
 * al., SIGGRAPH Asia 2023) is a PyTorch model that looks at a photograph of a garment and predicts
 * a sewing pattern. Neither the model nor its checkpoint can run here — but the thing it *predicts*
 * is a small, completely ordinary data structure, and that is worth reading carefully:
 *
 * ```json
 * { "pattern":  { "panels":  { "back": { "translation": [0, 29.6, -46.5],
 *                                        "vertices": [[-25, 25], …],
 *                                        "edges": [{ "endpoints": [0, 1] },
 *                                                  { "endpoints": [1, 2], "curvature": [0.7, -0.4] }, …] } },
 *                 "stitches": [[{ "panel": "back", "edge": 7 }, { "panel": "front", "edge": 1 }], …] },
 *   "properties": { "curvature_coords": "relative", "units_in_meter": 100 },
 *   "parameters": { "sllength": { "type": "additive_length", "value": 0, "range": [-20, 110],
 *                                 "influence": [{ "panel": "lfsleeve",
 *                                                 "edge_list": [{ "id": 3, "direction": "end", "along": [1, 0] }] }] } },
 *   "parameter_order": ["sllength", …] }
 * ```
 *
 * That structure is the whole interface between their model and the rest of the world, and it is
 * what this file implements: a panel is a **closed loop of vertices**, each edge optionally bowed by
 * **one control point in edge-relative coordinates** (`tx` along the edge, `ty` across it, both as
 * fractions of the edge's length — so scaling the edge scales the curve), plus a **translation** in
 * three dimensions and a list of **stitches** naming `(panel, edge)` pairs that are sewn.
 *
 * It is also, separately, a *parametric* format: `parameters` carry a type (`length`,
 * `additive_length`, `curve`), a value, and an `influence` list saying which ends of which edges they
 * move. That mechanism is implemented here too (`applyParameters`), because it is how a template
 * becomes a garment.
 *
 * **Nothing from the upstream repository is included.** `sail-sg/sewformer` ships no licence, so no
 * code and no template JSON is copied here: this is an independent implementation of the format as
 * documented in the paper and observable in the published spec files, and the templates in
 * `sw-templates.js` are authored for this page. See `docs/sewformer.md` and `NOTICE`.
 */

/* ------------------------------------------------------------------- helpers */

const r1 = (v) => Math.round(v * 10) / 10;
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/** The 90° rotation the relative curvature's second coordinate is measured across. */
const cross = (v) => [v[1], -v[0]];

const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1]];
const mul = (a, s) => [a[0] * s, a[1] * s];
const len = (v) => Math.hypot(v[0], v[1]);
const unit = (v) => {
  const l = len(v);
  return l > 1e-9 ? [v[0] / l, v[1] / l] : [0, 0];
};

/** Quadratic Bézier: the format stores exactly one control point per curved edge. */
export function quad(a, c, b, n = 10) {
  const pts = [];
  for (let i = 0; i <= n; i += 1) {
    const t = i / n;
    const u = 1 - t;
    pts.push([u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]]);
  }
  return pts;
}

/**
 * An edge's control point, from its relative curvature.
 *
 * `tx` runs along the edge, `ty` across it, both divided by the edge's length — the convention
 * `_control_to_relative_coord` establishes upstream (`curvature_coords: "relative"`). A control
 * point of `[0.5, 0.4]` therefore sits half way along and four tenths of the edge's length to the
 * side, which is why an edge can be stretched without its bow changing shape.
 */
export function controlPoint(start, end, curvature) {
  const [tx, ty] = curvature || [0, 0];
  const v = sub(end, start);
  return [start[0] + tx * v[0] + ty * cross(v)[0], start[1] + tx * v[1] + ty * cross(v)[1]];
}

/* --------------------------------------------------------------- the decoder */

/**
 * One panel of a spec → one piece, sampled into a polyline.
 *
 * @param {string} name - the panel's key (`front`, `skirt_back`, `lfsleeve` …)
 * @param {object} panel - `{ vertices, edges, translation?, rotation? }`
 * @param {object} [options] - `{ samples }` points per curved edge
 * @returns {{name, pts, curved, closed, translation}}
 */
export function decodePanel(name, panel, { samples = 10 } = {}) {
  if (!panel || !Array.isArray(panel.vertices) || !Array.isArray(panel.edges)) {
    throw new Error(`panel "${name}" has no vertices/edges`);
  }
  if (panel.vertices.length < 3 || panel.edges.length < 3) {
    throw new Error(`panel "${name}" is not a closed loop (${panel.vertices.length} vertices, ${panel.edges.length} edges)`);
  }

  const vertices = panel.vertices.map(([x, y]) => [Number(x), Number(y)]);
  const pts = [];
  let curved = 0;

  const push = (p) => {
    const last = pts[pts.length - 1];
    if (!last || Math.hypot(last[0] - p[0], last[1] - p[1]) > 0.02) pts.push([p[0], p[1]]);
  };

  for (const edge of panel.edges) {
    const [i, j] = edge.endpoints || [];
    const start = vertices[i];
    const end = vertices[j];
    if (!start || !end) throw new Error(`panel "${name}": edge points at a vertex that does not exist (${i}, ${j})`);
    if (edge.curvature) {
      curved += 1;
      /* a long edge wants more samples than a 3 cm one, or the bow reads as a kink */
      const n = Math.max(6, Math.min(28, Math.round(len(sub(end, start)) / 1.6)));
      quad(start, controlPoint(start, end, edge.curvature), end, n).forEach(push);
    } else {
      push(start);
      push(end);
    }
  }
  if (pts.length > 2 && Math.hypot(pts[0][0] - pts[pts.length - 1][0], pts[0][1] - pts[pts.length - 1][1]) < 0.02) pts.pop();

  return {
    name,
    pts,
    curved,
    edges: panel.edges.length,
    vertices: vertices.length,
    translation: panel.translation || [0, 0, 0],
    rotation: panel.rotation || [0, 0, 0],
  };
}

/**
 * A whole spec → pieces, plus what the spec says about itself.
 *
 * @param {object} spec - the `pattern` object (or a whole file with `pattern` in it)
 * @returns {{panels: Array, stitches: Array, properties: object, parameterOrder: string[]}}
 */
export function decodeSpec(spec, options = {}) {
  const pattern = spec?.pattern || spec;
  const panels = pattern?.panels;
  if (!panels || typeof panels !== "object") throw new Error("not a SewFormer pattern spec: no pattern.panels");

  const decoded = Object.entries(panels).map(([name, panel]) => decodePanel(name, panel, options));
  const stitches = (pattern.stitches || []).map((pair) => {
    if (!Array.isArray(pair) || pair.length !== 2) throw new Error("a stitch must name two (panel, edge) pairs");
    return pair.map((side) => ({ panel: side.panel, edge: side.edge }));
  });

  /* a stitch that points at a panel or an edge the spec does not have is a broken spec, not a
   * detail: their own loader raises on it too (`InvalidPatternDefError`) */
  for (const [a, b] of stitches) {
    for (const side of [a, b]) {
      const panel = panels[side.panel];
      if (!panel) throw new Error(`stitch refers to panel "${side.panel}", which the spec does not have`);
      if (!(side.edge >= 0 && side.edge < panel.edges.length)) {
        throw new Error(`stitch refers to edge ${side.edge} of "${side.panel}", which has ${panel.edges.length}`);
      }
    }
  }

  return {
    panels: decoded,
    stitches,
    properties: (spec?.properties || pattern?.properties || null),
    parameterOrder: spec?.parameter_order || [],
  };
}

/* ------------------------------------------------------- the parameter mechanism */

/**
 * The vertices an `influence` entry moves, and the point it moves them away from.
 *
 * `edge_list` entries are `{ id, direction: "start"|"end"|"both", along: [dx, dy] }`. `id` may be a
 * list — the format calls that a *meta edge*, a run of edges treated as one; the run is resolved to
 * its two ends, which is all the arithmetic needs.
 */
function metaEdge(pattern, panelName, influence) {
  const panel = pattern.panels[panelName];
  if (!panel) throw new Error(`parameter influence names panel "${panelName}", which the spec does not have`);

  const ids = Array.isArray(influence.id) ? influence.id : [influence.id];
  const direction = influence.direction || "end";
  if (!["start", "end", "both"].includes(direction)) throw new Error(`unknown influence direction "${direction}"`);

  const ends = ids.map((id) => {
    const edge = panel.edges[id];
    if (!edge) throw new Error(`parameter influence names edge ${id} of "${panelName}", which it does not have`);
    return edge.endpoints;
  });

  /* the first vertex of the run and the last one: the two the pivot can be taken from */
  const firstVertex = ends[0][0];
  const lastVertex = ends[ends.length - 1][1];

  const moveIds =
    direction === "end" ? [lastVertex]
    : direction === "start" ? [firstVertex]
    : [firstVertex, lastVertex];

  const fixed =
    direction === "end" ? panel.vertices[firstVertex]
    : direction === "start" ? panel.vertices[lastVertex]
    : mul(add(panel.vertices[firstVertex], panel.vertices[lastVertex]), 0.5);

  return {
    moveIds,
    coords: moveIds.map((id) => [...panel.vertices[id]]),
    fixed: [...fixed],
    along: unit(influence.along || [1, 0]),
  };
}

/**
 * One parameter applied to one influence: move the named vertices along the meta edge's line.
 *
 * This is `_extend_edge` upstream, in full: the pivot is the far end of the edge, each moving vertex
 * is projected onto the edge's own direction, and then moved by the value — added to the projection
 * (`additive_length`, in cm) or used to scale it (`length`, a factor).
 */
function extendEdge(pattern, panelName, influence, value, multiplicative) {
  const { moveIds, coords, fixed, along } = metaEdge(pattern, panelName, influence);
  if (!Number.isFinite(value)) throw new Error(`a parameter value is not a number: ${value}`);

  const moved = coords.map((coord) => {
    const offset = sub(coord, fixed);
    const projected = mul(along, offset[0] * along[0] + offset[1] * along[1]);
    if (multiplicative) return sub(coord, mul(projected, 1 - value));
    const norm = len(projected);
    return add(coord, mul(norm > 1e-9 ? mul(projected, 1 / norm) : [0, 0], value));
  });

  const panel = pattern.panels[panelName];
  moveIds.forEach((id, k) => {
    panel.vertices[id] = [r1(moved[k][0]), r1(moved[k][1])];
  });
}

/** `curve`: scale a curvy edge's control point — one coordinate, or both. */
function curveEdge(pattern, panelName, influence, value) {
  const panel = pattern.panels[panelName];
  for (const id of Array.isArray(influence.id) ? influence.id : [influence.id]) {
    const edge = panel.edges[id];
    if (!edge || !edge.curvature) {
      throw new Error(`curve influence names a straight edge ${id} of "${panelName}"`);
    }
    const [a, b] = edge.curvature;
    edge.curvature = Array.isArray(value) ? [r1(a * value[0]), r1(b * value[1])] : [r1(a), r1(b * value)];
  }
}

/**
 * Every parameter, in `parameter_order`, applied to a copy of the spec.
 *
 * The order matters and is part of the format: a `length` parameter that scales the tee's hem is
 * applied before the `wideness` that moves the same vertices, so the two compose the way the
 * dataset's templates were authored to.
 *
 * @param {object} spec - a whole spec (with `pattern` and `parameters`)
 * @param {object} values - `{ parameterName: value }`
 * @returns {object} the resolved spec, with parameters folded into the geometry
 */
export function applyParameters(spec, values = {}) {
  const out = JSON.parse(JSON.stringify(spec));
  const pattern = out.pattern || out;
  const parameters = out.parameters || {};
  const clamped = [];

  for (const name of out.parameter_order || Object.keys(parameters)) {
    const parameter = parameters[name];
    if (!parameter) throw new Error(`parameter_order names "${name}", which has no definition`);
    let value = name in values ? values[name] : (parameter.value ?? 0);
    const type = parameter.type || "additive_length";

    /* a range is a promise the template makes about its own parameter; respect it and say so */
    if (Array.isArray(parameter.range) && Number.isFinite(Number(value))) {
      const [lo, hi] = parameter.range;
      const bounded = clamp(Number(value), lo, hi);
      if (bounded !== Number(value)) clamped.push({ name, asked: Number(value), used: r1(bounded), range: [lo, hi] });
      value = bounded;
    }

    for (const panelInfluence of parameter.influence || []) {
      for (const influence of panelInfluence.edge_list || []) {
        if (type === "length") extendEdge(pattern, panelInfluence.panel, influence, value, true);
        else if (type === "additive_length") extendEdge(pattern, panelInfluence.panel, influence, value, false);
        else if (type === "curve") curveEdge(pattern, panelInfluence.panel, influence, value);
        else throw new Error(`unknown parameter type "${type}"`);
      }
    }
    if (parameters[name]) parameters[name].value = value;
  }

  return { spec: out, clamped };
}

export default decodeSpec;
