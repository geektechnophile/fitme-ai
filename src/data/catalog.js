/**
 * The atelier's ledger: figures, layers and garments.
 *
 * Everything here is DUMMY DATA on purpose (requirement 6): the page runs with no
 * backend at all. The shapes are deterministic - the same figure + layer + index
 * always yields the same names, fabrics and panel layout - so a screenshot taken
 * today can be reproduced tomorrow, and `mockApi.js` can log a believable request.
 */

/* ------------------------------------------------------------------ figures */

export const FIGURES = [
  {
    id: "man",
    label: "Man",
    kind: "man",
    rank: "Sovereign",
    blurb: "Broad shoulder, long line. The tailor's classic block.",
    accent: "#a33427",
    ink: "#2a2017",
  },
  {
    id: "woman",
    label: "Woman",
    kind: "woman",
    rank: "Enchantress",
    blurb: "Shaped waist, curved hip. Darts do the work here.",
    accent: "#7b3f6b",
    ink: "#2a1720",
  },
  {
    id: "boy",
    label: "Boy",
    kind: "boy",
    rank: "Apprentice",
    blurb: "Growing fast: cut with room in the shoulder and hem.",
    accent: "#3f6b4a",
    ink: "#17241f",
  },
  {
    id: "girl",
    label: "Girl",
    kind: "girl",
    rank: "Runekeeper",
    blurb: "Small frame, generous swing. Skirts that can run.",
    accent: "#2c4a6b",
    ink: "#1d1a2c",
  },
];

/* ------------------------------------------------------------------- layers */

export const LAYERS = [
  {
    id: "inner",
    label: "Inner Layer",
    sigil: "Ⅰ",
    blurb: "Against the skin — tunics, base robes, trousers.",
    hint: "soft hand, small seam allowance",
  },
  {
    id: "outer",
    label: "Outer Layer",
    sigil: "Ⅱ",
    blurb: "Over the shoulder — coats, capes, great things.",
    hint: "structured, wide allowance",
  },
];

/* ------------------------------------------------------------ kind catalogue */

const KIND_SETS = {
  inner: ["tee", "shirt", "robe", "dress", "vest", "trousers", "skirt", "jumpsuit", "shorts", "hoodie"],
  outer: ["coat", "cape", "robe", "vest", "hoodie", "shirt", "jumpsuit", "trousers", "dress", "tee"],
};

const NOUNS = {
  tee: "Tunic Tee",
  shirt: "Court Shirt",
  robe: "Ritual Robe",
  dress: "Gown",
  vest: "Waistcoat",
  trousers: "Trousers",
  skirt: "Circle Skirt",
  jumpsuit: "Working Suit",
  shorts: "Ranger Shorts",
  hoodie: "Hearth Hood",
  coat: "Greatcoat",
  cape: "Cloak",
};

const ADJECTIVES = {
  woman: ["Moonlit", "Thornbound", "Velvet", "Ember", "Starlit", "Ivory", "Hexed", "Lark", "Ashen", "Gilded"],
  man: ["Ironwood", "Warden's", "Gravelled", "Oathbound", "Cinder", "Old Road", "Lantern", "Saltmarsh", "Gallows", "Brass"],
  boy: ["Quickfoot", "Pebble", "Kettle", "Whistle", "Rook's", "Tinder", "Sprout", "Copper", "Fen", "Hop"],
  girl: ["Rune", "Dawn", "Petal", "Tinsel", "Moth", "Rain", "Cinder", "Lull", "Bramble", "Star"],
};

const FABRICS = [
  { name: "heavy linen", gsm: 240, stretch: 0 },
  { name: "boiled wool", gsm: 330, stretch: 4 },
  { name: "silk damask", gsm: 120, stretch: 0 },
  { name: "jersey knit", gsm: 175, stretch: 12 },
  { name: "waxed canvas", gsm: 380, stretch: 0 },
  { name: "gossamer voile", gsm: 90, stretch: 0 },
  { name: "quilted cotton", gsm: 260, stretch: 2 },
  { name: "ribbed knit", gsm: 210, stretch: 16 },
];

const HOUSES = ["House Vell", "The Salt Guild", "Order of the Loom", "Greyfen Atelier", "The Ember Court"];

/* --------------------------------------------------------------- panel maths */

/** A plain polygon: coarse on purpose, this is a sketch, not a solved block. */
const poly = (...points) => points;
const rect = (w, h) => poly([0, 0], [w, 0], [w, h], [0, h]);

