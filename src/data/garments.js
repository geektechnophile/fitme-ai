/**
 * The block room and the drawer's glyphs.
 *
 * The catalogue itself is `garment-catalogue.json` — five age bands × two genders × two
 * layers × 25 garments = **500 distinct garments**, named by hand and fixed. A garment on
 * that rack is not a name with a picture attached; it is still **a construction block plus
 * a set of measurements**, which is what the pattern room drafts:
 *
 *   kind    which block in `blocks.js` cuts it (tee, shirt, robe, dress, vest, trousers,
 *           skirt, jumpsuit, shorts, hoodie, coat, cape) — twelve constructions. The
 *           classifier below reads the catalogue's own name ("Boys Quilted Hooded Puffer
 *           Jacket") and answers with the block, plus the fit modifiers the name carries
 *           ("quilted", "puffer" ⇒ extra room; "cropped" ⇒ short; "sleeveless" ⇒ no sleeve).
 *   glyph   which traced study in `src/assets/garment-sprite.svg` draws it. The sprite is
 *           one file of 100 symbols (25 studies per layer × two body proportions); a rack
 *           of 25 prefers 25 different ones and reuses a study only when it has more of one
 *           block than the drawer has drawings of it.
 *
 * Nothing here is random and nothing is generated at build time: the same name always
 * classifies to the same block, the same recipe and the same glyph, so a rack never
 * reshuffles and a screenshot from today can be reproduced tomorrow.
 */

/* ---------------------------------------------------------------- the blocks */

/**
 * The twelve constructions. `length`, `sleeve`, `sweep` and `add` are the *defaults* for the
 * block; the name's modifiers (see MODIFIERS) move them.
 */
export const BLOCKS = {
  tee: { noun: "knit top", cut: "knit body, set-in sleeve", length: 66, sleeve: 20, sweep: 1.06, add: 8 },
  shirt: { noun: "shirt", cut: "placket front, cuffed sleeve", length: 78, sleeve: 60, sweep: 1.04, add: 6 },
  dress: { noun: "dress", cut: "fitted bodice, skirt", length: 104, sleeve: 12, sweep: 1.35, add: 6 },
  skirt: { noun: "skirt", cut: "darted panel, faced band", length: 68, sleeve: 0, sweep: 1.5, add: 0 },
  trousers: { noun: "trousers", cut: "fly front, straight leg", length: 102, sleeve: 0, sweep: 1.0, add: 0 },
  shorts: { noun: "shorts", cut: "drawcord waist, short leg", length: 46, sleeve: 0, sweep: 1.02, add: 0 },
  jumpsuit: { noun: "jumpsuit", cut: "bodice joined to legs", length: 140, sleeve: 56, sweep: 1.02, add: 2 },
  hoodie: { noun: "hoodie", cut: "raglan sleeve, hood", length: 70, sleeve: 58, sweep: 1.08, add: 8 },
  vest: { noun: "vest", cut: "deep V front, shaped armhole", length: 62, sleeve: 0, sweep: 1.03, add: 4 },
  coat: { noun: "coat", cut: "lapel front, lined", length: 110, sleeve: 60, sweep: 1.2, add: 14 },
  robe: { noun: "robe", cut: "kimono wrap, shawl band", length: 120, sleeve: 56, sweep: 1.4, add: 10 },
  cape: { noun: "cape", cut: "shoulder dart, full sweep", length: 90, sleeve: 0, sweep: 2.0, add: 24 },
};

/** The order the sheet, the docs and the tests enumerate the blocks in. */
export const BLOCK_KINDS = Object.keys(BLOCKS);

/* ------------------------------------------------------------- the classifier */

/**
 * Rules, in order. The first pattern that matches decides the block; the rule's `why` is
 * what the docs quote. Order matters and is the whole design: "saree blouse" is a blouse,
 * not a saree; a "bodysuit" is one piece, a "bodyshirt" is a shirt; "bib-short" is shorts,
 * a "pinafore" is a dress.
 */
