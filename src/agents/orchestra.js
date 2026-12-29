/**
 * The studio: an autonomous, multi-agent pattern department.
 *
 * One press on a drafting-source icon starts a chain, and each link is a separate agent
 * with its own mandate, its own tools and its own log lines:
 *
 *   supervisor  the brain. Takes the body, the layer and **the garment the user pressed**,
 *               writes the brief (with the rack's candidates), asks the planner model for
 *               fit intents, and keeps the pressed garment — the plan may advise on ease and
 *               allowance, it cannot substitute a different garment. It never drafts.
 *   drafter     one agent per engine — `freesewing` and `seamly` — each holding only its
 *               own tool (`draftWith("freesewing"|"seamly")`): a FreeSewing draft, or the
 *               `.val` + `.smis` file hand-off read back through the parser. Neither can
 *               see the other's work.
 *   validator   the QC agent. Owns `validateCut()`: closed cutting lines, piece codes,
 *               allowance, fold edges, notches, grain, front/back balance, hem swing,
 *               darts. Its verdict is geometry, not opinion, and no other agent can
 *               overrule it. It is also the only agent allowed to send work back.
 *   release     takes the validator's verdict, the file set and the sheet, and stamps the
 *               pattern. Only a cut that passed every error-severity check is released;
 *               otherwise the sheet is printed marked REJECT with the findings on it.
 *
 * The repair loop is the agents talking to each other, not one function trying again: the
 * validator sends the drafter back with a *fit* correction (ease, then allowance) when the
 * miss is one a number can move, and the supervisor bounds it at three passes. A geometry
 * miss is printed, never papered over.
 *
 * Honesty note: the only learned model here is the planner the supervisor calls. The
 * drafters are engines, the validator is arithmetic, and every one of them is named
 * exactly that way in the log and on the sheet.
 */

import { garmentsFor } from "../data/catalog.js";
import { draftWith, engineById } from "../engines/index.js";
import { MOCK_MODEL, auditPanels, buildPrompt, complete, validatePlan } from "./patternAgent.js";
import { REPAIRABLE_CUT, validateCut } from "./cutValidator.js";

/** Audit misses a fit number can move (the rest are geometry, and are reported as found). */
const REPAIRABLE_AUDIT = new Set(["ease-floor", "sweep", "notches", "min-size"]);

/** The department, as the UI shows it: four stations, in order. */
export const AGENTS = [
  { id: "supervisor", label: "Supervisor", role: "brain", note: "brief → plan → garment" },
  { id: "drafter", label: "Drafting agent", role: "engine", note: "one per engine, isolated" },
  { id: "validator", label: "Validator", role: "qc", note: "cut authenticity, geometry" },
  { id: "release", label: "Release", role: "issue", note: "stamp, files, sheet" },
];

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const round1 = (v) => Math.round(v * 10) / 10;

/** The supervisor's own rule when the plan does not name a garment. */
function defaultKind(layerId) {
  return layerId === "outer" ? "coat" : "tee";
}

/**
 * @param {object} args
 * @param {object} args.figure - catalogue figure
 * @param {object} args.layer - catalogue layer
 * @param {string} args.engineId - "freesewing" | "seamly"
 * @param {object} [args.garment] - the garment pressed in the wardrobe; when absent the
 *   supervisor falls back to the plan's kind (replays, scripts and older callers)
 * @param {(p: {system: string, user: string}) => Promise<object>} [args.request]
 * @param {(message: string, meta?: object) => void} [args.log]
 * @param {(stage: object) => void} [args.onStage] - live stage updates for the UI chain
 * @param {(message: string, meta?: object) => void} [args.draftLog] - how each 2D pattern was
 *   generated: every engine phase, every piece, and the dynamic/repeat verdict
 * @param {(record: object) => void} [args.onDraft] - one compact record per draft, for the
 *   bundle's draft table
 */
