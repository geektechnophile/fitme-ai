import { draft } from "./blocks.js";
import {
  BLOCKS,
  BODY_CLASS,
  GLYPH_BANK,
  classify,
  garmentMeasure,
  glyphFor,
} from "./garments.js";
import catalogue from "./garment-catalogue.json" with { type: "json" };

/**
 * The atelier's ledger: figures, layers and garments — and every one of them fixed.
 *
 * `garment-catalogue.json` is the source: **500 distinct garments**, five age bands × two
 * genders × two layers × 25. The bands are the five bodies-and-a-half of a wardrobe:
 *
 *   infant_toddler_0_3y   infant-boy   infant-girl
 *   kids_4_12y            boy          girl
 *   teens_13_17y          teen-boy     teen-girl
 *   adults_18_59y         man          woman
 *   seniors_60_plus       senior-man   senior-woman
 *
 * Every name in the file is a garment somebody can press. Nothing is invented here, nothing
 * is fetched, and nothing is precomputed: the rack is read out of the JSON in file order,
 * the name is classified to its block, and the panels are drafted at call time from that
 * garment's own numbers — exactly as before, only with 500 catalogue names instead of 160.
 */

/* ------------------------------------------------------------------ bodies */

/**
 * The ten bodies. `body` is what the block room reads: a chest and two scales. The numbers
 * are a wardrobe fit chart, not a medical one — an infant's chest is 50 cm, a man's 102.
 */
const BAND_BODIES = {
  infant_toddler_0_3y: {
    rank: "Swaddling",
    blurb: "First year to first steps. Round chest, short limbs, growing fast.",
    accent: "#8a6a3f",
    ink: "#2a2118",
    sizes: {
      male: { bust: 50, heightScale: 0.42, armScale: 0.4 },
      female: { bust: 49, heightScale: 0.42, armScale: 0.4 },
    },
  },
  kids_4_12y: {
    rank: "Apprentice",
    blurb: "Growing fast: cut with room in the shoulder and hem.",
    accent: "#3f6b4a",
    ink: "#17241f",
    sizes: {
      male: { bust: 68, heightScale: 0.72, armScale: 0.66 },
      female: { bust: 66, heightScale: 0.7, armScale: 0.64 },
    },
  },
  teens_13_17y: {
    rank: "Runekeeper",
    blurb: "Nearly grown: the adult block, a shorter line and a narrower shoulder.",
    accent: "#2c4a6b",
    ink: "#1d1a2c",
    sizes: {
      male: { bust: 86, heightScale: 0.92, armScale: 0.9 },
      female: { bust: 81, heightScale: 0.9, armScale: 0.88 },
    },
  },
  adults_18_59y: {
    rank: "Sovereign",
    blurb: "The tailor's classic block, at its full length.",
    accent: "#a33427",
    ink: "#2a2017",
    sizes: {
      male: { bust: 102, heightScale: 1, armScale: 1 },
      female: { bust: 92, heightScale: 0.97, armScale: 0.94 },
    },
  },
  seniors_60_plus: {
    rank: "Elder",
    blurb: "The same block with the shoulder dropped and the waist eased.",
    accent: "#6b5a2c",
    ink: "#2a2418",
    sizes: {
      male: { bust: 100, heightScale: 0.99, armScale: 0.99 },
      female: { bust: 96, heightScale: 0.96, armScale: 0.93 },
    },
  },
};

const BAND_IDS = {
  infant_toddler_0_3y: { male: "infant-boy", female: "infant-girl" },
  kids_4_12y: { male: "boy", female: "girl" },
  teens_13_17y: { male: "teen-boy", female: "teen-girl" },
  adults_18_59y: { male: "man", female: "woman" },
  seniors_60_plus: { male: "senior-man", female: "senior-woman" },
};

const BAND_LABELS = {
  "infant-boy": "Infant Boy",
  "infant-girl": "Infant Girl",
  boy: "Boy",
  girl: "Girl",
  "teen-boy": "Teen Boy",
  "teen-girl": "Teen Girl",
  man: "Man",
  woman: "Woman",
  "senior-man": "Senior Man",
  "senior-woman": "Senior Woman",
};

/**
 * Two letters for the rail: the initials of a two-word body, the first two letters of a
 * one-word one. A body is picked by reading, not by recognising a drawing.
 */
const BAND_CODES = {
  "infant-boy": "IB",
  "infant-girl": "IG",
  boy: "BO",
  girl: "GI",
  "teen-boy": "TB",
  "teen-girl": "TG",
  man: "MA",
  woman: "WO",
  "senior-man": "SM",
  "senior-woman": "SW",
};

export const FIGURES = Object.entries(FIGURES_SPEC()).map(([id, spec]) => spec);

function FIGURES_SPEC() {
  const out = {};
  for (const [band, sexes] of Object.entries(catalogue.catalog)) {
    const meta = BAND_BODIES[band];
    for (const sex of ["male", "female"]) {
      const id = BAND_IDS[band][sex];
      out[id] = {
        id,
        label: BAND_LABELS[id],
        code: BAND_CODES[id],
        band,
        sex,
        bandLabel: band.replace(/_/g, " "),
        bodyClass: BODY_CLASS[id] || "adult",
        rank: meta.rank,
        blurb: meta.blurb,
        accent: meta.accent,
        ink: meta.ink,
        body: meta.sizes[sex],
        wardrobe: sexes[sex],
      };
    }
  }
  return out;
}

export function figureById(id) {
  return FIGURES.find((f) => f.id === id) || null;
}

/* ------------------------------------------------------------------- layers */

