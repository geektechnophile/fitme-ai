/**
 * Small, request-scoped diagnostic journals for the optional SewFormer integration.
 *
 * This is deliberately not a general log viewer. A journal retains a few recent events for a
 * correlation id, and every string is scrubbed again at the browser boundary. In particular, an
 * upstream CLI can print a local path, a URL, a credential, or an image data URL while failing;
 * none of those are useful in the browser and none should cross this boundary verbatim.
 */

import { redact } from "./log.mjs";

export const DEBUG_REQUEST_ID = /^[A-Za-z0-9._-]{8,64}$/;
export const MAX_DEBUG_ENTRIES = 20;
export const MAX_DEBUG_OUTPUT_CHARS = 4_000;
export const MAX_DEBUG_REPLY_BYTES = 256 * 1024;

const LEVELS = new Set(["debug", "info", "warn", "error"]);
const MAX_REQUESTS = 24;
const MAX_MESSAGE_CHARS = 500;
const MAX_DETAIL_CHARS = 2_000;
const MAX_SOURCE_CHARS = 100;

/** Scrub text without attempting to interpret or execute anything printed by upstream code. */
export function sanitizeDebugText(value, maxChars = MAX_DETAIL_CHARS) {
  const limit = Math.max(1, Number(maxChars) || MAX_DETAIL_CHARS);
  const raw = String(value ?? "");
  // Cap before applying the expression-based scrubbers as well as after them.
  const bounded = raw.length > limit * 4 ? raw.slice(-limit * 4) : raw;
  let text = redact(bounded);
  text = text
    // Photos and other embedded data must never be retrieved with the diagnostics.
    .replace(/data:[a-z0-9.+-]+\/[a-z0-9.+-]+;base64,[a-z0-9+/=]+/gi, "[image data redacted]")
    // Keep the useful error, but not a service URL (including one with userinfo).
    .replace(/\b(?:https?|wss?|file):\/\/[^\s<>"']+/gi, "[URL redacted]")
    // CLI tracebacks commonly contain the operator's home directory or temporary directory.
    .replace(/[A-Za-z]:\\[^\s<>"']+/g, "[path redacted]")
    .replace(/(?<![A-Za-z0-9])\/(?:[^/\s<>"']+\/)+[^/\s<>"']*/g, "[path redacted]")
    // Also cover key=value and JSON-like key:value output from arbitrary CLI libraries.
    .replace(/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g, "[private key redacted]")
    .replace(/\bAKIA[0-9A-Z]{16}\b/g, "[credential redacted]")
    .replace(/(["']?)\b(api[-_]?key|access[-_]?token|refresh[-_]?token|client[-_]?secret|authorization|proxy[-_]?authorization|password|passwd|secret|token|cookie|image|photo|dataurl|url)\b["']?\s*[:=]\s*(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\r\n,;]+?(?=\s+\||,|;|$))/gim, (match, _quote, key) => `${key}=[redacted]`)
    // A raw base64 payload is not a diagnostic message, even when it has no data: prefix.
    .replace(/(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{80,}={0,2}(?![A-Za-z0-9+/=])/g, "[encoded data redacted]");
  return text.slice(-limit);
}

function timestamp(value, now) {
  if (typeof value === "string") {
    const parsed = Date.parse(value);
    if (Number.isFinite(parsed)) return new Date(parsed).toISOString();
  }
  return new Date(now()).toISOString();
}

/** Convert an untrusted upstream entry into the small shape accepted by the UI. */
export function sanitizeDebugEntry(entry, { now = () => Date.now(), sourcePrefix = "" } = {}) {
  if (!entry || typeof entry !== "object" || Array.isArray(entry)) return null;
  const source = sanitizeDebugText(entry.source || "unknown", MAX_SOURCE_CHARS);
  const clean = {
    ts: timestamp(entry.ts, now),
    level: LEVELS.has(entry.level) ? entry.level : "info",
    source: sourcePrefix ? `${sourcePrefix}:${source}`.slice(0, MAX_SOURCE_CHARS) : source,
    message: sanitizeDebugText(entry.message || "diagnostic event", MAX_MESSAGE_CHARS),
  };
  if (entry.detail !== undefined && entry.detail !== null) {
    let detail;
    try {
      detail = typeof entry.detail === "string" ? entry.detail : JSON.stringify(entry.detail);
    } catch {
      detail = "detail could not be serialized";
    }
    clean.detail = sanitizeDebugText(detail || "", MAX_DETAIL_CHARS);
  }
  for (const stream of ["stdout", "stderr"]) {
    if (entry[stream] !== undefined && entry[stream] !== null && String(entry[stream]).length) {
      clean[stream] = sanitizeDebugText(entry[stream], MAX_DEBUG_OUTPUT_CHARS);
    }
  }
  if (entry.outputTruncated === true) clean.outputTruncated = true;
  return clean;
}

/** Sanitize and cap entries received from another process before combining them. */
export function sanitizeDebugEntries(entries, options = {}) {
  if (!Array.isArray(entries)) return { entries: [], truncated: false };
  const maxEntries = options.maxEntries || MAX_DEBUG_ENTRIES;
  const clean = [];
  for (const entry of entries.slice(0, maxEntries)) {
    const item = sanitizeDebugEntry(entry, options);
    if (item) clean.push(item);
  }
  return { entries: clean, truncated: entries.length > maxEntries };
}

/**
 * A bounded LRU-ish collection: old request ids are evicted, and old entries within a request
 * are dropped first. No photo, request body, upstream URL, or credential is accepted here.
 */
export function createDebugBuffer({ maxRequests = MAX_REQUESTS, now = () => Date.now() } = {}) {
  const requests = new Map();

  function record(requestId, entry) {
    if (typeof requestId !== "string" || !DEBUG_REQUEST_ID.test(requestId)) return;
    let bucket = requests.get(requestId);
    if (!bucket) {
      if (requests.size >= maxRequests) requests.delete(requests.keys().next().value);
      bucket = { entries: [], truncated: false };
      requests.set(requestId, bucket);
    }
    const clean = sanitizeDebugEntry(entry, { now });
    if (!clean) return;
    bucket.entries.push(clean);
    if (bucket.entries.length > MAX_DEBUG_ENTRIES) {
      bucket.entries.splice(0, bucket.entries.length - MAX_DEBUG_ENTRIES);
      bucket.truncated = true;
    }
  }

  function get(requestId) {
    const bucket = requests.get(requestId);
    return {
      requestId,
      found: Boolean(bucket),
      entries: bucket ? bucket.entries.map((entry) => ({ ...entry })) : [],
      truncated: Boolean(bucket?.truncated),
    };
  }

  return {
    record,
    get,
    clear() { requests.clear(); },
  };
}
