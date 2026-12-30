import assert from "node:assert/strict";
import { test } from "node:test";
import {
  createDebugBuffer,
  MAX_DEBUG_ENTRIES,
  MAX_DEBUG_OUTPUT_CHARS,
  sanitizeDebugEntries,
  sanitizeDebugText,
} from "../server/diagnostics.mjs";

test("debug text keeps the error but removes photos, credentials, URLs and local paths", () => {
  const photo = `data:image/png;base64,${"A".repeat(120)}`;
  const input = [
    "Traceback at /home/operator/project/inference.py:42",
    "GET https://user:password@example.test/reconstruct",
    "apiKey=not-for-the-browser",
    "authorization: Bearer abcdefghijklmnop",
    photo,
    "C:\\Users\\operator\\model.pth",
  ].join(" | ");
  const clean = sanitizeDebugText(input);
  assert.match(clean, /Traceback/);
  assert.doesNotMatch(clean, /operator|example\.test|not-for-the-browser|abcdefghijklmnop|data:image|A{40}|Users/);
  assert.match(clean, /\[URL redacted\]/);
  assert.match(clean, /\[path redacted\]/);
  assert.match(clean, /\[image data redacted\]/);
  const assignments = sanitizeDebugText("password: value with spaces\nauthorization: Bearer short-secret\n-----BEGIN PRIVATE KEY-----\\nabc123\\n-----END PRIVATE KEY-----");
  assert.doesNotMatch(assignments, /value with spaces|short-secret|abc123|PRIVATE KEY/);
});

test("a journal is request-scoped and evicts old requests and entries", () => {
  const journal = createDebugBuffer({ maxRequests: 2, now: () => 1_700_000_000_000 });
  for (const id of ["req_first_1234", "req_second_1234", "req_third_1234"]) {
    journal.record(id, { source: "planner", message: `event for ${id}` });
  }
  assert.equal(journal.get("req_first_1234").found, false);
  assert.equal(journal.get("req_second_1234").found, true);
  assert.equal(journal.get("req_third_1234").found, true);

  const id = "req_busy_12345";
  for (let index = 0; index < MAX_DEBUG_ENTRIES + 5; index += 1) {
    journal.record(id, { source: "cli", message: `line ${index}`, stderr: "x ".repeat(MAX_DEBUG_OUTPUT_CHARS) });
  }
  const result = journal.get(id);
  assert.equal(result.entries.length, MAX_DEBUG_ENTRIES);
  assert.equal(result.truncated, true);
  assert.match(result.entries.at(-1).message, new RegExp(String(MAX_DEBUG_ENTRIES + 4)));
  assert.equal(result.entries.at(-1).stderr.length, MAX_DEBUG_OUTPUT_CHARS);
});

test("remote entries are sanitized again and capped before the planner combines them", () => {
  const result = sanitizeDebugEntries(Array.from({ length: MAX_DEBUG_ENTRIES + 3 }, (_, index) => ({
    ts: "2026-01-01T00:00:00.000Z",
    level: "error",
    source: "cli",
    message: `failure ${index} https://example.test/private`,
    detail: { token: "do-not-return-this", photo: { data: "nested-photo" }, url: "https://example.test/private" },
    stdout: "A".repeat(MAX_DEBUG_OUTPUT_CHARS + 50),
  })), { sourcePrefix: "adapter" });
  assert.equal(result.entries.length, MAX_DEBUG_ENTRIES);
  assert.equal(result.truncated, true);
  assert.equal(result.entries[0].source, "adapter:cli");
  assert.doesNotMatch(JSON.stringify(result), /example\.test|do-not-return-this|nested-photo|A{40}/);
});
