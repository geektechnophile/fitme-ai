/**
 * The pattern agent.
 *
 * An agentic loop around the drafting engines:
 *
 *   1. THINK   build a brief from the chosen body, layer, garment, fabric and engine;
 *              ask the model for a JSON *plan* (fit intents: wearing ease, seam allowance,
 *              which checks it expects to matter). Nothing is drafted yet.
 *   2. VALIDATE the answer against a schema. A malformed plan gets exactly one repair
 *              round-trip — the same discipline a real tool-using agent needs, because an
 *              LLM will eventually answer in prose instead of JSON.
 *   3. ACT     call the engine (`draftWith`) with the plan's fit numbers applied.
 *   4. OBSERVE run a production audit on the resulting cuts — closed pieces, minimum
 *              sizes, cut counts, notch coverage, front/back balance, ease floor.
 *   5. REPAIR  if the audit fails, adjust within the plan's own clamps and draft again
 *              (max two passes), then report which checks moved.
 *
 * The model is a **mock**: `complete()` is a deterministic, in-browser function over the
 * prompt (see MOCK_MODEL below). It is not a stub returning a canned string — the same
 * prompt always yields the same JSON, hashed and logged with token counts — but there is
 * no network call and no key in the client, which is the rule the whole page runs on.
 * Swap `complete` for a fetch to a server-side model and the loop above is unchanged.
 */

import { draftWith } from "../engines/index.js";
import { blockMetrics } from "../data/blocks.js";

/* ---------------------------------------------------------------- mock model */

export const MOCK_MODEL = {
  id: "loom-planner-1",
  provider: "mock-llm (in-browser, deterministic, no network)",
  context: 8192,
  network: false,
  temperature: 0,
};

const hash = (text) => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};

const tokens = (text) => Math.max(1, Math.round(text.length / 3.6));

/** Styles the mock planner can land on; the audit is what decides if one is acceptable. */
const STYLES = [
  { id: "snug", ease: 4, sa: 1.0, note: "snug second-skin fit" },
  { id: "classic", ease: 6, sa: 1.0, note: "classic wearing ease" },
  { id: "relaxed", ease: 10, sa: 1.2, note: "relaxed, room to move" },
  { id: "generous", ease: 14, sa: 1.5, note: "generous, layered over other clothes" },
];

/**
 * The "model". Deterministic completion over the prompt: same brief → same JSON.
 * @param {{system: string, user: string}} prompt
 * @returns {{text: string, usage: object, hash: number, latency: number}}
 */
export function complete(prompt) {
  const started = Date.now();
  const brief = JSON.parse(prompt.user);
  const seed = hash(prompt.system + prompt.user);
  const style = STYLES[seed % STYLES.length];
  // the supervisor offers a shortlist; the mock picks from it the way a planner would —
  // deterministically, so the same body + layer always returns the same garment
  const shortlist = Array.isArray(brief.candidates) ? brief.candidates.map((c) => c.kind).filter(Boolean) : [];
  const kind = shortlist.length ? shortlist[(seed >>> 3) % shortlist.length] : brief.kind;
  const wantsDarts = /(dress|vest|skirt|trousers)/.test(kind);
  const plan = {
    engine: brief.engine,
    kind,
    style: style.id,
    adjust: {
      ease_cm: style.ease,
      sa_cm: style.sa,
    },
    expect: wantsDarts ? ["closed", "min-size", "notches", "darts", "ease-floor"] : ["closed", "min-size", "notches", "balance", "ease-floor"],
    rationale: `${kind} in ${brief.fabric} for the ${brief.layer} layer → ${style.note}`,
    confidence: Number((0.55 + ((seed >>> 8) % 40) / 100).toFixed(2)),
  };
  return {
    text: JSON.stringify(plan),
    usage: { prompt_tokens: tokens(prompt.system + prompt.user), completion_tokens: tokens(JSON.stringify(plan)) },
    hash: seed,
    latency: Date.now() - started,
  };
}

