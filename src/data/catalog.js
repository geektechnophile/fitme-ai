import { draft } from "./blocks.js";
import { GARMENT_TABLE, garmentMeasure } from "./garments.js";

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
    label: "Innerwear Garment",
    short: "innerwear garment",
    sigil: "Ⅰ",
    blurb: "Against the skin — undervests, shifts, trousers.",
    hint: "soft hand, small seam allowance",
  },
  {
    id: "outer",
    label: "Outerwear Garment",
    short: "outerwear garment",
    sigil: "Ⅱ",
    blurb: "Over the shoulder — coats, capes, great things.",
    hint: "structured, wide allowance",
  },
];

/* ------------------------------------------------------------------ names */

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

/**
 * The rack for one body and one layer: **twenty garments**, in ledger order.
 *
 * Each entry is fully dressed for the studio: a name, a house, a fabric that is plausible
 * for the layer, and the panels the press is going to cost. Names and fabrics come from a
 * seeded generator so the rack is identical on every run — a screenshot from today can be
 * reproduced tomorrow — while the panels themselves are drafted here, at call time, from
 * the garment's own numbers. Nothing is precomputed and nothing is fetched.
 */
export function garmentsFor(figureId, layerId) {
  const figure = FIGURES.find((f) => f.id === figureId);
  if (!figure) return [];
  const table = GARMENT_TABLE[layerId] || GARMENT_TABLE.inner;
  const rand = lcg(
    figureId.split("").reduce((a, c) => a + c.charCodeAt(0), 0) * 97 +
      (LAYER_ORDER[layerId] ?? 0) * 13 +
      7
  );
  const adjectives = ADJECTIVES[figure.kind];

  return table.map((archetype, index) => {
    const fabric = FABRICS[Math.floor(rand() * FABRICS.length)];
    const house = HOUSES[Math.floor(rand() * HOUSES.length)];
    const adjective = adjectives[index % adjectives.length];
    const measure = garmentMeasure(figure.kind, layerId, archetype);
    const panels = draft(archetype.kind, measure);
    return {
      id: `${figureId}-${layerId}-${archetype.slug}`,
      index,
      slug: archetype.slug,
      figureId,
      layerId,
      kind: archetype.kind,
      cut: archetype.cut,
      name: `${adjective} ${archetype.noun}`,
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

/** The twenty garments of one layer for one body, by slug — what the drawer indexes by. */
export function garmentBySlug(figureId, layerId, slug) {
  return garmentsFor(figureId, layerId).find((g) => g.slug === slug) || null;
}
