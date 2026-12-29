#!/usr/bin/env node
/**
 * Loomspire planner — the local model service.
 *
 * The pattern agent asks one question per draft: "what fit numbers and checks do you expect for
 * this garment?". This process answers it with a model running on *your* machine — no cloud, no
 * account, no key — and speaks the exact contract the agent already validates:
 *
 *   GET  /health          → { ok, service, version, model, upstreamUp, modelPresent, … }
 *   POST /plan {brief,pass} → { text, usage, hash, model, provider, latency }
 *
 * Design rules, same as the hosted version:
 *   * Only a structured `brief` is accepted. There is no way to send a system prompt, so this is
 *     not a general-purpose model proxy.
 *   * Answers are forced to JSON (`response_format: json_object`), and the first balanced JSON
 *     object is extracted from the reply anyway — small local models wander.
 *   * If the model server is down, slow, or answers in prose, this returns 502/503 and the
 *     browser falls back to its deterministic mock. A missing model never breaks a screen —
 *     and it says so plainly (`503 model_missing`), because "the model was never pulled" and
 *     "the model server is down" look identical from the browser and are not the same bug.
 *
 * Any OpenAI-compatible server works: Ollama (default), llama.cpp's server, LM Studio, vLLM.
 * Zero dependencies — plain node:http, so the container is a few MB of runtime.
 *
 * Environment:
 *   PORT               default 8787
 *   LLM_BASE_URL       default http://ollama:11434/v1   (Ollama's OpenAI-compatible surface)
 *   LLM_MODEL          default qwen2.5:1.5b-instruct
 *   LLM_API_KEY        optional; sent as Bearer when set (vLLM, hosted gateways)
 *   LLM_TIMEOUT_MS     default 45000 (local models are slower than an API)
 *   WARMUP             default 1; set 0 to skip the boot-time warm-up call
 *   ALLOWED_ORIGINS    default "*"; comma-separated list otherwise
 *   MAX_BRIEF_BYTES    default 8192
 */

import http from "node:http";

const VERSION = "0.2.0";

const ENV = {
  port: Number(process.env.PORT || 8787),
  baseUrl: (process.env.LLM_BASE_URL || "http://ollama:11434/v1").replace(/\/$/, ""),
  model: process.env.LLM_MODEL || "qwen2.5:1.5b-instruct",
  apiKey: process.env.LLM_API_KEY || "",
  timeoutMs: Number(process.env.LLM_TIMEOUT_MS || 45000),
  allowedOrigins: process.env.ALLOWED_ORIGINS || "*",
  maxBrief: Number(process.env.MAX_BRIEF_BYTES || 8192),
  warmup: process.env.WARMUP !== "0",
};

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

/* --------------------------------------------------------------------- helpers */

const hash = (text) => {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};

const tokens = (text) => Math.max(1, Math.round(text.length / 3.6));

/** First balanced JSON object in a reply; falls back to a fenced block, then the raw text. */
function extractJson(text) {
  const start = text.indexOf("{");
  if (start >= 0) {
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
  }
  return null;
}

function corsHeaders(origin) {
  const allowed = ENV.allowedOrigins.split(",").map((s) => s.trim()).filter(Boolean);
  const allow = ENV.allowedOrigins.trim() === "*" || allowed.includes(origin) ? origin || "*" : allowed[0] || "*";
  return {
    "Access-Control-Allow-Origin": allow,
    "Access-Control-Allow-Headers": "authorization, apikey, content-type",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    Vary: "Origin",
  };
}

/* ------------------------------------------------------------------ rate limit */

const WINDOW_MS = 60_000;
const LIMIT = 20;
const hits = new Map();
const rateLimited = (ip) => {
  const now = Date.now();
  const list = (hits.get(ip) || []).filter((t) => now - t < WINDOW_MS);
  list.push(now);
  hits.set(ip, list);
  if (hits.size > 500) hits.clear();
  return list.length > LIMIT;
};

/* -------------------------------------------------------------------- upstream */

let upstreamCache = { at: 0, up: false, models: [] };

