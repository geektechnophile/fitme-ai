/**
 * Configuration, validated once at startup.
 *
 * Every environment variable the planner reads is declared here with its default, its type and
 * its bounds, and `loadConfig()` either returns a frozen, fully-typed object or throws a
 * `ConfigError` naming the variable and what was wrong with it. Nothing downstream parses env
 * again, and nothing downstream can receive `NaN`, `undefined` or a URL without a scheme — the
 * two failure modes that used to surface as a 90-second hang or a `listen EADDRINUSE` with no
 * explanation.
 *
 * Deliberate policy changes from the first cut, both documented in docs/operations.md:
 *   * `ALLOWED_ORIGINS` may no longer be `*` in production. The shipped stack is same-origin
 *     (nginx proxies `/planner/` to this service), so it sets the value empty and the service
 *     emits no CORS headers at all.
 *   * every number has a range, so a typo (`LLM_TIMEOUT_MS=45s`) is a startup error instead of
 *     a `setTimeout(NaN)` that fires immediately.
 */

const DEFAULTS = {
  PORT: 8787,
  HOST: "0.0.0.0",
  LLM_BASE_URL: "http://ollama:11434/v1",
  LLM_MODEL: "qwen2.5:1.5b-instruct",
  LLM_API_KEY: "",
  LLM_TIMEOUT_MS: 45000,
  SEWFORMER_BASE_URL: "",
  SEWFORMER_API_KEY: "",
  SEWFORMER_TIMEOUT_MS: 120000,
  SEWFORMER_MAX_IMAGE_BYTES: 8 * 1024 * 1024,
  MAX_BRIEF_BYTES: 8192,
  WARMUP: true,
  RATE_LIMIT_MAX: 20,
  RATE_LIMIT_WINDOW_MS: 60000,
  SHUTDOWN_GRACE_MS: 10000,
  LOG_LEVEL: "info",
};

export class ConfigError extends Error {
  constructor(problems) {
    super(`invalid configuration:\n  - ${problems.join("\n  - ")}`);
    this.name = "ConfigError";
    this.code = "config";
    this.problems = problems;
  }
}

const LOG_LEVELS = ["debug", "info", "warn", "error"];

const isBlank = (value) => value === undefined || value === null || String(value).trim() === "";

function int(problems, env, name, { min, max, fallback }) {
  const raw = env[name];
  if (isBlank(raw)) return fallback;
  const value = Number(String(raw).trim());
  if (!Number.isInteger(value)) {
    problems.push(`${name}="${raw}" is not an integer`);
    return fallback;
  }
  if (value < min || value > max) {
    problems.push(`${name}=${value} is outside ${min}..${max}`);
    return fallback;
  }
  return value;
}

function bool(problems, env, name, fallback) {
  const raw = env[name];
  if (isBlank(raw)) return fallback;
  const text = String(raw).trim().toLowerCase();
  if (["1", "true", "yes", "on"].includes(text)) return true;
  if (["0", "false", "no", "off"].includes(text)) return false;
  problems.push(`${name}="${raw}" is not a boolean (0/1, true/false)`);
  return fallback;
}

function url(problems, env, name, fallback) {
  const raw = isBlank(env[name]) ? fallback : String(env[name]).trim();
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      problems.push(`${name}="${raw}" must be an http(s) URL`);
      return fallback;
    }
    return parsed.toString().replace(/\/$/, "");
  } catch {
    problems.push(`${name}="${raw}" must be an http(s) URL`);
    return fallback;
  }
}

/** The reconstruction adapter is optional; an absent URL means “not configured”, not a bad URL. */
function optionalUrl(problems, env, name) {
  if (isBlank(env[name])) return null;
  return url(problems, env, name, null) || null;
}

/**
 * `"*"` (any origin), `""` (same-origin only — no CORS headers), or a comma-separated list of
 * origins. A list entry that is not an origin is a startup error: a half-parsed allow-list is
 * how a service ends up allowing more than it meant to.
 */
function origins(problems, env, { production }) {
  const raw = env.ALLOWED_ORIGINS;
  // absent means "pick the default for this environment"; an empty string is an instruction:
  // same-origin only, emit no CORS headers at all
  if (raw === undefined || raw === null) return production ? [] : ["*"];
  const text = String(raw).trim();
  if (text === "*") {
    if (production) {
      problems.push(
        'ALLOWED_ORIGINS="*" is refused in production — list the origins, or leave it empty for same-origin only',
      );
      return [];
    }
    return ["*"];
  }
  const list = text
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);
  for (const entry of list) {
    try {
      const parsed = new URL(entry);
      if (parsed.origin !== entry.replace(/\/$/, "")) throw new Error("not an origin");
    } catch {
      problems.push(`ALLOWED_ORIGINS entry "${entry}" is not an origin (scheme://host[:port])`);
    }
  }
  return list;
}

/**
 * @param {Record<string, string|undefined>} [env]
 * @returns {Readonly<object>} the validated configuration
 * @throws {ConfigError} when any value is out of range or malformed
 */
