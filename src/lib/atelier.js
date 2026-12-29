/**
 * Session ledger + the fake backend.
 *
 * Requirement 5 asks for a debug bundle with the *UI and the backend* log, so both
 * sides write into one ring buffer: `ui:` lines are produced by the React app,
 * `api:` lines by the mock resolver below. Nothing leaves the browser - the
 * "backend" is a deterministic in-page function - but the shape of the log
 * (request id, route, payload size, latency, status) is the shape a real one gives.
 */

import { debug } from "./log.js";

const MAX_ENTRIES = 600;
const START = Date.now();

export const APP_VERSION = "0.2.0";
export const BACKEND_LABEL = "mock-resolver (in-browser, no network)";

export function createSession() {
  const id = `sess_${Math.random().toString(36).slice(2, 8)}${Date.now().toString(36).slice(-4)}`;
  return { id, startedAt: START, entries: [], seq: 0, requestSeq: 0, drafts: [] };
}

export function record(session, channel, message, meta) {
  if (!session) return;
  session.seq += 1;
  session.entries.push({
    seq: session.seq,
    t: Date.now() - session.startedAt,
    channel,
    message,
    meta,
  });
  if (session.entries.length > MAX_ENTRIES) session.entries.shift();
  // Mirror into the browser console in a dev build (see src/lib/log.js) so a curious reviewer
  // can watch it live; a shipped page stays quiet.
  debug(channel, message, meta);
}

export const ui = (session, message, meta) => record(session, "ui", message, meta);
export const state = (session, message, meta) => record(session, "state", message, meta);

/* ------------------------------------------------------------- mock backend */

const LATENCY = { garments: 420, pattern: 380, plan: 340 };

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function requestId(session) {
  session.requestSeq += 1;
  return `req_${String(session.requestSeq).padStart(3, "0")}`;
}

/**
 * Fetches the twenty garments for a figure + layer.
 * @returns {Promise<{ok: boolean, status: number, data: unknown}>}
 */
export async function apiGetGarments(session, { figureId, layerId, resolve }) {
  const id = requestId(session);
  const route = `/api/garments?figure=${figureId ?? "?"}&layer=${layerId ?? "?"}`;
  const started = performance.now();
  record(session, "api", `→ GET ${route}`, { id, backend: BACKEND_LABEL });
  await sleep(LATENCY.garments + ((session.requestSeq * 37) % 90));

  if (!figureId || !layerId) {
    const duration = Math.round(performance.now() - started);
    record(session, "api", `← 422 ${route} ${duration}ms`, { id, error: "figure and layer are required" });
    return { ok: false, status: 422, data: null };
  }

  const data = resolve();
  const duration = Math.round(performance.now() - started);
  record(
    session,
    "api",
    `← 200 OK ${route} ${duration}ms`,
    { id, items: data.length, bytes: JSON.stringify(data).length, seed: "deterministic" }
  );
  return { ok: true, status: 200, data };
}

/** Fetches one garment's draft block (pattern + views). */
export async function apiGetPattern(session, { garmentId, name, resolve }) {
  const id = requestId(session);
  const route = `/api/patterns/${garmentId}`;
  const started = performance.now();
  record(session, "api", `→ GET ${route}`, { id });
  await sleep(LATENCY.pattern + ((session.requestSeq * 53) % 120));

  if (!garmentId) {
    const duration = Math.round(performance.now() - started);
    record(session, "api", `← 404 ${route} ${duration}ms`, { id, error: "no such garment" });
    return { ok: false, status: 404, data: null };
  }

  const data = resolve();
  const duration = Math.round(performance.now() - started);
  record(session, "api", `← 200 OK ${route} ${duration}ms`, {
    id,
    garment: name,
    panels: data.pattern.panels.length,
    cutParts: data.pattern.panels.reduce((n, p) => n + p.count, 0),
    bytes: JSON.stringify(data).length,
  });
  return { ok: true, status: 200, data };
}