function bodiceFront(w = 118, h = 196, neck = 30, waist = 0.86) {
  return poly(
    [0, 0],
    [w, 0],
    [w, h * 0.34 - 10],
    [w - 4, h * 0.34],
    [w - 2, h * 0.62],
    [w * waist, h * 0.72],
    [w * waist, h],
    [0, h],
    [0, h * 0.72],
    [w * 0.14, h * 0.72],
    [neck, h * 0.06],
    [0, h * 0.04]
  );
}

function bodiceBack(w = 118, h = 198, neck = 34) {
  return poly(
    [0, 0],
    [neck, 0],
    [w - neck, 0],
    [w, h * 0.05],
    [w, h * 0.3],
    [w - 3, h * 0.34],
    [w - 1, h * 0.62],
    [w * 0.88, h * 0.74],
    [w * 0.88, h],
    [0, h],
    [0, h * 0.74],
    [w * 0.12, h * 0.74],
    [0, h * 0.62]
  );
}

function sleeve(len = 150, cap = 34, wrist = 26) {
  return poly(
    [0, cap],
    [cap * 0.55, cap * 0.3],
    [cap * 1.2, 0],
    [cap * 1.8, cap * 0.3],
    [cap * 2.1, cap],
    [cap * 2.1 - wrist * 0.15, len],
    [cap * 0.4 - wrist * 0.1, len],
    [0, cap]
  );
}

function skirtPanel(w = 132, waist = 40, h = 210, flare = 1) {
  const half = (w - waist) / 2;
  return poly(
    [0, 0],
    [waist, 0],
    [waist, 26],
    [waist + half * flare + 6, h],
    [0, h],
    [0, 26]
  );
}

function legPanel(w = 74, h = 250, taper = 0.62, rise = 42) {
  return poly(
    [0, 0],
    [w, 0],
    [w, rise],
    [w + 6, h * 0.6],
    [w * taper + 8, h],
    [w * taper - 14, h],
    [w * 0.36, h * 0.62],
    [0, rise]
  );
}

function hoodHalf(w = 96, h = 92) {
  return poly([0, h], [w * 0.1, h * 0.55], [w * 0.42, h * 0.12], [w, h * 0.18], [w, h * 0.86], [0, h]);
}

function trapezoid(top = 90, bottom = 150, h = 200) {
  const d = (bottom - top) / 2;
  return poly([0, 0], [top, 0], [top + d, h], [-d, h]);
}

function capePanel(w = 128, h = 214) {
  return poly([0, 0], [w, 0], [w, 50], [w + 26, h], [-26, h], [0, 50]);
}

/* ------------------------------------------------------------------ patterns */

const LAYER_ORDER = { inner: 0, outer: 1 };