// A positive answer is worth caching (the browser asks often). A negative one is not: on a cold
// `docker compose up` the model server takes a few seconds to appear, and a ten-second "down"
// would make a healthy stack look broken — including the answer to "is the model pulled?".
const TTL_UP = 10_000;
const TTL_DOWN = 2_000;

async function probeUpstream(force = false) {
  if (!force && Date.now() - upstreamCache.at < (upstreamCache.up ? TTL_UP : TTL_DOWN)) return upstreamCache;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 2000);
  try {
    const response = await fetch(`${ENV.baseUrl}/models`, {
      headers: ENV.apiKey ? { Authorization: `Bearer ${ENV.apiKey}` } : {},
      signal: controller.signal,
    });
    const body = await response.json().catch(() => ({}));
    const models = Array.isArray(body?.data) ? body.data.map((m) => m.id) : [];
    upstreamCache = { at: Date.now(), up: response.ok, models };
  } catch {
    upstreamCache = { at: Date.now(), up: false, models: [] };
  } finally {
    clearTimeout(timer);
  }
  return upstreamCache;
}

/**
 * Is the configured model actually on the server? Ollama answers `/models` with what it holds, so
 * a configured name that is not in that list is a model nobody pulled. `null` means the list could
 * not be read — some gateways hide it — and is never treated as absence.
 */
const modelPresence = (models) => (models.length ? models.includes(ENV.model) : null);

/**
 * Calls the model. Tries `response_format: json_object` first (Ollama, vLLM and OpenAI support
 * it); if the server rejects that field, retries once without it and leans on extractJson().
 */
