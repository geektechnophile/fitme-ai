/**
 * Session ledger + the fake backend.
 *
 * Requirement 5 asks for a debug bundle with the *UI and the backend* log, so both
 * sides write into one ring buffer: `ui:` lines are produced by the React app,
 * `api:` lines by the mock resolver below. Nothing leaves the browser - the
 * "backend" is a deterministic in-page function - but the shape of the log
 * (request id, route, payload size, latency, status) is the shape a real one gives.
 */

const MAX_ENTRIES = 600;
const START = Date.now();

export const APP_VERSION = "0.1.0";
export const BACKEND_LABEL = "mock-resolver (in-browser, no network)";

export function createSession() {
  const id = `sess_${Math.random().toString(36).slice(2, 8)}${Date.now().toString(36).slice(-4)}`;
  return { id, startedAt: START, entries: [], seq: 0, requestSeq: 0 };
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
  // Mirror into the browser console so a curious reviewer can watch it live.
  if (meta) console.debug(`[${channel}] ${message}`, meta);
  else console.debug(`[${channel}] ${message}`);
}

export const ui = (session, message, meta) => record(session, "ui", message, meta);
export const state = (session, message, meta) => record(session, "state", message, meta);

/* ------------------------------------------------------------- mock backend */

const LATENCY = { garments: 420, pattern: 380 };

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function requestId(session) {
  session.requestSeq += 1;
  return `req_${String(session.requestSeq).padStart(3, "0")}`;
}

/**
 * Fetches the ten garments for a figure + layer.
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
    `step           : ${context.step}/4  (${context.stepName})`,
    `figure         : ${context.figure ? `${context.figure.id} (${context.figure.label})` : "— not chosen —"}`,
    `layer          : ${context.layer ? `${context.layer.id} (${context.layer.label})` : "— not chosen —"}`,
    `garment        : ${context.garment ? `${context.garment.name} [${context.garment.id}]` : "— not chosen —"}`,
    `panel count    : ${context.garment ? context.garment.pattern.panels.length : 0}`,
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
    ...section("UI LOG (front-end events)", uiEntries),
    ...section("BACKEND LOG (mock resolver)", apiEntries),
    ...timeline,
    "==================== END OF BUNDLE ====================",
  ].join("\n");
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
