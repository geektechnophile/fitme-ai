import assert from "node:assert/strict";
import { test } from "node:test";
import { ConfigError, CONFIG_DEFAULTS, loadConfig } from "../server/config.mjs";

const env = (overrides = {}) => ({ NODE_ENV: "development", ...overrides });

test("defaults are complete and in range", () => {
  const config = loadConfig(env());
  assert.equal(config.port, 8787);
  assert.equal(config.host, "0.0.0.0");
  assert.equal(config.model, "qwen2.5:1.5b-instruct");
  assert.equal(config.upstream, "http://ollama:11434/v1");
  assert.equal(config.timeoutMs, 45000);
  assert.equal(config.maxBriefBytes, 8192);
  assert.equal(config.rateLimit.max, 20);
  assert.equal(config.rateLimit.windowMs, 60000);
  assert.equal(config.log.format, "pretty", "a dev run is human-readable");
  assert.deepEqual(config.allowedOrigins, ["*"], "dev may allow any origin");
  assert.ok(Object.isFrozen(config));
});

test("every documented default survives loadConfig unchanged", () => {
  const config = loadConfig(env());
  assert.equal(config.port, CONFIG_DEFAULTS.PORT);
  assert.equal(config.timeoutMs, CONFIG_DEFAULTS.LLM_TIMEOUT_MS);
  assert.equal(config.maxBriefBytes, CONFIG_DEFAULTS.MAX_BRIEF_BYTES);
  assert.equal(config.rateLimit.max, CONFIG_DEFAULTS.RATE_LIMIT_MAX);
});

test("production defaults to JSON logs and no wildcard CORS", () => {
  const config = loadConfig({ NODE_ENV: "production" });
  assert.equal(config.log.format, "json");
  assert.deepEqual(config.allowedOrigins, [], "empty means same-origin only: no CORS headers at all");
  assert.equal(config.production, true);
});

test('production refuses ALLOWED_ORIGINS="*"', () => {
  assert.throws(
    () => loadConfig({ NODE_ENV: "production", ALLOWED_ORIGINS: "*" }),
    (error) => {
      assert.ok(error instanceof ConfigError);
      assert.match(error.message, /ALLOWED_ORIGINS/);
      assert.match(error.message, /refused in production/);
      return true;
    },
  );
});

test("a bad number is a startup error naming the variable", () => {
  assert.throws(
    () => loadConfig(env({ PORT: "eighty" })),
    (error) => error instanceof ConfigError && /PORT="eighty" is not an integer/.test(error.message),
  );
  assert.throws(() => loadConfig(env({ PORT: "70000" })), /PORT=70000 is outside 1\.\.65535/);
  assert.throws(() => loadConfig(env({ LLM_TIMEOUT_MS: "45s" })), /LLM_TIMEOUT_MS/);
  assert.throws(() => loadConfig(env({ MAX_BRIEF_BYTES: "1" })), /MAX_BRIEF_BYTES=1 is outside/);
  assert.throws(() => loadConfig(env({ RATE_LIMIT_MAX: "0" })), /RATE_LIMIT_MAX=0 is outside/);
});

test("every problem is reported at once, not one per restart", () => {
  try {
    loadConfig(env({ PORT: "x", LLM_TIMEOUT_MS: "y", LOG_LEVEL: "loud" }));
    assert.fail("should have thrown");
  } catch (error) {
    assert.ok(error instanceof ConfigError);
    assert.equal(error.problems.length, 3, error.message);
    assert.equal(error.code, "config");
  }
});

test("the upstream URL must be http(s) and keeps no trailing slash", () => {
  assert.equal(loadConfig(env({ LLM_BASE_URL: "http://127.0.0.1:11434/v1/" })).upstream, "http://127.0.0.1:11434/v1");
  // "ollama:11434" parses as a URL with an `ollama:` scheme — still a startup error, and the
  // message says what to fix rather than which parser noticed
  assert.throws(() => loadConfig(env({ LLM_BASE_URL: "ollama:11434" })), /must be an http\(s\) URL/);
  assert.throws(() => loadConfig(env({ LLM_BASE_URL: "ftp://ollama/v1" })), /must be an http\(s\) URL/);
});

test("ALLOWED_ORIGINS is a list of origins, or nothing", () => {
  const config = loadConfig(env({ ALLOWED_ORIGINS: "https://a.example, http://localhost:8080" }));
  assert.deepEqual(config.allowedOrigins, ["https://a.example", "http://localhost:8080"]);
  // a path is not an origin: an allow-list entry that silently means "anything under this host"
  // is how a service ends up allowing more than it meant to
  assert.throws(() => loadConfig(env({ ALLOWED_ORIGINS: "https://a.example/app" })), /is not an origin/);
  assert.deepEqual(loadConfig(env({ ALLOWED_ORIGINS: "" })).allowedOrigins, []);
});

test("booleans accept the forms people actually write, and reject the rest", () => {
  assert.equal(loadConfig(env({ WARMUP: "0" })).warmup, false);
  assert.equal(loadConfig(env({ WARMUP: "false" })).warmup, false);
  assert.equal(loadConfig(env({ WARMUP: "1" })).warmup, true);
  assert.throws(() => loadConfig(env({ WARMUP: "maybe" })), /WARMUP="maybe" is not a boolean/);
});

test("log level and format are closed sets", () => {
  assert.throws(() => loadConfig(env({ LOG_LEVEL: "verbose" })), /LOG_LEVEL/);
  assert.throws(() => loadConfig(env({ LOG_FORMAT: "xml" })), /LOG_FORMAT/);
  assert.equal(loadConfig(env({ LOG_FORMAT: "json" })).log.format, "json");
});

test("the API key is carried but never required", () => {
  assert.equal(loadConfig(env()).apiKey, "");
  assert.equal(loadConfig(env({ LLM_API_KEY: "sk-test-123" })).apiKey, "sk-test-123");
});