/* --------------------------------------------------------------------- brief */

/**
 * The prompt for one knitting-together of UI state. Kept short and structured: the mock
 * reads it as JSON, a real model would read it as a user turn.
 */
export function buildPrompt({ garment, engineId, pass = 0, candidates = [] }) {
  const system =
    "You are Loomspire's pattern planner. Answer with one JSON object only: " +
    '{"engine":string,"kind":string,"style":string,"adjust":{"ease_cm":number,"sa_cm":number},"expect":string[],"rationale":string,"confidence":number}. ' +
    "No prose, no markdown. Numbers are centimetres. " +
    "Choose kind from the brief's candidates — that garment is what gets cut.";
  const brief = {
    task: "plan a draft",
    kind: garment.kind,
    name: garment.name,
    figure: garment.figureId,
    layer: garment.layerId,
    fabric: garment.fabric,
    gsm: garment.gsm,
    stretch: garment.stretch,
    engine: engineId,
    ...(candidates.length ? { candidates } : {}),
    measurements: {
      bust: garment.measurements.bust_cm,
      waist: garment.measurements.waist_cm,
      hip: garment.measurements.hip_cm,
      length: garment.measurements.length_cm,
      sleeve: garment.measurements.sleeve_cm,
    },
    pass,
  };
  return { system, user: JSON.stringify(brief), brief, pass };
}

/* ------------------------------------------------------------------ validate */

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/**
 * Validates a plan against the schema. Everything out of range is *clamped and
 * reported*, never trusted as-is — a planner that asks for 40 cm of ease gets 24 and a
 * line in the log.
 */
export function validatePlan(plan) {
  const repairs = [];
  const warnings = [];
  if (!plan || typeof plan !== "object" || Array.isArray(plan)) {
    return { ok: false, repairs: ["plan is not an object"], warnings, plan: null };
  }
  const out = {
    engine: typeof plan.engine === "string" ? plan.engine : null,
    kind: typeof plan.kind === "string" ? plan.kind.slice(0, 24).toLowerCase() : null,
    style: typeof plan.style === "string" ? plan.style.slice(0, 24) : "unknown",
    adjust: {},
    expect: Array.isArray(plan.expect) ? plan.expect.filter((x) => typeof x === "string").slice(0, 8) : [],
    rationale: typeof plan.rationale === "string" ? plan.rationale.slice(0, 160) : "",
    confidence: Number.isFinite(plan.confidence) ? clamp(plan.confidence, 0, 1) : 0.5,
  };
  if (!out.engine) warnings.push("engine missing");
  if (!out.rationale) warnings.push("rationale missing");
  if (plan.adjust && typeof plan.adjust !== "object") repairs.push("adjust is not an object");
  const adjust = plan.adjust && typeof plan.adjust === "object" ? plan.adjust : {};
  if (!plan.adjust) warnings.push("adjust missing → defaults");
  for (const [key, lo, hi, dflt] of [
    ["ease_cm", 0, 24, 6],
    ["sa_cm", 0, 3, 1],
  ]) {
    const value = Number(adjust[key]);
    if (!Number.isFinite(value)) {
      warnings.push(`${key} missing → ${dflt}`);
      out.adjust[key] = dflt;
    } else {
      const bounded = clamp(value, lo, hi);
      if (bounded !== value) warnings.push(`${key} ${value} clamped to ${bounded}`);
      out.adjust[key] = bounded;
    }
  }
  return { ok: repairs.length === 0, plan: out, repairs, warnings };
}

/** Checks a fit number can move; the rest are reported as found. */
const REPAIRABLE = ["ease-floor", "notches", "min-size", "sweep"];

/* --------------------------------------------------------------------- audit */

const area = (pts) => {
  let a = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a / 2);
};

const bbox = (pts) => {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  return { w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys) };
};

