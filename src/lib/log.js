/**
 * The frontend's one logging door.
 *
 * The page keeps its own structured log in memory (`src/lib/atelier.js` → the debug bundle), and
 * mirrors it to the browser console only when someone asked for it: a development build, or
 * `VITE_DEBUG_LOG=1` in a production build. A shipped page does not narrate itself into a
 * stranger's devtools, and no component reaches for `console` directly — `npm run lint` fails a
 * module under `src/` that does.
 *
 * Redaction is deliberately shallow here: everything logged comes from the page's own session
 * ledger, and the one secret in the build (`VITE_PLANNER_KEY`, a *publishable* key) is never
 * passed through this function. The rule that matters is enforced upstream: `describePlanner()`
 * returns the host and never the key.
 */

const ENV = (typeof import.meta !== "undefined" && import.meta.env) || {};

/** On in dev builds and when explicitly asked for; off in a plain production build. */
export const DEBUG = Boolean(ENV.DEV || ENV.VITE_DEBUG_LOG);

/**
 * @param {string} channel  e.g. "ui", "api", "pattern"
 * @param {string} message
 * @param {Record<string, unknown>} [meta]
 */
export function debug(channel, message, meta) {
  if (!DEBUG || typeof console === "undefined") return;
  if (meta === undefined) console.debug(`[${channel}] ${message}`);
  else console.debug(`[${channel}] ${message}`, meta);
}

/**
 * Always printed. For the one case where the console *is* the fallback: a clipboard write that
 * failed, and the debug bundle printed so it can still be selected and copied by hand.
 */
export function notice(channel, message, meta) {
  if (typeof console === "undefined") return;
  if (meta === undefined) console.info(`[${channel}] ${message}`);
  else console.info(`[${channel}] ${message}`, meta);
}