function patternFor(kind, layer) {
  const thin = layer === "inner";
  switch (kind) {
    case "tee":
      return {
        panels: [
          { name: "bodice_front", label: "BODICE FRONT", count: thin ? 1 : 2, onFold: true, pts: bodiceFront(116, 188, 30) },
          { name: "bodice_back", label: "BODICE BACK", count: 1, onFold: true, pts: bodiceBack(116, 190) },
          { name: "sleeve", label: "SHORT SLEEVE", count: 2, pts: sleeve(64, 30, 24) },
          { name: "neckband", label: "NECKBAND", count: 1, onFold: true, pts: rect(120, 12) },
        ],
      };
    case "shirt":
      return {
        panels: [
          { name: "front", label: "SHIRT FRONT", count: 2, pts: bodiceFront(104, 200, 26) },
          { name: "back", label: "SHIRT BACK", count: 1, onFold: true, pts: bodiceBack(112, 204) },
          { name: "sleeve", label: "SLEEVE", count: 2, pts: sleeve(168, 34, 24) },
          { name: "collar", label: "COLLAR BAND", count: 2, pts: trapezoid(74, 96, 26) },
          { name: "cuff", label: "CUFF", count: 2, pts: rect(54, 22) },
        ],
      };
    case "robe":
      return {
        panels: [
          { name: "front", label: "ROBE FRONT", count: 2, pts: bodiceFront(112, 216, 30) },
          { name: "back", label: "ROBE BACK", count: 1, onFold: true, pts: bodiceBack(120, 218) },
          { name: "skirt", label: "ROBE SKIRT", count: 2, pts: skirtPanel(140, 52, 230, 0.7) },
          { name: "sleeve", label: "WIDE SLEEVE", count: 2, pts: sleeve(176, 32, 34) },
          { name: "sash", label: "SASH", count: 1, onFold: true, pts: rect(180, 26) },
        ],
      };
    case "dress":
      return {
        panels: [
          { name: "bodice_front", label: "BODICE FRONT", count: 1, onFold: true, pts: bodiceFront(108, 168, 32, 0.8) },
          { name: "bodice_back", label: "BODICE BACK", count: 1, onFold: true, pts: bodiceBack(108, 170, 36) },
          { name: "skirt_front", label: "SKIRT FRONT", count: 1, onFold: true, pts: skirtPanel(126, 44, 232, 1.25) },
          { name: "skirt_back", label: "SKIRT BACK", count: 1, onFold: true, pts: skirtPanel(126, 44, 234, 1.25) },
          { name: "sleeve", label: "CAP SLEEVE", count: 2, pts: sleeve(46, 30, 22) },
        ],
      };
    case "vest":
      return {
        panels: [
          { name: "front", label: "VEST FRONT", count: 2, pts: bodiceFront(102, 176, 24) },
          { name: "back", label: "VEST BACK", count: 1, onFold: true, pts: bodiceBack(108, 178) },
          { name: "facing", label: "ARMHOLE FACING", count: 2, pts: rect(16, 86) },
        ],
      };
    case "trousers":
      return {
        panels: [
          { name: "leg_front", label: "LEG FRONT", count: 2, pts: legPanel(78, 262, 0.6, 46) },
          { name: "leg_back", label: "LEG BACK", count: 2, pts: legPanel(82, 264, 0.64, 54) },
          { name: "waistband", label: "WAISTBAND", count: 1, onFold: true, pts: rect(148, 34) },
          { name: "pocket", label: "POCKET BAG", count: 2, pts: poly([0, 0], [64, 0], [58, 84], [10, 92]) },
        ],
      };
    case "skirt":
      return {
        panels: [
          { name: "front", label: "SKIRT FRONT", count: 1, onFold: true, pts: skirtPanel(124, 46, 236, 1.4) },
          { name: "back", label: "SKIRT BACK", count: 1, onFold: true, pts: skirtPanel(124, 46, 238, 1.4) },
          { name: "waistband", label: "WAISTBAND", count: 1, onFold: true, pts: rect(132, 36) },
        ],
      };
    case "jumpsuit":
      return {
        panels: [
          { name: "bodice_front", label: "BODICE FRONT", count: 1, onFold: true, pts: bodiceFront(104, 158, 28) },
          { name: "bodice_back", label: "BODICE BACK", count: 1, onFold: true, pts: bodiceBack(104, 160) },
          { name: "leg_front", label: "LEG FRONT", count: 2, pts: legPanel(68, 216, 0.66, 40) },
          { name: "leg_back", label: "LEG BACK", count: 2, pts: legPanel(72, 218, 0.7, 48) },
          { name: "sleeve", label: "SLEEVE", count: 2, pts: sleeve(108, 32, 22) },
        ],
      };
    case "shorts":
      return {
        panels: [
          { name: "leg_front", label: "SHORT FRONT", count: 2, pts: legPanel(80, 128, 0.82, 44) },
          { name: "leg_back", label: "SHORT BACK", count: 2, pts: legPanel(84, 132, 0.86, 52) },
          { name: "waistband", label: "WAISTBAND", count: 1, onFold: true, pts: rect(150, 34) },
        ],
      };
    case "hoodie":
      return {
        panels: [
          { name: "front", label: "HOODIE FRONT", count: 1, onFold: true, pts: bodiceFront(120, 196, 32) },
          { name: "back", label: "HOODIE BACK", count: 1, onFold: true, pts: bodiceBack(120, 200) },
          { name: "hood_side", label: "HOOD SIDE", count: 2, pts: hoodHalf() },
          { name: "sleeve", label: "SLEEVE", count: 2, pts: sleeve(156, 34, 26) },
          { name: "cuff", label: "CUFF / HEM BAND", count: 2, pts: rect(88, 22) },
        ],
      };
    case "coat":
      return {
        panels: [
          { name: "coat_front", label: "COAT FRONT", count: 2, pts: bodiceFront(128, 248, 34) },
          { name: "coat_back", label: "COAT BACK", count: 1, onFold: true, pts: bodiceBack(136, 252) },
          { name: "lapel", label: "LAPEL", count: 2, pts: trapezoid(30, 62, 118) },
          { name: "sleeve", label: "COAT SLEEVE", count: 2, pts: sleeve(186, 40, 30) },
          { name: "belt", label: "BELT", count: 1, pts: rect(196, 32) },
        ],
      };
    case "cape":
    default:
      return {
        panels: [
          { name: "cape", label: "CAPE PANEL", count: 2, pts: capePanel(128, 226) },
          { name: "hood", label: "HOOD HALF", count: 2, pts: hoodHalf(104, 104) },
          { name: "clasp", label: "CLASP TAB", count: 2, pts: rect(34, 18) },
        ],
      };
  }
}

