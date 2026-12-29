import assert from "node:assert/strict";
import { test } from "node:test";
import { createLogger, nullLogger, redact, REDACTED } from "../server/log.mjs";

const collector = (opts = {}) => {
  const lines = [];
  const logger = createLogger({ service: "test", version: "9.9.9", format: "json", write: (line) => lines.push(line), ...opts });
  return { logger, lines };
};

test("a JSON line carries ts, level, service, version and msg", () => {
  const { logger, lines } = collector({ now: () => Date.UTC(2026, 0, 4, 10, 22, 31) });
  logger.info("plan served", { ms: 812 });
  assert.equal(lines.length, 1);
  const record = JSON.parse(lines[0]);
  assert.equal(record.ts, "2026-01-04T10:22:31.000Z");
  assert.equal(record.level, "info");
  assert.equal(record.service, "test");
  assert.equal(record.version, "9.9.9");
  assert.equal(record.msg, "plan served");
  assert.equal(record.ms, 812);
});

test("the level filter is real", () => {
  const { logger, lines } = collector({ level: "warn" });
  logger.debug("no");
  logger.info("no");
  logger.warn("yes");
  logger.error("yes");
  assert.equal(lines.length, 2);
  assert.deepEqual(
    lines.map((l) => JSON.parse(l).level),
    ["warn", "error"],
  );
});

test("child loggers carry bindings — the correlation id travels", () => {
  const { logger, lines } = collector();
  const child = logger.child({ requestId: "req_abc" });
  child.info("plan served");
  const record = JSON.parse(lines[0]);
  assert.equal(record.requestId, "req_abc");
});

test("secrets are redacted by key, at any depth", () => {
  const { logger, lines } = collector();
  logger.info("upstream", {
    apiKey: "sk-live-abcdefghijkl",
    nested: { authorization: "Bearer abcdefghijkl", ok: 1 },
    list: [{ password: "hunter2" }],
    safe: "keep me",
  });
  const raw = lines[0];
  assert.ok(!raw.includes("sk-live-abcdefghijkl"));
  assert.ok(!raw.includes("hunter2"));
  const record = JSON.parse(raw);
  assert.equal(record.apiKey, REDACTED);
  assert.equal(record.nested.authorization, REDACTED);
  assert.equal(record.list[0].password, REDACTED);
  assert.equal(record.safe, "keep me");
});

test("secret-shaped values are redacted even under innocent keys", () => {
  assert.match(redact("authorization: Bearer abcdefghijklmnop"), new RegExp(REDACTED));
  assert.match(redact("key is sk-abcdefghijklmnop"), new RegExp(REDACTED));
  assert.match(redact("sb_secret_abcdefghijkl"), new RegExp(REDACTED));
  assert.equal(redact("plain text"), "plain text");
});

test("errors are flattened to name/message/code, without a stack", () => {
  const error = Object.assign(new Error("upstream 502"), { code: "upstream" });
  const flat = redact(error);
  assert.deepEqual(flat, { name: "Error", message: "upstream 502", code: "upstream" });
  assert.equal(flat.stack, undefined);
});

test("a pathological payload cannot explode the log", () => {
  const deep = { a: { b: { c: { d: { e: { f: { g: { h: 1 } } } } } } } };
  assert.match(JSON.stringify(redact(deep)), /\[depth\]/);
  const wide = { list: Array.from({ length: 500 }, (_, i) => i) };
  assert.equal(redact(wide).list.length, 50);
});

test("pretty format is one readable line", () => {
  const lines = [];
  const logger = createLogger({ service: "loomspire-planner", format: "pretty", write: (line) => lines.push(line) });
  logger.info("warm-up done in 47ms");
  assert.match(lines[0], /^.+Z {2}info {2}\[loomspire-planner\] warm-up done in 47ms$/);
});

test("the null logger writes nothing and still chains", () => {
  const logger = nullLogger();
  logger.info("x");
  logger.child({ a: 1 }).error("y");
  assert.ok(true);
});
