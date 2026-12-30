/**
 * The planner service, as a request handler you can mount anywhere.
 *
 * `createPlannerApp()` returns `{ handler, probeUpstream, modelPresence, warmUp, ready, close }`
 * and never touches the process: no `listen`, no signal handlers, no `process.exit`. That is what
 * makes the whole service testable in-process (`tests/server.test.mjs` mounts `handler` on an
 * ephemeral port) and it keeps the entrypoint (`planner.mjs`) to startup, shutdown and nothing
 * else.
 *
 * Contract, unchanged from v0.1:
 *   GET  /health          → build + upstream detail (free: no token, no model needed)
 *   GET  /healthz         → liveness: the process is up (never probes the model)
 *   GET  /readyz          → readiness: 200 when a plan could be served, 503 otherwise
 *   GET  /metrics         → Prometheus text
 *   POST /plan {brief}    → { text, usage, hash, model, provider, latency, version }
 *   GET  /sewformer/status → optional RGB adapter configuration/capability boundary
 *   GET  /sewformer/debug?requestId=… → bounded, sanitized diagnostics for one reconstruction
 *   POST /sewformer/reconstruct {image, options} → upstream SewFormer pattern spec
 *
 * The two SewFormer routes are separate from the planner contract above. Anything that can go wrong comes back as RFC 9457 Problem Details (see problem.mjs) with the
 * v0.1 `code`/`error` fields still present, the request id in the body and in `X-Request-Id`, and
 * no upstream body, URL or stack trace.
 */

import { createHash, randomBytes } from "node:crypto";
import { createMetrics } from "./metrics.mjs";
import { problemBody, sendJson, sendProblem, SECURITY_HEADERS, titleFor } from "./problem.mjs";
import { createSewformerReconstructor, SewformerError } from "./sewformer.mjs";
import { createDebugBuffer, DEBUG_REQUEST_ID } from "./diagnostics.mjs";

export const VERSION = "0.3.0";

const SYSTEM = [
  "You are Loomspire's pattern planner.",
  "Answer with one JSON object only:",
  '{"engine":string,"kind":string,"style":string,"adjust":{"ease_cm":number,"sa_cm":number},',
  '"expect":string[],"rationale":string,"confidence":number}.',
  "No prose, no markdown. Numbers are centimetres.",
  "ease_cm must be between 0 and 24, sa_cm between 0 and 3.",
  "An outer layer needs at least 10 cm of wearing ease; an inner layer at least 4.",
  "Choose kind from the brief's candidates — that garment is what gets cut.",
  "The rationale is one short sentence.",
].join(" ");

/* ------------------------------------------------------------------ helpers */

const hash = (text) => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};

const tokens = (text) => Math.max(1, Math.round(text.length / 3.6));

/** First balanced JSON object in a reply; null when the model wrote prose instead. */
export function extractJson(text) {
  const start = text.indexOf("{");
  if (start < 0) return null;
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let i = start; i < text.length; i += 1) {
    const ch = text[i];
    if (inString) {
      if (escaped) escaped = false;
      else if (ch === "\\") escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') inString = true;
    else if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) return text.slice(start, i + 1);
    }
  }
  return null;
}

const REQUEST_ID = /^[A-Za-z0-9._-]{8,64}$/;
const newRequestId = () => `req_${randomBytes(6).toString("hex")}`;

const ipOf = (req) => String(req.headers["x-forwarded-for"] || req.socket?.remoteAddress || "unknown").split(",")[0].trim();
const ipHash = (ip) => createHash("sha256").update(ip).digest("hex").slice(0, 12);

const DANGEROUS_KEYS = new Set(["__proto__", "constructor", "prototype"]);

/**
 * Is this a plain JSON value we are willing to forward? Bounded depth, bounded width, no
 * prototype-polluting keys. The byte cap already limits total size; this limits *shape*.
 */
