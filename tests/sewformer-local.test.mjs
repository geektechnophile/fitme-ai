import assert from "node:assert/strict";
import fs from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { createLocalSewformerAdapter, loadLocalSewformerConfig } from "../server/sewformer-local.mjs";
import { SewformerError } from "../server/sewformer.mjs";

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

function config(overrides = {}) {
  return {
    python: "unused-in-tests",
    inferencePath: "/unused/inference.py",
    configPath: "/unused/test.yaml",
    timeoutMs: 1000,
    maxImageBytes: 1024 * 1024,
    model: "fake-local",
    apiKey: "",
    ...overrides,
  };
}

async function boot(runInference, overrides = {}) {
  const adapter = createLocalSewformerAdapter({ config: config(overrides), runInference, logger: null });
  const server = http.createServer(adapter.handler);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return {
    base: `http://127.0.0.1:${server.address().port}`,
    async close() { await new Promise((resolve) => server.close(resolve)); },
  };
}

const post = (base, body = { image: PNG, options: { input: "rgb" } }, headers = {}) => fetch(`${base}/reconstruct`, {
  method: "POST",
  headers: { "Content-Type": "application/json", ...headers },
  body: typeof body === "string" ? body : JSON.stringify(body),
});

async function fakeCliRoot(t) {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "sewformer-local-test-"));
  t.after(async () => { await fs.rm(root, { recursive: true, force: true }); });
  const inferencePath = path.join(root, "inference.mjs");
  const configPath = path.join(root, "test.yaml");
  await fs.writeFile(configPath, "fake: true\n");
  await fs.writeFile(inferencePath, `
    import fs from "node:fs";
    import path from "node:path";
    const output = process.argv[process.argv.indexOf("-o") + 1];
    fs.mkdirSync(output, { recursive: true });
    fs.writeFileSync(path.join(output, "_predicted_single_specification.json"), ${JSON.stringify(JSON.stringify(SPEC))});
  `);
  return { root, inferencePath, configPath };
}

test("local configuration requires an upstream repository and validates bounds", () => {
  const loaded = loadLocalSewformerConfig({
    SEWFORMER_LOCAL_REPO: path.resolve("upstream"),
    SEWFORMER_LOCAL_PORT: "9090",
    SEWFORMER_LOCAL_PYTHON: "python",
  });
  assert.equal(loaded.port, 9090);
  assert.equal(loaded.inferencePath, path.join(path.resolve("upstream"), "Sewformer", "inference.py"));
  assert.equal(loaded.configPath, path.join(path.resolve("upstream"), "Sewformer", "configs", "test.yaml"));
  assert.throws(() => loadLocalSewformerConfig({}), /SEWFORMER_LOCAL_REPO/);
  assert.throws(() => loadLocalSewformerConfig({ SEWFORMER_LOCAL_REPO: "x", SEWFORMER_LOCAL_PORT: "0" }), /SEWFORMER_LOCAL_PORT/);
  assert.throws(() => loadLocalSewformerConfig({ SEWFORMER_LOCAL_REPO: "x", SEWFORMER_LOCAL_TIMEOUT_MS: "120001" }), /SEWFORMER_LOCAL_TIMEOUT_MS/);
});

test("the local adapter runs a CLI and returns its validated prediction spec", async (t) => {
  const files = await fakeCliRoot(t);
  const world = await boot(undefined, {
    python: process.execPath,
    inferencePath: files.inferencePath,
    configPath: files.configPath,
  });
  try {
    const response = await post(world.base);
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.source, "sewformer-local-cli");
    assert.equal(body.model, "fake-local");
    assert.deepEqual(body.spec, SPEC);
    const health = await (await fetch(`${world.base}/health`)).json();
    assert.equal(health.capabilities.mesh, false);
    assert.equal(health.capabilities.editing, "external-services");
  } finally {
    await world.close();
  }
});

test("invalid photos never invoke the local inference runner", async () => {
  let called = false;
  const world = await boot(async () => { called = true; });
  try {
    const response = await post(world.base, { image: "data:image/png;base64,aGVsbG8=", options: {} });
    assert.equal(response.status, 400);
    assert.equal((await response.json()).code, "bad_image");
    assert.equal(called, false);
  } finally {
    await world.close();
  }
});

test("CLI failures are safe problem responses and never expose process output", async () => {
  const world = await boot(async () => {
    throw new SewformerError("sewformer_upstream", 502, "local SewFormer inference failed", "check the local logs");
  });
  try {
    const response = await post(world.base);
    assert.equal(response.status, 502);
    const body = await response.json();
    assert.equal(body.code, "sewformer_upstream");
    assert.doesNotMatch(JSON.stringify(body), /SECRET|inference\.py|unused/);
  } finally {
    await world.close();
  }
});

test("missing or malformed prediction specs are rejected", async () => {
  for (const contents of [null, JSON.stringify({ pattern: { panels: {} } })]) {
    const world = await boot(async ({ outputDir }) => {
      if (contents !== null) await fs.writeFile(path.join(outputDir, "_predicted_single_specification.json"), contents);
    });
    try {
      const response = await post(world.base);
      assert.equal(response.status, 502);
      assert.equal((await response.json()).code, "sewformer_invalid_response");
    } finally {
      await world.close();
    }
  }
});

test("a stalled inference is aborted and reported as a timeout", async () => {
  const world = await boot(({ signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener("abort", () => {
      const error = new Error("aborted");
      error.name = "AbortError";
      reject(error);
    }, { once: true });
  }), { timeoutMs: 20 });
  try {
    const response = await post(world.base);
    assert.equal(response.status, 504);
    assert.equal((await response.json()).code, "timeout");
  } finally {
    await world.close();
  }
});

test("optional bearer authentication protects a non-loopback deployment", async () => {
  const world = await boot(async ({ outputDir }) => {
    await fs.writeFile(path.join(outputDir, "_predicted_single_specification.json"), JSON.stringify(SPEC));
  }, { apiKey: "local-test-token" });
  try {
    const denied = await post(world.base);
    assert.equal(denied.status, 401);
    assert.equal((await denied.json()).code, "unauthorized");
    const allowed = await post(world.base, undefined, { Authorization: "Bearer local-test-token" });
    assert.equal(allowed.status, 200);
  } finally {
    await world.close();
  }
});
