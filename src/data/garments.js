/**
 * The garment ledger: twenty garments for each layer, per body.
 *
 * A garment is not a name with a picture attached. It is **a construction block plus a set
 * of measurements**, which is exactly what the pattern room can draft:
 *
 *   kind    which block in `blocks.js` cuts it (tee, shirt, robe, dress, vest, trousers,
 *           skirt, jumpsuit, shorts, hoodie, coat, cape) — twelve constructions, and every
 *           garment here names the one it is cut from, so the sheet and the icons agree.
 *   length  body length in cm before the body's own height scale — a shacket and a
 *           greatcoat are the same coat block at two lengths.
 *   sleeve  sleeve length in cm, 0 for sleeveless. The tee block reads it too, so the
 *           undervest is drafted with an armhole binding, not a short sleeve.
 *   sweep   hem circumference as a multiple of the chest — the difference between a
 *           poncho and a shoulder mantle.
 *   add     how much room the block carries over the bare body.
 *
 * Twenty per layer per body gives 4 × 2 × 20 = **160 garments**, each with its own
 * thumbnail, its own name and its own numbers. Two garments may share a block (three
 * coats are still three coats), but no two may draft the same panels: `npm run smoke`
 * fails if the twenty patterns on a rack are not twenty distinct cuts.
 *
 * `slug` is the identity: it names the icon (`garment/<layer>-<slug>-<body>.png`), the id
 * and the log line, so a rack never reshuffles between runs.
 */

/** Body height scale for the garment's length: a boy wears a short coat, not a cropped one. */
const BODY_SCALE = { man: 1, woman: 0.97, boy: 0.8, girl: 0.78 };

/** Sleeve lengths are absolute, but a child's arm is shorter — same block, shorter sleeve. */
const ARM_SCALE = { man: 1, woman: 0.94, boy: 0.82, girl: 0.8 };

export const BUST_BASE = { man: 102, woman: 92, boy: 68, girl: 66 };

/**
 * The two racks. `noun` is the name the sheet prints; `cut` is the one line the studio log
 * and the docs quote — a plain description of what the block is doing.
 */
