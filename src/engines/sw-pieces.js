/**
 * SewFormer's pieces and its parameter influences: the shapes a template is made of.
 *
 * A template in the upstream format is vertices, edges and a parameter list; a parameter list is a
 * set of *influences* — "move this end of this edge along this axis". Those two vocabularies are
 * here, apart from the templates themselves (`sw-templates.js`), because every template reuses them
 * and none of them is about a particular garment.
 *
 * The shapes are drafted for this page on a 92 cm bust / 74 cm waist / 95 cm hip reference body, y
 * up, half panels starting at x = 0 on the fold. Nothing here is copied from `sail-sg/sewformer`,
 * which publishes no licence: see the header of `sw-templates.js`.
 */

/**
 * A half bodice: hem at y = 0, shoulder line at y = `length`, centre line on the fold at x = 0.
 *
 * `armDepth` is the armscye depth — shoulder to underarm — which is the one measurement that decides
 * where the armhole starts, so it is named rather than folded into the side seam.
 */
export const bodiceHalf = ({
  hem,
  side,
  length,
  armDepth,
  neckHalf,
  neckDrop,
  shoulderIn = 5.5,
  armBow = -0.2,
  neckBow = 0.18,
  back = false,
}) => ({
  verts: {
    hemC: [0, 0],
    hemS: [hem, 0],
    side: [side, length - armDepth],
    sh: [side - shoulderIn, length - 4],
    neckS: [neckHalf, length - 2],
    neckC: [0, length - 2 - neckDrop],
  },
  loop: [
    ["hemC", "hemS"],
    ["hemS", "side"],
    ["side", "sh", [0.5, armBow]],
    ["sh", "neckS"],
    ["neckS", "neckC", [0.5, back ? -0.06 : neckBow]],
    ["neckC", "hemC"],
  ],
});

/** A sleeve: the cap is one bowed edge from `topOut` back to `topIn`, as the dataset draws it. */
export const sleeve = ({ cap = 12, length = 15, hem = 10.5, bow = 0.5 }) => ({
  verts: {
    hemIn: [-hem, 0],
    hemOut: [hem, 0],
    topOut: [cap, length],
    topIn: [-cap, length],
  },
  loop: [
    ["hemIn", "hemOut"],
    ["hemOut", "topOut"],
    ["topOut", "topIn", [0.5, bow]],
    ["topIn", "hemIn"],
  ],
});

/** An A-line skirt half from the waist down: the hem is wider than the waist by `flare`. */
export const skirtHalf = ({ waist, flare, drop }) => ({
  verts: {
    waistC: [0, 0],
    waistS: [waist, 0],
    hemS: [waist + flare, -drop],
    hemC: [0, -drop - 2],
  },
  loop: [
    ["waistC", "waistS"],
    ["waistS", "hemS"],
    ["hemS", "hemC"],
    ["hemC", "waistC"],
  ],
});

/** A trouser quarter: waist at the top, crotch at the centre bottom, one leg down to the hem. */
export const trouserQuarter = ({ waist, hip, drop, hemOut, hemIn, crotch, crotchBow = 0.12 }) => ({
  verts: {
    waistC: [0, 0],
    waistS: [waist, -1],
    hip: [hip, -drop],
    hemOut: [hemOut, -92],
    hemIn: [hemIn, -92],
    crotch: [0, -crotch],
  },
  loop: [
    ["waistC", "waistS"],
    ["waistS", "hip"],
    ["hip", "hemOut"],
    ["hemOut", "hemIn"],
    ["hemIn", "crotch", [0.5, crotchBow]],
    ["crotch", "waistC"],
  ],
});

/**
 * A jumpsuit quarter: one side of a jumpsuit from the shoulder to the ankle.
 *
 * A jumpsuit is not a bodice with trousers buttoned on — it is cut as one side, the centre front and
 * centre back running from the neck to the crotch in an unbroken seam. That is also what makes the
 * sewn view come out right: a side panel is a *half*, so the front view is two of them and the back
 * view is the other two, with no bodice stacked on top of a leg.
 */