const RULES = [
  // --- names that contain a garment word but mean another garment
  ["saree blouse|sari blouse", "shirt", "a saree blouse is a blouse"],
  ["dress shirt", "shirt", "a dress shirt is a shirt"],
  ["dress trouser|dress pant", "trousers", "dress trousers are trousers"],
  ["bib-short|bib short", "shorts", "a bib-short is a short with a bib, not a pinafore"],
  ["bodyvest|body vest", "vest", "a bodyvest is a vest in one layer"],
  ["bodyshirt", "shirt", "a bodyshirt is a shirt with a snap crotch"],
  ["crop top", "tee", "a crop top is a knit body"],
  ["under-dress|undershort|bikini short|bike short", "shorts", "worn under a dress, cut as a short"],
  ["cape dress", "dress", "a dress with a cape, not a cape"],

  // --- one piece, from shoulder to hem
  ["jumpsuit|romper|overalls|boilersuit|coverall|pramsuit|snowsuit|bunting|bubble suit|union suit|onesie|leotard|playsuit|sunsuit|bodysuit|sleeper", "jumpsuit", "one piece from shoulder to hem"],

  // --- sleep bags and shoulder-drapes
  ["swaddle|sleep sack|sleeping pod|wearable blanket|sleeping bag", "cape", "a sleep bag is a sweep from the neck down"],
  ["poncho|capelet|cape\\b|cloak|shrug|bolero", "cape", "no sleeve, all sweep"],

  // --- accessories cut from a round rather than a torso
  ["hat set|sun hat|bonnet|mittens|bib collar|drool bib|\\bbib\\b", "cape", "a hat, a mitten or a bib is cut from a round"],

  // --- wraps and dresses
  ["dressing gown", "robe", "a dressing gown is a wrap"],
  ["dress|gown|frock|sundress|anarkali|lehenga|choli|saree|kameez|kaftan|caftan|nightgown|nightdress|house shift", "dress", "a bodice joined to a skirt"],
  ["skort|skirt|kilt", "skirt", "a skirt, or a skirt over a concealed short"],

  // --- hosiery, before the dress rule can see a "dress sock"
  ["sock|tights|pantyhose|stockings|bootie|leg-warmer|leg warmer", "trousers", "hosiery is two tapered tubes — the trouser block"],

  // --- legs
  ["shorts|briefs?|boxers?|trunks?|thong|pant(y|ies)|hipster|boyshort|bikini|underwear|bloomers?|drawers|period|liner|jockstrap|shaper", "shorts", "a short leg — the smallest two-leg block"],
  ["trouser|pants?\\b(?!y)|jeans|jegging|slack|chino|joggers?|sweatpants|track pants|leggings?|long-john|long john|palazzo|culotte|bottoms?\\b", "trousers", "two legs, one waist"],

  // --- vest and small tops (before the coat rule: "waistcoat" contains "coat")
  ["vest|waistcoat|gilet|stays|bralette|bra\\b|bandeau|tank|a-shirt|singlet|camisole|cami\\b|bodice|shelf-bra|binder|tube top", "vest", "no sleeve, shaped armhole"],

  // --- wraps and housewear
  ["robe|bathrobe|housecoat|house robe|bed jacket|chemise|negligee|teddy|nightwear|sleep gown|spa robe|house ?gown", "robe", "a wrap: open front, shawl band, wide body"],

  // --- suits, jackets and the outer layer
  ["tracksuit set|two-piece tracksuit|two-piece suit|business suit|\\bsuit\\b", "coat", "a suit is a jacket on the coat block"],
  ["coat|jacket|parka|puffer|anorak|trench|windbreaker|bomber|blazer|shacket|sherwani|overcoat|slicker|shell jacket|running shell", "coat", "a full outer layer: lapel front, lining, wide allowance"],

  // --- knitwear
  ["hoodie|sweatshirt|sweater|jumper|pullover|quarter-zip|half-zip|cardigan|turtleneck|twinset|mock-neck|crewneck sweat", "hoodie", "a knit outer: raglan sleeve, ribbed hem"],

  // --- shirts and blouses
  ["shirt|blouse|oxford|button-down|button front|placket|polo|henley|kurta|kurti|overshirt|safari|work shirt|tee shirt|t-shirt|rash guard|nightshirt|pajama|pyjama|nightsuit", "shirt", "a placket front with a collar stand"],

  // --- the plain knit tops, and the fallback
  ["tee|t-shirt|crewneck|raglan|jersey|base[- ]layer|thermal|undershirt|tunic|top\\b", "tee", "a knit body: no placket, bound neck"],
];

