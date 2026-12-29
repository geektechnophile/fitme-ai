/**
 * The planner transport.
 *
 * Two ways to answer the agent's one question ("what fit numbers and checks do you expect
 * for this garment?"), behind one contract:
 *
 *   live  → POST { brief } to the local planner service (server/planner.mjs, the default
 *           in Docker) or to the Supabase edge function, both of which hold the model
 *           server-side; the browser only ever sends a brief
 *   mock  → the deterministic in-browser model in patternAgent.js
 *
 * The live planner is used when `VITE_PLANNER_URL` and `VITE_PLANNER_KEY` are present in the
 * build environment. If the call fails for any reason — no key on the function, offline,
 * timeout, a model that answers in prose — the request degrades to the mock and the reason is
 * recorded, so the page keeps working with no network. That fallback is the rule the whole app
 * is built on: a missing service must never break a screen.
 *
 * The key that ships here is the project's *publishable* key. It is public by design; the
 * secret that matters (`LLM_API_KEY`) lives only in the edge function's environment.
 *
 * Response contract, shared by both providers:
 *   { text: string, usage: { prompt_tokens, completion_tokens }, hash: number, model: string }
 */

import { MOCK_MODEL, complete as mockComplete } from "./patternAgent.js";

// Vite replaces `import.meta.env` wholesale (dev and build, client and SSR). It must be
// written literally like this — `import.meta?.env` would defeat the replacement and the
// live planner would silently never turn on.
const ENV = import.meta.env || {};

// A model on your own machine is slower to first token than an API, so the ceiling is a build
// knob: 4 s by default (a hosted function), 20 s in the Docker image (a 1.5B model on CPU).
const TIMEOUT_MS = Math.min(60000, Math.max(1000, Number(ENV.VITE_PLANNER_TIMEOUT_MS) || 4000));

export const PLANNER_CONFIG = {
  url: ENV.VITE_PLANNER_URL || "",
  key: ENV.VITE_PLANNER_KEY || "",
  timeoutMs: TIMEOUT_MS,
};

/** Where the planner is pointing, for logs and the debug bundle — never the key itself. */
export function describePlanner(planner) {
  if (!planner) return "—";
  const host = planner.host ? ` · ${planner.host}` : "";
  return `${planner.label}${host} (${planner.mode})`;
}

/**
 * The live provider.
 * @param {object} options
 * @param {string} options.url - full function URL
 * @param {string} options.key - publishable/anon key sent as `apikey`
 * @param {Function} [options.fetchImpl] - injectable for tests
 */
export function createLivePlanner({ url, key, fetchImpl = globalThis.fetch, timeoutMs = PLANNER_CONFIG.timeoutMs } = {}) {
  // A key is optional: the local planner service needs none, the hosted function wants the
  // project's publishable key. A relative `url` (/planner/plan) is served by the same origin.
  const enabled = Boolean(url && typeof fetchImpl === "function");
  let host = "";
  try {
    host = url ? new URL(url, "http://local").host : "";
  } catch {
    host = url || "";
  }
  const label = /^https?:\/\//.test(url || "") ? "edge" : "local";
  return {
    id: "live",
    label,
    mode: "live",
    enabled,
    host,
    reason: enabled ? "" : "no VITE_PLANNER_URL in this build",
    /**
     * @returns {Promise<{text: string, usage: object, hash: number, model: string, provider: string, latency: number}|null>}
     * null means "this provider could not answer" — the caller decides what to do.
     */
    async request(prompt) {
      if (!enabled) return null;
      const started = Date.now();
      const controller = typeof AbortController === "function" ? new AbortController() : null;
      const timer = setTimeout(() => controller?.abort(), timeoutMs);
      try {
        const response = await fetchImpl(url, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(key ? { apikey: key, Authorization: `Bearer ${key}` } : {}),
          },
          body: JSON.stringify({ brief: prompt.brief ?? JSON.parse(prompt.user), pass: prompt.pass ?? 0 }),
          signal: controller?.signal,
        });
        const text = await response.text();
        if (!response.ok) {
          let code = `http_${response.status}`;
          try {
            code = JSON.parse(text)?.code || code;
          } catch {
            /* keep the status code */
          }
          return { error: code, status: response.status, provider: label, latency: Date.now() - started };
        }
        const data = JSON.parse(text);
        if (!data || typeof data.text !== "string") {
          return { error: "empty_answer", provider: label, latency: Date.now() - started };
        }
        return {
          text: data.text,
          usage: {
            prompt_tokens: Number(data.usage?.prompt_tokens) || 0,
            completion_tokens: Number(data.usage?.completion_tokens) || 0,
          },
          hash: Number(data.hash) || 0,
          model: String(data.model || label),
          provider: String(data.provider || label),
          latency: Date.now() - started,
        };
      } catch (error) {
        return { error: error?.name === "AbortError" ? "timeout" : String(error).slice(0, 80), provider: label, latency: Date.now() - started };
      } finally {
        clearTimeout(timer);
      }
    },
  };
}

/** The deterministic provider — the same code path the harnesses and offline builds use. */
export function createMockPlanner({ complete = mockComplete, reason = "offline build" } = {}) {
  return {
    id: "mock",
    label: MOCK_MODEL.provider.split(" (")[0],
    mode: "mock",
    enabled: true,
    host: "",
    reason,
    async request(prompt) {
      const answer = complete(prompt);
      return {
        text: answer.text,
        usage: answer.usage,
        hash: answer.hash,
        model: MOCK_MODEL.id,
        provider: "mock",
        latency: answer.latency ?? 0,
      };
    },
  };
}

/**
 * Live-first, mock-always-available.
 *
 * `request()` never throws and never returns null: it returns the answer plus `provider`
 * (`local-planner`, `edge` or `mock`) and, when it had to fall back, `fallback`.
 */
export function createPlanner({ url = PLANNER_CONFIG.url, key = PLANNER_CONFIG.key, fetchImpl, timeoutMs } = {}) {
  const live = createLivePlanner({ url, key, fetchImpl, timeoutMs });
  const mock = createMockPlanner({ reason: live.enabled ? "live planner failed" : live.reason });
  return {
    mode: live.enabled ? "live" : "mock",
    label: live.enabled ? live.label : mock.label,
    host: live.host,
    reason: live.reason,
    describe() {
      return describePlanner(this);
    },
    async request(prompt) {
      if (live.enabled) {
        const answer = await live.request(prompt);
        if (answer && answer.text) return answer;
        const fallback = await mock.request(prompt);
        return { ...fallback, fallback: answer?.error || "live planner unavailable" };
      }
      return mock.request(prompt);
    },
  };
}