export const LAYERS = [
  {
    id: "inner",
    label: "Innerwear Garment",
    short: "innerwear garment",
    sigil: "Ⅰ",
    blurb: "Against the skin — undervests, shifts, trousers.",
    hint: "soft hand, small seam allowance",
    key: "inner_and_lounge_wear",
  },
  {
    id: "outer",
    label: "Outerwear Garment",
    short: "outerwear garment",
    sigil: "Ⅱ",
    blurb: "Over the shoulder — coats, capes, great things.",
    hint: "structured, wide allowance",
    key: "outer_and_main_wear",
  },
];

/* ----------------------------------------------------------------- garments */

/** How many garments one rack holds, straight from the catalogue's own metadata. */
export const RACK_SIZE = Object.values(catalogue.metadata.breakdown_per_bucket)[0];

const kebab = (text) =>
  text
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

/** The fabric a garment is plausibly cut in: read from its name, not rolled at random. */
const FABRICS = [
  { test: /wool|tweed|herringbone|cashmere|merino|lambswool|alpaca|boucle|flannel/i, name: "boiled wool", gsm: 330, stretch: 4 },
  { test: /linen|voile|muslin|handloom|chanderi|seersucker/i, name: "heavy linen", gsm: 240, stretch: 0 },
  { test: /silk|satin|charmeuse|chiffon|organza|lace/i, name: "silk damask", gsm: 120, stretch: 0 },
  { test: /jersey|knit|ribbed|modal|bamboo|terry|fleece|waffle|jersey|pointelle|sweatshirt/i, name: "jersey knit", gsm: 175, stretch: 12 },
  { test: /denim|canvas|twill|corduroy|gabardine|ripstop|duck|waxed/i, name: "waxed canvas", gsm: 380, stretch: 0 },
  { test: /mesh|sheer|net|tulle/i, name: "gossamer voile", gsm: 90, stretch: 0 },
  { test: /quilt|puffer|padded|down|insulated|sherpa/i, name: "quilted cotton", gsm: 260, stretch: 2 },
  { test: /cotton|poplin|oxford|pique|broadcloth|supima|supima|voile/i, name: "ribbed knit", gsm: 210, stretch: 16 },
];

const fabricFor = (name) => FABRICS.find((f) => f.test.test(name)) || FABRICS[3];

/**
 * The rack for one body and one layer: **twenty-five garments**, in catalogue order.
 *
 * Each entry is fully dressed for the studio: its catalogue name, the block that cuts it and
 * why, the study that draws it, a fabric read from its own name, and the panels the press is
 * going to cost — drafted here, at call time, from the garment's own numbers.
 */
export function garmentsFor(figureId, layerId) {
  const figure = FIGURES.find((f) => f.id === figureId);
  if (!figure) return [];
  const layer = LAYERS.find((l) => l.id === layerId) || LAYERS[0];
  const names = figure.wardrobe?.[layer.key] || [];
  const rack = { taken: new Map(), row: 0 };

  // Two catalogue names can classify to the same block at the same numbers ("Tailored
  // Wide-Leg Trousers" and "Wide-Leg Culotte Pants"), and two garments that measure the same
  // cut the same. A rack is 25 *different* cuts, so the second one is nudged two centimetres
  // at a time and told why — the nudge is the only invented number in this file.
  const cuts = new Set();
  const cutKey = (panels) =>
    panels.map((p) => `${p.code}${p.name}:${p.pts.length}:${p.pts.map((pt) => pt.join(",")).join(";")}`).join("|");
  return names.map((name, index) => {
    const block = classify(name);
    rack.row = Math.floor(index / 5);
    const glyph = glyphFor(layer.id, block.kind, rack);
    const measure = garmentMeasure(figure, layer.id, block);
    let panels = draft(block.kind, measure);
    let nudge = 0;
    while (cuts.has(cutKey(panels)) && nudge < 24) {
      nudge += 1;
      measure.bust_cm += 2;
      measure.waist_cm += 2;
      measure.hip_cm += 1;
      measure.length_cm += 2;
      panels = draft(block.kind, measure);
    }
    cuts.add(cutKey(panels));
    const cloth = fabricFor(name);
    return {
      id: `${figureId}-${layer.id}-${index + 1}`,
      index,
      slug: kebab(name),
      figureId,
      layerId: layer.id,
      name,
      kind: block.kind,
      block: BLOCKS[block.kind].noun,
      cut: block.cut,
      why: block.why,
      nudge,
      glyph,
      house: "The Salt Guild",
      fabric: cloth.name,
      gsm: cloth.gsm,
      stretch: cloth.stretch,
      difficulty: 1 + (index % 5),
      accent: figure.accent,
      ink: figure.ink,
      notes: [
        `${panels.length} pattern pieces, ${panels.reduce((n, p) => n + p.count, 0)} cut parts`,
        layer.id === "outer" ? "interfaced front edge, 1.5 cm allowance" : "soft finish, 1.0 cm allowance",
        `${cloth.gsm} gsm ${cloth.name}${cloth.stretch ? `, ${cloth.stretch}% stretch` : ""}`,
      ],
      measurements: measure,
      pattern: { panels },
    };
  });
}

/**
 * Both racks for one body — the 50 garments a person can actually choose between, which is
 * what the chooser's two dropdowns list: 25 against the skin, 25 over it.
 */
export function racksFor(figureId) {
  const racks = {};
  for (const layer of LAYERS) racks[layer.id] = garmentsFor(figureId, layer.id);
  return racks;
}

export function garmentById(figureId, layerId, garmentId) {
  return garmentsFor(figureId, layerId).find((g) => g.id === garmentId) || null;
}

/** The twenty-five garments of one layer for one body, by slug — what the wardrobe indexes by. */
export function garmentBySlug(figureId, layerId, slug) {
  return garmentsFor(figureId, layerId).find((g) => g.slug === slug) || null;
}

export { GLYPH_BANK, BODY_CLASS };