/**
 * The planner call.
 *
 * This is the AI leg of the app, and it is logged like every other backend call: a
 * request line, a latency, a token count, a response hash. `complete` is injected so the
 * page can run the deterministic in-browser model (see src/agents/patternAgent.js) while
 * the log keeps the shape of a real inference request — no key, no network, no surprise.
 */
export async function apiAgentPlan(session, { prompt, planner, pass = 0 }) {
  const id = requestId(session);
  const route = "/api/agent/plan";
  const started = performance.now();
  record(session, "api", `→ POST ${route}`, {
    id,
    planner: planner?.label || "mock",
    mode: planner?.mode || "mock",
    host: planner?.host || "in-browser",
    pass,
    chars: prompt.system.length + prompt.user.length,
    temperature: 0,
  });
  const answer = await planner.request(prompt);
  const duration = Math.round(performance.now() - started);

  if (!answer || !answer.text) {
    record(session, "api", `← 502 ${route} ${duration}ms`, { id, error: "planner returned nothing" });
    throw new Error("planner returned nothing");
  }

  if (answer.fallback) {
    record(session, "api", `← 200 ${route} ${duration}ms · fell back to mock`, {
      id,
      provider: answer.provider,
      fallback: answer.fallback,
      prompt_tokens: answer.usage.prompt_tokens,
      completion_tokens: answer.usage.completion_tokens,
    });
  } else {
    record(session, "api", `← 200 OK ${route} ${duration}ms`, {
      id,
      provider: answer.provider,
      model: answer.model,
      prompt_tokens: answer.usage.prompt_tokens,
      completion_tokens: answer.usage.completion_tokens,
      hash: answer.hash,
      json: true,
    });
  }
  return answer;
}

/* ------------------------------------------------------------------ logging */

const stamp = (entry) => `[+${String(entry.t).padStart(6, " ")}ms] ${entry.channel.padEnd(5)} ${entry.message}`;

