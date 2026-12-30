/**
 * Optional host-side adapter around the official SewFormer CLI.
 *
 * This is not a model implementation. The operator supplies a cloned upstream repository and a
 * Python environment containing its checkpoint and dependencies. Each request gets an isolated
 * input/output directory; the CLI is invoked without a shell and its prediction spec is validated
 * with the same validator used by the planner adapter.
 *
 * The browser never talks to this service directly. It talks to the planner's existing
 * /planner/sewformer/reconstruct route, which forwards to this service through SEWFORMER_BASE_URL.
 */

import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { inspectImage, SewformerError, validateSpec } from "./sewformer.mjs";
import { sendJson, sendProblem } from "./problem.mjs";

const DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const MAX_SPEC_BYTES = 4 * 1024 * 1024;
const MAX_REQUEST_OVERHEAD = 64 * 1024;
const MAX_LOG_CHARS = 8_000;
const MAX_OUTPUT_ENTRIES = 5_000;
const MAX_OUTPUT_DEPTH = 12;
const IMAGE_EXTENSIONS = { "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp" };

const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const requestId = () => `req_${randomBytes(6).toString("hex")}`;
const invalidOutput = (detail = "local SewFormer inference did not produce a usable pattern specification") =>
  new SewformerError("sewformer_invalid_response", 502, detail, "check the local SewFormer CLI output and configuration");
const timeoutError = () => new SewformerError(
  "timeout",
  504,
  "local SewFormer inference did not answer in time",
  "check the model, input, and SEWFORMER_LOCAL_TIMEOUT_MS",
);

/**
 * Parse the separate local adapter's environment. The planner has its own schema; these variables
 * deliberately belong to this host-only process and are documented in docs/sewformer.md.
 */
export function loadLocalSewformerConfig(env = {}) {
  const problems = [];
  const text = (key, fallback = "") => String(env[key] ?? fallback).trim();
  const integer = (key, fallback, min, max) => {
    const raw = text(key, String(fallback));
    const value = Number(raw);
    if (!Number.isInteger(value) || value < min || value > max) {
      problems.push(`${key}="${raw}" must be an integer from ${min} to ${max}`);
      return fallback;
    }
    return value;
  };

  const repo = text("SEWFORMER_LOCAL_REPO");
  if (!repo) problems.push("SEWFORMER_LOCAL_REPO is required; set it to the cloned upstream repository");
  const host = text("SEWFORMER_LOCAL_HOST", "127.0.0.1") || "127.0.0.1";
  const port = integer("SEWFORMER_LOCAL_PORT", 8090, 1, 65535);
  const timeoutMs = integer("SEWFORMER_LOCAL_TIMEOUT_MS", 120000, 1000, 120000);
  const maxImageBytes = integer("SEWFORMER_LOCAL_MAX_IMAGE_BYTES", DEFAULT_MAX_IMAGE_BYTES, 1024, 16 * 1024 * 1024);
  const python = text("SEWFORMER_LOCAL_PYTHON", "python3") || "python3";
  const configName = text("SEWFORMER_LOCAL_CONFIG", "configs/test.yaml") || "configs/test.yaml";
  const model = text("SEWFORMER_LOCAL_MODEL", "local-sewformer-cli").slice(0, 200) || "local-sewformer-cli";
  if (problems.length) throw new Error(`invalid local SewFormer configuration:\n  - ${problems.join("\n  - ")}`);

  const resolvedRepo = path.resolve(repo);
  const upstreamDir = path.join(resolvedRepo, "Sewformer");
  return Object.freeze({
    repo: resolvedRepo,
    upstreamDir,
    inferencePath: path.join(upstreamDir, "inference.py"),
    configPath: path.isAbsolute(configName) ? configName : path.resolve(upstreamDir, configName),
    python,
    host,
    port,
    timeoutMs,
    maxImageBytes,
    apiKey: text("SEWFORMER_LOCAL_API_KEY"),
    model,
  });
}

async function readRequestBody(req, limit) {
  const declared = Number(req.headers["content-length"] || 0);
  if (Number.isFinite(declared) && declared > limit) {
    req.resume();
    throw new SewformerError("image_too_large", 413, `the reconstruction request is larger than ${limit} bytes`, "choose a smaller photo");
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) {
      req.resume();
      throw new SewformerError("image_too_large", 413, `the reconstruction request is larger than ${limit} bytes`, "choose a smaller photo");
    }
    chunks.push(chunk);
  }
  return Buffer.concat(chunks).toString("utf8");
}

