import assert from "node:assert/strict";
import http from "node:http";
import { test } from "node:test";
import { createPlannerApp } from "../server/app.mjs";
import { loadConfig } from "../server/config.mjs";
import { nullLogger } from "../server/log.mjs";
import { createSewformerReconstructor } from "../server/sewformer.mjs";

// A valid 1×1 PNG signature is enough for the adapter's content/type check; no image decoder is
// needed by the server, and the upstream fake does not inspect the pixels.
const PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";

const rectangle = (name) => ({
  vertices: [[0, 0], [10, 0], [10, 10], [0, 10]],
  edges: [{ endpoints: [0, 1] }, { endpoints: [1, 2] }, { endpoints: [2, 3] }, { endpoints: [3, 0] }],
  translation: [0, 0, 0],
  rotation: [0, 0, 0],
  name,
});
const SPEC = {
  pattern: {
    panels: { front: rectangle("front"), back: rectangle("back") },
    stitches: [[{ panel: "front", edge: 1 }, { panel: "back", edge: 3 }]],
  },
};

async function boot({ configured = true, fetchImpl, env = {} } = {}) {
  const config = loadConfig({
    NODE_ENV: "test",
    SEWFORMER_BASE_URL: configured ? "http://sewformer.test" : "",
    SEWFORMER_API_KEY: "adapter-token",
    SEWFORMER_TIMEOUT_MS: "1000",
    ...env,
  });
  const app = createPlannerApp({
    config,
    logger: nullLogger(),
    fetchImpl: fetchImpl || (async () => new Response("not used", { status: 500 })),
  });
  const server = http.createServer(app.handler);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  return {
    base,
    app,
    async close() {
      await new Promise((resolve) => server.close(resolve));
    },
  };
}

const reconstruct = (base, body) => fetch(`${base}/sewformer/reconstruct`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: typeof body === "string" ? body : JSON.stringify(body),
});

test("SewFormer configuration is optional and validated at startup", () => {
  assert.equal(loadConfig({}).sewformer.upstream, null);
  assert.equal(loadConfig({}).sewformer.timeoutMs, 120000);
  assert.equal(loadConfig({ SEWFORMER_BASE_URL: "http://127.0.0.1:8090/" }).sewformer.upstream, "http://127.0.0.1:8090");
  assert.throws(() => loadConfig({ SEWFORMER_BASE_URL: "ftp://sewformer.test" }), /SEWFORMER_BASE_URL/);
  assert.throws(() => loadConfig({ SEWFORMER_TIMEOUT_MS: "1" }), /SEWFORMER_TIMEOUT_MS/);
  assert.throws(() => loadConfig({ SEWFORMER_MAX_IMAGE_BYTES: "1" }), /SEWFORMER_MAX_IMAGE_BYTES/);
});

test("the status route reports an unconfigured adapter without calling an upstream", async () => {
  const world = await boot({ configured: false });
  try {
    const status = await (await fetch(`${world.base}/sewformer/status`)).json();
    assert.equal(status.configured, false);
    assert.equal(status.capabilities.mesh, false);
    const response = await reconstruct(world.base, { image: PNG, options: {} });
    assert.equal(response.status, 503);
    assert.equal((await response.json()).code, "sewformer_not_configured");
  } finally {
    await world.close();
  }
});

test("a configured reconstruction forwards the photo, options and bearer token", async () => {
  let sent;
  const world = await boot({
    fetchImpl: async (url, init) => {
      sent = { url: String(url), init };
      return new Response(JSON.stringify({ spec: SPEC, model: "sf-test" }), { status: 200 });
    },
  });
  try {
    const response = await reconstruct(world.base, { image: PNG, options: { input: "rgb" } });
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.source, "sewformer-upstream");
    assert.equal(body.model, "sf-test");
    assert.deepEqual(body.spec, SPEC);
    assert.equal(sent.url, "http://sewformer.test/reconstruct");
    assert.equal(sent.init.headers.Authorization, "Bearer adapter-token");
    assert.deepEqual(JSON.parse(sent.init.body).options, { input: "rgb" });
    assert.equal(JSON.parse(sent.init.body).image, PNG);
  } finally {
    await world.close();
  }
});

test("invalid image content is refused before the upstream is called", async () => {
  let called = false;
  const world = await boot({ fetchImpl: async () => { called = true; return new Response("{}", { status: 200 }); } });
  try {
    const response = await reconstruct(world.base, { image: "data:image/png;base64,aGVsbG8=", options: {} });
    assert.equal(response.status, 400);
    assert.equal((await response.json()).code, "bad_image");
    assert.equal(called, false);
  } finally {
    await world.close();
  }
});

test("the reconstruction request body has its own bounded image limit", async () => {
  const world = await boot({ env: { SEWFORMER_MAX_IMAGE_BYTES: "1024" } });
  try {
    const response = await reconstruct(world.base, { image: `data:image/png;base64,${"A".repeat(70000)}`, options: {} });
    assert.equal(response.status, 413);
    assert.equal((await response.json()).code, "image_too_large");
  } finally {
    await world.close();
  }
});

test("upstream failures return safe problem details and never leak the upstream body", async () => {
  const world = await boot({
    fetchImpl: async () => new Response(JSON.stringify({ error: "SECRET-UPSTREAM-BODY" }), { status: 500 }),
  });
  try {
    const response = await reconstruct(world.base, { image: PNG, options: {} });
    assert.equal(response.status, 502);
    const body = await response.json();
    assert.equal(body.code, "sewformer_upstream");
    assert.doesNotMatch(JSON.stringify(body), /SECRET-UPSTREAM-BODY|sewformer\.test/);
  } finally {
    await world.close();
  }
});

test("non-JSON and malformed upstream specs are rejected as invalid responses", async () => {
  for (const reply of ["not json", JSON.stringify({ spec: { pattern: { panels: {} } } })]) {
    const world = await boot({ fetchImpl: async () => new Response(reply, { status: 200 }) });
    try {
      const response = await reconstruct(world.base, { image: PNG, options: {} });
      assert.equal(response.status, 502);
      assert.equal((await response.json()).code, "sewformer_invalid_response");
    } finally {
      await world.close();
    }
  }
});

test("the adapter aborts a slow upstream call with a timeout problem", async () => {
  const adapter = createSewformerReconstructor({
    config: { sewformer: { upstream: "http://sewformer.test", timeoutMs: 10, maxImageBytes: 1024 * 1024 } },
    fetchImpl: (_url, init) => new Promise((_resolve, reject) => {
      init.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    }),
  });
  await assert.rejects(adapter.reconstruct(PNG), (error) => error.code === "timeout" && error.status === 504);
});
