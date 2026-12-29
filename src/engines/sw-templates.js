/**
 * Templates in SewFormer's pattern format, authored for this page.
 *
 * The upstream repository (`sail-sg/sewformer`, SIGGRAPH Asia 2023) ships its dataset's templates
 * under `SewFactory/meta_infos/Patterns/` — `basic tee/tee.json`, `pants/pants_straight_sides.json`,
 * `skirts/skirt_2_panels.json`, `combos/dress_sleeveless.json` and so on — but **it ships no
 * licence**, so none of that JSON is reproduced here. What is reproduced is the *format* (a closed
 * loop of vertices, one relative control point per curved edge, a 3D translation per panel, a stitch
 * list, and parameters that move named edge ends) and the *vocabulary* the dataset uses for panels
 * and parameters (`front`, `back`, `top_front`, `skirt_front`, `lfsleeve`, `wb_front`, `wideness`,
 * `sllength`, `length`…). The geometry below is drafted for this page's own reference body.
 *
 * Two deliberate departures, both because this page cuts cloth in one piece where the dataset
 * simulates it in halves:
 *
 *   * the dataset splits each sleeve into a front half and a back half (`lfsleeve` + `lbsleeve`),
 *     each carrying half a cap; a cutter would rather have one sleeve, so `lfsleeve` here is the
 *     whole sleeve and its cap edge is stitched to the front armhole *and* the back one;
 *   * `wb_front` + `wb_back` are joined into a single `waistband`, for the same reason.
 *
 * Everything is centimetres, y up, and half-panels start at x = 0 (the centre line, cut on the fold).
 * The reference body is bust 92 / waist 74 / hip 95 — the same body `gc-body.js` takes as its mean —
 * so a garment's own measurements arrive as parameter values and not as scale factors on the file.
 */

import {
  BODICE_CHAIN,
  JUMPSUIT_CHAIN,
  PANT_CHAIN,
  SKIRT_CHAIN,
  band,
  bodiceHalf,
  hemDown,
  hemOut,
  hoodHalf,
  jumpsuitQuarter,
  skirtHalf,
  sleeve,
  sleeveDown,
  sleeveOut,
  trouserQuarter,
  widen,
} from "./sw-pieces.js";

/* ------------------------------------------------------------------ the builder */

/**
 * A panel from named vertices and a loop of named edges.
 *
 * Names are how the influences below address an edge ("hemC>hemS") without counting array indices,
 * which is the one thing a hand-written spec always gets wrong.
 */
function piece(verts, loop) {
  const names = Object.keys(verts);
  const index = new Map(names.map((name, i) => [name, i]));
  const edges = [];
  const byKey = new Map();

  loop.forEach(([a, b, curvature]) => {
    if (!index.has(a) || !index.has(b)) throw new Error(`edge ${a}>${b} names a vertex that is not in the panel`);
    byKey.set(`${a}>${b}`, edges.length);
    edges.push(curvature ? { endpoints: [index.get(a), index.get(b)], curvature } : { endpoints: [index.get(a), index.get(b)] });
  });

  return { vertices: names.map((name) => verts[name]), edges, byKey };
}

/**
 * Assembles one template: resolves every influence to an edge id, and every stitch to an edge id.
 *
 * @param {object} spec - `{ panels, cut, fold, stitches, parameters, order, reference, note }`
 */
