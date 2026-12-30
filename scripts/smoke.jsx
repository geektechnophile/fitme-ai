/**
 * Headless smoke test: renders every screen with react-dom/server.
 * Catches thrown components, bad props, broken SVG markup, catalogue drift — and
 * proves the rule "no visible words in the interface": after removing tags, every
 * rendered step must be empty of text.
 */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { FIGURES, LAYERS, RACK_SIZE, garmentsFor, racksFor } from "../src/data/catalog.js";
import { BLOCK_KINDS, GLYPH_BANK } from "../src/data/garments.js";
import { SKETCH_ENGINE_ICONS } from "../src/data/icons.js";
import { GARMENT_SYMBOL_COUNT, garmentSymbol, hasGarmentSymbol } from "../src/data/sprite.js";
import AvatarRail from "../src/components/AvatarRail.jsx";
import TopBar from "../src/components/TopBar.jsx";
import WardrobeBar from "../src/components/WardrobeBar.jsx";
import Board from "../src/components/Board.jsx";
import SewformerWorkspace from "../src/components/SewformerWorkspace.jsx";
import { stitchViews } from "../src/lib/stitch.js";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import App from "../src/App.jsx";
import { createSession, buildDebugReport, ui, apiGetGarments } from "../src/lib/atelier.js";
import { ENGINES, OFFERED_ENGINES, draftWith, engineById, resetDraftMemory } from "../src/engines/index.js";
import { toVal, toSmis, seamlyMeasurements, seamlyIncrements, draftSeamly } from "../src/engines/seamly.js";
import { draftVal } from "../src/engines/val.js";
import { draftFreesewing, readStacks, flattenD } from "../src/engines/freesewing.js";
import { fsMeasurements, FS_BLOCKS } from "../src/engines/fs-body.js";
import { evaluate } from "../src/engines/formula.js";
import { auditPanels, buildPrompt, complete, validatePlan, runPatternAgent } from "../src/agents/patternAgent.js";
import { AGENTS, runStudio } from "../src/agents/orchestra.js";
import { validateCut } from "../src/agents/cutValidator.js";
import { createPlanner } from "../src/agents/llm.js";

const out = [];
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  process.exitCode = 1;
};
const ok = (label, html, musts = []) => {
  const missing = musts.filter((m) => !html.includes(m));
  if (missing.length) fail(`${label} (missing: ${missing.join(", ")})`);
  else out.push(`PASS  ${label}`);
};