export const jumpsuitQuarter = ({ ankle = 3, hem = 14, knee = 17, hip = 21, side = 22, shoulder = 17, neckHalf = 7.5, neckDrop = 5, crotch = 28 }) => ({
  verts: {
    ankleIn: [ankle, 0],
    ankleOut: [hem, 0],
    kneeOut: [knee, 30],
    hipOut: [hip, 60],
    underarm: [side, 78],
    sh: [shoulder, 96],
    neckS: [neckHalf, 98],
    neckC: [0, 98 - neckDrop],
    crotch: [0, crotch],
  },
  loop: [
    ["ankleIn", "ankleOut"],
    ["ankleOut", "kneeOut"],
    ["kneeOut", "hipOut"],
    ["hipOut", "underarm"],
    ["underarm", "sh", [0.5, 0.12]],
    ["sh", "neckS"],
    ["neckS", "neckC", [0.5, 0.18]],
    ["neckC", "crotch"],
    ["crotch", "ankleIn", [0.5, 0.1]],
  ],
});

/** A band, cut once: the waist of a skirt or trouser, the neck of a cape. */
export const band = (width, height) => ({
  verts: { a: [0, 0], b: [width, 0], c: [width, height], d: [0, height] },
  loop: [
    ["a", "b"],
    ["b", "c"],
    ["c", "d"],
    ["d", "a"],
  ],
});

/** A hood half: centre front on the fold, crown at the top. */
export const hoodHalf = () => ({
  verts: { c0: [0, 0], c1: [15, 0], c2: [13, 22], c3: [0, 26] },
  loop: [
    ["c0", "c1"],
    ["c1", "c2"],
    ["c2", "c3", [0.5, 0.12]],
    ["c3", "c0"],
  ],
});

/* --------------------------------------------------------------- the influences */

/* Widening: the format scales a vertex along an axis about a *pivot*, so width has to be scaled
 * from the centre line, one vertex at a time, along the run of edges that leads away from it. Each
 * prefix of that run names the next vertex to move, pivoting on the centre-line vertex it starts
 * from — which is how a half panel narrows as a whole instead of only at the hem. */
export const widen = (panel, chain) =>
  chain.map((_, i) => ({ panel, at: chain.slice(0, i + 1), direction: "end", along: [1, 0] }));

/* the run of edges a half bodice takes from its hem corner up to the neck */
export const BODICE_CHAIN = ["hemC>hemS", "hemS>side", "side>sh", "sh>neckS"];
/* and a skirt or cape, from the waist corner down to the hem */
export const SKIRT_CHAIN = ["waistC>waistS", "waistS>hemS"];
/* a trouser quarter, from the waist corner down the outseam */
export const PANT_CHAIN = ["waistC>waistS", "waistS>hip", "hip>hemOut"];
/* a jumpsuit side, from the neck down the centre to the crotch and out along the leg */
export const JUMPSUIT_CHAIN = ["neckC>crotch", "crotch>ankleIn", "ankleIn>ankleOut", "ankleOut>kneeOut", "kneeOut>hipOut"];

/* Lengthening a half panel: both hem corners have to come down, and they sit on two different
 * edges — the centre line and the side seam — so the parameter names both. */
export const hemDown = (panel, centre = "neckC>hemC", side = "hemS>side") => [
  { panel, at: [centre], direction: "end", along: [0, -1] },
  { panel, at: [side], direction: "start", along: [0, -1] },
];

/* Widening a half panel: the hem corner goes out along the hem, and the underarm follows a little. */
export const hemOut = (panel, hem = "hemC>hemS", side = "hemS>side") => [
  { panel, at: [hem], direction: "end", along: [1, 0] },
  { panel, at: [side], direction: "end", along: [1, 0] },
];

/* Lengthening a sleeve: its two side seams each carry one hem corner. */
export const sleeveDown = (panel) =>
  panel
    ? [
        { panel, at: ["hemOut>topOut"], direction: "start", along: [0, -1] },
        { panel, at: ["topIn>hemIn"], direction: "end", along: [0, -1] },
      ]
    : [];

export const sleeveOut = (panel) => (panel ? [{ panel, at: ["hemIn>hemOut"], direction: "start", along: [1, 0] }] : []);