async function findPredictionFiles(root) {
  const files = [];
  let visited = 0;
  async function walk(directory, depth) {
    if (depth > MAX_OUTPUT_DEPTH || visited > MAX_OUTPUT_ENTRIES) return;
    const entries = await fs.readdir(directory, { withFileTypes: true });
    for (const entry of entries) {
      visited += 1;
      if (visited > MAX_OUTPUT_ENTRIES) return;
      const filename = path.join(directory, entry.name);
      // Do not follow links out of the per-request output directory.
      if (entry.isSymbolicLink()) continue;
      if (entry.isDirectory()) await walk(filename, depth + 1);
      else if (entry.isFile() && /(?:^|_)specification\.json$/.test(entry.name)) files.push(filename);
    }
  }
  await walk(root, 0);
  return files;
}

async function readPredictionSpec(outputDir) {
  let files;
  try {
    files = await findPredictionFiles(outputDir);
  } catch {
    throw invalidOutput("the local SewFormer output directory could not be read");
  }
  const preferred = files.filter((file) => path.basename(file) === "_predicted_single_specification.json");
  const candidates = preferred.length === 1 ? preferred : files;
  if (candidates.length !== 1) throw invalidOutput();
  const filename = candidates[0];
  let stat;
  try {
    stat = await fs.stat(filename);
  } catch {
    throw invalidOutput("the local SewFormer prediction file could not be read");
  }
  if (stat.size > MAX_SPEC_BYTES) throw invalidOutput("the local SewFormer prediction specification is too large");
  let parsed;
  try {
    parsed = JSON.parse(await fs.readFile(filename, "utf8"));
  } catch {
    throw invalidOutput("the local SewFormer prediction specification is not valid JSON");
  }
  return parsed;
}

/**
 * Run the upstream CLI. The signal is supplied by the adapter's bounded request lifecycle; no
 * request data is interpolated into a shell command.
 */