export const GARMENT_TABLE = {
  inner: [
    { slug: "undervest", kind: "tee", noun: "Undervest", cut: "knit body, bound armhole", add: 4, length: 64, sleeve: 3, sweep: 1.02 },
    { slug: "field-tee", kind: "tee", noun: "Field Tee", cut: "knit body, short sleeve", add: 8, length: 66, sleeve: 20, sweep: 1.04 },
    { slug: "henley", kind: "tee", noun: "Hearth Henley", cut: "knit body, long narrow sleeve", add: 6, length: 72, sleeve: 56, sweep: 1.03 },
    { slug: "camisole", kind: "vest", noun: "Silk Camisole", cut: "strap front, pointed hem", add: 2, length: 58, sleeve: 0, sweep: 1.02 },
    { slug: "blouse", kind: "shirt", noun: "Court Blouse", cut: "placket front, soft collar", add: 6, length: 68, sleeve: 54, sweep: 1.05 },
    { slug: "shirt", kind: "shirt", noun: "Court Shirt", cut: "placket front, cuffed sleeve", add: 6, length: 78, sleeve: 60, sweep: 1.04 },
    { slug: "tunic", kind: "shirt", noun: "Road Tunic", cut: "placket front, knee length", add: 10, length: 92, sleeve: 40, sweep: 1.08 },
    { slug: "shift", kind: "dress", noun: "Shift Dress", cut: "fitted bodice, narrow skirt", add: 6, length: 96, sleeve: 6, sweep: 1.2 },
    { slug: "gown", kind: "dress", noun: "Gown", cut: "fitted bodice, full skirt", add: 4, length: 128, sleeve: 12, sweep: 1.5 },
    { slug: "circle-skirt", kind: "skirt", noun: "Circle Skirt", cut: "darted panel, curved band", add: 0, length: 72, sleeve: 0, sweep: 1.6 },
    { slug: "trousers", kind: "trousers", noun: "Trousers", cut: "fly front, straight leg", add: 0, length: 102, sleeve: 0, sweep: 1 },
    { slug: "leggings", kind: "trousers", noun: "Leggings", cut: "fly front, narrow leg", add: -6, length: 100, sleeve: 0, sweep: 0.86 },
    { slug: "shorts", kind: "shorts", noun: "Ranger Shorts", cut: "drawcord waist, short leg", add: 0, length: 46, sleeve: 0, sweep: 1.02 },
    { slug: "suit", kind: "jumpsuit", noun: "Working Suit", cut: "bodice joined to legs", add: 2, length: 140, sleeve: 56, sweep: 1.02 },
    { slug: "waistcoat", kind: "vest", noun: "Waistcoat", cut: "deep V front, shaped armhole", add: 4, length: 62, sleeve: 0, sweep: 1.03 },
    { slug: "hood", kind: "hoodie", noun: "Hearth Hood", cut: "raglan sleeve, two-piece hood", add: 8, length: 70, sleeve: 58, sweep: 1.08 },
    { slug: "robe", kind: "robe", noun: "Ritual Robe", cut: "kimono wrap, shawl band", add: 6, length: 130, sleeve: 56, sweep: 1.5 },
    { slug: "stays", kind: "vest", noun: "Boned Stays", cut: "short bodice, deep V", add: 0, length: 44, sleeve: 0, sweep: 1 },
    { slug: "pinafore", kind: "dress", noun: "Bib Pinafore", cut: "bodice over gathered skirt", add: 4, length: 88, sleeve: 0, sweep: 1.3 },
    { slug: "chemise", kind: "robe", noun: "Under Chemise", cut: "loose wrap, wide body", add: 10, length: 118, sleeve: 30, sweep: 1.4 },
  ],
  outer: [
    { slug: "greatcoat", kind: "coat", noun: "Greatcoat", cut: "lapel front, full length", add: 14, length: 112, sleeve: 62, sweep: 1.2 },
    { slug: "carrick", kind: "coat", noun: "Carrick Coat", cut: "lapel front, short skirt", add: 12, length: 88, sleeve: 60, sweep: 1.14 },
    { slug: "stormcoat", kind: "coat", noun: "Storm Coat", cut: "lapel front, long skirt", add: 16, length: 104, sleeve: 60, sweep: 1.18 },
    { slug: "cloak", kind: "cape", noun: "Cloak", cut: "shoulder dart, full sweep", add: 26, length: 96, sleeve: 0, sweep: 2.1 },
    { slug: "mantle", kind: "cape", noun: "Shoulder Mantle", cut: "short cape panel", add: 18, length: 52, sleeve: 0, sweep: 1.7 },
    { slug: "ritual-robe", kind: "robe", noun: "Ritual Robe", cut: "kimono wrap, wide sleeve", add: 10, length: 132, sleeve: 58, sweep: 1.5 },
    { slug: "open-robe", kind: "robe", noun: "Open Robe", cut: "kimono wrap, mid length", add: 12, length: 96, sleeve: 52, sweep: 1.35 },
    { slug: "gilet", kind: "vest", noun: "Long Gilet", cut: "deep V front, long hem", add: 10, length: 84, sleeve: 0, sweep: 1.05 },
    { slug: "field-vest", kind: "vest", noun: "Field Vest", cut: "short gilet, shaped armhole", add: 12, length: 66, sleeve: 0, sweep: 1.04 },
    { slug: "hooded-coat", kind: "hoodie", noun: "Hooded Greatcoat", cut: "raglan sleeve, full length", add: 14, length: 108, sleeve: 60, sweep: 1.1 },
    { slug: "hearth-hood", kind: "hoodie", noun: "Hearth Hood", cut: "raglan sleeve, short body", add: 10, length: 74, sleeve: 58, sweep: 1.08 },
    { slug: "overshirt", kind: "shirt", noun: "Overshirt", cut: "placket front, long body", add: 12, length: 84, sleeve: 58, sweep: 1.08 },
    { slug: "shacket", kind: "shirt", noun: "Shacket", cut: "placket front, boxy short", add: 10, length: 68, sleeve: 56, sweep: 1.1 },
    { slug: "coverall", kind: "jumpsuit", noun: "Coverall", cut: "bodice joined to legs", add: 10, length: 140, sleeve: 58, sweep: 1.06 },
    { slug: "over-trousers", kind: "trousers", noun: "Over-Trousers", cut: "fly front, wide leg", add: 8, length: 104, sleeve: 0, sweep: 1.18 },
    { slug: "overdress", kind: "dress", noun: "Overdress", cut: "bodice over full skirt", add: 12, length: 126, sleeve: 10, sweep: 1.5 },
    { slug: "surcoat", kind: "dress", noun: "Surcoat", cut: "bodice over short skirt", add: 8, length: 92, sleeve: 0, sweep: 1.3 },
    { slug: "apron-skirt", kind: "skirt", noun: "Apron Skirt", cut: "darted panel, wide sweep", add: 8, length: 84, sleeve: 0, sweep: 1.5 },
    { slug: "poncho", kind: "cape", noun: "Poncho", cut: "cape panel, no closure", add: 24, length: 78, sleeve: 0, sweep: 2.4 },
    { slug: "over-tunic", kind: "tee", noun: "Over-Tunic", cut: "knit body, square sleeve", add: 12, length: 90, sleeve: 30, sweep: 1.06 },
  ],
};

/**
 * Four bodies, two proportions. The drawer's glyph is drawn once per proportion class — an
 * adult's garment and a child's — because the icon shows the garment, not the wearer; the
 * pattern underneath is drafted from the individual body's own measurements either way.
 */
export const BODY_CLASS = { man: "adult", woman: "adult", boy: "child", girl: "child" };

/** Short label for a layer, used in aria-labels and logs. */
export const LAYER_NAMES = { inner: "innerwear garment", outer: "outerwear garment" };

/**
 * The numbers a garment asks the block room for, on a given body.
 *
 * Body figures come from `catalog.js`; the garment only says how much room, how long, how
 * wide. Length and sleeve scale with the body, so the same garment on a girl is the same
 * garment, not a man's coat shrunk by eye.
 */
export function garmentMeasure(figureKind, layerId, archetype) {
  const body = BUST_BASE[figureKind] ?? 92;
  const add = archetype.add ?? 4;
  const bust = body + add;
  const heightScale = BODY_SCALE[figureKind] ?? 1;
  const armScale = ARM_SCALE[figureKind] ?? 1;
  const outer = layerId === "outer";
  return {
    bust_cm: bust,
    waist_cm: Math.round(body * 0.78 + add),
    hip_cm: Math.round(body * 1.04 + add),
    length_cm: Math.round(archetype.length * heightScale),
    sleeve_cm: Math.round((archetype.sleeve ?? 0) * armScale),
    shoulder_cm: Math.round(body * 0.44),
    hem_cm: Math.round(bust * (archetype.sweep ?? 1.04)),
    ease_cm: outer ? 12 : 6,
    sa_cm: outer ? 1.5 : 1,
  };
}
