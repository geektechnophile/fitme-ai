import assert from "node:assert/strict";
import { test } from "node:test";
import { problemBody, titleFor, PROBLEM_BASE, SECURITY_HEADERS } from "../server/problem.mjs";

test("a problem is RFC 9457 shaped, with a stable type per code", () => {
  const body = problemBody({ code: "model_missing", status: 503, detail: "model is not pulled", instance: "/plan", requestId: "req_1" });
  assert.equal(body.type, `${PROBLEM_BASE}/model_missing`);
  assert.equal(body.title, "Model not pulled");
  assert.equal(body.status, 503);
  assert.equal(body.detail, "model is not pulled");
  assert.equal(body.instance, "/plan");
  assert.equal(body.requestId, "req_1");
  assert.equal(body.code, "model_missing");
});

test("the v0.1 fields are still published, so old clients keep working", () => {
  const body = problemBody({ code: "bad_body", status: 400, detail: "the body is not JSON" });
  assert.equal(body.error, "the body is not JSON", "v0.1 read `error`");
  assert.equal(body.code, "bad_body", "v0.1 read `code`");
});

test("detail falls back to the title, and no stack ever appears", () => {
  const body = problemBody({ code: "internal", status: 500 });
  assert.equal(body.detail, "Internal error");
  assert.equal(body.stack, undefined);
  assert.equal(JSON.stringify(body).includes("at "), false);
});

test("there is a title for every code the server can emit", () => {
  for (const code of [
    "not_found",
    "method_not_allowed",
    "unsupported_media_type",
    "bad_body",
    "no_brief",
    "too_large",
    "rate",
    "model_missing",
    "not_json",
    "upstream",
    "upstream_json",
    "timeout",
    "not_ready",
    "internal",
  ]) {
    assert.notEqual(titleFor(code), "Request failed", `${code} has no title`);
  }
});

test("every response header set forbids sniffing and caching", () => {
  assert.equal(SECURITY_HEADERS["X-Content-Type-Options"], "nosniff");
  assert.equal(SECURITY_HEADERS["Cache-Control"], "no-store");
  assert.equal(SECURITY_HEADERS["Referrer-Policy"], "no-referrer");
  assert.ok(Object.isFrozen(SECURITY_HEADERS));
});
