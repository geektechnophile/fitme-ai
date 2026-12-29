import { draft } from "./blocks.js";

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

/** Inner first, outer second — part of the deterministic seed so the rack never shuffles. */
const LAYER_ORDER = { inner: 0, outer: 1 };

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
    const measure = {
      ...measurements(kind, figure),
      ease_cm: layerId === "outer" ? 12 : 6,
      sa_cm: layerId === "outer" ? 1.5 : 1.0,
    };
    const panels = draft(kind, measure);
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
        `${panels.length} pattern pieces, ${panels.reduce((n, p) => n + p.count, 0)} cut parts`,
        layerId === "outer" ? "interfaced front edge, 1.5 cm allowance" : "soft finish, 1.0 cm allowance",
        `${fabric.gsm} gsm ${fabric.name}${fabric.stretch ? `, ${fabric.stretch}% stretch` : ""}`,
      ],
      measurements: measure,
      pattern: { panels },
    };
  });
}

export function garmentById(figureId, layerId, garmentId) {
  return garmentsFor(figureId, layerId).find((g) => g.id === garmentId) || null;
}