/** Fit modifiers the name carries. Multipliers, applied after the block's own numbers. */
const MODIFIERS = [
  [/\b(cropped|boxy|cropped boxy|mini)\b/, "length", 0.66, "cropped"],
  [/\b(micro-mini|micro mini)\b/, "length", 0.55, "micro-mini"],
  [/\b(maxi|floor-length|floor length|full-length|ankle-length)\b/, "length", 1.25, "maxi"],
  [/\b(midi|mid-calf|knee-length|knee length)\b/, "length", 1.02, "midi"],
  [/\b(puffer|quilted|padded|insulated|sherpa|fleece|down|thermal|heavyweight|double-layer|double layer)\b/, "add", 6, "padded"],
  [/\b(oversized|relaxed|baggy|wide-leg|wide leg|loose-fit|loose fit|wide-cut|wide cut|boxy)\b/, "add", 8, "oversized"],
  [/\b(slim|fitted|skinny|bodycon|slim-fit|slim fit|compression|sculpting|shapewear|control-top|tucked)\b/, "add", -5, "close"],
  [/\b(pleated|flared|gathered|tiered|smocked|ruched|a-line|circle|swing|full skirt|peplum)\b/, "sweep", 0.14, "flared"],
  [/\b(wrap|crossover|cross-over|surplice|kimono)\b/, "sweep", 0.06, "wrap"],
];

const SLEEVES = [
  [/\b(sleeveless|strapless|tube|halter|spaghetti|off-shoulder|one-shoulder|bandeau|tank|a-shirt|singlet)\b/, "sleeve", 0],
  [/\b(short-sleeve|short sleeve|cap-sleeve|flutter-sleeve|puff-sleeve|tulip-sleeve|baby tee)\b/, "sleeve", 20],
  [/\b(three-quarter|3\/4)\b/, "sleeve", 46],
  [/\b(long-sleeve|long sleeve|full-zip|zip-up|zip-front|hooded|turtleneck|mock-neck|crewneck sweat)\b/, "sleeve", 58],
];

/** The classifier: a catalogue name in, the block and its recipe out. */
export function classify(name) {
  const lower = name.toLowerCase();
  const recipe = { length: null, sleeve: null, sweep: null, add: null };
  let kind = "tee";
  let why = "no rule matched — cut on the plain knit block";

  const rule = RULES.find(([pattern]) => new RegExp(pattern).test(lower));
  if (rule) {
    kind = rule[1];
    why = rule[2];
  }

  for (const [pattern, field, value] of MODIFIERS) {
    if (pattern.test(lower) && recipe[field] === null) recipe[field] = value;
  }
  for (const [pattern, field, value] of SLEEVES) {
    if (pattern.test(lower)) {
      recipe.sleeve = value;
      break;
    }
  }

  const block = BLOCKS[kind] || BLOCKS.tee;
  const add = recipe.add === null ? block.add : block.add + recipe.add;
  return {
    kind,
    why,
    cut: block.cut,
    length: Math.round(block.length * (recipe.length === null ? 1 : recipe.length)),
    sleeve: recipe.sleeve === null ? block.sleeve : recipe.sleeve,
    sweep: Number((block.sweep + (recipe.sweep === null ? 0 : recipe.sweep)).toFixed(2)),
    add,
  };
}

