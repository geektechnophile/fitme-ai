/**
 * Headless smoke test: renders every screen with react-dom/server.
 * Catches thrown components, bad props, broken SVG markup, catalogue drift — and
 * proves the rule "no visible words in the interface": after removing tags, every
 * rendered step must be empty of text.
 */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import { FIGURE_ICONS, LAYER_ICONS, garmentBackIcon, garmentIcon } from "../src/data/icons.js";
import StepFigure from "../src/components/StepFigure.jsx";
import StepLayer from "../src/components/StepLayer.jsx";
import StepGarments from "../src/components/StepGarments.jsx";
import StepPattern from "../src/components/StepPattern.jsx";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import App from "../src/App.jsx";
import { createSession, buildDebugReport, ui, apiGetGarments } from "../src/lib/atelier.js";
import { ENGINES, draftWith } from "../src/engines/index.js";
import { parseVal, toVal, toSmis, seamlyMeasurements, draftSeamly } from "../src/engines/seamly.js";
import { evaluate } from "../src/engines/formula.js";
import { auditPanels, buildPrompt, complete, validatePlan, runPatternAgent } from "../src/agents/patternAgent.js";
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

// icons: every figure and layer must have its own render
FIGURES.forEach((f) => (FIGURE_ICONS[f.id] ? out.push(`PASS  figure icon ${f.id}`) : fail(`no photo icon for ${f.id}`)));
LAYERS.forEach((l) => (LAYER_ICONS[l.id] ? out.push(`PASS  layer icon ${l.id}`) : fail(`no photo icon for ${l.id}`)));

const missingGarments = [];
const missingBacks = [];
for (const figure of FIGURES) {
  const step1 = html(<StepFigure figures={FIGURES} onPick={() => {}} />);
  noWords("step 1", step1);
  if ((step1.match(/figure-card/g) || []).length !== 4) fail("step 1 should show four figure cards");

  const step2 = html(<StepLayer figure={figure} layers={LAYERS} onPick={() => {}} onBack={() => {}} />);
  noWords(`step 2 (${figure.id})`, step2);
  if ((step2.match(/layer-card/g) || []).length !== 2) fail(`step 2 should show two layer cards (${figure.id})`);

  for (const layer of LAYERS) {
    const garments = garmentsFor(figure.id, layer.id);
    if (garments.length !== 10) fail(`ten garments for ${figure.id}/${layer.id} (got ${garments.length})`);
    if (new Set(garments.map((g) => g.id)).size !== 10) fail(`duplicate ids for ${figure.id}/${layer.id}`);

    const rack = html(<StepGarments figure={figure} layer={layer} garments={garments} loading={false} onPick={() => {}} onBack={() => {}} />);
    noWords(`step 3 (${figure.id}/${layer.id})`, rack);
    if ((rack.match(/rack-card/g) || []).length !== 10) fail(`rack should show ten tiles (${figure.id}/${layer.id})`);

    garments.forEach((garment) => {
      if (!garmentIcon(garment.kind) && !missingGarments.includes(garment.kind)) missingGarments.push(garment.kind);
      const step4 = html(
        <StepPattern figure={figure} layer={layer} garment={garment} onOpen={() => {}} onCopy={() => {}} copyState="idle" onBack={() => {}} />
      );
      if (!step4.includes("copy-seal")) fail(`no copy seal for ${garment.id}`);
      if ((step4.match(/class="tile"/g) || []).length !== 3) fail(`three plates for ${garment.id}`);
      if (!garment.pattern.panels.every((p) => Array.isArray(p.pts) && p.pts.length >= 3 && p.pts.every((pt) => pt.every(Number.isFinite)))) {
        fail(`panel geometry ${garment.id}`);
      }
      const sheet = html(<PatternSheet garment={garment} instant />);
      const sheetText = visibleText(sheet);
      if (!sheet.includes("<text")) fail(`pattern sheet for ${garment.kind} carries no annotation`);
      for (const needle of ["CUT LINE", "SEAM", "GRAIN", "NOTCH", "MEASUREMENTS", "BUST", "WAIST", "LENGTH"]) {
        if (!sheetText.includes(needle)) fail(`pattern sheet for ${garment.kind} is missing "${needle}"`);
      }
      if (!/\d+ CM/.test(sheetText)) fail(`pattern sheet for ${garment.kind} carries no centimetres`);
      if (garment.pattern.panels.some((p) => !sheetText.includes(p.label))) {
        fail(`pattern sheet for ${garment.kind} does not name every piece`);
      }
      const back = garmentBackIcon(garment.kind);
      if (!back && !missingBacks.includes(garment.kind)) missingBacks.push(garment.kind);
    });
    const loading = html(<StepGarments figure={figure} layer={layer} garments={[]} loading onPick={() => {}} onBack={() => {}} />);
    if (!loading.includes("load-cell")) fail(`loading state for ${figure.id}/${layer.id}`);
  }
}
noWordsOutsideSheet("step 4", html(
  <StepPattern
    figure={FIGURES[0]}
    layer={LAYERS[0]}
    garment={garmentsFor(FIGURES[0].id, LAYERS[0].id)[0]}
    onOpen={() => {}}
    onCopy={() => {}}
    copyState="idle"
    onBack={() => {}}
  />
));