function metaLine(entry) {
  if (!entry.meta) return null;
  const parts = Object.entries(entry.meta).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`);
  return `                        ↳ ${parts.join("  ")}`;
}

function envLines(session, context) {
  const nav = typeof navigator !== "undefined" ? navigator : {};
  const viewport = typeof window !== "undefined" ? `${window.innerWidth}x${window.innerHeight} @${window.devicePixelRatio || 1}x` : "n/a";
  return [
    "==================== LOOMSPIRE DEBUG BUNDLE ====================",
    `session        : ${session.id}`,
    `app version    : ${APP_VERSION}`,
    `generated      : ${new Date().toISOString()}`,
    `session length : ${Date.now() - session.startedAt} ms`,
    `backend        : ${BACKEND_LABEL} — 0 network calls, 0 credentials`,
    `user agent     : ${nav.userAgent || "n/a"}`,
    `viewport       : ${viewport}`,
    `language       : ${nav.language || "n/a"}`,
    `url            : ${typeof window !== "undefined" ? window.location.href : "n/a"}`,
    "",
    "--- STATE AT COPY TIME ---",
    `screen         : ${context.screen || "board"} — rail · wardrobe · generate · sheet`,
    `figure         : ${context.figure ? `${context.figure.id} (${context.figure.label})` : "— not chosen —"}`,
    `layer          : ${context.layer ? `${context.layer.id} (${context.layer.label})` : "— not chosen —"}`,
    `garment        : ${context.garment ? `${context.garment.name} [${context.garment.id}]` : "— not chosen —"}`,
    `engines built  : atelier · freesewing · seamly (3 drafting sources, armed in the top bar)`,
    `drafting source: ${context.engine ? `${context.engine.id} (${context.engine.label})` : "— not drafted —"}`,
    `draft panels   : ${context.draft ? context.draft.panels.length : context.garment ? context.garment.pattern.panels.length : 0}`,
    `draft engine   : ${
      context.draft?.detail
        ? `${context.draft.detail.engine}${context.draft.detail.file ? ` · ${context.draft.detail.file}` : ""}${
            context.draft.detail.designs ? ` · ${context.draft.detail.designs.map((d) => `${d.slug}@${d.version}`).join(" + ")}` : ""
          } · ${context.draft.detail.panels} panels in ${context.draft.detail.elapsed} ms`
        : "— not generated —"
    }`,
    `draft hashes   : ${
      context.draft?.fingerprint ? `geometry ${context.draft.fingerprint} · inputs ${context.draft.inputHash} · verdict ${context.draft.draftVerdict || "—"}` : "—"
    }`,
    `draft repeats  : ${(session.drafts || []).length} draft(s) this session · ${(session.drafts || []).filter((d) => d.verdict === "repeat").length} deterministic repeat(s)`,
    `planner        : ${context.agent ? `${context.agent.provider} · ${context.agent.model} · ${context.agent.prompt}+${context.agent.completion} tok · hash ${context.agent.hash}` : "— not run —"}`,
    `planner route  : ${context.planner || "—"}${context.agent?.fallback ? ` · last call fell back (${context.agent.fallback})` : ""}`,
    `agent passes   : ${context.agent ? `${context.agent.passes} draft pass(es), audit ${context.agent.audit}` : "—"}`,
    `open popup     : ${context.popup || "none"}`,
    `ledger entries : ${session.entries.length}`,
    "",
  ];
}

/**
 * The full bundle: environment, UI log, backend log, and the merged timeline.
 * Sections are explicit so a bug report can be read without the rest.
 */
export function buildDebugReport(session, context) {
  const uiEntries = session.entries.filter((e) => e.channel === "ui" || e.channel === "state");
  const apiEntries = session.entries.filter((e) => e.channel === "api");
  const agentEntries = session.entries.filter((e) => e.channel === "agent");

  const section = (title, entries) => {
    const lines = [`--- ${title} (${entries.length} lines) ---`];
    if (!entries.length) lines.push("(nothing recorded)");
    entries.forEach((entry) => {
      lines.push(stamp(entry));
      const extra = metaLine(entry);
      if (extra) lines.push(extra);
    });
    lines.push("");
    return lines;
  };

  const timeline = [
    "--- MERGED TIMELINE ---",
    ...session.entries.map((e) => `${String(e.t).padStart(6, " ")}ms  ${e.channel.padEnd(5)} ${e.message}`),
    "",
  ];

  return [
    ...envLines(session, context),
    ...patternLines(session, context),
    ...section("UI LOG (front-end events)", uiEntries),
    ...section("AGENT LOG (planner, tools, audit)", agentEntries),
    ...section("BACKEND LOG (mock resolver)", apiEntries),
    ...timeline,
    "==================== END OF BUNDLE ====================",
  ].join("\n");
}

/* --------------------------------------------------- 2D pattern generation log */

/** The verdict, in words a bug report can be read with. */
const VERDICT_TEXT = {
  first: "first draft of this garment — nothing to compare against yet",
  dynamic: "DYNAMIC ✓ inputs changed, geometry changed with them",
  repeat: "DETERMINISTIC REPEAT · same inputs, same geometry — re-drafted, not cached",
  clamped: "CLAMPED ⚠ inputs changed, geometry did not — a knob is outside the design's range",
  noise: "NON-DETERMINISTIC ⚠ same inputs, different geometry",
};

const VERDICT_SHORT = {
  first: "first",
  dynamic: "DYNAMIC",
  repeat: "REPEAT",
  clamped: "CLAMPED ⚠",
  noise: "NOISY ⚠",
};

const DRAFT_COLUMNS = ["#", "src", "kind", "garment", "panels", "pts", "notch", "area", "hash", "inputs", "ms", "verdict"];

function draftRow(record) {
  return [
    record.serial,
    record.code,
    record.kind,
    record.name,
    record.panels,
    record.points,
    record.notches,
    record.area ? `${record.area} cm²` : "—",
    record.hash,
    record.inputHash,
    record.elapsed,
    VERDICT_SHORT[record.verdict] || record.verdict,
  ];
}

/** Renders a small fixed-width table, so the bundle stays readable in a monospace box. */
function table(columns, rows) {
  const widths = columns.map((c, i) => Math.max(String(c).length, ...rows.map((r) => String(r[i]).length)));
  const line = (cells) => cells.map((cell, i) => String(cell).padEnd(widths[i])).join("  ");
  return [line(columns), widths.map((w) => "─".repeat(w)).join("  "), ...rows.map(line)];
}

/**
 * The 2D section of the bundle: what each engine actually did, step by step, and whether the
 * sheet was generated this time or served from somewhere. This is the section that answers
 * *"is it generating dynamically every time?"* without reading any other part of the log.
 */
function patternLines(session, context) {
  const entries = session.entries.filter((e) => e.channel === "pattern");
  const drafts = session.drafts || [];
  const detail = context.draft?.detail || null;
  const lines = [`--- 2D PATTERN LOG (how the sheet was generated, ${entries.length} lines) ---`];

  if (!entries.length) lines.push("(no engine phases recorded — the sheet was not drafted in this session)");
  entries.forEach((entry) => {
    lines.push(stamp(entry));
    const extra = metaLine(entry);
    if (extra) lines.push(extra);
  });
  lines.push("");

  if (drafts.length) {
    lines.push(`--- DRAFTS IN THIS SESSION (${drafts.length}) ---`);
    lines.push(...table(DRAFT_COLUMNS, drafts.map(draftRow)));
    lines.push("");
  }

  if (detail) {
    lines.push(`--- ENGINE PHASES · ${detail.engine}${detail.file ? ` · ${detail.file}` : ""}${detail.designs ? ` · ${detail.designs.map((d) => `${d.slug}@${d.version}`).join(" + ")}` : ""} ---`);
    const rows = (detail.phases || []).map((phase, index) => [
      `${index + 1}/${detail.phases.length}`,
      phase.name,
      `${phase.ms} ms`,
      phase.note,
    ]);
    if (rows.length) lines.push(...table(["step", "phase", "time", "what it did"], rows));
    else lines.push("(the engine returned no phases)");
    lines.push("");
  }

  /* ------------------------------------------------------------ the verdict */
  const last = drafts[drafts.length - 1];
  if (last) {
    const repeats = drafts.filter((d) => d.verdict === "repeat").length;
    lines.push("--- VERDICT ---");
    lines.push(`last draft     : #${last.serial} · ${last.code} · ${last.garment} · ${last.steps} engine step(s) in ${last.elapsed} ms`);
    lines.push(`inputs         : ${last.inputHash}${last.clamped?.length ? ` (clamped: ${last.clamped.join(", ")})` : ""}`);
    lines.push(`geometry       : ${last.hash} · ${last.panels} panels · ${last.points} points · ${last.notches} notches`);
    lines.push(`verdict        : ${VERDICT_TEXT[last.verdict] || last.verdict}`);
    lines.push(`re-drafts      : ${repeats} of ${drafts.length} reproduced identical geometry with identical inputs`);
    lines.push(
      `source         : ${last.source} · ${
        drafts.length > 1 ? `${drafts.length} drafts this session, ${new Set(drafts.map((d) => d.hash)).size} distinct geometry hash(es)` : "1 draft this session"
      }`
    );
    lines.push("");
  }

  return lines;
}

/* --------------------------------------------------------------- clipboard */

export async function copyText(session, text) {
  const size = `${(new Blob([text]).size / 1024).toFixed(1)} KB`;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      record(session, "ui", "clipboard.writeText() resolved", { bytes: text.length });
      return { ok: true, method: "clipboard-api", size };
    }
    throw new Error("clipboard API unavailable");
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    record(session, "ui", "clipboard fallback via execCommand", { ok, error: String(error) });
    return { ok, method: "execCommand", size };
  }
}