/** Production checks a cutter would actually make on the table. */
export function auditPanels(panels, garment) {
  const M = blockMetrics(garment.measurements);
  const checks = [];
  // `severity` separates what fails a draft from what a cutter is told about it: a facing
  // with no dart or a coat tail longer than its back is a note, not a rejected cut.
  const push = (id, pass, detail, severity = "error") => checks.push({ id, pass, detail, severity });

  const areas = panels.map((p) => area(p.pts));
  push("closed", panels.every((p) => p.pts.length >= 3) && areas.every((a) => a > 4), `${panels.length} pieces, min area ${Math.round(Math.min(...areas))} cm²`);

  const boxes = panels.map((p) => bbox(p.pts));
  const smallest = Math.min(...boxes.map((b) => Math.min(b.w, b.h)));
  // The floor is an absolute seam minimum, not a body one: a 1.2 cm strip is a sliver on any
  // wearer, and it must not fail a garment only because the wearer is small (a toddler's back
  // yoke strip is 1.2 cm at FreeSewing's own scale, so 1.0 is the line we hold).
  push("min-size", smallest >= 1.0, `smallest side ${smallest.toFixed(1)} cm`);

  const cutParts = panels.reduce((n, p) => n + p.count, 0);
  push("cut-parts", cutParts >= 2 && cutParts <= 40, `${cutParts} cut parts`);

  const notches = panels.reduce((n, p) => n + (p.notches || []).length, 0);
  push("notches", notches >= Math.ceil(panels.length / 2), `${notches} notches on ${panels.length} pieces`, "warn");

  const wanted = /dress|vest|skirt|trousers|jumpsuit/.test(garment.kind);
  const darts = panels.reduce((n, p) => n + (p.darts || []).length, 0);
  if (wanted) push("darts", darts >= 1, `${darts} darts`, "warn");

  // balance: the body front and body back of one block must be drafted to the same depth
  const bodyDepth = (side) => {
    const piece = panels.find(
      (p) => p.label.includes(side) && !/YOKE|FACING|LAPEL|FLAP|STRAP|COLLAR/.test(p.label)
    );
    return piece ? bbox(piece.pts).h : null;
  };
  const frontH = bodyDepth("FRONT");
  const backH = bodyDepth("BACK");
  if (frontH && backH) {
    push(
      "balance",
      Math.abs(frontH - backH) <= Math.max(3, frontH * 0.22),
      `front ${Math.round(frontH)} vs back ${Math.round(backH)} cm`,
      "warn"
    );
  } else {
    push("balance", true, "single-panel kind, no front/back pair");
  }

  const floor = garment.layerId === "outer" ? 10 : 4;
  const ease = garment.measurements.ease_cm;
  push("ease-floor", ease >= floor, `ease ${ease} cm vs floor ${floor} cm`);

  const sweep = /skirt|dress|cape|robe|coat/.test(garment.kind);
  if (sweep) push("sweep", M.hem_cm >= M.waist_cm, `hem ${M.hem_cm} ≥ waist ${M.waist_cm} cm`);

  return {
    pass: checks.every((c) => c.pass || c.severity === "warn"),
    checks,
    failures: checks.filter((c) => !c.pass && c.severity !== "warn"),
    notes: checks.filter((c) => !c.pass && c.severity === "warn"),
  };
}

/* ---------------------------------------------------------------------- loop */

/**
 * The single-agent entry point, kept for scripts and replays: it is the studio with the
 * garment already chosen. The multi-agent graph lives in `./orchestra.js`; this wrapper
 * defers the import so the two modules can share this file's brief, schema and audit
 * without a circular import at module init.
 *
 * @param {object} args - { garment, engineId, request?, log?, onStage? }
 * @returns {Promise<object>} the studio report (panels, plan, verdict, audit, usage, trace)
 */
export async function runPatternAgent(args) {
  const { runStudio } = await import("./orchestra.js");
  return runStudio(args);
}