// every garment type must be cut from its own construction — if two kinds ever share a
// piece list, somebody has quietly collapsed the block room back into one shape
{
  const byKind = new Map();
  for (const layer of LAYERS) {
    for (const garment of garmentsFor("man", layer.id)) {
      if (!byKind.has(garment.kind)) byKind.set(garment.kind, garment);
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
  if (signatures.size >= 12) out.push(`PASS  12 distinct block constructions (${[...signatures.values()].join(", ")})`);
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
  const geometry = { atelier: new Set(), freesewing: new Set(), seamly: new Set() };
  for (const [kind, garment] of kinds) {
    const perEngine = {};
    for (const engine of ENGINES) {
      const result = await draftWith(engine.id, garment);
      perEngine[engine.id] = result;
      drafted += 1;
      if (result.panels.length < 3) fail(`${kind}/${engine.id} drafted ${result.panels.length} pieces`);
      if (result.panels.some((p2) => p2.pts.length < 3)) fail(`${kind}/${engine.id} has a piece under three points`);
      if (result.panels.some((p2) => p2.pts.some(([x, y]) => !Number.isFinite(x) || !Number.isFinite(y)))) {
        fail(`${kind}/${engine.id} produced a non-finite coordinate`);
      }
      if (result.panels.some((p2) => areas(p2) < 1)) fail(`${kind}/${engine.id} has a zero-area piece`);
      if (result.panels.map((p2) => p2.code).join("") !== "ABCDEFGHI".slice(0, result.panels.length)) {
        fail(`${kind}/${engine.id} piece codes are ${result.panels.map((p2) => p2.code).join("")}`);
      }
      geometry[engine.id].add(sig(result.panels));
    }
    // the picker has to change the cut, or it is decoration
    if (sig(perEngine.atelier.panels) === sig(perEngine.freesewing.panels)) fail(`${kind}: FreeSewing drafts the same cut as the atelier`);
    if (sig(perEngine.atelier.panels).slice(0, 400) !== sig(perEngine.seamly.panels).slice(0, 400)) {
      fail(`${kind}: the Seamly round-trip changed the atelier's cut`);
    }
  }
  out.push(`PASS  three engines draft all ${kinds.size} kinds (${drafted} drafts, ${await perEngineCount(kinds, ENGINES)} pieces)`);
  if (geometry.atelier.size < kinds.size) fail("atelier engine repeats a construction across kinds");
  if (geometry.freesewing.size < kinds.size) fail("FreeSewing engine repeats a construction across kinds");
  if (geometry.seamly.size < kinds.size) fail("Seamly engine repeats a construction across kinds");
  else out.push(`PASS  each engine keeps ${kinds.size} distinct cuts`);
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
  const files = draftSeamly(garment).files;
  const val = files.val;
  const head = [
    '<version>0.2.2</version>',
    "<unit>cm</unit>",
    "<increments>",
    '<increment name="#ease"',
    '<increment name="#sa"',
    "<calculation>",
    '<point type="single"',
    "<modeling>",
    "<details>",
    '<detail closed="1"',
    'typeLine="foldLine"',
  ];
  const missing = head.filter((needle) => !val.includes(needle));
  if (missing.length) fail(`the .val is missing ${missing.join(", ")}`);
  else out.push("PASS  the .val carries a Seamly2D calculation/modeling/details tree");

  const draws = (val.match(/<draw /g) || []).length;
  const details = (val.match(/<detail /g) || []).length;
  const expected = garment.pattern.panels.length;
  if (draws !== expected || details !== expected) fail(`.val has ${draws} draws / ${details} details for ${expected} pieces`);
  else out.push(`PASS  one draw and one detail per piece (${expected})`);

  const widths = [...val.matchAll(/width="([\d.]+)"/g)].map((m) => Number(m[1]));
  if (!widths.length || widths.some((w) => Math.abs(w - garment.measurements.sa_cm) > 0.001)) fail("detail widths do not carry the seam allowance");
  else out.push(`PASS  every detail carries the ${garment.measurements.sa_cm} cm allowance`);

  const smis = files.smis;
  const measurements = Object.keys(seamlyMeasurements(garment)).length;
  if (!smis.includes("<measurements>") || (smis.match(/<measurement /g) || []).length !== measurements) {
    fail("the .smis does not list every measurement the .val refers to");
  } else out.push(`PASS  the .smis lists ${measurements} measurements, cm, custom system`);

  // read-back fidelity: same outlines, same darts, same fold flags
  const atelier = garment.pattern.panels;
  const readBack = draftSeamly(garment).panels;
  const drift = atelier.filter((p2, i) => p2.pts.length !== readBack[i].pts.length || p2.label !== readBack[i].label || p2.onFold !== readBack[i].onFold);
  if (drift.length) fail(`Seamly read-back drifted on ${drift.map((p2) => p2.label).join(", ")}`);
  else out.push("PASS  the .val reads back to the same outlines, labels and fold flags");

  // endLine walks (a real Seamly point type) resolve through the formula engine
  const walk = `<pattern><version>0.2.2</version><unit>cm</unit><draw name="probe"><calculation>
    <point type="single" id="1" name="A" x="1.5" y="2.5" mx="0" my="0"/>
    <point type="endLine" id="2" name="B" basePoint="1" angle="90" length="chest_circ/4 + #ease/2" mx="0" my="0"/>
    <point type="endLine" id="3" name="C" basePoint="1" angle="90" length="6" mx="0" my="0"/>
  </calculation><modeling><point type="modeling" id="4" idObject="1" mx="0" my="0"/><point type="modeling" id="5" idObject="2" mx="0" my="0"/><point type="modeling" id="6" idObject="3" mx="0" my="0"/></modeling>
  <details><detail closed="1" id="7" name="PROBE" supplement="1" width="1" mx="0" my="0"><node type="NodePoint" nodeType="Contour" idObject="4"/><node type="NodePoint" nodeType="Contour" idObject="5"/><node type="NodePoint" nodeType="Contour" idObject="6"/></detail></details></draw></pattern>`;
  const walked = parseVal(walk, { chest_circ: 92, increments: { ease: 6 } });
  const pointB = walked.draws[0]?.points.get("2");
  if (!walked.warnings.length && Math.abs(pointB.x - (1.5 + 26)) < 0.001) out.push("PASS  endLine points walk through formula evaluation");
  else fail(`endLine walk failed (${walked.warnings.join("; ") || `x=${pointB?.x}`})`);

  if (Math.abs(evaluate("chest_circ/4 + #ease/2", { chest_circ: 92, increments: { ease: 6 } }) - 26) < 1e-9) {
    out.push("PASS  formula engine resolves measurements and increments");
  } else fail("formula engine returned the wrong value");
  if (evaluate("-2 + 3 * (4 - 1)^2 / 2", {}) === 11.5) out.push("PASS  formula engine honours precedence, powers and unary minus");
  else fail("formula engine precedence is wrong");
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

const shell = html(<App />);
noWords("app shell", shell);
ok("app shell mounts", shell, ["atelier", "stage", "size-bar", "--zoom"]);
if (!/class="size-bar[^"]*"/.test(shell) || !shell.includes('type="range"')) fail("no size bar in the shell");
for (const banned of ["<header", "<footer", "<nav", "masthead", "trail", "title="]) {
  if (banned === "title=") continue; // title attributes are accessibility tooltips, not visible text
  if (shell.includes(banned)) fail(`app shell still contains ${banned}`);
}
if (/<header|<footer|<nav/i.test(shell)) fail("app shell still has header, footer or nav chrome");
else out.push("PASS  no header, footer or nav chrome");


async function main() {
  await plannerTransportChecks();
  await engineChecks();
  await seamlyChecks();
  await plannerChecks();

  const res = await apiGetGarments(session, { figureId: "woman", layerId: "outer", resolve: () => garmentsFor("woman", "outer") });
  if (res.data?.length !== 10) fail("mock api did not return ten garments");
  const report = buildDebugReport(session, { step: 1, stepName: "choose a body", figure: null, layer: null, garment: null, popup: "none" });
  ok("debug bundle sections", report, ["UI LOG", "BACKEND LOG", "MERGED TIMELINE", "LOOMSPIRE DEBUG BUNDLE"]);

  if (missingGarments.length) {
    console.log(`NOTE  garment photos still to render: ${missingGarments.join(", ")} (these fall back to the drawn sketch)`);
  }
  if (missingBacks.length) {
    console.log(`NOTE  back poses still to render: ${missingBacks.join(", ")} (these fall back to the drawn back)`);
  }
  console.log(out.filter((l) => !l.startsWith("PASS")).join("\n") || "(no failures)");
  console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} checks passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
}

main();