async function askModel(user, pass) {
  const system = pass ? `${SYSTEM} A previous answer was rejected; answer strictly.` : SYSTEM;
  const payload = (jsonMode) => ({
    model: ENV.model,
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
    const timer = setTimeout(() => controller.abort(), ENV.timeoutMs);
    try {
      const response = await fetch(`${ENV.baseUrl}/chat/completions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(ENV.apiKey ? { Authorization: `Bearer ${ENV.apiKey}` } : {}),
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
  if (!result.ok && result.status === 400 && /response_format|json/i.test(result.text)) {
    result = await call(false);
  }
  if (!result.ok) {
    throw Object.assign(new Error(`upstream ${result.status}: ${result.text.slice(0, 180)}`), { code: "upstream", status: result.status });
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
    model: body?.model ?? ENV.model,
  };
}

/* ---------------------------------------------------------------------- server */

const send = (res, status, headers, body) => {
  res.writeHead(status, { ...headers, "Content-Type": "application/json" });
  res.end(JSON.stringify(body));
};

const server = http.createServer(async (req, res) => {
  const origin = req.headers.origin || "";
  const headers = corsHeaders(origin);

  if (req.method === "OPTIONS") {
    res.writeHead(204, headers);
    res.end();
    return;
  }

  const url = new URL(req.url || "/", "http://localhost");

  if (req.method === "GET" && (url.pathname === "/health" || url.pathname === "/")) {
    const upstream = await probeUpstream();
    send(res, 200, headers, {
      ok: true,
      service: "loomspire-planner",
      version: VERSION,
      mode: "local",
      model: ENV.model,
      upstream: ENV.baseUrl,
      upstreamUp: upstream.up,
      modelPresent: modelPresence(upstream.models),
      modelsSeen: upstream.models.slice(0, 8),
      timeoutMs: ENV.timeoutMs,
      rateLimit: `${LIMIT}/min per address`,
    });
    return;
  }

  if (req.method !== "POST" || (url.pathname !== "/plan" && url.pathname !== "/")) {
    send(res, 404, headers, { error: "not found", code: "not_found" });
    return;
  }

  const ip = (req.headers["x-forwarded-for"] || req.socket.remoteAddress || "unknown").split(",")[0].trim();
  if (rateLimited(ip)) {
    send(res, 429, headers, { error: "rate limited", code: "rate" });
    return;
  }

  let raw = "";
  for await (const chunk of req) {
    raw += chunk;
    if (raw.length > ENV.maxBrief) {
      send(res, 413, headers, { error: "brief too large", code: "too_large" });
      return;
    }
  }

  let body;
  try {
    body = JSON.parse(raw || "{}");
  } catch (error) {
    send(res, 400, headers, { error: `bad json: ${error.message}`, code: "bad_body" });
    return;
  }
  if (!body || typeof body.brief !== "object" || body.brief === null) {
    send(res, 400, headers, { error: "brief object required", code: "no_brief" });
    return;
  }
  // The system prompt is ours, always. A caller posting one is ignored, not obeyed.
  if (body.system) body.pass = body.pass ?? 0;

  // "Nothing answered" and "the server is up but the weights were never pulled" both end as a
  // fallback in the browser; only one of them is fixed by `docker compose up model-pull`.
  const upstream = await probeUpstream();
  if (upstream.up && modelPresence(upstream.models) === false) {
    send(res, 503, headers, {
      error: `model ${ENV.model} is not pulled on ${ENV.baseUrl}`,
      code: "model_missing",
      hint: `ollama pull ${ENV.model} — or set LLM_MODEL to one the server already has: ${upstream.models.slice(0, 6).join(", ")}`,
      models: upstream.models.slice(0, 12),
    });
    return;
  }

  const started = Date.now();
  try {
    const answer = await askModel(JSON.stringify(body.brief), Number(body.pass) || 0);
    send(res, 200, headers, {
      text: answer.json,
      usage: answer.usage,
      hash: hash(answer.json),
      model: answer.model,
      provider: "local-planner",
      latency: Date.now() - started,
      version: VERSION,
    });
  } catch (error) {
    const status = error.code === "not_json" ? 502 : error.code === "upstream" ? 502 : 504;
    send(res, status, headers, {
      error: String(error.message || error),
      code: error.code || "upstream",
      hint: error.code === "upstream" ? `is ${ENV.baseUrl} running and is the model pulled?` : undefined,
    });
  }
});

/**
 * Load the weights before anyone clicks. A 1.5B model on CPU can take 10 s to page in; without
 * this the very first plan would always lose its race against the browser's timeout.
 */
async function warmUp() {
  if (!ENV.warmup) return;
  const upstream = await probeUpstream();
  if (upstream.up && modelPresence(upstream.models) === false) {
    console.log(`[loomspire-planner] warm-up skipped · ${ENV.model} is not pulled yet (the model-pull job does that)`);
    return;
  }
  const started = Date.now();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), ENV.timeoutMs);
  try {
    // One token is enough: it forces the server to load the weights into memory.
    const response = await fetch(`${ENV.baseUrl}/chat/completions`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(ENV.apiKey ? { Authorization: `Bearer ${ENV.apiKey}` } : {}),
      },
      body: JSON.stringify({
        model: ENV.model,
        temperature: 0,
        max_tokens: 1,
        messages: [{ role: "user", content: "ok" }],
      }),
      signal: controller.signal,
    });
    await response.text();
    console.log(`[loomspire-planner] warm-up ${response.ok ? "done" : `skipped (${response.status})`} in ${Date.now() - started}ms`);
  } catch (error) {
    console.log(`[loomspire-planner] warm-up skipped (${error?.message || error})`);
  } finally {
    clearTimeout(timer);
  }
}

server.listen(ENV.port, "0.0.0.0", () => {
  console.log(`[loomspire-planner] ${VERSION} listening on :${ENV.port}`);
  console.log(`[loomspire-planner] model=${ENV.model} upstream=${ENV.baseUrl} timeout=${ENV.timeoutMs}ms`);
  probeUpstream(true)
    .then((u) => {
      const presence = modelPresence(u.models);
      console.log(
        `[loomspire-planner] upstream ${u.up ? "reachable" : "NOT reachable"}` +
          `${u.models.length ? ` · ${u.models.slice(0, 4).join(", ")}` : ""}` +
          `${presence === null ? "" : ` · ${ENV.model} ${presence ? "present" : "NOT pulled"}`}`
      );
      if (u.up) return warmUp();
    })
    .catch(() => {});
});