export function runLocalSewformerInference({ python, inferencePath, configPath, inputDir, outputDir, signal, logger = null } = {}) {
  return new Promise((resolve, reject) => {
    let child;
    try {
      child = spawn(python, [inferencePath, "-c", configPath, "-d", inputDir, "-t", "real", "-o", outputDir], {
        cwd: path.dirname(inferencePath),
        stdio: ["ignore", "pipe", "pipe"],
      });
    } catch (error) {
      reject(new SewformerError("sewformer_unavailable", 503, "the local SewFormer Python process could not be started", "check SEWFORMER_LOCAL_PYTHON and the upstream installation"));
      return;
    }

    let stdout = "";
    let stderr = "";
    let settled = false;
    let aborted = false;
    let killTimer;
    const append = (current, chunk) => (current + chunk.toString("utf8")).slice(-MAX_LOG_CHARS);
    const finish = (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(killTimer);
      signal?.removeEventListener("abort", onAbort);
      if (error) reject(error);
      else resolve();
    };
    function onAbort() {
      aborted = true;
      child.kill("SIGTERM");
      killTimer = setTimeout(() => child.kill("SIGKILL"), 2000);
    }

    child.stdout?.on("data", (chunk) => { stdout = append(stdout, chunk); });
    child.stderr?.on("data", (chunk) => { stderr = append(stderr, chunk); });
    child.on("error", () => finish(new SewformerError(
      "sewformer_unavailable",
      503,
      "the local SewFormer Python process could not be started",
      "check SEWFORMER_LOCAL_PYTHON and the upstream installation",
    )));
    child.on("close", (code, signalName) => {
      if (aborted) {
        finish(timeoutError());
      } else if (code !== 0) {
        logger?.error?.("local SewFormer inference failed", { code, signal: signalName, output: (stderr || stdout).slice(-4000) });
        finish(new SewformerError(
          "sewformer_upstream",
          502,
          "local SewFormer inference failed",
          "check the local SewFormer CLI logs and model setup",
        ));
      } else {
        finish();
      }
    });
    if (signal?.aborted) onAbort();
    else signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/** Create an HTTP handler and a reconstruct function; inference is injectable for offline tests. */
export function createLocalSewformerAdapter({ config, runInference = runLocalSewformerInference, logger = null } = {}) {
  if (!config) throw new Error("createLocalSewformerAdapter needs a local configuration");
  const maxImageBytes = config.maxImageBytes || DEFAULT_MAX_IMAGE_BYTES;
  const timeoutMs = config.timeoutMs || 120000;
  const requestLimit = Math.ceil((maxImageBytes * 4) / 3) + MAX_REQUEST_OVERHEAD;

  async function reconstruct(image) {
    const inspected = inspectImage(image, maxImageBytes);
    const work = await fs.mkdtemp(path.join(os.tmpdir(), "sewformer-local-"));
    const controller = new AbortController();
    let timer;
    try {
      const inputDir = path.join(work, "input");
      const outputDir = path.join(work, "output");
      await fs.mkdir(inputDir);
      await fs.mkdir(outputDir);
      const extension = IMAGE_EXTENSIONS[inspected.mimeType] || "png";
      const encoded = image.slice(image.indexOf(",") + 1);
      await fs.writeFile(path.join(inputDir, `input.${extension}`), Buffer.from(encoded, "base64"), { flag: "wx" });

      timer = setTimeout(() => controller.abort(), timeoutMs);
      await runInference({
        python: config.python,
        inferencePath: config.inferencePath,
        configPath: config.configPath,
        inputDir,
        outputDir,
        signal: controller.signal,
        logger,
      });
      if (controller.signal.aborted) throw timeoutError();
      const spec = await readPredictionSpec(outputDir);
      validateSpec(spec);
      return { spec, model: config.model || "local-sewformer-cli", source: "sewformer-local-cli" };
    } catch (error) {
      if (controller.signal.aborted) throw timeoutError();
      throw error;
    } finally {
      clearTimeout(timer);
      try {
        await fs.rm(work, { recursive: true, force: true });
      } catch (cleanupError) {
        logger?.warn?.("could not remove temporary SewFormer files", { error: cleanupError?.message });
      }
    }
  }

  function health() {
    return {
      ok: true,
      service: "sewformer-local-adapter",
      configured: true,
      inference: "local-cli",
      capabilities: { rgbPattern: true, mesh: false, editing: "external-services" },
    };
  }

  async function handler(req, res) {
    const id = requestId();
    const route = String(req.url || "/").split("?")[0];
    try {
      if (route === "/healthz" && req.method === "GET") {
        sendJson(res, 200, { ok: true, service: "sewformer-local-adapter" });
        return;
      }
      if (route === "/health" && req.method === "GET") {
        sendJson(res, 200, health());
        return;
      }
      if (route !== "/reconstruct") {
        sendProblem(res, 404, { code: "not_found", detail: "not a local SewFormer route", instance: route, requestId: id });
        return;
      }
      if (req.method !== "POST") {
        res.setHeader("Allow", "POST");
        sendProblem(res, 405, { code: "method_not_allowed", detail: "this route takes POST", instance: route, requestId: id });
        return;
      }
      if (config.apiKey && req.headers.authorization !== `Bearer ${config.apiKey}`) {
        sendProblem(res, 401, { code: "unauthorized", detail: "a valid bearer token is required", instance: route, requestId: id });
        return;
      }
      if (!/^application\/(problem\+)?json\b/i.test(String(req.headers["content-type"] || ""))) {
        sendProblem(res, 415, { code: "unsupported_media_type", detail: "send application/json", instance: route, requestId: id });
        return;
      }
      const raw = await readRequestBody(req, requestLimit);
      let parsed;
      try {
        parsed = JSON.parse(raw || "{}");
      } catch {
        throw new SewformerError("bad_body", 400, "the body is not JSON");
      }
      if (!isObject(parsed)) throw new SewformerError("bad_body", 400, "send one JSON object");
      const options = parsed.options ?? {};
      if (!isObject(options) || (options.input !== undefined && options.input !== "rgb")) {
        throw new SewformerError("bad_body", 400, "options must be a bounded RGB input object");
      }
      sendJson(res, 200, await reconstruct(parsed.image));
    } catch (error) {
      if (error instanceof SewformerError) {
        logger?.warn?.("local SewFormer request refused", { code: error.code, status: error.status });
        sendProblem(res, error.status, {
          code: error.code,
          detail: error.message,
          hint: error.hint,
          instance: route,
          requestId: id,
        });
      } else {
        logger?.error?.("local SewFormer adapter error", { error });
        if (!res.headersSent) sendProblem(res, 500, { code: "internal", detail: "the local SewFormer adapter could not answer", instance: route, requestId: id });
      }
    }
  }

  return { handler, reconstruct, health };
}