/* ------------------------------------------------------------- measurements */

/**
 * Body measurements for the drafted block. These are the numbers printed on the
 * pattern sheet, so they have to be plausible per kind: a vest is short, a cape has
 * no sleeve, a skirt's hem sweeps far wider than its hip.
 */
function measurements(kind, figure) {
  const base = { man: 102, woman: 92, boy: 68, girl: 66 }[figure.kind];
  const add = { dress: 0, coat: 14, cape: 26, robe: 10, tee: 8, shirt: 6, vest: 2, trousers: 0, skirt: 0, jumpsuit: 2, shorts: 0, hoodie: 12 }[kind] ?? 4;
  const bust = base + add;
  const length = { dress: 118, coat: 112, cape: 96, robe: 132, tee: 66, shirt: 74, vest: 62, trousers: 102, skirt: 72, jumpsuit: 142, shorts: 46, hoodie: 70 }[kind] ?? 80;
  const sleeve = { tee: 22, shirt: 60, robe: 58, dress: 14, vest: 6, trousers: 0, skirt: 0, jumpsuit: 60, shorts: 0, hoodie: 60, coat: 62, cape: 0 }[kind] ?? 32;
  const hemSweep = { skirt: 1.62, dress: 1.48, cape: 2.1, robe: 1.5, coat: 1.2, hoodie: 1.08 }[kind] ?? 1.04;
  return {
    bust_cm: bust,
    waist_cm: Math.round(base * 0.78 + add),
    hip_cm: Math.round(base * 1.04 + add),
    length_cm: length,
    sleeve_cm: sleeve,
    shoulder_cm: Math.round(base * 0.44),
    hem_cm: Math.round(bust * hemSweep),
  };
}

/* --------------------------------------------------------------------- seed */

function lcg(seed) {
  let s = seed % 2147483647;
  if (s <= 0) s += 2147483646;
  return () => {
    s = (s * 16807) % 2147483647;
    return (s - 1) / 2147483646;
  };
}

/* ----------------------------------------------------------------- garments */

export function garmentsFor(figureId, layerId) {
  const figure = FIGURES.find((f) => f.id === figureId);
  if (!figure) return [];
  const kinds = KIND_SETS[layerId] || KIND_SETS.inner;
  const rand = lcg(
    figureId.split("").reduce((a, c) => a + c.charCodeAt(0), 0) * 97 +
      (LAYER_ORDER[layerId] ?? 0) * 13 +
      7
  );
  const adjectives = ADJECTIVES[figure.kind];

  return kinds.map((kind, index) => {
    const fabric = FABRICS[Math.floor(rand() * FABRICS.length)];
    const house = HOUSES[Math.floor(rand() * HOUSES.length)];
    const adjective = adjectives[(index + (layerId === "outer" ? 3 : 0)) % adjectives.length];
    const noun = NOUNS[kind] || "Garment";
    const pattern = patternFor(kind, layerId);
    const measure = measurements(kind, figure);
    return {
      id: `${figureId}-${layerId}-${kind}-${index}`,
      index,
      figureId,
      layerId,
      kind,
      name: `${adjective} ${noun}`,
      house,
      fabric: fabric.name,
      gsm: fabric.gsm,
      stretch: fabric.stretch,
      difficulty: 1 + Math.floor(rand() * 5),
      accent: figure.accent,
      ink: figure.ink,
      notes: [
        `${pattern.panels.length} pattern pieces, ${pattern.panels.reduce((n, p) => n + p.count, 0)} cut parts`,
        layerId === "outer" ? "interfaced front edge, 1.5 cm allowance" : "soft finish, 1.0 cm allowance",
        `${fabric.gsm} gsm ${fabric.name}${fabric.stretch ? `, ${fabric.stretch}% stretch` : ""}`,
      ],
      measurements: { ...measure, ease_cm: layerId === "outer" ? 12 : 6, sa_cm: layerId === "outer" ? 1.5 : 1.0 },
      pattern,
    };
  });
}

export function garmentById(figureId, layerId, garmentId) {
  return garmentsFor(figureId, layerId).find((g) => g.id === garmentId) || null;
}