export function isSafeJson(value, depth = 0, budget = { nodes: 0 }) {
  budget.nodes += 1;
  if (budget.nodes > 5000) return false;
  if (depth > 8) return false;
  if (value === null) return true;
  const type = typeof value;
  if (type === "string") return value.length <= 4096;
  if (type === "number") return Number.isFinite(value);
  if (type === "boolean") return true;
  if (type !== "object") return false;
  const entries = Array.isArray(value) ? value.map((v, i) => [i, v]) : Object.entries(value);
  if (entries.length > 200) return false;
  if (!Array.isArray(value) && Object.keys(value).some((key) => DANGEROUS_KEYS.has(key))) return false;
  return entries.every(([, item]) => isSafeJson(item, depth + 1, budget));
}

/* --------------------------------------------------------------------- app */

/**
 * @param {object} options
 * @param {object} options.config       output of loadConfig()
 * @param {object} options.logger       output of createLogger()
 * @param {Function} [options.fetchImpl] injectable for tests
 * @param {() => number} [options.now]
 */
export function createPlannerApp({ config, logger, fetchImpl = globalThis.fetch, now = () => Date.now() } = {}) {
  if (!config) throw new Error("createPlannerApp needs a validated config");
  if (!logger) throw new Error("createPlannerApp needs a logger");

  const metrics = createMetrics({ version: VERSION, model: config.model });
  const sewformer = createSewformerReconstructor({ config, fetchImpl, logger });
  const diagnostics = createDebugBuffer({ now });
  const startedAt = now();

  /* --------------------------------------------------------------- upstream */

  // A positive answer is worth caching (the browser asks often). A negative one is not: on a cold
  // `docker compose up` the model server takes a few seconds to appear, and a ten-second "down"
  // would make a healthy stack look broken — including the answer to "is the model pulled?".
  const TTL_UP = 10_000;
  const TTL_DOWN = 2_000;
  let upstreamCache = { at: 0, up: false, models: [] };

  const modelPresence = (models) => (models.length ? models.includes(config.model) : null);

  async function probeUpstream(force = false) {
    if (!force && now() - upstreamCache.at < (upstreamCache.up ? TTL_UP : TTL_DOWN)) return upstreamCache;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2000);
    try {
      const response = await fetchImpl(`${config.upstream}/models`, {
        headers: config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {},
        signal: controller.signal,
      });
      const body = await response.json().catch(() => ({}));
      const models = Array.isArray(body?.data) ? body.data.map((m) => m.id) : [];
      upstreamCache = { at: now(), up: response.ok, models };
    } catch (error) {
      upstreamCache = { at: now(), up: false, models: [] };
      logger.debug("upstream probe failed", { error });
    } finally {
      clearTimeout(timer);
    }
    metrics.setUpstream({ up: upstreamCache.up, modelPresent: modelPresence(upstreamCache.models) });
    return upstreamCache;
  }

  async function callUpstream(user, pass) {
    const system = pass ? `${SYSTEM} A previous answer was rejected; answer strictly.` : SYSTEM;
    const payload = (jsonMode) => ({
      model: config.model,
      temperature: 0,
      max_tokens: 400,
      ...(jsonMode ? { response_format: { type: "json_object" } } : {}),
      messages: [
        { role: "system", content: system },
        { role: "user", content: user },
      ],
    });

    const call = async (jsonMode) => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), config.timeoutMs);
      try {
        const response = await fetchImpl(`${config.upstream}/chat/completions`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {}),
          },
          body: JSON.stringify(payload(jsonMode)),
          signal: controller.signal,
        });
        const text = await response.text();
        return { ok: response.ok, status: response.status, text };
      } finally {
        clearTimeout(timer);
      }
    };

    let result = await call(true);
    // Ollama, vLLM and OpenAI all accept `response_format`; a gateway that does not says 400.
    if (!result.ok && result.status === 400 && /response_format|json/i.test(result.text)) {
      result = await call(false);
    }
    if (!result.ok) {
      throw Object.assign(new Error(`upstream ${result.status}`), {
        code: "upstream",
        upstreamStatus: result.status,
        upstreamBody: result.text.slice(0, 500),
      });
    }
    let body;
    try {
      body = JSON.parse(result.text);
    } catch {
      throw Object.assign(new Error("upstream did not return JSON"), { code: "upstream_json" });
    }
    const answer = body?.choices?.[0]?.message?.content ?? "";
    const json = extractJson(String(answer));
    if (!json) throw Object.assign(new Error("model did not answer with JSON"), { code: "not_json" });
    return {
      json,
      usage: {
        prompt_tokens: body?.usage?.prompt_tokens ?? tokens(system + user),
        completion_tokens: body?.usage?.completion_tokens ?? tokens(json),
      },
      model: body?.model ?? config.model,
    };
  }

  /** Load the weights before anyone clicks — a 1.5B model on CPU pages in slowly. */
  async function warmUp() {
    if (!config.warmup) {
      logger.info("warm-up skipped (WARMUP=0)");
      return;
    }
    const upstream = await probeUpstream();
    if (upstream.up && modelPresence(upstream.models) === false) {
      logger.warn(`warm-up skipped · ${config.model} is not pulled yet (the model-pull job does that)`, { model: config.model });
      return;
    }
    const started = now();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), config.timeoutMs);
    try {
      const response = await fetchImpl(`${config.upstream}/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(config.apiKey ? { Authorization: `Bearer ${config.apiKey}` } : {}),
        },
        body: JSON.stringify({
          model: config.model,
          temperature: 0,
          max_tokens: 1,
          messages: [{ role: "user", content: "ok" }],
        }),
        signal: controller.signal,
      });
      await response.text();
      logger.info(`warm-up ${response.ok ? "done" : `skipped (${response.status})`} in ${now() - started}ms`);
    } catch (error) {
      logger.warn(`warm-up skipped (${error?.message || error})`);
    } finally {
      clearTimeout(timer);
    }
  }

  /* ------------------------------------------------------------ rate limit */

  const buckets = new Map();
  const MAX_BUCKETS = 10_000;
  let calls = 0;

  /** Sliding window, swept: the map cannot grow past MAX_BUCKETS, and no `clear()` stampede. */
  function rateLimited(ip, kind = "plan") {
    const at = now();
    calls += 1;
    const key = `${kind}:${ip}`;
    if (calls % 500 === 0) {
      for (const [bucket, times] of buckets) {
        if (!times.length || at - times[times.length - 1] >= config.rateLimit.windowMs) buckets.delete(bucket);
      }
    }
    if (buckets.size >= MAX_BUCKETS && !buckets.has(key)) {
      // evict the oldest insertion — a Map keeps insertion order
      const oldest = buckets.keys().next().value;
      if (oldest !== undefined) buckets.delete(oldest);
    }
    const times = (buckets.get(key) || []).filter((t) => at - t < config.rateLimit.windowMs);
    times.push(at);
    buckets.set(key, times);
    if (times.length > config.rateLimit.max) {
      const oldest = times[0];
      return { limited: true, retryAfter: Math.max(1, Math.ceil((config.rateLimit.windowMs - (at - oldest)) / 1000)) };
    }
    return { limited: false, retryAfter: 0 };
  }

  /* ------------------------------------------------------------------ cors */

  function corsHeaders(origin) {
    if (!origin) return {};
    const allowAll = config.allowedOrigins.includes("*");
    if (!allowAll && !config.allowedOrigins.includes(origin)) return {};
    return {
      "Access-Control-Allow-Origin": origin,
      "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-request-id",
      "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
      "Access-Control-Max-Age": "600",
      Vary: "Origin",
    };
  }

  /* ---------------------------------------------------------------- routes */

  const healthPayload = async (requestId) => {
    const upstream = await probeUpstream();
    const presence = modelPresence(upstream.models);
    return {
      ok: true,
      status: "up",
      service: config.service,
      version: VERSION,
      mode: "local",
      model: config.model,
      upstream: config.upstream,
      upstreamUp: upstream.up,
      modelPresent: presence,
      modelsSeen: upstream.models.slice(0, 8),
      timeoutMs: config.timeoutMs,
      rateLimit: `${config.rateLimit.max}/${Math.round(config.rateLimit.windowMs / 1000)}s per address`,
      startedAt: new Date(startedAt).toISOString(),
      uptimeMs: now() - startedAt,
      logFormat: config.log.format,
      requestId,
    };
  };

  async function readBody(req) {
    const declared = Number(req.headers["content-length"] || 0);
    if (declared > config.maxBriefBytes) return { tooLarge: true };
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
      size += chunk.length;
      if (size > config.maxBriefBytes) return { tooLarge: true };
      chunks.push(chunk);
    }
    return { raw: Buffer.concat(chunks).toString("utf8"), size };
  }

  async function readReconstructionBody(req) {
    // Base64 adds roughly one third to the decoded photo. Keep the whole request bounded
    // independently of the much smaller planner brief limit.
    const limit = Math.ceil((config.sewformer.maxImageBytes * 4) / 3) + 65536;
    const declared = Number(req.headers["content-length"] || 0);
    if (declared > limit) return { tooLarge: true, limit };
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
      size += chunk.length;
      if (size > limit) return { tooLarge: true, limit };
      chunks.push(chunk);
    }
    return { raw: Buffer.concat(chunks).toString("utf8"), size, limit };
  }

  async function handleReconstruct(req, res, { requestId, route, headers, log }) {
    const record = (level, message, detail) => diagnostics.record(requestId, { source: "planner", level, message, detail });
    record("info", "SewFormer reconstruction request received");
    const contentType = String(req.headers["content-type"] || "");
    if (!/^application\/(problem\+)?json\b/i.test(contentType)) {
      record("warn", "SewFormer reconstruction refused: unsupported media type", { code: "unsupported_media_type", status: 415 });
      sendProblem(res, 415, { code: "unsupported_media_type", detail: "send application/json", instance: route, requestId }, headers);
      return;
    }

    const body = await readReconstructionBody(req);
    if (body.tooLarge) {
      req.resume();
      record("warn", "SewFormer reconstruction refused: image too large", { code: "image_too_large", status: 413 });
      sendProblem(res, 413, {
        code: "image_too_large",
        detail: `the reconstruction request is larger than ${body.limit} bytes`,
        hint: "choose a smaller PNG, JPEG or WebP photo",
        instance: route,
        requestId,
      }, headers);
      return;
    }

    let parsed;
    try {
      parsed = JSON.parse(body.raw || "{}");
    } catch {
      record("warn", "SewFormer reconstruction refused: malformed JSON", { code: "bad_body", status: 400 });
      sendProblem(res, 400, { code: "bad_body", detail: "the body is not JSON", instance: route, requestId }, headers);
      return;
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      record("warn", "SewFormer reconstruction refused: invalid body", { code: "bad_body", status: 400 });
      sendProblem(res, 400, { code: "bad_body", detail: "send one JSON object", instance: route, requestId }, headers);
      return;
    }
    const options = parsed.options ?? {};
    if (!options || typeof options !== "object" || Array.isArray(options) || !isSafeJson(options)) {
      record("warn", "SewFormer reconstruction refused: invalid options", { code: "bad_body", status: 400 });
      sendProblem(res, 400, { code: "bad_body", detail: "options must be a bounded JSON object", instance: route, requestId }, headers);
      return;
    }

    const started = now();
    try {
      const result = await sewformer.reconstruct(parsed.image, options, { requestId });
      record("info", "SewFormer reconstruction served", { ms: now() - started, model: result.model });
      log.info("SewFormer reconstruction served", { ms: now() - started, model: result.model });
      sendJson(res, 200, { ...result, source: "sewformer-upstream" }, headers);
    } catch (error) {
      if (!(error instanceof SewformerError)) {
        record("error", "SewFormer reconstruction failed internally", { code: "internal", status: 500 });
        throw error;
      }
      const detail = { code: error.code, status: error.status, ms: now() - started };
      if (error.upstreamStatus !== undefined) detail.upstreamStatus = error.upstreamStatus;
      record("warn", error.message, detail);
      log.warn("SewFormer reconstruction refused", detail);
      sendProblem(res, error.status, {
        code: error.code,
        detail: error.message,
        hint: error.hint,
        instance: route,
        requestId,
      }, headers);
    }
  }

  async function handlePlan(req, res, { requestId, route, headers, log }) {
    const contentType = String(req.headers["content-type"] || "");
    if (!/^application\/(problem\+)?json\b/i.test(contentType)) {
      log.warn("rejected plan: wrong content type", { contentType: contentType.slice(0, 60) });
      sendProblem(res, 415, { code: "unsupported_media_type", detail: "send application/json", instance: route, requestId }, headers);
      return;
    }

    const body = await readBody(req);
    if (body.tooLarge) {
      // drain rather than leave a half-read socket behind
      req.resume();
      log.warn("rejected plan: body too large", { limitBytes: config.maxBriefBytes, declared: req.headers["content-length"] || "" });
      sendProblem(
        res,
        413,
        {
          code: "too_large",
          detail: `the brief is larger than ${config.maxBriefBytes} bytes`,
          hint: "send the brief itself — not the whole garment",
          instance: route,
          requestId,
        },
        headers,
      );
      return;
    }

    let parsed;
    try {
      parsed = JSON.parse(body.raw || "{}");
    } catch {
      log.warn("rejected plan: malformed JSON", { bytes: body.size });
      sendProblem(res, 400, { code: "bad_body", detail: "the body is not JSON", instance: route, requestId }, headers);
      return;
    }

    // The system prompt is ours, always. A caller posting one is ignored, not obeyed.
    const brief = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed.brief : undefined;
    if (!brief || typeof brief !== "object" || Array.isArray(brief)) {
      log.warn("rejected plan: no brief");
      sendProblem(
        res,
        400,
        { code: "no_brief", detail: "a `brief` object is required", instance: route, requestId },
        headers,
      );
      return;
    }
    if (!isSafeJson(brief)) {
      log.warn("rejected plan: brief shape refused", { bytes: body.size });
      sendProblem(
        res,
        400,
        { code: "bad_body", detail: "the brief is too deep, too wide or contains reserved keys", instance: route, requestId },
        headers,
      );
      return;
    }

    // "Nothing answered" and "the server is up but the weights were never pulled" both end as a
    // fallback in the browser; only one of them is fixed by `docker compose up model-pull`.
    const upstream = await probeUpstream();
    if (upstream.up && modelPresence(upstream.models) === false) {
      log.warn("refused plan: model not pulled", { model: config.model });
      sendProblem(
        res,
        503,
        {
          code: "model_missing",
          detail: `model ${config.model} is not pulled on the upstream server`,
          hint: `ollama pull ${config.model} — or set LLM_MODEL to one the server already has: ${upstream.models.slice(0, 6).join(", ")}`,
          instance: route,
          requestId,
          extra: { models: upstream.models.slice(0, 12) },
        },
        headers,
      );
      return;
    }

    const started = now();
    try {
      const answer = await callUpstream(JSON.stringify(brief), Number(parsed.pass) || 0);
      const latency = now() - started;
      log.info("plan served", { ms: latency, promptTokens: answer.usage.prompt_tokens, completionTokens: answer.usage.completion_tokens });
      sendJson(
        res,
        200,
        {
          text: answer.json,
          usage: answer.usage,
          hash: hash(answer.json),
          model: answer.model,
          provider: "local-planner",
          latency,
          version: VERSION,
          requestId,
        },
        headers,
      );
    } catch (error) {
      const timedOut = error?.name === "AbortError";
      const status = timedOut ? 504 : 502;
      const code = timedOut ? "timeout" : error.code === "not_json" ? "not_json" : error.code === "upstream_json" ? "upstream_json" : "upstream";
      // the upstream body and URL stay here, in the log, with the request id — never in the reply
      log.error("plan failed", {
        code,
        status,
        ms: now() - started,
        error,
        upstreamStatus: error.upstreamStatus,
        upstreamBody: error.upstreamBody,
      });
      sendProblem(
        res,
        status,
        {
          code,
          detail:
            code === "not_json"
              ? "the model answered in prose instead of JSON"
              : timedOut
                ? `the model did not answer within ${config.timeoutMs}ms`
                : "the model server did not answer with a usable plan",
          hint: code === "not_json" ? "a smaller, more instructable model usually fixes this" : `is the model server at ${config.upstream} running, and is the model pulled?`,
          instance: route,
          requestId,
        },
        headers,
      );
    }
  }

  /** One request, start to finish: id, headers, route, log line, metrics. */
  async function handler(req, res) {
    const started = now();
    const origin = String(req.headers.origin || "");
    const headers = corsHeaders(origin);
    const incoming = String(req.headers["x-request-id"] || "");
    const requestId = REQUEST_ID.test(incoming) ? incoming : newRequestId();
    const url = new URL(req.url || "/", "http://localhost");
    const path = url.pathname;
    const route = path === "/" ? "/" : path;
    res.setHeader("X-Request-Id", requestId);
    for (const [key, value] of Object.entries(SECURITY_HEADERS)) res.setHeader(key, value);
    for (const [key, value] of Object.entries(headers)) res.setHeader(key, value);

    const log = logger.child({ requestId, route });
    let status = 200;

    try {
      if (req.method === "OPTIONS") {
        res.writeHead(204, headers);
        res.end();
        status = 204;
        return;
      }

      if (req.method === "GET" && route === "/healthz") {
        sendJson(res, 200, { ok: true, status: "live", service: config.service, version: VERSION, uptimeMs: now() - startedAt }, headers);
        return;
      }

      if (req.method === "GET" && route === "/readyz") {
        const upstream = await probeUpstream();
        const presence = modelPresence(upstream.models);
        const ready = upstream.up && presence !== false;
        status = ready ? 200 : 503;
        if (ready) {
          sendJson(res, 200, { ok: true, status: "ready", upstreamUp: upstream.up, modelPresent: presence, requestId }, headers);
        } else {
          sendProblem(
            res,
            503,
            {
              code: "not_ready",
              detail: !upstream.up ? "the model server is unreachable" : "the configured model is not pulled",
              instance: route,
              requestId,
              extra: { upstreamUp: upstream.up, modelPresent: presence },
            },
            headers,
          );
        }
        return;
      }

      if (req.method === "GET" && (route === "/health" || route === "/")) {
        sendJson(res, 200, await healthPayload(requestId), headers);
        return;
      }

      if (req.method === "GET" && route === "/metrics") {
        const text = metrics.render();
        res.writeHead(200, { ...SECURITY_HEADERS, "Content-Type": "text/plain; version=0.0.4; charset=utf-8" });
        res.end(text);
        return;
      }

      if (route === "/sewformer/status") {
        if (req.method !== "GET") {
          status = 405;
          res.setHeader("Allow", "GET, OPTIONS");
          sendProblem(res, 405, { code: "method_not_allowed", detail: "this route takes GET", instance: route, requestId }, headers);
          return;
        }
        sendJson(res, 200, { ...sewformer.health(), capabilities: { rgbPattern: true, mesh: false, editing: "external-services" } }, headers);
        return;
      }

      if (route === "/sewformer/debug") {
        if (req.method !== "GET") {
          status = 405;
          res.setHeader("Allow", "GET, OPTIONS");
          sendProblem(res, 405, { code: "method_not_allowed", detail: "this route takes GET", instance: route, requestId }, headers);
          return;
        }
        const ids = url.searchParams.getAll("requestId");
        if (ids.length !== 1 || !DEBUG_REQUEST_ID.test(ids[0])) {
          status = 400;
          sendProblem(res, 400, { code: "bad_request", detail: "send one valid requestId query parameter", instance: route, requestId }, headers);
          return;
        }
        const debugId = ids[0];
        res.setHeader("X-Request-Id", debugId);
        const ip = ipOf(req);
        const limit = rateLimited(ip, "sewformer-debug");
        if (limit.limited) {
          metrics.rateLimited();
          status = 429;
          sendProblem(res, 429, {
            code: "rate",
            detail: `more than ${config.rateLimit.max} debug requests in ${Math.round(config.rateLimit.windowMs / 1000)}s`,
            hint: "wait for the window to pass, then try again",
            instance: route,
            requestId: debugId,
          }, { ...headers, "Retry-After": String(limit.retryAfter) });
          return;
        }
        const local = diagnostics.get(debugId);
        const remote = await sewformer.debug(debugId);
        const combined = [...local.entries, ...remote.entries].sort((a, b) => a.ts.localeCompare(b.ts));
        const entries = combined.slice(-30);
        sendJson(res, 200, {
          requestId: debugId,
          found: local.found || remote.found,
          truncated: local.truncated || remote.truncated || combined.length > entries.length,
          entries,
          adapter: {
            configured: remote.configured,
            available: remote.available,
            ...(remote.upstreamStatus !== undefined ? { status: remote.upstreamStatus } : {}),
            ...(remote.unavailableReason ? { reason: remote.unavailableReason } : {}),
            ...(remote.invalidReply ? { invalidReply: true } : {}),
          },
        }, headers);
        return;
      }

      if (route === "/sewformer/reconstruct") {
        if (req.method !== "POST") {
          status = 405;
          res.setHeader("Allow", "POST, OPTIONS");
          sendProblem(res, 405, { code: "method_not_allowed", detail: "this route takes POST", instance: route, requestId }, headers);
          return;
        }
        const ip = ipOf(req);
        const limit = rateLimited(ip, "reconstruction");
        if (limit.limited) {
          metrics.rateLimited();
          status = 429;
          sendProblem(res, 429, {
            code: "rate",
            detail: `more than ${config.rateLimit.max} reconstruction requests in ${Math.round(config.rateLimit.windowMs / 1000)}s`,
            hint: "wait for the window to pass, or use the labelled local preview",
            instance: route,
            requestId,
          }, { ...headers, "Retry-After": String(limit.retryAfter) });
          return;
        }
        await handleReconstruct(req, res, { requestId, route, headers, log });
        status = res.statusCode;
        return;
      }

      const isPlanRoute = route === "/plan" || route === "/";
      if (!isPlanRoute) {
        status = 404;
        log.warn("no such route");
        sendProblem(res, 404, { code: "not_found", detail: `${req.method} ${route} is not a route`, instance: route, requestId }, headers);
        return;
      }
      if (req.method !== "POST") {
        status = 405;
        res.setHeader("Allow", "POST, OPTIONS");
        log.warn("method not allowed");
        sendProblem(res, 405, { code: "method_not_allowed", detail: "this route takes POST", instance: route, requestId }, headers);
        return;
      }

      const ip = ipOf(req);
      const limit = rateLimited(ip);
      if (limit.limited) {
        metrics.rateLimited();
        status = 429;
        log.warn("rate limited", { ipHash: ipHash(ip) });
        sendProblem(
          res,
          429,
          {
            code: "rate",
            detail: `more than ${config.rateLimit.max} plans in ${Math.round(config.rateLimit.windowMs / 1000)}s`,
            hint: "the browser falls back to its deterministic mock until the window passes",
            instance: route,
            requestId,
          },
          { ...headers, "Retry-After": String(limit.retryAfter) },
        );
        return;
      }

      await handlePlan(req, res, { requestId, route, headers, log });
      status = res.statusCode;
      if (status >= 400) log.warn("plan request refused", { status, ipHash: ipHash(ip) });
      else log.info("plan request served", { status, ipHash: ipHash(ip) });
      return;
    } catch (error) {
      status = 500;
      log.error("unhandled error", { error });
      if (!res.headersSent) {
        sendProblem(
          res,
          500,
          { code: "internal", detail: "the planner could not answer", instance: route, requestId },
          headers,
        );
      } else {
        res.end();
      }
    } finally {
      const ms = now() - started;
      metrics.observeRequest({ route, method: req.method || "GET", status, ms });
      if (route !== "/metrics") log.debug("request done", { status, ms });
    }
  }

  return {
    handler,
    probeUpstream,
    modelPresence,
    sewformer,
    warmUp,
    version: VERSION,
    /** Readiness as a plain value, for a startup self-check or a test. */
    async ready() {
      const upstream = await probeUpstream();
      const presence = modelPresence(upstream.models);
      return { ready: upstream.up && presence !== false, upstreamUp: upstream.up, modelPresent: presence };
    },
    metrics,
    close() {
      buckets.clear();
      diagnostics.clear();
    },
  };
}

export { problemBody, titleFor };