/** Everything a sighted user would read: text nodes outside tags. */
const visibleText = (html) =>
  html
    .replace(/<[^>]*>/g, " ")
    .replace(/&[a-z#0-9]+;/gi, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Visible words outside the drafting sheet — the sheet is data, and may speak. */
const noWordsOutsideSheet = (label, markup) => {
  const stripped = markup.replace(/<svg[\s\S]*?<\/svg>/g, " ");
  const text = visibleText(stripped);
  if (text) fail(`${label} still shows words outside the sheet: "${text.slice(0, 80)}"`);
  else out.push(`PASS  ${label} is wordless outside the sheet`);
};

const noWords = (label, html) => {
  const text = visibleText(html);
  if (text) fail(`${label} still shows words: "${text.slice(0, 80)}"`);
  else out.push(`PASS  ${label} is wordless`);
};

const html = (node) => renderToStaticMarkup(node);

const session = createSession();
ui(session, "smoke run");

// ------------------------------------------------------------ bodies and marks
// A body is named in two letters, so the rail is read instead of recognised. The ten codes have
// to be exactly that: two capitals each, no two the same, and the reading order of the five ages.
const BODY_CODES = ["IB", "IG", "BO", "GI", "TB", "TG", "MA", "WO", "SM", "SW"];
if (FIGURES.map((f) => f.code).join(" ") !== BODY_CODES.join(" ")) {
  fail(`the bodies do not carry the ten two-letter codes (got ${FIGURES.map((f) => f.code).join(" ")})`);
} else out.push("PASS  the ten bodies answer to IB IG BO GI TB TG MA WO SM SW");
if (FIGURES.some((f) => !/^[A-Z]{2}$/.test(f.code))) fail("a body code is not two capitals");
if (new Set(FIGURES.map((f) => f.code)).size !== 10) fail("two bodies share a two-letter code");
OFFERED_ENGINES.forEach((id) =>
  SKETCH_ENGINE_ICONS[id] ? out.push(`PASS  graphite engine ${id}`) : fail(`no sketch for engine ${id}`)
);
if (OFFERED_ENGINES.length !== 4) fail(`the top bar must offer exactly four sources (has ${OFFERED_ENGINES.length})`);

// The three edges and the middle: rail, wardrobe bar, source bar, board.
{
  const rail = html(<AvatarRail figures={FIGURES} value={FIGURES[0]} onPick={() => {}} />);
  if ((rail.match(/class="avatar(?: is-on)?"/g) || []).length !== 10) fail("the rail should show ten bodies");
  if ((rail.match(/class="avatar is-on"/g) || []).length !== 1) fail("the rail should mark exactly one body as chosen");
  if ((rail.match(/<img /g) || []).length !== 0) fail("the rail carries no pictures — a body is two letters");
  if ((rail.match(/class="avatar-code"/g) || []).length !== 10) fail("every body on the rail must carry its two letters");
  // the only thing the rail says is those ten codes, in order
  if (visibleText(rail) !== BODY_CODES.join(" ")) {
    fail(`the rail reads "${visibleText(rail)}" — it should read only the ten codes`);
  } else out.push("PASS  the rail is ten two-letter labels and nothing else");
  if (!rail.includes('aria-label="Body: Infant Boy"')) fail("a body tile must still name its body to assistive tech");

  const racks = racksFor("woman");
  const bar = html(
    <WardrobeBar layers={LAYERS} racks={racks} value={racks.outer[5]} onPick={() => {}} onCopy={() => {}} zoom={1} onZoom={() => {}} />
  );
  const selects = (bar.match(/<select /g) || []).length;
  if (selects !== 2) fail(`the wardrobe bar should offer two dropdowns (has ${selects})`);
  if ((bar.match(/<img /g) || []).length !== 0) fail("the wardrobe bar carries no icons — it is two dropdowns");
  const options = [...bar.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\/option>/g)].map((m) => [m[1], m[2]]);
  const named = options.filter(([value]) => value);
  if (named.length !== 50) fail(`the bar should list 50 garments (25 innerwear + 25 outerwear), has ${named.length}`);
  if (named.slice(0, RACK_SIZE).map(([, name]) => name).join("|") !== racks.inner.map((g) => g.name).join("|")) {
    fail("the innerwear dropdown must list the catalogue in file order, verbatim");
  }
  if (named.slice(RACK_SIZE).map(([, name]) => name).join("|") !== racks.outer.map((g) => g.name).join("|")) {
    fail("the outerwear dropdown must list the catalogue in file order, verbatim");
  }
  if (named.some(([, name]) => /&amp;|undefined|NaN/.test(name))) fail("a dropdown entry does not read as a garment name");
  if (!/aria-label="Choose the innerwear garment — 25 in the wardrobe"/.test(bar)) {
    fail("the innerwear dropdown must be named for assistive tech");
  }
  if (!/aria-label="Choose the outerwear garment — 25 in the wardrobe"/.test(bar)) {
    fail("the outerwear dropdown must be named for assistive tech");
  }
  noWords("the wardrobe bar outside its dropdowns", bar.replace(/<select[\s\S]*?<\/select>/g, " "));
  // one garment at a time: choosing it in one dropdown is what releases the other (checked in flow)

  const top = html(
    <TopBar
      engines={OFFERED_ENGINES.map((id) => engineById(id))}
      engineId="freesewing"
      onEngine={() => {}}
      onGenerate={() => {}}
      canGenerate
      running={false}
      stages={[]}
    />
  );
  noWords("the top bar", top);
  if ((top.match(/class="source(?: is-on)?"/g) || []).length !== OFFERED_ENGINES.length) {
    fail("the top bar should show one source per offered engine");
  }
  if ((top.match(/class="source is-on"/g) || []).length !== 1) fail("exactly one source must be armed");
  if (!top.includes('aria-label="Draft with FreeSewing (armed)"')) fail("the armed source must say so to assistive tech");
  if (!top.includes('class="generate is-ready"')) fail("generate must arm itself when a garment is chosen");
  if (!top.includes('aria-label="Generate the 2D pattern"')) fail("the generate press has no accessible name");
  if ((top.match(/chain-node/g) || []).length !== AGENTS.length) fail("the top bar must carry one station per agent");

  const inert = html(<TopBar engines={OFFERED_ENGINES.map((id) => engineById(id))} engineId="seamly" onEngine={() => {}} onGenerate={() => {}} canGenerate={false} running={false} />);
  if (!/class="generate"[^>]*disabled/.test(inert)) fail("generate must be inert until a garment is chosen");

  const empty = html(<Board garment={null} draft={null} running={false} onOpen={() => {}} />);
  noWords("the empty board", empty);
  if (!empty.includes("pane-empty")) fail("an empty board should be one dashed plate");

  const chosen = racks.outer[5];
  const drafting = html(<Board garment={chosen} draft={null} running onOpen={() => {}} />);
  if (!drafting.includes("output-scan")) fail("the board shows no working state while the agents draft");
  if (drafting.includes("sheet-tile is-ready")) fail("the board offers a sheet before it exists");
  if ((drafting.match(/data-flat="/g) || []).length !== 0) fail("the board draws no seams before a pattern exists");
  noWordsOutsideSheet("the board while drafting", drafting);
}

async function studioChecks() {
  // ------------------------------------------------------------- the studio
  // One run per body × layer × offered engine: the agents must release a valid cut every time.
  const studioRuns = [];
  for (const engineId of OFFERED_ENGINES) {
    for (const figure of FIGURES) {
      for (const layer of LAYERS) {
        const rack = garmentsFor(figure.id, layer.id);
        const pressed = rack[(rack.length - 1) - (studioRuns.length % rack.length)];
        const report = await runStudio({ figure, layer, engineId, garment: pressed });
        studioRuns.push({ figure, layer, engineId, report, pressed });
        const tag = `${engineId}/${figure.id}/${layer.id}`;
        if (report.garment.slug !== pressed.slug) {
          fail(`${tag}: the studio drafted ${report.garment.slug}, not the pressed ${pressed.slug}`);
        }
        if (!report.trace.some((line) => /pressed in the wardrobe/.test(line.message))) {
          fail(`${tag}: the supervisor did not record that the garment was pressed`);
        }
        if (!report.verdict.pass) fail(`${tag}: validator rejected the cut (${report.verdict.findings.map((f) => f.id).join(", ")})`);
        if (!report.released) fail(`${tag}: not released`);
        if (report.panels.length < 2) fail(`${tag}: only ${report.panels.length} pieces`);
        if (report.agents.length !== AGENTS.length || report.agents.some((a) => a.status !== "done")) {
          fail(`${tag}: the agent chain did not finish (${report.agents.map((a) => `${a.id}:${a.status}`).join(" ")})`);
        }
        const catalogue = garmentsFor(figure.id, layer.id).map((g) => g.kind);
        if (!catalogue.includes(report.garment.kind)) fail(`${tag}: supervisor chose ${report.garment.kind}, not in the shortlist`);
        const codes = report.panels.map((p) => p.code).join("");
        const ordered = report.panels.every((p, i) => p.code === String.fromCharCode(65 + i) || /^[A-Z]{2}$/.test(p.code));
        if (!ordered || new Set(codes).size !== codes.length) fail(`${tag}: piece codes are ${codes}`);
      }
    }
  }
  out.push(
    `PASS  ${studioRuns.length} studio runs released a validated ${OFFERED_ENGINES.join("/")} cut ` +
      `(${studioRuns.filter((r) => r.report.attempts > 1).length} needed a repair pass)`
  );

  // the pressed garment is the brief: the plan may advise on fit, never substitute a garment
  {
    const figure = FIGURES.find((f) => f.id === "woman") || FIGURES[0];
    const layer = LAYERS[1];
    const rack = garmentsFor(figure.id, layer.id);
    const pressed = rack[0];
    const otherKind = rack.find((g) => g.kind !== pressed.kind);
    const asked = [];
    const answer = (kind) => async (prompt) => {
      asked.push(prompt.brief);
      return {
        text: JSON.stringify({
          engine: "freesewing",
          kind,
          style: "relaxed",
          adjust: { ease_cm: 13, sa_cm: 1.5 },
          expect: ["closed"],
          rationale: "smoke",
          confidence: 0.9,
        }),
        usage: { prompt_tokens: 12, completion_tokens: 12 },
        hash: 7,
        model: "stub",
        provider: "stub",
      };
    };

    const report = await runStudio({ figure, layer, engineId: "freesewing", garment: pressed, request: answer(otherKind.kind) });
    if (report.garment.slug !== pressed.slug) fail(`the plan overruled the press (${report.garment.slug} vs ${pressed.slug})`);
    else out.push(`PASS  the supervisor keeps the pressed ${pressed.slug} even when the plan names a ${otherKind.kind}`);
    if (report.garment.kind !== pressed.kind) fail("the pressed garment lost its own block");
    if (!report.trace.some((line) => /keeps its .* block/.test(line.message))) {
      fail("the supervisor did not say it had overruled the plan's garment");
    }
    if (report.plan.adjust.ease_cm !== 13) fail("the plan's fit numbers should still be used");
    if (!asked[0].candidates || asked[0].candidates.length !== RACK_SIZE) fail(`the brief did not carry the rack (${asked[0].candidates?.length})`);
    if (!asked[0].candidates.every((c) => c.slug)) fail("the brief's candidates must carry their slugs");
    if (report.usage.model !== "stub") fail("the studio did not report the model that answered");

    // without a press (scripts, replays) the supervisor still falls back to the plan's kind
    const replay = await runStudio({ figure, layer, engineId: "freesewing", request: answer(otherKind.kind) });
    if (replay.garment.slug !== otherKind.slug) fail(`the replay path ignored the plan (${replay.garment.slug} vs ${otherKind.slug})`);
    else out.push("PASS  without a press the supervisor still follows the plan's kind (replay path)");
  }

  // a plan naming a garment that is not on the rack must not be able to smuggle one in
  {
    const report = await runStudio({
      figure: FIGURES[0],
      layer: LAYERS[0],
      engineId: "seamly",
      request: async () => ({
        text: JSON.stringify({
          engine: "seamly",
          kind: "spacesuit",
          style: "odd",
          adjust: { ease_cm: 6, sa_cm: 1 },
          expect: [],
          rationale: "invented",
          confidence: 0.4,
        }),
        usage: { prompt_tokens: 5, completion_tokens: 5 },
        hash: 3,
        model: "stub",
        provider: "stub",
      }),
    });
    const catalogue = garmentsFor(FIGURES[0].id, LAYERS[0].id).map((g) => g.kind);
    if (!catalogue.includes(report.garment.kind)) fail("a plan could smuggle in a garment that is not on the rack");
    else out.push("PASS  a garment the plan invents is refused; the supervisor falls back to the layer's default");
  }

  // the validator is an instrument, not a rubber stamp
  {
    const garment = garmentsFor("woman", "outer").find((g) => g.kind === "coat");
    const clean = await draftWith("freesewing", garment);
    const good = validateCut(clean.panels, garment);
    if (!good.pass) fail(`validator rejects a clean FreeSewing coat (${good.findings.map((f) => f.id).join(", ")})`);

    const broken = clean.panels.map((p, i) => (i === 0 ? { ...p, pts: p.pts.slice(0, 2) } : p));
    if (validateCut(broken, garment).pass) fail("validator accepted a piece with two points");

    const runaway = clean.panels.map((p, i) => (i === 0 ? { ...p, pts: p.pts.map(([x, y]) => [x, i ? y : Number.NaN]) } : p));
    if (validateCut(runaway, garment).pass) fail("validator accepted a NaN coordinate");

    const noFold = clean.panels.map((p) => ({ ...p, onFold: false }));
    const folds = validateCut(noFold, garment);
    if (!folds.pass) fail("a cut with no fold pieces should still pass (nothing on the fold to check)");

    const oneCode = clean.panels.map((p) => ({ ...p, code: "A" }));
    if (validateCut(oneCode, garment).pass) fail("validator accepted duplicate piece codes");

    out.push("PASS  the validator catches broken geometry and passes a sound cut");
  }

  // the sheet the output icon opens: a production drawing, not a sketch
  {
    const run = studioRuns[0];
    const sheet = html(
      <PatternSheet
        garment={run.report.garment}
        panels={run.report.panels}
        measurements={run.report.garment.measurements}
        source={run.report.engine.code}
        agent={{ passes: run.report.attempts, checks: `${run.report.audit.checks.filter((c) => c.pass).length}/${run.report.audit.checks.length}` }}
        stamp={run.report.verdict.stamp}
        released={run.report.released}
        figure={run.figure}
        layer={run.layer}
        production
      />
    );
    const text = visibleText(sheet);
    for (const needle of ["CUT LINE", "SEAM", "GRAIN", "NOTCH", "MEASUREMENTS", "CUT TICKET", "LOOMSPIRE", "PATTERN SERVICE", "RELEASED", "SCALE 1:", "TOLERANCE"]) {
      if (!text.includes(needle)) fail(`the production sheet is missing "${needle}"`);
    }
    if (!text.includes(run.report.garment.name.toUpperCase())) fail("the sheet does not name the garment in its title block");
    if (!text.includes(run.layer.label.toUpperCase())) fail(`the sheet does not print the layer's name (${run.layer.label})`);
    if (!text.includes(run.figure.label.toUpperCase())) fail("the sheet does not print the body it was cut for");
    if (!text.includes(run.report.verdict.stamp)) fail("the sheet does not carry the validator's stamp");
    if (!run.report.panels.every((p) => text.includes(p.label))) fail("the cut ticket does not list every piece");
    const rejected = html(
      <PatternSheet
        garment={run.report.garment}
        panels={run.report.panels}
        stamp="QC REJECT 2"
        released={false}
        production
      />
    );
    if (!visibleText(rejected).includes("NOT RELEASED")) {
      fail("the sheet has no rejected state — a cut that fails QC must print as such");
    }
    out.push("PASS  the production sheet carries legend, ticket, tolerances and the QC stamp");
  }

  // the board with a sheet on it: the pattern, the two flats, the seals — and no words outside the sheet
  {
    const run = studioRuns[0];
    const markup = html(<Board garment={run.report.garment} draft={run.report} running={false} onOpen={() => {}} />);
    noWordsOutsideSheet("the board", markup);
    if (!markup.includes("sheet-tile is-ready")) fail("the board has no pressable sheet");
    if ((markup.match(/data-flat="/g) || []).length !== 2) fail("the board must draw the garment front and back");
    if (!markup.includes("CUT LINE")) fail("the board's sheet is not the drafted sheet");

    /* The flats are the garment's own. Neither is drawn: both are assembled from this draft's
     * panels, so every path on the board is a path `stitchViews()` made out of `draft.panels`. */
    const views = stitchViews(run.report.panels, { kind: run.report.garment.kind });
    if (!views.front || !views.back) fail("the draft sews up into one side only");
    const flatMarkup = markup.slice(markup.indexOf('class="flats"'));
    for (const side of ["front", "back"]) {
      const view = views[side];
      const outside = view.paths.filter((p) => !flatMarkup.includes(`d="${p.d}"`));
      if (outside.length) fail(`the ${side} flat is not the drafted ${side} (${outside.length} panels redrawn)`);
      if (!flatMarkup.includes(`data-panels="${view.panelCount}"`)) fail(`the ${side} flat does not say how many panels it sewed`);
    }
    const front = views.front?.paths.map((p) => p.d).join("|") ?? "";
    const back = views.back?.paths.map((p) => p.d).join("|") ?? "";
    if (!front || front === back) fail("the front and back flats are the same drawing");
    else out.push(`PASS  front and back are the draft's own panels, sewn up (${views.front.panelCount} pieces vs ${views.back.panelCount})`);
    // only the two garment frames: the sigils under them are little svgs of their own
    const frames = [...flatMarkup.matchAll(/viewBox="([^"]+)" preserveAspectRatio/g)].map((m) => m[1]);
    if (new Set(frames).size !== 1) fail(`front and back are drawn in two frames (${frames.join(" vs ")})`);
    else out.push(`PASS  both flats share one frame, so the back is not blown up to the front's size`);
    if (frames[0] !== views.viewBox) fail("the board does not use the frame the stitching asked for");
    const panelCount = flatMarkup.match(/data-panels="/g) || [];
    if (panelCount.length !== 2) fail("both flats must report their panel count");

  }
}

// The wardrobe: twenty-five garments for every body and layer — 10 × 2 × 25 = 500, the whole
// catalogue — each with its own name, its own numbers and its own cut. Two garments may share
// a block (a trench and a parka are both cut on the coat block) but no two may draft the same
// panels, and no row of five may show the same drawing twice.
{
  const cut = (garment) =>
    garment.pattern.panels.map((p) => `${p.code}${p.name}:${p.pts.length}:${p.pts.map((pt) => pt.join(",")).join(";")}`).join("|");
  let tiles = 0;
  for (const figure of FIGURES) {
    for (const layer of LAYERS) {
      const garments = garmentsFor(figure.id, layer.id);
      const tag = `${figure.id}/${layer.id}`;
      if (garments.length !== RACK_SIZE) fail(`${RACK_SIZE} garments for ${tag} (got ${garments.length})`);
      if (new Set(garments.map((g) => g.id)).size !== RACK_SIZE) fail(`duplicate ids for ${tag}`);
      if (new Set(garments.map((g) => g.slug)).size !== RACK_SIZE) fail(`duplicate slugs for ${tag}`);
      if (new Set(garments.map(cut)).size !== RACK_SIZE) fail(`${tag} has two garments drafted from the same cut`);
      if (new Set(garments.map((g) => g.name)).size !== RACK_SIZE) fail(`${tag} repeats a garment name`);
      if (garments.some((g) => !g.pattern.panels.every((p) => Array.isArray(p.pts) && p.pts.length >= 3 && p.pts.every((pt) => pt.every(Number.isFinite))))) {
        fail(`panel geometry ${tag}`);
      }
      if (garments.some((g) => (layer.id === "outer" ? g.measurements.ease_cm < 10 : g.measurements.ease_cm < 4))) {
        fail(`${tag} carries a garment under the layer's ease floor`);
      }
      if (!garments.every((g) => g.layerId === layer.id && g.figureId === figure.id)) fail(`${tag} carries a garment from another rack`);
      if (garments.some((g) => !BLOCK_KINDS.includes(g.kind))) fail(`${tag} carries a garment with no block`);
      const symbols = garments.map((g) => garmentSymbol(figure.id, layer.id, g.glyph));
      if (symbols.some((id) => !hasGarmentSymbol(id))) fail(`${tag} points at a symbol the sprite does not carry`);
      // five to a row: a row is what the eye compares, and a row never repeats a drawing
      for (let row = 0; row * 5 < symbols.length; row += 1) {
        const five = symbols.slice(row * 5, row * 5 + 5);
        if (new Set(five).size !== five.length) fail(`${tag} row ${row + 1} shows the same glyph twice`);
      }
      tiles += symbols.length;
      // the body must reach the numbers, not only the name: a woman's coat is not a man's
      const other = FIGURES.find((f) => f.band === figure.band && f.sex !== figure.sex);
      if (other) {
        const mine = garments[0];
        const peer = garmentsFor(other.id, layer.id).find((g) => g.kind === mine.kind);
        if (peer && peer.measurements.bust_cm === mine.measurements.bust_cm && peer.measurements.hip_cm === mine.measurements.hip_cm) {
          fail(`${tag} drafts the same body numbers as ${other.id} (${mine.kind})`);
        }
      }
    }
  }
  if (tiles !== 500) fail(`the wardrobe should hold 500 garments (found ${tiles})`);
  out.push(`PASS  ${RACK_SIZE} catalogue garments per body × layer (${tiles} garments, no repeated cut, no repeated glyph in a row)`);

  // and the body reaches the *length* as well: the same block on a toddler is shorter
  const infantCoat = garmentsFor("infant-boy", "outer").find((g) => g.kind === "coat");
  const manCoat = garmentsFor("man", "outer").find((g) => g.kind === "coat");
  if (infantCoat && manCoat && infantCoat.measurements.length_cm < manCoat.measurements.length_cm * 0.6) {
    out.push(`PASS  the age band reaches the block (a coat is ${infantCoat.measurements.length_cm} cm on an infant, ${manCoat.measurements.length_cm} cm on a man)`);
  } else fail(`the age band does not scale the block (${infantCoat?.measurements.length_cm} vs ${manCoat?.measurements.length_cm})`);
}

// the catalogue itself: 500 fixed garments, every bucket twenty-five, every name with a block
{
  const names = new Set();
  let total = 0;
  for (const figure of FIGURES) {
    for (const layer of LAYERS) {
      for (const g of garmentsFor(figure.id, layer.id)) {
        names.add(g.name);
        total += 1;
        if (!g.why) fail(`${g.name} was classified without a reason`);
        if (!g.glyph) fail(`${g.name} was never given a drawing`);
      }
    }
  }
  if (total !== 500) fail(`the catalogue should hold 500 garments (found ${total})`);
  if (names.size !== 500) fail(`the catalogue repeats a name (${names.size} distinct of ${total})`);
  if (FIGURES.length !== 10) fail(`ten bodies, five age bands × two genders (found ${FIGURES.length})`);
  if (new Set(FIGURES.map((f) => f.band)).size !== 5) fail("the bodies do not cover five age bands");
  if (FIGURES.some((f) => !f.wardrobe || f.wardrobe.inner_and_lounge_wear.length !== 25 || f.wardrobe.outer_and_main_wear.length !== 25)) {
    fail("a body's wardrobe is not 25 + 25");
  }
  out.push(`PASS  the catalogue is the JSON: 500 fixed garments, ${FIGURES.length} bodies, 25 per bucket`);
}

// one sprite, one hundred symbols: 25 studies per layer at the drawer's two proportions.
// Ten bodies share them — the five adult bodies draw one glyph, the five child bodies the
// other, and the adult and the child never draw the same one.
{
  if (GARMENT_SYMBOL_COUNT !== 100) fail(`the sprite should carry 100 symbols (has ${GARMENT_SYMBOL_COUNT})`);
  const symbols = new Set();
  for (const layer of LAYERS) {
    const bank = GLYPH_BANK[layer.id];
    if (bank.length !== 25) fail(`${layer.id}: the drawer offers 25 drawings (has ${bank.length})`);
    for (const { slug } of bank) {
      const adult = garmentSymbol("man", layer.id, slug);
      const woman = garmentSymbol("woman", layer.id, slug);
      const teen = garmentSymbol("teen-girl", layer.id, slug);
      const child = garmentSymbol("boy", layer.id, slug);
      const infant = garmentSymbol("infant-boy", layer.id, slug);
      if (adult !== woman || adult !== teen) fail(`${slug}: the adult bodies should share a glyph`);
      if (child !== infant) fail(`${slug}: the child bodies should share a glyph`);
      if (adult === child) fail(`${slug}: the adult and the child glyph must differ`);
      if (!hasGarmentSymbol(adult) || !hasGarmentSymbol(child)) fail(`${slug}: a symbol is missing from the sprite`);
      symbols.add(adult);
      symbols.add(child);
    }
  }
  if (symbols.size !== 100) fail(`the drawer uses ${symbols.size} symbols, the sprite carries 100`);
  out.push(`PASS  one sprite, ${symbols.size} traced symbols, two proportions for ten bodies`);
}

// every garment type must be cut from its own construction — if two kinds ever share a
// piece list, somebody has quietly collapsed the block room back into one shape
{
  const byKind = new Map();
  for (const figure of FIGURES) {
    for (const layer of LAYERS) {
      for (const garment of garmentsFor(figure.id, layer.id)) {
        if (!byKind.has(garment.kind)) byKind.set(garment.kind, garment);
      }
    }
  }

  const bbox = (pts) => {
    const xs = pts.map((p2) => p2[0]);
    const ys = pts.map((p2) => p2[1]);
    return `${Math.round(Math.max(...xs) - Math.min(...xs))}x${Math.round(Math.max(...ys) - Math.min(...ys))}`;
  };

  const signatures = new Map();
  for (const [kind, garment] of byKind) {
    const panels = garment.pattern.panels;
    const sig = panels.map((p2) => `${p2.code}${p2.name}:${p2.pts.length}:${bbox(p2.pts)}`).join("|");
    if (signatures.has(sig)) fail(`${signatures.get(sig)} and ${kind} are cut the same way`);
    else signatures.set(sig, kind);
    const codes = panels.map((p2) => p2.code).join("");
    if (codes !== "ABCDEFGHI".slice(0, panels.length)) fail(`${kind} piece codes are ${codes}`);
    if (panels.some((p2) => !p2.darts)) fail(`${kind} piece without a dart array`);
  }
  if (signatures.size >= 12) out.push(`PASS  12 distinct block constructions (${[...signatures.values()].sort().join(", ")})`);
  else fail(`only ${signatures.size} distinct block constructions`);
}

// ---------------------------------------------------------------------------
// three drafting engines, one panel model
// ---------------------------------------------------------------------------
async function engineChecks() {
  const kinds = new Map();
  for (const layer of LAYERS) {
    for (const garment of garmentsFor("woman", layer.id)) if (!kinds.has(garment.kind)) kinds.set(garment.kind, garment);
  }
  const sig = (panels) => panels.map((p2) => `${p2.code}${p2.pts.length}${p2.pts.map((q) => q.join(",")).join(";")}`).join("|");
  const areas = (p2) => {
    let a = 0;
    for (let i = 0; i < p2.pts.length; i += 1) {
      const [x1, y1] = p2.pts[i];
      const [x2, y2] = p2.pts[(i + 1) % p2.pts.length];
      a += x1 * y2 - x2 * y1;
    }
    return Math.abs(a / 2);
  };

  let drafted = 0;
  const geometry = Object.fromEntries(ENGINES.map((e) => [e.id, new Set()]));
  for (const [kind, garment] of kinds) {
    const perEngine = {};
    for (const engine of ENGINES) {
      const result = await draftWith(engine.id, garment);
      perEngine[engine.id] = result;
      drafted += 1;
      if (result.panels.length < 2) fail(`${kind}/${engine.id} drafted ${result.panels.length} pieces`);
      if (result.panels.some((p2) => p2.pts.length < 3)) fail(`${kind}/${engine.id} has a piece under three points`);
      if (result.panels.some((p2) => p2.pts.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y)))) {
        fail(`${kind}/${engine.id} produced a non-finite coordinate`);
      }
      if (result.panels.some((p2) => areas(p2) < 1)) fail(`${kind}/${engine.id} has a zero-area piece`);
      const codes = result.panels.map((p2) => p2.code);
      if (new Set(codes).size !== codes.length || codes.some((c) => !/^[A-Z]{1,2}$/.test(c))) {
        fail(`${kind}/${engine.id} piece codes are ${codes.join("")}`);
      }
      geometry[engine.id].add(sig(result.panels));
    }
    // the picker has to change the cut, or it is decoration — no two sources, and no source
    // and the atelier's own block, may land on the same geometry for a kind
    for (const a of ENGINES) {
      for (const b of ENGINES) {
        if (a.id >= b.id) continue;
        if (sig(perEngine[a.id].panels) === sig(perEngine[b.id].panels)) {
          fail(`${kind}: ${a.label} and ${b.label} draft the same cut`);
        }
      }
    }
  }
  out.push(
    `PASS  ${ENGINES.length} engines draft all ${kinds.size} kinds (${drafted} drafts, ${await perEngineCount(kinds, ENGINES)} pieces)`
  );
  if (geometry.atelier.size < kinds.size) fail("atelier engine repeats a construction across kinds");
  // FreeSewing legitimately reuses one published design for two garment classes (carlton
  // coats and robes); what must not repeat is the *cut*, which the fit numbers separate.
  for (const engine of ENGINES) {
    if (geometry[engine.id].size < kinds.size) fail(`${engine.label} engine repeats a cut across kinds`);
  }
  out.push(`PASS  each engine keeps ${kinds.size} distinct cuts`);
}

async function perEngineCount(kinds, engines) {
  let n = 0;
  for (const [, garment] of kinds) for (const engine of engines) n += (await draftWith(engine.id, garment)).panels.length;
  return n;
}

// ---------------------------------------------------------------------------
// the Seamly2D file: real schema, real round-trip, real formula engine
// ---------------------------------------------------------------------------
async function seamlyChecks() {
  const garment = garmentsFor("woman", "outer")[0];
  const draft = draftSeamly(garment);
  const val = draft.files.val;

  /* the file has to be a Seamly pattern, not a picture of one */
  const head = [
    "<version>0.2.4</version>",
    "<unit>cm</unit>",
    "<increments>",
    '<increment name="#ease"',
    '<increment name="#sa"',
    "<calculation>",
    '<point type="single"',
    '<point type="endLine"',
    '<spline id=',
    "<details>",
    '<detail name=',
    "<nodes>",
    "<node idObject=",
    "</pattern>",
  ];
  const missing = head.filter((needle) => !val.includes(needle));
  if (missing.length) fail(`the .val is missing ${missing.join(", ")}`);
  else out.push("PASS  the .val carries a Seamly2D calculation/details tree");

  /* and it has to be parametric: coordinates as formulas over measurements + increments */
  const formulas = [...val.matchAll(/(?:length|angle|formula|\sx|\sy)="([^"]*)"/g)]
    .map((m) => m[1])
    .filter((v) => v && !/^-?\d*\.?\d+$/.test(v));
  const parametric = formulas.filter((f) => /(_circ|_width|waist_to|trouser_inseam|armhole_circ|#ease|#length|#sleeve|#hem|#sa)/.test(f));
  if (parametric.length < 8) fail(`only ${parametric.length} of ${formulas.length} formulas read measurements/increments`);
  else out.push(`PASS  ${parametric.length} formula${parametric.length === 1 ? "" : "s"} in the .val read measurements and increments`);

  const draws = (val.match(/<draw /g) || []).length;
  if (draws !== draft.panels.length) fail(`.val has ${draws} draws for ${draft.panels.length} panels`);
  else out.push(`PASS  one draw per drafted piece (${draws})`);

  const smis = draft.files.smis;
  const measurements = Object.keys(seamlyMeasurements(garment)).length;
  if (!smis.includes("<measurements>") || (smis.match(/<measurement /g) || []).length !== measurements) {
    fail("the .smis does not list every measurement the .val refers to");
  } else out.push(`PASS  the .smis lists ${measurements} measurements, cm, custom system`);

  /* the draft is the file: reading it back with this body's numbers gives the panels */
  const again = draftVal(val, seamlyMeasurements(garment));
  const same = again.panels.every((p2, i) => JSON.stringify(p2.pts) === JSON.stringify(draft.panels[i].pts));
  if (!same) fail("re-reading the .val did not reproduce the same panels");
  else out.push("PASS  the sheet is the .val read back and evaluated");

  /* dynamic: a different body ⇒ different pieces, out of the same file */
  const bigger = draftVal(val, { ...seamlyMeasurements(garment), chest_circ: garment.measurements.bust_cm + 20 });
  const width = (panels) => Math.max(...panels[0].pts.map((q) => q[0]));
  if (!(width(bigger.panels) > width(draft.panels) + 1)) fail("a wider chest did not widen the .val's panels");
  else out.push(`PASS  the same .val drafts wider on a wider chest (${width(draft.panels)} → ${width(bigger.panels)} cm)`);

  /* dynamic: different increments ⇒ different pieces, out of the same file */
  const longer = draftSeamly({
    ...garment,
    measurements: { ...garment.measurements, length_cm: garment.measurements.length_cm + 15, ease_cm: garment.measurements.ease_cm + 6 },
  });
  const height = (panels) => Math.max(...panels[0].pts.map((q) => q[1]));
  if (!(height(longer.panels) > height(draft.panels) + 5)) fail("the garment's own length did not move the .val's hem");
  else out.push(`PASS  the garment's increments re-draft the .val (${height(draft.panels)} → ${height(longer.panels)} cm)`);

  const increments = seamlyIncrements(garment);
  if (!Object.keys(increments).every((k) => typeof increments[k] === "number")) fail("a garment increment is not a number");
  else if (draft.stats.formulas < 8) fail(`only ${draft.stats.formulas} formulas resolved`);
  else out.push(`PASS  ${draft.stats.formulas} formulas resolve per draft, increments ${Object.entries(increments).map(([k, v]) => `#${k} ${v}`).join(" ")}`);

  /* an unknown node fails loudly instead of drawing half a piece */
  const walk = `<pattern><version>0.2.4</version><unit>cm</unit><draw name="probe"><calculation>
    <point type="single" id="1" name="A" x="1.5" y="2.5"/>
    <point type="endLine" id="2" name="B" basePoint="1" angle="90" length="chest_circ/4 + #ease/2"/>
    <point type="nonsenseNode" id="3" name="C" basePoint="1"/>
  </calculation></draw></pattern>`;
  let loud = false;
  try {
    draftVal(walk, { chest_circ: 92 }, { ease: 6 });
  } catch (err) {
    loud = /nonsenseNode/.test(err.message);
  }
  if (!loud) fail("an unsupported Seamly node was drafted instead of reported");
  else out.push("PASS  an unsupported Seamly node is reported, not guessed");

  if (Math.abs(evaluate("chest_circ/4 + #ease/2", { chest_circ: 92, increments: { ease: 6 } }) - 26) < 1e-9) {
    out.push("PASS  formula engine resolves measurements and increments");
  } else fail("formula engine returned the wrong value");
  if (evaluate("-2 + 3 * (4 - 1)^2 / 2", {}) === 11.5) out.push("PASS  formula engine honours precedence, powers and unary minus");
  else fail("formula engine precedence is wrong");
  if (Math.abs(evaluate("sqrt(4)+sin(30)+cos(60)+pi()/pi()", {}) - 4) < 1e-9) {
    out.push("PASS  formula engine has the trigonometric verbs Seamly patterns use");
  } else fail("formula engine trigonometry is wrong");
}

// ---------------------------------------------------------------------------
// FreeSewing: the published designs, drafted live
// ---------------------------------------------------------------------------
async function freesewingChecks() {
  // the catalogue is 500 garments now, so the probe reads both of a woman's racks
  const rackOf = (figureId) => [...garmentsFor(figureId, "inner"), ...garmentsFor(figureId, "outer")];
  const tee = rackOf("woman").find((g) => g.kind === "tee" && g.measurements.sleeve_cm >= 10);
  const shirt = rackOf("woman").find((g) => g.kind === "shirt");
  const coat = rackOf("woman").find((g) => g.kind === "coat");
  const skirt = rackOf("woman").find((g) => g.kind === "skirt");
  const trousers = rackOf("woman").find((g) => g.kind === "trousers");

  const runs = [
    ["tee", tee, "teagan"],
    ["shirt", shirt, "simon"],
    ["coat", coat, "carlton"],
    ["skirt", skirt, "sandy"],
    ["trousers", trousers, "titan"],
  ];
  for (const [label, garment, slug] of runs) {
    if (!garment) {
      fail(`no ${label} garment to draft`);
      continue;
    }
    const draft = await draftFreesewing(garment);
    if (!draft.stats.design.includes(`@freesewing/${slug}@`)) fail(`${label} drafted with ${draft.stats.design}, not @freesewing/${slug}`);
    else if (!draft.panels.length) fail(`${label} drafted no panels`);
    else out.push(`PASS  ${label} is drafted by the published @freesewing/${slug} (${draft.panels.length} panels)`);
  }

  /* the panels are FreeSewing's parts, named by its own draft */
  const shirtDraft = await draftFreesewing(shirt);
  const labels = shirtDraft.panels.map((p2) => p2.label);
  for (const needle of ["COLLAR", "SLEEVE", "FRONT", "BACK"]) {
    if (!labels.some((l) => l.includes(needle))) fail(`the shirt has no ${needle} panel (${labels.join(", ")})`);
  }
  out.push(`PASS  the sheet's pieces are FreeSewing's parts (${labels.slice(0, 5).join(", ")}…)`);

  /* live, not stored: the same garment at a wider ease drafts different geometry */
  const wider = await draftFreesewing({
    ...tee,
    measurements: { ...tee.measurements, ease_cm: tee.measurements.ease_cm + 10, length_cm: tee.measurements.length_cm + 10 },
  });
  const tight = await draftFreesewing(tee);
  const width = (draft) => Math.max(...draft.panels[0].pts.map((q) => q[0]));
  if (!(width(wider) > width(tight) + 1)) fail("more ease did not widen the FreeSewing cut");
  else out.push(`PASS  more ease re-drafts the FreeSewing cut (${width(tight)} → ${width(wider)} cm)`);

  /* the trouser block takes the length straight through (no design ceiling to hit), so it is
     the honest place to assert that a longer garment drafts a longer cut */
  const height = (draft) => Math.max(...draft.panels[0].pts.map((q) => q[1]));
  const legBase = await draftFreesewing(trousers);
  const longer = await draftFreesewing({ ...trousers, measurements: { ...trousers.measurements, length_cm: trousers.measurements.length_cm + 12 } });
  if (!(height(longer) > height(legBase) + 4)) fail("a longer garment did not lengthen the FreeSewing cut");
  else out.push(`PASS  a longer garment re-drafts the FreeSewing cut (${height(legBase)} → ${height(longer)} cm, ${trousers.name})`);

  /* the option values are the garment's, clamped to the design's own ranges */
  if (!(tight.stats.options.chestEase > 0)) fail("FreeSewing drafted without a chestEase from the garment");
  else out.push(`PASS  the draft carries the garment's options (${Object.entries(tight.stats.options).map(([k, v]) => `${k} ${typeof v === "number" ? Math.round(v * 1000) / 10 + "%" : v}`).join(" ")})`);

  /* the body bridge: nine garment numbers ⇒ FreeSewing's measurement vocabulary */
  const body = fsMeasurements(tee.measurements);
  const wanted = ["chest", "waist", "seat", "neck", "hpsToWaistBack", "crossSeam", "shoulderToWrist", "wrist"];
  const missingBody = wanted.filter((k) => typeof body[k] !== "number" || !(body[k] > 0));
  if (missingBody.length) fail(`the FreeSewing body model is missing ${missingBody.join(", ")}`);
  else if (body.chest !== tee.measurements.bust_cm) fail("the body model does not carry the garment's chest");
  else out.push("PASS  the body model fills FreeSewing's measurement names from the garment's nine");

  /* every kind has a published design, and nothing silently falls back to the atelier */
  const kinds = new Set();
  for (const layer of LAYERS) for (const garment of garmentsFor("woman", layer.id)) kinds.add(garment.kind);
  const unmapped = [...kinds].filter((kind) => !FS_BLOCKS[kind]);
  if (unmapped.length) fail(`no FreeSewing block for ${unmapped.join(", ")}`);
  else out.push(`PASS  all ${kinds.size} garment kinds name a published FreeSewing design`);

  /* the SVG reader is what turns FreeSewing's render into panels */
  const camel = readStacks(
    '<svg><!-- Start of group #fs-stack-simon.collarStand --><g id="fs-stack-simon.collarStand" transform="translate(4, 6)">' +
      '<path id="fs-1" class="fabric" d="M 0,0 L 10,0 L 10,5 Z"/></g><!-- end of group #fs-stack-simon.collarStand --></svg>'
  );
  if (camel.length !== 1 || camel[0].fabrics.length !== 1) fail("the FreeSewing SVG reader missed a stack");
  else if (flattenD("M 0,0 L 10,0 L 10,5 Z").length !== 3) fail("the path flattener lost a vertex");
  else out.push("PASS  FreeSewing's rendered SVG reads back as panels");
}

// ---------------------------------------------------------------------------
// the planner: deterministic, schema-checked, audited
// ---------------------------------------------------------------------------
async function plannerChecks() {
  const garment = garmentsFor("woman", "outer")[3];
  const prompt = buildPrompt({ garment, engineId: "freesewing" });
  const a = complete(prompt);
  const b = complete(prompt);
  if (a.text === b.text && a.hash === b.hash) out.push("PASS  the planner is deterministic (same brief, same answer, same hash)");
  else fail("the planner answers differently for the same brief");

  let json = null;
  try {
    json = JSON.parse(a.text);
  } catch (error) {
    fail(`the planner did not answer with JSON: ${error.message}`);
  }
  const validated = validatePlan(json);
  if (validated.ok && validated.plan.adjust.ease_cm >= 0) out.push("PASS  the plan validates against the schema");
  else fail(`plan validation failed: ${validated.repairs.join("; ")}`);

  const clamped = validatePlan({ engine: "seamly", adjust: { ease_cm: 96, sa_cm: -4 } });
  if (clamped.plan.adjust.ease_cm === 24 && clamped.plan.adjust.sa_cm === 0) out.push("PASS  out-of-range fit numbers are clamped, not trusted");
  else fail(`clamping failed: ${JSON.stringify(clamped.plan.adjust)}`);

  const thin = validatePlan({ engine: "seamly" });
  if (thin.ok && thin.warnings.length >= 2) out.push(`PASS  a thin plan is defaulted and reported (${thin.warnings.length} warnings)`);
  else fail("a plan with no fit numbers was not flagged");
  const broken = validatePlan("seamly, please make it nice");
  if (!broken.ok && broken.repairs.length) out.push("PASS  a non-object answer is rejected outright");
  else fail("a prose answer passed validation");

  const draft = await draftWith("freesewing", { ...garment, measurements: { ...garment.measurements, ease_cm: 14 } });
  const audit = auditPanels(draft.panels, { ...garment, measurements: { ...garment.measurements, ease_cm: 14 } });
  if (audit.pass && audit.checks.length >= 6) out.push(`PASS  the audit holds on a clean draft (${audit.checks.map((c) => c.id).join(", ")})`);
  else fail(`audit failed on a clean draft: ${audit.failures.map((f) => `${f.id} ${f.detail}`).join("; ")}`);

  const tight = auditPanels(draft.panels, { ...garment, measurements: { ...garment.measurements, ease_cm: 2 } });
  if (!tight.pass && tight.failures.some((f) => f.id === "ease-floor")) out.push("PASS  the audit catches a too-tight outer layer");
  else fail("the audit let a 2 cm ease through on a coat");
}

// ---------------------------------------------------------------------------
// the 2D pattern log: is the sheet generated every time, or served from somewhere?
// ---------------------------------------------------------------------------
async function draftLogChecks() {
  resetDraftMemory();
  const garment = garmentsFor("woman", "outer").find((g) => g.kind === "coat") || garmentsFor("woman", "outer")[0];
  const lines = [];
  const records = [];
  const log = (message, meta) => lines.push({ message, meta });
  const options = { log, onRecord: (r) => records.push(r) };

  const first = await draftWith("freesewing", garment, options);
  const again = await draftWith("freesewing", garment, options);
  const moved = await draftWith("freesewing", { ...garment, measurements: { ...garment.measurements, ease_cm: garment.measurements.ease_cm + 8 } }, options);

  // 1. every engine reports its phases, and every phase says what it cost
  const phases = first.detail?.phases || [];
  if (phases.length >= 4 && phases.every((p) => p.name && Number.isFinite(p.ms) && p.note)) {
    out.push(`PASS  the engine reports each generation step (${phases.map((p) => p.name).join(" → ")})`);
  } else fail(`the engine phases are incomplete: ${JSON.stringify(phases).slice(0, 200)}`);
  if (phases.some((p) => /import/.test(p.name)) && phases.some((p) => /parse/.test(p.name))) {
    out.push("PASS  the log names the import (fetch) and the parse (SVG → panels) separately");
  } else fail("the import and parse phases were not reported apart");

  // 2. the same inputs must reproduce the same geometry — that is how we know nothing is cached
  if (first.fingerprint === again.fingerprint && again.verdict === "repeat") {
    out.push(`PASS  a repeat draft reproduces ${first.fingerprint} exactly and is labelled a deterministic repeat`);
  } else fail(`the repeat draft changed geometry (${first.fingerprint} → ${again.fingerprint}, ${again.verdict})`);

  // 3. different fit numbers must move the geometry, and say so
  if (moved.fingerprint !== first.fingerprint && moved.verdict === "dynamic") {
    out.push(`PASS  changing ease by 8 cm moves the geometry (${first.fingerprint} → ${moved.fingerprint}) and is labelled DYNAMIC`);
  } else fail(`the geometry did not move when ease changed (${first.fingerprint} → ${moved.fingerprint}, ${moved.verdict})`);

  // 4. the log itself carries the verdict, so a pasted bundle needs no interpretation
  const dynamic = lines.find((l) => l.meta?.verdict === "dynamic");
  const repeat = lines.find((l) => l.meta?.verdict === "repeat");
  if (dynamic && /inputs changed/.test(dynamic.message) && repeat && /identical inputs/.test(repeat.message)) {
    out.push("PASS  the pattern log prints both verdicts in words (inputs changed / identical inputs)");
  } else fail("the pattern log does not explain the verdict");
  if (records.length === 3 && records.every((r) => r.hash && r.inputHash && r.steps > 0 && r.source)) {
    out.push("PASS  each draft leaves a record (source, hashes, steps) for the bundle's draft table");
  } else fail(`draft records are incomplete: ${JSON.stringify(records).slice(0, 200)}`);

  // 5. the Seamly engine narrates its own pipeline the same way
  resetDraftMemory();
  const seamyLines = [];
  const seamly = await draftWith("seamly", garment, { log: (m, meta) => seamyLines.push({ m, meta }) });
  const seamlyPhases = seamly.detail?.phases || [];
  if (seamlyPhases.some((p) => /template/.test(p.name)) && seamlyPhases.some((p) => /^eval /.test(p.name)) && seamly.fingerprint) {
    out.push(`PASS  the Seamly engine logs .val → eval → panels (${seamlyPhases.map((p) => p.name).join(" → ")})`);
  } else fail(`the Seamly phases are incomplete: ${JSON.stringify(seamlyPhases).slice(0, 200)}`);
  if (seamyLines.some((l) => /files written/.test(l.m))) out.push("PASS  the log records the .val + .smis it wrote");
  else fail("the log did not record the files the Seamly engine wrote");

  // 6. the copied bundle gets a dedicated section, before the UI log
  const session = createSession();
  resetDraftMemory();
  await draftWith("freesewing", garment, { log: (m, meta) => (session.entries.push({ seq: 0, t: 0, channel: "pattern", message: m, meta })), onRecord: (r) => session.drafts.push(r) });
  const bundle = buildDebugReport(session, { step: 5, stepName: "studio", figure: null, layer: null, garment, popup: "none", engine: engineById("freesewing"), draft: { ...first, verdict: { stamp: "QC" } } });
  const at = bundle.indexOf("--- 2D PATTERN LOG");
  const uiAt = bundle.indexOf("--- UI LOG");
  if (at > 0 && uiAt > at && bundle.includes("--- VERDICT ---") && bundle.includes("--- DRAFTS IN THIS SESSION")) {
    out.push("PASS  the bundle has a 2D pattern log section, with a per-draft table and a verdict");
  } else fail("the 2D pattern log is missing from the bundle");
}

// ---------------------------------------------------------------------------
// the planner transport: live edge function first, deterministic mock as the floor
// ---------------------------------------------------------------------------
async function plannerTransportChecks() {
  const garment = garmentsFor("woman", "outer")[2];
  const prompt = buildPrompt({ garment, engineId: "atelier" });

  if (prompt.brief && typeof prompt.brief === "object" && JSON.stringify(prompt.brief).length > 40) {
    out.push("PASS  the brief is structured JSON, not a prose prompt");
  } else fail("buildPrompt did not produce a brief object");

  // 1. no configuration at all → mock, never a network call
  {
    const planner = createPlanner({ url: "", key: "" });
    const answer = await planner.request(prompt);
    if (planner.mode === "mock" && answer.provider === "mock" && JSON.parse(answer.text)) {
      out.push("PASS  an unconfigured build plans with the mock and nothing else");
    } else fail(`unconfigured planner ran in ${planner.mode} mode`);
  }

  // 2. a live function that answers → the plan comes from the edge, not the mock
  {
    let seen = null;
    const fetchImpl = async (url, init) => {
      seen = { url, body: JSON.parse(init.body), headers: init.headers };
      return new Response(
        JSON.stringify({
          text: JSON.stringify({
            engine: "atelier",
            style: "relaxed",
            adjust: { ease_cm: 12, sa_cm: 1.5 },
            expect: ["closed", "ease-floor"],
            rationale: "live answer",
            confidence: 0.9,
          }),
          usage: { prompt_tokens: 111, completion_tokens: 39 },
          hash: 123456,
          model: "stub-model",
        }),
        { status: 200 }
      );
    };
    const planner = createPlanner({ url: "https://example.supabase.co/functions/v1/loomspire-planner", key: "pk_pub", fetchImpl });
    const answer = await planner.request(prompt);
    const plan = JSON.parse(answer.text);
    const okBody = seen && seen.body.brief && seen.body.brief.kind === garment.kind && !seen.body.system;
    if (
      planner.mode === "live" &&
      answer.provider === "edge" &&
      answer.model === "stub-model" &&
      answer.usage.completion_tokens === 39 &&
      plan.adjust.ease_cm === 12 &&
      okBody &&
      seen.headers.apikey === "pk_pub" &&
      !JSON.stringify(seen.body).includes("You are Loomspire")
    ) {
      out.push("PASS  a live edge function supplies the plan; only a brief is sent, never a system prompt");
    } else {
      fail(`live planner path broken (${JSON.stringify({ mode: planner.mode, provider: answer.provider, body: seen?.body?.kind })} )`);
    }
    // the loop runs end to end on the live answer
    const report = await runPatternAgent({ garment, engineId: "atelier", request: planner.request });
    if (report.panels.length === garment.pattern.panels.length && report.usage.provider === "edge") {
      out.push(`PASS  the agent loop runs on a live plan (${report.attempts} pass, audit ${report.audit.checks.filter((c) => c.pass).length}/${report.audit.checks.length})`);
    } else fail("the agent loop did not consume the live plan");
  }

  // 2b. the local planner: a relative URL and no key at all
  {
    let seen = null;
    const fetchImpl = async (url, init) => {
      seen = { url, headers: init.headers, body: JSON.parse(init.body) };
      return new Response(
        JSON.stringify({
          text: JSON.stringify({ engine: "atelier", style: "classic", adjust: { ease_cm: 10, sa_cm: 1.2 }, expect: [], rationale: "local", confidence: 0.7 }),
          usage: { prompt_tokens: 90, completion_tokens: 22 },
          hash: 42,
          model: "qwen2.5:1.5b-instruct",
          provider: "local-planner",
        }),
        { status: 200 }
      );
    };
    const planner = createPlanner({ url: "/planner/plan", key: "", fetchImpl });
    const answer = await planner.request(prompt);
    const local = planner.mode === "live" && answer.provider === "local-planner" && planner.label === "local";
    const noKey = seen && !seen.headers.apikey && !seen.headers.Authorization;
    if (local && noKey && JSON.parse(answer.text).adjust.sa_cm === 1.2) {
      out.push("PASS  a relative URL and no key drive the local planner, same contract");
    } else fail(`local planner path broken (${JSON.stringify({ mode: planner.mode, provider: answer.provider, label: planner.label, headers: seen?.headers })} )`);
  }

  // 2c. the timeout ceiling: 4 s by default (a hosted API), 20 s in the Docker build (a CPU model)
  {
    const { PLANNER_CONFIG } = await import("../src/agents/llm.js");
    // the ceiling is a build knob, clamped to 1–60 s; whatever this build set, both must agree
    const expected = Math.min(60000, Math.max(1000, Number(import.meta.env.VITE_PLANNER_TIMEOUT_MS) || 4000));
    let aborted = false;
    const slow = (url, init) =>
      new Promise((resolve, reject) => {
        init.signal?.addEventListener("abort", () => {
          aborted = true;
          reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
        });
      });
    const planner = createPlanner({ url: "/planner/plan", key: "", fetchImpl: slow, timeoutMs: 40 });
    const answer = await planner.request(prompt);
    if (PLANNER_CONFIG.timeoutMs === expected && aborted && answer.provider === "mock" && answer.fallback === "timeout") {
      out.push(`PASS  a plan that outlives its ${expected} ms ceiling aborts and falls back to the mock`);
    } else {
      fail(`timeout ceiling not honoured (${JSON.stringify({ configured: PLANNER_CONFIG.timeoutMs, aborted, provider: answer.provider, fallback: answer.fallback })} )`);
    }
  }

  // 3. the function has no model key yet → 503 missing_key → fall back to the mock
  {
    const fetchImpl = async () => new Response(JSON.stringify({ error: "no key", code: "missing_key" }), { status: 503 });
    const planner = createPlanner({ url: "https://example.supabase.co/functions/v1/loomspire-planner", key: "pk_pub", fetchImpl });
    const answer = await planner.request(prompt);
    if (answer.provider === "mock" && answer.fallback === "missing_key") out.push("PASS  an unkeyed function degrades to the mock and names the reason");
    else fail(`missing_key fallback wrong (${answer.provider} / ${answer.fallback})`);
  }

  // 4. a broken network / a model answering in prose must not break a screen
  {
    const throwing = async () => {
      throw Object.assign(new Error("boom"), { name: "TypeError" });
    };
    const a = await createPlanner({ url: "https://example.supabase.co/f/x", key: "k", fetchImpl: throwing }).request(prompt);
    const prose = async () => new Response("I think a relaxed fit would suit this coat nicely.", { status: 200 });
    const b = await createPlanner({ url: "https://example.supabase.co/f/x", key: "k", fetchImpl: prose }).request(prompt);
    if (a.provider === "mock" && b.provider === "mock" && Boolean(JSON.parse(b.text))) {
      out.push("PASS  a dead fetch and a non-JSON answer both fall back to the mock");
    } else fail("planner failure paths leaked");
    if (a.fallback && b.fallback) out.push(`PASS  both fallbacks are named in the log (${a.fallback} / ${b.fallback})`);
    else fail("fallback reasons are not recorded");
  }

  // 5. a prose *reply* that still validates is rejected by the agent's schema, not by luck
  {
    const planner = createPlanner({ url: "", key: "" });
    const answer = await planner.request(prompt);
    const validated = validatePlan(JSON.parse(answer.text));
    if (validated.ok) out.push("PASS  the mock's own answer passes the schema");
    else fail("the mock produced an answer its own validator rejects");
  }
}

const sewformerShell = html(<SewformerWorkspace />);
ok("the labelled SewFormer workspace mounts", sewformerShell, [
  "sewformer-workspace",
  "RGB input",
  "2D sewing pattern",
  "Front / back previews",
  "3D garment mesh",
  "Local approximation",
  "Direct SewFormer outputs",
  "Downstream / external applications",
]);
if (!sewformerShell.includes('data-approximation="true"')) fail("the local 3D/editing preview must be marked as an approximation");
else out.push("PASS  the schematic 3D/editing preview is labelled as an approximation");

const shell = html(<App />);
{
  // One board: a rail of bodies, two bars, and the middle where the sheet lands.
  ok("app shell mounts", shell, ["atelier", "rail", "platen", "bar-top", "bar-bottom", "board", "size-bar", "--zoom"]);
  ok("the main page has labelled workspace tabs", shell, ["workspace-tabs", "Drafting board", "SewFormer studio", "role=\"tablist\""]);
  if (!/class="size-bar[^"]*"/.test(shell) || !shell.includes('type="range"')) fail("no size bar in the shell");

  const avatars = (shell.match(/class="avatar(?: is-on)?"/g) || []).length;
  if (avatars === 10) out.push("PASS  the rail carries all ten bodies");
  else fail(`the rail carries ${avatars} bodies, not 10`);

  const sources = (shell.match(/class="source(?: is-on)?"/g) || []).length;
  if (sources === OFFERED_ENGINES.length) out.push(`PASS  the top bar arms one of ${sources} sources`);
  else fail(`the top bar has ${sources} sources, not ${OFFERED_ENGINES.length}`);
  if (/class="generate[^"]*"[^>]*disabled/.test(shell)) out.push("PASS  generate is inert until a garment is chosen");
  else fail("generate must wait for a garment");

  const drops = (shell.match(/<select /g) || []).length;
  if (drops === 2) out.push("PASS  the bottom bar is two dropdowns and no icons");
  else fail(`the bottom bar has ${drops} dropdowns, not 2`);
  // the wardrobe is filled from the chosen body, so at boot the two dropdowns are placeholders
  const options = [...shell.matchAll(/<option value="([^"]*)"[^>]*>([^<]*)<\/option>/g)];
  const real = options.filter(([, value]) => value).length;
  if (options.length === 2 && real === 0) out.push("PASS  at boot the bar holds two empty dropdowns — the wardrobe needs a body");
  else fail(`at boot the bar holds ${options.length} options (${real} named), expected two placeholders`);

  // the bars are the chrome: they are what the board is framed by, and nothing else is
  const stray = shell.match(/<(header|footer|nav|aside)\b/g) || [];
  const expected = ["<header", "<footer", "<aside"];
  const clean = stray.length === 3 && expected.every((tag) => stray.includes(tag));
  if (clean) out.push("PASS  three framing elements only: the body rail, the top bar, the bottom bar");
  else fail(`the shell frames itself with ${stray.length} elements: ${stray.join(", ")}`);
  if (shell.includes("<table") || shell.includes('role="navigation"')) fail("a table or a nav menu crept in");
  else out.push("PASS  no menu, no table, no navigation");
}

async function main() {
  await studioChecks();
  await plannerTransportChecks();
  await engineChecks();
  await freesewingChecks();
  await seamlyChecks();
  await plannerChecks();
  await draftLogChecks();

  const res = await apiGetGarments(session, { figureId: "woman", layerId: "outer", resolve: () => garmentsFor("woman", "outer") });
  if (res.data?.length !== RACK_SIZE) fail(`mock api did not return the ${RACK_SIZE} garments (${res.data?.length})`);
  const report = buildDebugReport(session, { screen: "board", figure: null, layer: null, garment: null, popup: "none" });
  ok("debug bundle sections", report, ["2D PATTERN LOG", "UI LOG", "BACKEND LOG", "MERGED TIMELINE", "LOOMSPIRE DEBUG BUNDLE"]);

  console.log(out.filter((l) => !l.startsWith("PASS")).join("\n") || "(no failures)");
  console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} checks passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
}

main();