export async function runStudio({
  figure,
  layer,
  garment: pressed = null,
  engineId,
  request = async (prompt) => complete(prompt),
  log = () => {},
  onStage = () => {},
  draftLog = () => {},
  onDraft = () => {},
  maxPasses = 3,
}) {
  const trace = [];
  const stages = [];
  const say = (agent, message, meta) => {
    const line = { agent, message, meta };
    trace.push(line);
    log(message, { agent, ...meta });
  };
  const stage = (id, status, patch = {}) => {
    const row = { id, status, ...patch };
    const at = stages.findIndex((s) => s.id === id);
    if (at >= 0) stages[at] = { ...stages[at], ...row };
    else stages.push(row);
    onStage({ stages: stages.map((s) => ({ ...s })) });
  };
  const started = Date.now();

  /* ------------------------------------------------ 1 · supervisor: the brief */
  stage("supervisor", "running");
  const rack = garmentsFor(figure?.id, layer?.id);
  // the pressed garment is the brief; the rest of the rack is context for the planner
  const catalogue = pressed ? (rack.length ? rack : [pressed]) : rack;
  if (!catalogue.length) throw new Error("no garments for that body and layer");

  const seed = pressed || catalogue[0];
  const prompt = buildPrompt({
    garment: seed,
    engineId,
    candidates: catalogue.map((g) => ({ kind: g.kind, name: g.name, slug: g.slug })),
  });
  say(
    "supervisor",
    `brief · ${figure?.id ?? seed.figureId}/${layer?.id ?? seed.layerId} · ${catalogue.length} on the rack · garment ${seed.slug} · engine ${engineId}`,
    { fabric: seed.fabric, gsm: seed.gsm, pressed: Boolean(pressed) }
  );

  let answer = await request(prompt);
  say(
    "supervisor",
    `plan answered · ${answer.provider ?? "mock"} · ${answer.model ?? MOCK_MODEL.id} · ${answer.usage.prompt_tokens}→${answer.usage.completion_tokens} tok · hash ${answer.hash}${answer.fallback ? ` · fell back (${answer.fallback})` : ""}`,
    { provider: answer.provider ?? "mock", model: answer.model ?? MOCK_MODEL.id, hash: answer.hash, fallback: answer.fallback || null }
  );

  let validation = parsePlan(answer.text);
  if (!validation.ok) {
    say("supervisor", `plan rejected · ${validation.repairs.slice(0, 2).join("; ")}`);
    const repair = buildPrompt({ garment: seed, engineId, pass: 1, candidates: catalogue.map((g) => ({ kind: g.kind, slug: g.slug })) });
    repair.system = `${repair.system} Previous answer was invalid: ${validation.repairs.join("; ")}. Return corrected JSON only.`;
    answer = await request(repair);
    validation = parsePlan(answer.text);
  }
  const plan = validation.plan || {
    engine: engineId,
    style: "fallback",
    kind: null,
    adjust: { ease_cm: seed.measurements.ease_cm, sa_cm: seed.measurements.sa_cm },
    expect: [],
    rationale: "planner unavailable — drafting with the garment's own fit numbers",
    confidence: 0,
  };

  // The garment is the user's press, not the brain's guess. The plan can still advise on
  // fit numbers (ease, allowance) — it cannot swap the garment that was asked for. Without a
  // press (scripts, replays) the supervisor falls back to the plan's kind, then to the rule.
  const named = plan.kind && catalogue.find((g) => g.kind === plan.kind);
  const garment = pressed || named || catalogue.find((g) => g.kind === defaultKind(layer?.id)) || seed;
  const why = pressed ? "pressed in the wardrobe" : named ? "named by the plan" : "supervisor default for this layer";
  say("supervisor", `garment chosen · ${garment.name} [${garment.kind}] · ${why}`, {
    slug: garment.slug,
    kind: garment.kind,
    style: plan.style,
    ease: plan.adjust.ease_cm,
    sa: plan.adjust.sa_cm,
    confidence: plan.confidence,
    rationale: plan.rationale,
  });
  if (pressed && plan.kind && plan.kind !== pressed.kind) {
    say("supervisor", `plan suggested a ${plan.kind}; the pressed ${pressed.slug} keeps its ${pressed.kind} block`, {
      plan: plan.kind,
      ui: pressed.kind,
    });
  }
  if (plan.engine && plan.engine !== engineId) {
    say("supervisor", `plan suggested ${plan.engine}; the pressed source keeps ${engineId}`, { plan: plan.engine, ui: engineId });
  }
  stage("supervisor", "done", { ms: Date.now() - started, note: `${garment.kind} · ${plan.style}` });

  /* ------------------------------------- 2 · drafting agent · 3 · validator */
  const engine = engineById(engineId);
  let ease = plan.adjust.ease_cm;
  let sa = plan.adjust.sa_cm;
  let attempts = 0;
  let best = null;

  while (attempts < maxPasses) {
    attempts += 1;
    const draftStart = Date.now();
    stage("drafter", attempts === 1 ? "running" : `retry ${attempts}`);

    const patched = { ...garment, measurements: { ...garment.measurements, ease_cm: ease, sa_cm: sa } };
    const draft = await draftWith(engineId, patched, { log: draftLog, onRecord: onDraft });
    say("drafter", `${engine.label} · pass ${attempts} · ${draft.panels.length} pieces · ${draft.elapsed}ms`, {
      engine: engine.code,
      ease,
      sa,
      panels: draft.panels.length,
      files: draft.files ? Object.values(draft.files.names || {}).join(" + ") : null,
    });
    if (draft.files) say("drafter", `wrote ${draft.files.names.val} + ${draft.files.names.smis}`, { bytes: draft.files.val.length + draft.files.smis.length });
    stage("drafter", "done", { ms: Date.now() - draftStart, note: `${engine.code} · ${draft.panels.length} pieces` });

    const validateStart = Date.now();
    stage("validator", attempts === 1 ? "running" : `pass ${attempts}`);
    const audit = auditPanels(draft.panels, patched);
    const verdict = validateCut(draft.panels, patched);
    say("validator", `cut ${verdict.pass ? "authentic" : "rejected"} · ${verdict.ok}/${verdict.checked} · audit ${audit.checks.filter((c) => c.pass).length}/${audit.checks.length}`, {
      verdict: verdict.stamp,
      findings: verdict.findings.map((f) => `${f.severity}:${f.id} ${f.detail}`),
    });
    stage("validator", "done", { ms: Date.now() - validateStart, note: verdict.stamp });

    const candidate = { draft, audit, verdict, patched, ease, sa, attempts };
    if (!best || verdict.findings.filter((f) => f.severity === "error").length <= best.verdict.findings.filter((f) => f.severity === "error").length) {
      best = candidate;
    }
    if (verdict.pass && audit.pass) break;

    // The validator sends work back for two reasons: a cut finding it can name, or a
    // production-audit miss that a fit number can actually move (ease floor, hem sweep,
    // notch coverage). Geometry it cannot fix is reported, never nudged into passing.
    const cutIds = verdict.findings.filter((f) => f.severity === "error").map((f) => f.id);
    const auditIds = audit.failures.map((f) => f.id);
    const actionable = [...new Set([...cutIds.filter((id) => REPAIRABLE_CUT.has(id)), ...auditIds.filter((id) => REPAIRABLE_AUDIT.has(id))])];
    if (!actionable.length) {
      say("validator", `nothing a fit number can fix among ${[...cutIds, ...auditIds].join(", ") || "no findings"} — reported as drafted`);
      break;
    }
    if (actionable.some((id) => id === "balance" || id === "sweep")) ease = clamp(round1(ease + 2), 0, 24);
    else if (actionable.some((id) => id === "ease-floor" || id === "swing")) ease = clamp(round1(ease + 4), 0, 24);
    else if (actionable.some((id) => id === "allowance")) sa = clamp(round1(sa + 0.2), 0.5, 3);
    else ease = clamp(round1(ease + 2), 0, 24);
    say("validator", `sending back to ${engine.code} → ease ${ease} cm · sa ${sa} cm`, { to: engineId, ease, sa, actionable });
  }

  /* ------------------------------------------------------------- 4 · release */
  stage("release", "running");
  const verdict = best.verdict;
  const released = verdict.pass && best.audit.pass;
  say("release", `${released ? "released" : "released as rejected"} · ${best.draft.panels.length} pieces · ease ${best.ease} cm · sa ${best.sa} cm · ${best.attempts} pass(es)`, {
    stamp: verdict.stamp,
    score: Number(verdict.score.toFixed(2)),
    checks: verdict.checks.map((c) => `${c.id}:${c.pass ? "ok" : "no"}`),
  });
  stage("release", "done", { ms: Date.now() - started, note: released ? "stamped" : "rejected" });

  return {
    // the sheet
    engineId,
    engine: best.draft.engine,
    panels: best.draft.panels,
    files: best.draft.files,
    stats: best.draft.stats,
    /* which design / which .val actually drafted the sheet */
    meta: best.draft.meta,
    /* how it was generated: phases, fingerprints, and whether the geometry moved */
    detail: best.draft.detail,
    fingerprint: best.draft.fingerprint,
    inputHash: best.draft.inputHash,
    draftVerdict: best.draft.verdict,
    garment: best.patched,

    // the department's own record
    agents: stages.length ? AGENTS.map((a) => ({ ...a, ...(stages.find((s) => s.id === a.id) || { status: "idle" }) })) : [],
    stages,
    plan,
    verdict,
    audit: best.audit,
    attempts,
    released,
    elapsed: Date.now() - started,

    // compatibility with the single-agent loop's report shape
    trace,
    usage: {
      model: answer.model ?? MOCK_MODEL.id,
      provider: answer.provider ?? "mock",
      fallback: answer.fallback || null,
      prompt: answer.usage.prompt_tokens,
      completion: answer.usage.completion_tokens,
      hash: answer.hash,
    },
    draftTrace: best.draft.trace,
  };
}

function parsePlan(text) {
  try {
    return validatePlan(JSON.parse(text));
  } catch (error) {
    return { ok: false, repairs: [`answer was not JSON: ${error.message}`], warnings: [], plan: null };
  }
}

/** The old single-agent entry point, kept so scripts and replays still have it. */
export async function runPatternAgentFromStudio(args) {
  return runStudio(args);
}