export function loadConfig(env = process.env) {
  const problems = [];
  const nodeEnv = env.NODE_ENV || "development";
  const production = nodeEnv === "production";

  const port = int(problems, env, "PORT", { min: 1, max: 65535, fallback: DEFAULTS.PORT });
  const timeoutMs = int(problems, env, "LLM_TIMEOUT_MS", { min: 250, max: 600000, fallback: DEFAULTS.LLM_TIMEOUT_MS });
  const sewformerTimeoutMs = int(problems, env, "SEWFORMER_TIMEOUT_MS", {
    min: 1000,
    max: 120000,
    fallback: DEFAULTS.SEWFORMER_TIMEOUT_MS,
  });
  const sewformerMaxImageBytes = int(problems, env, "SEWFORMER_MAX_IMAGE_BYTES", {
    min: 1024,
    max: 16 * 1024 * 1024,
    fallback: DEFAULTS.SEWFORMER_MAX_IMAGE_BYTES,
  });
  const maxBriefBytes = int(problems, env, "MAX_BRIEF_BYTES", {
    min: 512,
    max: 1024 * 1024,
    fallback: DEFAULTS.MAX_BRIEF_BYTES,
  });
  const rateMax = int(problems, env, "RATE_LIMIT_MAX", { min: 1, max: 100000, fallback: DEFAULTS.RATE_LIMIT_MAX });
  const rateWindowMs = int(problems, env, "RATE_LIMIT_WINDOW_MS", {
    min: 1000,
    max: 3600000,
    fallback: DEFAULTS.RATE_LIMIT_WINDOW_MS,
  });
  const shutdownGraceMs = int(problems, env, "SHUTDOWN_GRACE_MS", {
    min: 100,
    max: 60000,
    fallback: DEFAULTS.SHUTDOWN_GRACE_MS,
  });

  const model = String(env.LLM_MODEL ?? DEFAULTS.LLM_MODEL).trim();
  if (!model || model.length > 200) problems.push("LLM_MODEL must be 1..200 characters");

  const logLevelRaw = String(env.LOG_LEVEL ?? DEFAULTS.LOG_LEVEL).trim().toLowerCase();
  if (!LOG_LEVELS.includes(logLevelRaw)) problems.push(`LOG_LEVEL="${logLevelRaw}" is not one of ${LOG_LEVELS.join("|")}`);

  const logFormatRaw = String(env.LOG_FORMAT ?? (production ? "json" : "pretty")).trim().toLowerCase();
  if (!["json", "pretty"].includes(logFormatRaw)) problems.push(`LOG_FORMAT="${logFormatRaw}" is not json|pretty`);

  const config = {
    service: "loomspire-planner",
    nodeEnv,
    production,
    host: String(env.HOST ?? DEFAULTS.HOST).trim(),
    port,
    upstream: url(problems, env, "LLM_BASE_URL", DEFAULTS.LLM_BASE_URL),
    model,
    // never logged, never serialised — see log.mjs
    apiKey: String(env.LLM_API_KEY ?? DEFAULTS.LLM_API_KEY).trim(),
    timeoutMs,
    sewformer: {
      upstream: optionalUrl(problems, env, "SEWFORMER_BASE_URL"),
      apiKey: String(env.SEWFORMER_API_KEY ?? DEFAULTS.SEWFORMER_API_KEY).trim(),
      timeoutMs: sewformerTimeoutMs,
      maxImageBytes: sewformerMaxImageBytes,
    },
    maxBriefBytes,
    warmup: bool(problems, env, "WARMUP", DEFAULTS.WARMUP),
    allowedOrigins: origins(problems, env, { production }),
    rateLimit: { max: rateMax, windowMs: rateWindowMs },
    shutdownGraceMs,
    log: { level: logLevelRaw, format: logFormatRaw },
  };

  if (problems.length) throw new ConfigError(problems);
  return Object.freeze(config);
}

/**
 * Every variable this service reads, in the order they are documented. `.env.example` must name
 * all of them (a test enforces it) and nothing may read `process.env` outside this file.
 */
export const CONFIG_KEYS = Object.freeze([
  "NODE_ENV",
  "HOST",
  "PORT",
  "LLM_BASE_URL",
  "LLM_MODEL",
  "LLM_API_KEY",
  "LLM_TIMEOUT_MS",
  "SEWFORMER_BASE_URL",
  "SEWFORMER_API_KEY",
  "SEWFORMER_TIMEOUT_MS",
  "SEWFORMER_MAX_IMAGE_BYTES",
  "MAX_BRIEF_BYTES",
  "WARMUP",
  "RATE_LIMIT_MAX",
  "RATE_LIMIT_WINDOW_MS",
  "SHUTDOWN_GRACE_MS",
  "ALLOWED_ORIGINS",
  "LOG_LEVEL",
  "LOG_FORMAT",
]);

/** The defaults, for documentation and for tests that assert they stay in range. */
export const CONFIG_DEFAULTS = Object.freeze({ ...DEFAULTS, LOG_FORMAT: "pretty (json when NODE_ENV=production)" });
