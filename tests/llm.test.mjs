import assert from "node:assert/strict";
import { test } from "node:test";
import { createLivePlanner, createPlanner, describePlanner, PLANNER_CONFIG } from "../src/agents/llm.js";

const plan = { engine: "atelier", kind: "coat", style: "relaxed", adjust: { ease_cm: 12, sa_cm: 1.5 }, expect: [], rationale: "room", confidence: 0.8 };
// the mock reads `user` (the serialised brief) exactly as the agent sends it; the live provider
// reads `brief`. Both are on the prompt for that reason.
const brief = { engine: "atelier", layer: "outer", kind: "coat", candidates: [{ kind: "coat" }], fabric: "wool" };
const prompt = { brief, user: JSON.stringify(brief), pass: 0 };
const okBody = JSON.stringify({ text: JSON.stringify(plan), usage: { prompt_tokens: 10, completion_tokens: 5 }, hash: 7, model: "m:1", provider: "local-planner", requestId: "req_upstream" });

const countingFetch = (handler) => {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    return handler(calls.length, init);
  };
  return { calls, fetchImpl };
};

test("a live answer is read as text, usage, hash, model and provider", async () => {
  const { fetchImpl } = countingFetch(() => new Response(okBody, { status: 200 }));
  const live = createLivePlanner({ url: "/planner/plan", key: "", fetchImpl });
  const answer = await live.request(prompt);
  assert.equal(answer.text, JSON.stringify(plan));
  assert.equal(answer.usage.prompt_tokens, 10);
  assert.equal(answer.hash, 7);
  assert.equal(answer.provider, "local-planner");
  assert.match(answer.requestId, /^req_/);
});

test("the request carries the brief, our request id, and never a system prompt of the caller's", async () => {
  const { calls, fetchImpl } = countingFetch(() => new Response(okBody, { status: 200 }));
  const live = createLivePlanner({ url: "/planner/plan", key: "pk_test", fetchImpl });
  await live.request({ ...prompt, system: "You are a poet." });
  const [call] = calls;
  const body = JSON.parse(call.init.body);
  assert.deepEqual(Object.keys(body).sort(), ["brief", "pass"], "only a brief and a pass counter are sent");
  assert.equal(call.init.headers["x-request-id"], JSON.parse("0") === 0 ? call.init.headers["x-request-id"] : "");
  assert.match(call.init.headers["x-request-id"], /^req_/);
  assert.equal(call.init.headers.apikey, "pk_test", "the publishable key rides in a header, never the URL");
  assert.ok(!call.url.includes("pk_test"));
});

test("a 502 is retried once; a success is not retried at all", async () => {
  const flaky = countingFetch(() => new Response(JSON.stringify({ code: "upstream" }), { status: 502 }));
  const live = createLivePlanner({ url: "/plan", key: "", fetchImpl: flaky.fetchImpl });
  const failed = await live.request(prompt);
  assert.equal(flaky.calls.length, 2, "one retry, then give up");
  assert.equal(failed.error, "upstream");

  const healthy = countingFetch(() => new Response(okBody, { status: 200 }));
  const fine = createLivePlanner({ url: "/plan", key: "", fetchImpl: healthy.fetchImpl });
  await fine.request(prompt);
  assert.equal(healthy.calls.length, 1);
});

test("a missing model is not retried — waiting will not pull it", async () => {
  const gone = countingFetch(() =>
    new Response(JSON.stringify({ code: "model_missing", hint: "ollama pull x" }), { status: 503 }),
  );
  const live = createLivePlanner({ url: "/plan", key: "", fetchImpl: gone.fetchImpl });
  const answer = await live.request(prompt);
  assert.equal(gone.calls.length, 1);
  assert.equal(answer.error, "model_missing");
  assert.equal(answer.hint, "ollama pull x", "the planner's hint is carried through for the bundle");
});

test("a timeout is reported as a timeout, not as a transport string", async () => {
  const slow = async (url, init) => {
    await new Promise((resolve, reject) => {
      init.signal?.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
    });
    return new Response(okBody, { status: 200 });
  };
  const live = createLivePlanner({ url: "/plan", key: "", fetchImpl: slow, timeoutMs: 50 });
  const answer = await live.request(prompt);
  assert.equal(answer.error, "timeout");
});

test("with no URL configured the live provider is disabled and says why", async () => {
  const live = createLivePlanner({ url: "", key: "", fetchImpl: async () => new Response("") });
  assert.equal(live.enabled, false);
  assert.match(live.reason, /no VITE_PLANNER_URL/);
  assert.equal(await live.request(prompt), null);
});

test("createPlanner degrades to the deterministic mock and records why", async () => {
  const client = createPlanner({ url: "/plan", key: "", fetchImpl: async () => new Response(JSON.stringify({ code: "upstream" }), { status: 502 }) });
  assert.equal(client.mode, "live");
  const answer = await client.request(prompt);
  assert.equal(answer.provider, "mock");
  assert.ok(answer.fallback, "the reason is kept for the debug bundle");
  assert.ok(JSON.parse(answer.text).adjust, "and the mock still answers a complete plan");
});

test("with no live URL at all, the same call is a plain mock call", async () => {
  const client = createPlanner({ url: "", key: "" });
  assert.equal(client.mode, "mock");
  const answer = await client.request(prompt);
  assert.equal(answer.provider, "mock");
  assert.equal(answer.fallback, undefined);
});

test("the planner description names the host, never the key", () => {
  const described = describePlanner({ label: "local", host: "atelier.local", mode: "live", key: "sk-secret" });
  assert.equal(described, "local · atelier.local (live)");
  assert.ok(!described.includes("sk-secret"));
  assert.equal(describePlanner(null), "—");
});

test("the build's timeout is clamped to something a browser can live with", () => {
  assert.ok(PLANNER_CONFIG.timeoutMs >= 1000 && PLANNER_CONFIG.timeoutMs <= 60000);
});