function buildTemplate(spec) {
  const panels = {};
  const edges = {};
  const mirrored = new Set();
  for (const [name, def] of Object.entries(spec.panels)) {
    if (def.mirrored) mirrored.add(name);
    const verts = def.mirrored
      ? Object.fromEntries(Object.entries(def.verts).map(([k, [x, y]]) => [k, [-x, y]]))
      : def.verts;
    /* mirroring a panel mirrors its bows too: the second curvature coordinate is measured across
     * the edge, and across the edge is the other way round on a reflected outline. Leave it and the
     * two sleeves of one garment wear their caps inside out. */
    const loop = def.mirrored
      ? def.loop.map(([a, b, curvature]) => [a, b, curvature ? [curvature[0], -curvature[1]] : curvature])
      : def.loop;
    const built = piece(verts, loop);
    edges[name] = built.byKey;
    panels[name] = {
      translation: def.translation || [0, 0, 0],
      rotation: def.rotation || [0, 0, 0],
      vertices: built.vertices,
      edges: built.edges,
    };
  }

  const edgeId = (panel, key) => {
    const id = edges[panel]?.get(key);
    if (id === undefined) throw new Error(`template ${spec.name}: panel "${panel}" has no edge ${key}`);
    return id;
  };

  /* a left panel and its mirror are one construction written twice — upstream lists every panel an
   * influence touches, so the twin is expanded here rather than retyped for each parameter */
  const twin = new Map();
  for (const [a, b] of spec.pairs || []) {
    twin.set(a, b);
    twin.set(b, a);
  }

  const parameters = {};
  for (const [name, param] of Object.entries(spec.parameters)) {
    const seen = new Set();
    const list = [];
    const push = (panel, inf) => {
      /* Several edges named together are a *meta edge* — one run measured as one, with the pivot at
       * the far end of the run. Writing them as separate entries instead would apply the parameter
       * once per edge, and a multiplication applied five times is not the same cut. */
      const ids = inf.at.map((key) => edgeId(panel, key));
      const entry = {
        panel,
        edge_list: [
          {
            id: ids.length === 1 ? ids[0] : ids,
            direction: inf.direction,
            /* a mirrored panel is the same edge running the other way across the page, so the axis
             * the parameter pushes along has to come with it */
            along: mirrored.has(panel) ? [-inf.along[0], inf.along[1]] : inf.along,
          },
        ],
      };
      /* two entries moving the same run of the same panel would move it twice */
      const key = `${panel}:${ids.join(",")}:${inf.direction}`;
      if (seen.has(key)) return;
      seen.add(key);
      list.push(entry);
    };
    for (const inf of param.influence) {
      push(inf.panel, inf);
      if (twin.has(inf.panel)) push(twin.get(inf.panel), inf);
    }
    parameters[name] = { type: param.type, value: param.value, range: param.range, influence: list };
  }

  const stitches = spec.stitches.map(([a, b]) => [
    { panel: a[0], edge: edgeId(a[0], a[1]) },
    { panel: b[0], edge: edgeId(b[0], b[1]) },
  ]);

  return {
    name: spec.name,
    note: spec.note,
    reference: spec.reference,
    cut: spec.cut,
    fold: spec.fold || [],
    /* the spec proper, in the shape their `inference.py` writes and their loader reads */
    spec: {
      pattern: { panels, stitches },
      properties: { curvature_coords: "relative", normalize_panel_translation: false, units_in_meter: 100 },
      parameters,
      parameter_order: spec.order,
    },
  };
}

/* --------------------------------------------------------------------- templates */

/** The template for each garment kind, keyed the way `gc-body.js` keys its programs. */
export const KIND_TEMPLATE = Object.freeze({
  tee: "tee",
  shirt: "jacket",
  dress: "dress",
  skirt: "skirt",
  trousers: "pants",
  shorts: "pants",
  jumpsuit: "jumpsuit",
  hoodie: "hoodie",
  vest: "tee",
  coat: "jacket",
  robe: "jacket",
  cape: "cape",
});

/** Which templates have sleeves at all (a vest does not, a skirt cannot). */
export const TEMPLATE_ORDER = Object.freeze(["tee", "jacket", "hoodie", "dress", "skirt", "pants", "jumpsuit", "cape"]);

const REFERENCE = Object.freeze({ bust: 92, waist: 74, hip: 95, height: 168 });