/* ----------------------------------------------------------------- the glyphs */

/**
 * The drawer's glyph bank: **25 studies per layer**, each a traced drawing from the one
 * sprite. `family` is the block the study looks like — used only to pick a drawing that
 * matches the garment (a puffer gets the coat study, not the camisole).
 */
export const GLYPH_BANK = {
  inner: [
    { slug: "undervest", family: "tee" },
    { slug: "field-tee", family: "tee" },
    { slug: "henley", family: "tee" },
    { slug: "thermal", family: "tee" },
    { slug: "tunic", family: "tee" },
    { slug: "blouse", family: "shirt" },
    { slug: "shirt", family: "shirt" },
    { slug: "pajama", family: "shirt" },
    { slug: "shift", family: "dress" },
    { slug: "gown", family: "dress" },
    { slug: "pinafore", family: "dress" },
    { slug: "circle-skirt", family: "skirt" },
    { slug: "trousers", family: "trousers" },
    { slug: "leggings", family: "trousers" },
    { slug: "shorts", family: "shorts" },
    { slug: "brief", family: "shorts" },
    { slug: "bloomer", family: "shorts" },
    { slug: "suit", family: "jumpsuit" },
    { slug: "bodysuit", family: "jumpsuit" },
    { slug: "waistcoat", family: "vest" },
    { slug: "stays", family: "vest" },
    { slug: "camisole", family: "vest" },
    { slug: "hood", family: "hoodie" },
    { slug: "robe", family: "robe" },
    { slug: "slip", family: "robe" },
  ],
  outer: [
    { slug: "greatcoat", family: "coat" },
    { slug: "carrick", family: "coat" },
    { slug: "stormcoat", family: "coat" },
    { slug: "parka", family: "coat" },
    { slug: "puffer", family: "coat" },
    { slug: "blazer", family: "coat" },
    { slug: "shacket", family: "coat" },
    { slug: "hooded-coat", family: "hoodie" },
    { slug: "hearth-hood", family: "hoodie" },
    { slug: "cardigan", family: "hoodie" },
    { slug: "ritual-robe", family: "robe" },
    { slug: "open-robe", family: "robe" },
    { slug: "cloak", family: "cape" },
    { slug: "poncho", family: "cape" },
    { slug: "gilet", family: "vest" },
    { slug: "field-vest", family: "vest" },
    { slug: "overshirt", family: "shirt" },
    { slug: "over-tunic", family: "tee" },
    { slug: "overdress", family: "dress" },
    { slug: "surcoat", family: "dress" },
    { slug: "gown", family: "dress" },
    { slug: "apron-skirt", family: "skirt" },
    { slug: "over-trousers", family: "trousers" },
    { slug: "chino", family: "trousers" },
    { slug: "cargo", family: "shorts" },
  ],
};

/** Where a block may borrow a drawing when its own family is out: nearest silhouette first. */
const NEAR = {
  tee: ["tee", "shirt", "vest", "hoodie", "jumpsuit", "robe"],
  shirt: ["shirt", "tee", "hoodie", "robe", "vest"],
  dress: ["dress", "robe", "skirt", "tee", "coat"],
  skirt: ["skirt", "dress", "shorts", "trousers"],
  trousers: ["trousers", "shorts", "skirt", "jumpsuit"],
  shorts: ["shorts", "trousers", "skirt", "jumpsuit"],
  jumpsuit: ["jumpsuit", "robe", "dress", "trousers", "tee"],
  hoodie: ["hoodie", "tee", "shirt", "coat", "robe"],
  vest: ["vest", "tee", "shirt", "hoodie", "shorts"],
  coat: ["coat", "hoodie", "robe", "cape", "shirt", "tee"],
  robe: ["robe", "dress", "coat", "hoodie", "tee"],
  cape: ["cape", "robe", "coat", "hoodie", "dress"],
};