export const TEMPLATES = Object.freeze({
  /* ---------------------------------------------------------------------- tee */
  tee: buildTemplate({
    name: "tee",
    note: "the dataset's `basic tee`, drafted as one sleeve per side",
    reference: REFERENCE,
    cut: { front: 2, back: 2, lfsleeve: 2, rfsleeve: 2 },
    fold: ["front", "back"],
    panels: {
      front: {
        ...bodiceHalf({ hem: 24, side: 25.5, length: 66, armDepth: 20, neckHalf: 7.5, neckDrop: 5 }),
        translation: [0, 62, 9],
      },
      back: {
        ...bodiceHalf({ hem: 24.5, side: 26, length: 66, armDepth: 20, neckHalf: 7.5, neckDrop: 0.5, back: true }),
        translation: [0, 62, -9],
      },
      lfsleeve: { ...sleeve({}), translation: [-26, 54, 4] },
      rfsleeve: { ...sleeve({}), mirrored: true, translation: [26, 54, 4] },
    },
    stitches: [
      [["front", "hemS>side"], ["back", "hemS>side"]],
      [["front", "sh>neckS"], ["back", "sh>neckS"]],
      [["front", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["back", "side>sh"], ["lfsleeve", "topOut>topIn"]],
    ],
    order: ["wideness", "length", "sllength", "sleeve_wide", "collar_wide", "fcollar_depth", "bcollar_depth", "sldepth"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.6, 1.8],
        influence: [...widen("front", BODICE_CHAIN), ...widen("back", BODICE_CHAIN)],
      },
      length: { type: "additive_length", value: 0, range: [-50, 70], influence: [...hemDown("front"), ...hemDown("back")] },
      sllength: {
        type: "additive_length",
        value: 0,
        range: [-18, 40],
        influence: [...sleeveDown("lfsleeve"), ...sleeveDown("rfsleeve")],
      },
      sleeve_wide: { type: "length", value: 1, range: [0.7, 1.6], influence: [...sleeveOut("lfsleeve"), ...sleeveOut("rfsleeve")] },
      collar_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.6],
        influence: [
          { panel: "front", at: ["neckS>neckC"], direction: "start", along: [1, 0] },
          { panel: "back", at: ["neckS>neckC"], direction: "start", along: [1, 0] },
        ],
      },
      fcollar_depth: { type: "curve", value: 1, range: [0, 3.4], influence: [{ panel: "front", at: ["neckS>neckC"], direction: "start", along: [1, 0] }] },
      bcollar_depth: { type: "curve", value: 1, range: [0, 3], influence: [{ panel: "back", at: ["neckS>neckC"], direction: "start", along: [1, 0] }] },
      sldepth: {
        type: "curve",
        value: 1,
        range: [0.3, 1.8],
        influence: [
          { panel: "front", at: ["side>sh"], direction: "end", along: [1, 0] },
          { panel: "back", at: ["side>sh"], direction: "end", along: [1, 0] },
        ],
      },
    },
  }),

  /* ------------------------------------------------------------------- jacket */
  jacket: buildTemplate({
    name: "jacket",
    note: "a coat/shirt body: two front halves (the opening at the centre), one back, two sleeves",
    reference: REFERENCE,
    pairs: [["front_left", "front_right"]],
    cut: { front_left: 2, front_right: 2, back: 2, lfsleeve: 2, rfsleeve: 2 },
    fold: ["back"],
    panels: {
      front_left: {
        ...bodiceHalf({ hem: 26, side: 27.5, length: 76, armDepth: 21, neckHalf: 8, neckDrop: 4, armBow: -0.2, neckBow: 0.2 }),
        translation: [15, 70, 11],
      },
      front_right: {
        ...bodiceHalf({ hem: 26, side: 27.5, length: 76, armDepth: 21, neckHalf: 8, neckDrop: 4, armBow: -0.2, neckBow: 0.2 }),
        mirrored: true,
        translation: [-15, 70, 11],
      },
      back: {
        ...bodiceHalf({ hem: 26.5, side: 28, length: 76, armDepth: 21, neckHalf: 8, neckDrop: 1, back: true, armBow: -0.2 }),
        translation: [0, 70, -11],
      },
      lfsleeve: { ...sleeve({ cap: 13, length: 17, hem: 11, bow: 0.55 }), translation: [-31, 62, 5] },
      rfsleeve: { ...sleeve({ cap: 13, length: 17, hem: 11, bow: 0.55 }), mirrored: true, translation: [31, 62, 5] },
    },
    stitches: [
      [["front_left", "hemS>side"], ["back", "hemS>side"]],
      [["front_left", "sh>neckS"], ["back", "sh>neckS"]],
      [["front_left", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["back", "side>sh"], ["lfsleeve", "topOut>topIn"]],
    ],
    order: ["wideness", "length", "sllength", "sleeve_wide", "collar_wide", "fcollar_depth", "sldepth"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.65, 1.9],
        influence: [...widen("front_left", BODICE_CHAIN), ...widen("back", BODICE_CHAIN)],
      },
      length: {
        type: "additive_length",
        value: 0,
        range: [-55, 70],
        influence: [...hemDown("front_left"), ...hemDown("back")],
      },
      sllength: {
        type: "additive_length",
        value: 0,
        range: [-20, 44],
        influence: [...sleeveDown("lfsleeve"), ...sleeveDown("rfsleeve")],
      },
      sleeve_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [...sleeveOut("lfsleeve"), ...sleeveOut("rfsleeve")],
      },
      collar_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [{ panel: "front_left", at: ["neckS>neckC"], direction: "start", along: [1, 0] }],
      },
      fcollar_depth: {
        type: "curve",
        value: 1,
        range: [0.4, 4],
        influence: [{ panel: "front_left", at: ["neckS>neckC"], direction: "start", along: [1, 0] }],
      },
      sldepth: {
        type: "curve",
        value: 1,
        range: [0.3, 1.9],
        influence: [
          { panel: "front_left", at: ["side>sh"], direction: "end", along: [1, 0] },
          { panel: "back", at: ["side>sh"], direction: "end", along: [1, 0] },
        ],
      },
    },
  }),

  /* ------------------------------------------------------------------- hoodie */
  hoodie: buildTemplate({
    name: "hoodie",
    note: "the jacket's body with a two-piece hood on the neckline",
    reference: REFERENCE,
    pairs: [
      ["front_left", "front_right"],
      ["Lhood", "Rhood"],
    ],
    cut: { front_left: 2, front_right: 2, back: 2, lfsleeve: 2, rfsleeve: 2, Lhood: 2, Rhood: 2 },
    fold: ["back", "Lhood", "Rhood"],
    panels: {
      front_left: {
        ...bodiceHalf({ hem: 27, side: 28.5, length: 74, armDepth: 21, neckHalf: 8.5, neckDrop: 3, armBow: -0.2, neckBow: 0.16 }),
        translation: [15, 68, 11],
      },
      front_right: {
        ...bodiceHalf({ hem: 27, side: 28.5, length: 74, armDepth: 21, neckHalf: 8.5, neckDrop: 3, armBow: -0.2, neckBow: 0.16 }),
        mirrored: true,
        translation: [-15, 68, 11],
      },
      back: {
        ...bodiceHalf({ hem: 27.5, side: 29, length: 74, armDepth: 21, neckHalf: 8.5, neckDrop: 1, back: true, armBow: -0.2 }),
        translation: [0, 68, -11],
      },
      lfsleeve: { ...sleeve({ cap: 13.5, length: 17, hem: 11.5, bow: 0.55 }), translation: [-32, 60, 5] },
      rfsleeve: { ...sleeve({ cap: 13.5, length: 17, hem: 11.5, bow: 0.55 }), mirrored: true, translation: [32, 60, 5] },
      Lhood: { ...hoodHalf(), translation: [9, 82, 2] },
      Rhood: { ...hoodHalf(), mirrored: true, translation: [-9, 82, 2] },
    },
    stitches: [
      [["front_left", "hemS>side"], ["back", "hemS>side"]],
      [["front_left", "sh>neckS"], ["back", "sh>neckS"]],
      [["front_left", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["back", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["back", "neckS>neckC"], ["Lhood", "c0>c1"]],
    ],
    order: ["wideness", "length", "sllength", "sleeve_wide", "collar_wide", "sldepth"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.7, 1.9],
        influence: [...widen("front_left", BODICE_CHAIN), ...widen("back", BODICE_CHAIN)],
      },
      length: {
        type: "additive_length",
        value: 0,
        range: [-45, 60],
        influence: [...hemDown("front_left"), ...hemDown("back")],
      },
      sllength: {
        type: "additive_length",
        value: 0,
        range: [-20, 44],
        influence: [...sleeveDown("lfsleeve"), ...sleeveDown("rfsleeve")],
      },
      sleeve_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [...sleeveOut("lfsleeve"), ...sleeveOut("rfsleeve")],
      },
      collar_wide: {
        type: "length",
        value: 1,
        range: [0.8, 1.6],
        influence: [{ panel: "front_left", at: ["neckS>neckC"], direction: "start", along: [1, 0] }],
      },
      sldepth: {
        type: "curve",
        value: 1,
        range: [0.3, 1.9],
        influence: [
          { panel: "front_left", at: ["side>sh"], direction: "end", along: [1, 0] },
          { panel: "back", at: ["side>sh"], direction: "end", along: [1, 0] },
        ],
      },
    },
  }),

  /* -------------------------------------------------------------------- dress */
  dress: buildTemplate({
    name: "dress",
    note: "a bodice and a skirt cut as one: `combos/dress_sleeveless` with a sleeve on top",
    reference: REFERENCE,
    cut: { top_front: 2, top_back: 2, lfsleeve: 2, rfsleeve: 2, skirt_front: 2, skirt_back: 2 },
    fold: ["top_front", "top_back", "skirt_front", "skirt_back"],
    panels: {
      top_front: {
        ...bodiceHalf({ hem: 21, side: 22.5, length: 26, armDepth: 17, neckHalf: 7, neckDrop: 5.5 }),
        translation: [0, 44, 9],
      },
      top_back: {
        ...bodiceHalf({ hem: 21.5, side: 23, length: 26, armDepth: 17, neckHalf: 7, neckDrop: 0.5, back: true }),
        translation: [0, 44, -9],
      },
      lfsleeve: { ...sleeve({ cap: 11.5, length: 13, hem: 9.5, bow: 0.5 }), translation: [-23, 34, 4] },
      rfsleeve: { ...sleeve({ cap: 11.5, length: 13, hem: 9.5, bow: 0.5 }), mirrored: true, translation: [23, 34, 4] },
      skirt_front: { ...skirtHalf({ waist: 21, flare: 12, drop: 58 }), translation: [0, 16, 9] },
      skirt_back: { ...skirtHalf({ waist: 21.5, flare: 12, drop: 58 }), translation: [0, 16, -9] },
    },
    stitches: [
      [["top_front", "hemS>side"], ["top_back", "hemS>side"]],
      [["top_front", "sh>neckS"], ["top_back", "sh>neckS"]],
      [["top_front", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["top_back", "side>sh"], ["lfsleeve", "topOut>topIn"]],
      [["top_front", "hemC>hemS"], ["skirt_front", "waistC>waistS"]],
      [["top_back", "hemC>hemS"], ["skirt_back", "waistC>waistS"]],
      [["skirt_front", "waistS>hemS"], ["skirt_back", "waistS>hemS"]],
    ],
    order: ["wideness", "top_length", "sllength", "collar_wide", "waist_wideness", "skirt_length", "skirt_wideness"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.65, 1.7],
        influence: [...widen("top_front", BODICE_CHAIN), ...widen("top_back", BODICE_CHAIN)],
      },
      top_length: { type: "additive_length", value: 0, range: [-20, 28], influence: [...hemDown("top_front"), ...hemDown("top_back")] },
      sllength: {
        type: "additive_length",
        value: 0,
        range: [-16, 30],
        influence: [...sleeveDown("lfsleeve"), ...sleeveDown("rfsleeve")],
      },
      collar_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.6],
        influence: [{ panel: "top_front", at: ["neckS>neckC"], direction: "start", along: [1, 0] }],
      },
      waist_wideness: {
        type: "length",
        value: 1,
        range: [0.7, 1.6],
        influence: [
          { panel: "top_front", at: ["hemC>hemS"], direction: "end", along: [1, 0] },
          { panel: "top_back", at: ["hemC>hemS"], direction: "end", along: [1, 0] },
        ],
      },
      skirt_length: {
        type: "additive_length",
        value: 0,
        range: [-48, 60],
        influence: [
          { panel: "skirt_front", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "skirt_front", at: ["hemC>waistC"], direction: "start", along: [0, 1] },
          { panel: "skirt_back", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "skirt_back", at: ["hemC>waistC"], direction: "start", along: [0, 1] },
        ],
      },
      skirt_wideness: {
        type: "length",
        value: 1,
        range: [0.7, 2.4],
        influence: [...widen("skirt_front", SKIRT_CHAIN), ...widen("skirt_back", SKIRT_CHAIN)],
      },
    },
  }),

  /* -------------------------------------------------------------------- skirt */
  skirt: buildTemplate({
    name: "skirt",
    note: "`skirts/skirt_2_panels` — two panels and a band",
    reference: REFERENCE,
    cut: { skirt_front: 2, skirt_back: 2, waistband: 1 },
    fold: ["skirt_front", "skirt_back"],
    panels: {
      skirt_front: { ...skirtHalf({ waist: 20, flare: 8, drop: 62 }), translation: [0, 22, 9] },
      skirt_back: { ...skirtHalf({ waist: 20.5, flare: 8, drop: 62 }), translation: [0, 22, -9] },
      waistband: { ...band(41, 4.2), translation: [0, 26, 0] },
    },
    stitches: [
      [["skirt_front", "waistC>waistS"], ["waistband", "a>b"]],
      [["skirt_back", "waistC>waistS"], ["waistband", "a>b"]],
      [["skirt_front", "waistS>hemS"], ["skirt_back", "waistS>hemS"]],
    ],
    order: ["waist_wideness", "skirt_length", "wideness"],
    parameters: {
      waist_wideness: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [
          { panel: "skirt_front", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
          { panel: "skirt_back", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
          { panel: "waistband", at: ["a>b"], direction: "end", along: [1, 0] },
        ],
      },
      skirt_length: {
        type: "additive_length",
        value: 0,
        range: [-48, 90],
        influence: [
          { panel: "skirt_front", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "skirt_front", at: ["hemS>hemC"], direction: "end", along: [0, 1] },
          { panel: "skirt_back", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "skirt_back", at: ["hemS>hemC"], direction: "end", along: [0, 1] },
        ],
      },
      wideness: {
        type: "length",
        value: 1,
        range: [0.5, 3],
        influence: [...widen("skirt_front", SKIRT_CHAIN), ...widen("skirt_back", SKIRT_CHAIN)],
      },
    },
  }),

  /* -------------------------------------------------------------------- pants */
  pants: buildTemplate({
    name: "pants",
    note: "`pants/pants_straight_sides` — four quarters and a band",
    reference: REFERENCE,
    pairs: [
      ["pant_front_left", "pant_front_right"],
      ["pant_back_left", "pant_back_right"],
    ],
    cut: { pant_front_left: 2, pant_front_right: 2, pant_back_left: 2, pant_back_right: 2, waistband: 1 },
    fold: [],
    panels: {
      pant_front_left: { ...trouserQuarter({ waist: 18, hip: 21, drop: 14, hemOut: 13, hemIn: 6, crotch: 30 }), translation: [10, 16, 9] },
      pant_front_right: {
        ...trouserQuarter({ waist: 18, hip: 21, drop: 14, hemOut: 13, hemIn: 6, crotch: 30 }),
        mirrored: true,
        translation: [-10, 16, 9],
      },
      pant_back_left: {
        ...trouserQuarter({ waist: 18.5, hip: 22, drop: 15, hemOut: 14, hemIn: 7, crotch: 32 }),
        translation: [10, 16, -9],
      },
      pant_back_right: {
        ...trouserQuarter({ waist: 18.5, hip: 22, drop: 15, hemOut: 14, hemIn: 7, crotch: 32 }),
        mirrored: true,
        translation: [-10, 16, -9],
      },
      waistband: { ...band(38, 4), translation: [0, 2, 0] },
    },
    stitches: [
      [["pant_front_left", "waistC>waistS"], ["waistband", "a>b"]],
      [["pant_back_left", "waistC>waistS"], ["waistband", "a>b"]],
      [["pant_front_left", "waistS>hip"], ["pant_back_left", "waistS>hip"]],
      [["pant_front_left", "crotch>waistC"], ["pant_front_right", "crotch>waistC"]],
    ],
    order: ["waist_wideness", "length", "wideness", "crotch_depth"],
    parameters: {
      waist_wideness: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [
          { panel: "pant_front_left", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
          { panel: "pant_back_left", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
        ],
      },
      length: {
        type: "additive_length",
        value: 0,
        range: [-62, 20],
        influence: [
          { panel: "pant_front_left", at: ["hip>hemOut"], direction: "end", along: [0, 1] },
          { panel: "pant_front_left", at: ["hemOut>hemIn"], direction: "end", along: [0, 1] },
          { panel: "pant_back_left", at: ["hip>hemOut"], direction: "end", along: [0, 1] },
          { panel: "pant_back_left", at: ["hemOut>hemIn"], direction: "end", along: [0, 1] },
        ],
      },
      wideness: {
        type: "length",
        value: 1,
        range: [0.6, 2],
        influence: [...widen("pant_front_left", PANT_CHAIN), ...widen("pant_back_left", PANT_CHAIN)],
      },
      crotch_depth: {
        type: "additive_length",
        value: 0,
        range: [-8, 6],
        influence: [
          { panel: "pant_front_left", at: ["hemIn>crotch"], direction: "end", along: [0, -1] },
          { panel: "pant_back_left", at: ["hemIn>crotch"], direction: "end", along: [0, -1] },
        ],
      },
    },
  }),

  /* ----------------------------------------------------------------- jumpsuit */
  jumpsuit: buildTemplate({
    name: "jumpsuit",
    note: "the combos' jumpsuit: one side per panel, neck to ankle, plus a sleeve",
    reference: REFERENCE,
    pairs: [
      ["jumpsuit_front_left", "jumpsuit_front_right"],
      ["jumpsuit_back_left", "jumpsuit_back_right"],
    ],
    cut: {
      jumpsuit_front_left: 2,
      jumpsuit_front_right: 2,
      jumpsuit_back_left: 2,
      jumpsuit_back_right: 2,
      lfsleeve: 2,
      rfsleeve: 2,
    },
    fold: [],
    panels: {
      jumpsuit_front_left: { ...jumpsuitQuarter({}), translation: [12, 98, 9] },
      jumpsuit_front_right: { ...jumpsuitQuarter({}), mirrored: true, translation: [-12, 98, 9] },
      jumpsuit_back_left: { ...jumpsuitQuarter({ neckDrop: 1 }), translation: [12, 98, -9] },
      jumpsuit_back_right: { ...jumpsuitQuarter({ neckDrop: 1 }), mirrored: true, translation: [-12, 98, -9] },
      lfsleeve: { ...sleeve({ cap: 11.5, length: 14, hem: 9.5, bow: 0.5 }), translation: [-24, 84, 4] },
      rfsleeve: { ...sleeve({ cap: 11.5, length: 14, hem: 9.5, bow: 0.5 }), mirrored: true, translation: [24, 84, 4] },
    },
    stitches: [
      [["jumpsuit_front_left", "neckC>crotch"], ["jumpsuit_front_right", "neckC>crotch"]],
      [["jumpsuit_back_left", "neckC>crotch"], ["jumpsuit_back_right", "neckC>crotch"]],
      [["jumpsuit_front_left", "crotch>ankleIn"], ["jumpsuit_back_left", "crotch>ankleIn"]],
      [["jumpsuit_front_left", "underarm>sh"], ["lfsleeve", "topOut>topIn"]],
      [["jumpsuit_back_left", "underarm>sh"], ["lfsleeve", "topOut>topIn"]],
    ],
    order: ["wideness", "length", "sllength", "sleeve_wide", "collar_wide", "sldepth"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.6, 1.8],
        influence: [
          ...widen("jumpsuit_front_left", JUMPSUIT_CHAIN),
          ...widen("jumpsuit_back_left", JUMPSUIT_CHAIN),
        ],
      },
      length: {
        type: "additive_length",
        value: 0,
        range: [-62, 20],
        influence: [
          { panel: "jumpsuit_front_left", at: ["ankleOut>kneeOut"], direction: "start", along: [0, -1] },
          { panel: "jumpsuit_front_left", at: ["crotch>ankleIn"], direction: "end", along: [0, -1] },
          { panel: "jumpsuit_back_left", at: ["ankleOut>kneeOut"], direction: "start", along: [0, -1] },
          { panel: "jumpsuit_back_left", at: ["crotch>ankleIn"], direction: "end", along: [0, -1] },
        ],
      },
      sllength: {
        type: "additive_length",
        value: 0,
        range: [-16, 32],
        influence: [...sleeveDown("lfsleeve"), ...sleeveDown("rfsleeve")],
      },
      sleeve_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.7],
        influence: [...sleeveOut("lfsleeve"), ...sleeveOut("rfsleeve")],
      },
      collar_wide: {
        type: "length",
        value: 1,
        range: [0.7, 1.6],
        influence: [{ panel: "jumpsuit_front_left", at: ["neckS>neckC"], direction: "start", along: [1, 0] }],
      },
      sldepth: {
        type: "curve",
        value: 1,
        range: [0.3, 1.9],
        influence: [
          { panel: "jumpsuit_front_left", at: ["underarm>sh"], direction: "end", along: [1, 0] },
          { panel: "jumpsuit_back_left", at: ["underarm>sh"], direction: "end", along: [1, 0] },
        ],
      },
    },
  }),

  /* --------------------------------------------------------------------- cape */
  cape: buildTemplate({
    name: "cape",
    note: "a cape: two flared panels on a neck band — the dataset has no cape, so the flare is the skirt's",
    reference: REFERENCE,
    cut: { cape_front: 2, cape_back: 2, neckband: 1 },
    fold: ["cape_front", "cape_back"],
    panels: {
      cape_front: { ...skirtHalf({ waist: 11, flare: 30, drop: 68 }), translation: [0, 32, 9] },
      cape_back: { ...skirtHalf({ waist: 11.5, flare: 30, drop: 68 }), translation: [0, 32, -9] },
      neckband: { ...band(46, 3.6), translation: [0, 40, 0] },
    },
    stitches: [
      [["cape_front", "waistC>waistS"], ["neckband", "a>b"]],
      [["cape_front", "waistS>hemS"], ["cape_back", "waistS>hemS"]],
    ],
    order: ["wideness", "skirt_length", "waist_wideness"],
    parameters: {
      wideness: {
        type: "length",
        value: 1,
        range: [0.5, 3],
        influence: [...widen("cape_front", SKIRT_CHAIN), ...widen("cape_back", SKIRT_CHAIN)],
      },
      skirt_length: {
        type: "additive_length",
        value: 0,
        range: [-48, 90],
        influence: [
          { panel: "cape_front", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "cape_front", at: ["hemS>hemC"], direction: "end", along: [0, 1] },
          { panel: "cape_back", at: ["waistS>hemS"], direction: "end", along: [0, 1] },
          { panel: "cape_back", at: ["hemS>hemC"], direction: "end", along: [0, 1] },
        ],
      },
      waist_wideness: {
        type: "length",
        value: 1,
        range: [0.6, 2.2],
        influence: [
          { panel: "cape_front", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
          { panel: "cape_back", at: ["waistC>waistS"], direction: "end", along: [1, 0] },
          { panel: "neckband", at: ["a>b"], direction: "end", along: [1, 0] },
        ],
      },
    },
  }),
});

export function templateFor(kind) {
  return TEMPLATES[KIND_TEMPLATE[kind] || "tee"];
}

export default TEMPLATES;