/** The row a tile sits in — five to a row on the board. */
const ROW = 5;

/**
 * The glyph for one garment on one rack.
 *
 * The rack has 25 garments and the drawer has 25 drawings per layer, but a rack can want eleven
 * coats — so this walks the *rack*, not the garment: the family a garment belongs to first,
 * then the nearest silhouettes, and a drawing is only ever repeated in a **different row**.
 * That is the rule the eye cares about: no two garments side by side are the same drawing.
 *
 * @param {string} layerId
 * @param {string} kind
 * @param {{taken: Map<string, Set<number>>, row: number}} rack - what this rack has drawn
 */
export function glyphFor(layerId, kind, rack) {
  const bank = GLYPH_BANK[layerId] || GLYPH_BANK.inner;
  const families = NEAR[kind] || NEAR.tee;
  const free = (g) => !(rack.taken.get(g.slug) || new Set()).has(rack.row);
  const take = (g) => {
    if (!rack.taken.has(g.slug)) rack.taken.set(g.slug, new Set());
    rack.taken.get(g.slug).add(rack.row);
    return g.slug;
  };

  const used = (g) => rack.taken.get(g.slug)?.size || 0;
  for (const family of families) {
    // the least-drawn study of this family, so a rack of eleven coats gets eleven different
    // coats rather than the same one ten times
    const pick = bank
      .filter((g) => g.family === family && free(g))
      .sort((a, b) => used(a) - used(b))[0];
    if (pick) return take(pick);
  }
  // every related drawing is already in this row: any drawing that is not, least used first
  const spare = bank.filter(free).sort((a, b) => used(a) - used(b));
  if (spare.length) return take(spare[0]);
  // every drawing is in this row (impossible on a 25-tile rack): share the family's first
  return take(bank.find((g) => g.family === families[0]) || bank[0]);
}

/* ------------------------------------------------------------------ the bodies */

/**
 * The drawer's two proportions. Ten bodies share two drawings' worth of proportion: an
 * infant, a child and a teen are all cut on the child's drawing, an adult and a senior on
 * the adult's — the glyph shows the garment, not the wearer.
 */
export const BODY_CLASS = {
  "infant-boy": "child",
  "infant-girl": "child",
  boy: "child",
  girl: "child",
  "teen-boy": "adult",
  "teen-girl": "adult",
  man: "adult",
  woman: "adult",
  "senior-man": "adult",
  "senior-woman": "adult",
};

/** Short label for a layer, used in aria-labels and logs. */
export const LAYER_NAMES = { inner: "innerwear garment", outer: "outerwear garment" };

/**
 * The numbers a garment asks the block room for, on a given body.
 *
 * The body contributes its chest, its height and its arm; the garment contributes how much
 * room, how long, how wide. Length and sleeve scale with the body, so the same garment on a
 * toddler is the same garment, not a man's coat shrunk by eye.
 */
export function garmentMeasure(figure, layerId, recipe) {
  const body = figure?.body?.bust ?? 92;
  const outer = layerId === "outer";
  const add = recipe.add ?? 4;
  const bust = body + add;
  return {
    bust_cm: bust,
    waist_cm: Math.round(body * 0.8 + add),
    hip_cm: Math.round(body * 1.03 + add),
    length_cm: Math.round(recipe.length * (figure?.body?.heightScale ?? 1)),
    sleeve_cm: Math.round((recipe.sleeve ?? 0) * (figure?.body?.armScale ?? 1)),
    shoulder_cm: Math.round(body * 0.44),
    hem_cm: Math.round(bust * (recipe.sweep ?? 1.04)),
    ease_cm: outer ? 12 : 6,
    sa_cm: outer ? 1.5 : 1,
  };
}
