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
 * GET /debug?requestId=… returns only the bounded, sanitized journal for that same request; the
 * browser reaches it through the planner's /planner/sewformer/debug route, never directly.
 */

import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { inspectImage, SewformerError, validateSpec } from "./sewformer.mjs";
import { sendJson, sendProblem } from "./problem.mjs";
import { createDebugBuffer, DEBUG_REQUEST_ID } from "./diagnostics.mjs";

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
export function runLocalSewformerInference({ python, inferencePath, configPath, inputDir, outputDir, signal, logger = null, recordDebug = () => {}, env = {} } = {}) {
  return new Promise((resolve, reject) => {
    let child;
    try {
      const upstreamDir = path.dirname(inferencePath);
      // The upstream script derives this path from three parent directories. Depending on where
      // the clone was placed, that can miss the SewFactory directory inside the repository. Keep
      // both layouts on PYTHONPATH; Python will still find customconfig without editing upstream.
      const packageDirs = [
        path.resolve(upstreamDir, "..", "SewFactory", "packages"),
        path.resolve(upstreamDir, "..", "..", "SewFactory", "packages"),
      ];
      const pythonPath = [...new Set([
        ...packageDirs,
        upstreamDir,
        ...(env.PYTHONPATH ? [String(env.PYTHONPATH)] : []),
      ])].join(path.delimiter);
      child = spawn(python, [inferencePath, "-c", configPath, "-d", inputDir, "-t", "real", "-o", outputDir], {
        cwd: upstreamDir,
        env: { ...env, PYTHONPATH: pythonPath },
        stdio: ["ignore", "pipe", "pipe"],
      });
    } catch (error) {
      recordDebug({ source: "cli", level: "error", message: "the local SewFormer Python process could not be started", detail: { errorCode: error?.code } });
      reject(new SewformerError("sewformer_unavailable", 503, "the local SewFormer Python process could not be started", "check SEWFORMER_LOCAL_PYTHON and the upstream installation"));
      return;
    }

    const output = { stdout: "", stderr: "", stdoutTruncated: false, stderrTruncated: false };
    let settled = false;
    let aborted = false;
    let killTimer;
    const append = (stream, chunk) => {
      const next = output[stream] + chunk.toString("utf8");
      output[stream] = next.slice(-MAX_LOG_CHARS);
      if (next.length > MAX_LOG_CHARS) output[`${stream}Truncated`] = true;
    };
    const recordOutput = (message, level, detail = {}) => {
      recordDebug({
        source: "cli",
        level,
        message,
        detail: { ...detail, ...(output.stdoutTruncated || output.stderrTruncated ? { outputTruncated: true } : {}) },
        stdout: output.stdout,
        stderr: output.stderr,
        outputTruncated: output.stdoutTruncated || output.stderrTruncated,
      });
    };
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

    child.stdout?.on("data", (chunk) => { append("stdout", chunk); });
    child.stderr?.on("data", (chunk) => { append("stderr", chunk); });
    child.on("error", (error) => {
      recordOutput("the local SewFormer Python process could not be started", "error", { errorCode: error?.code });
      finish(new SewformerError(
        "sewformer_unavailable",
        503,
        "the local SewFormer Python process could not be started",
        "check SEWFORMER_LOCAL_PYTHON and the upstream installation",
      ));
    });
    child.on("close", (code, signalName) => {
      if (aborted) {
        recordOutput("local SewFormer inference was aborted", "warn", { code, signal: signalName, aborted: true });
        logger?.warn?.("local SewFormer inference aborted", { code, signal: signalName, output: (stderrOrStdout(output)) });
        finish(timeoutError());
      } else if (code !== 0) {
        recordOutput("local SewFormer CLI exited with an error", "error", { code, signal: signalName });
        logger?.error?.("local SewFormer inference failed", { code, signal: signalName, output: stderrOrStdout(output) });
        finish(new SewformerError(
          "sewformer_upstream",
          502,
          "local SewFormer inference failed",
          "check the local SewFormer CLI logs and model setup",
        ));
      } else {
        recordOutput("local SewFormer CLI exited successfully", "info", { code, signal: signalName });
        finish();
      }
    });
    if (signal?.aborted) onAbort();
    else signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function stderrOrStdout(output) {
  return (output.stderr || output.stdout).slice(-4000);
}

/** Create an HTTP handler and a reconstruct function; inference is injectable for offline tests. */
export function createLocalSewformerAdapter({ config, runInference = runLocalSewformerInference, logger = null, env = {} } = {}) {
  if (!config) throw new Error("createLocalSewformerAdapter needs a local configuration");
  const maxImageBytes = config.maxImageBytes || DEFAULT_MAX_IMAGE_BYTES;
  const timeoutMs = config.timeoutMs || 120000;
  const requestLimit = Math.ceil((maxImageBytes * 4) / 3) + MAX_REQUEST_OVERHEAD;
  const diagnostics = createDebugBuffer();

  async function reconstruct(image, { requestId: suppliedRequestId } = {}) {
    const id = DEBUG_REQUEST_ID.test(suppliedRequestId || "") ? suppliedRequestId : requestId();
    const log = logger?.child?.({ requestId: id }) || logger;
    const record = (entry) => diagnostics.record(id, entry);
    const controller = new AbortController();
    let timer;
    let work;
    record({ source: "adapter", level: "info", message: "local reconstruction started" });
    try {
      const inspected = inspectImage(image, maxImageBytes);
      work = await fs.mkdtemp(path.join(os.tmpdir(), "sewformer-local-"));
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
        logger: log,
        recordDebug: record,
        env,
      });
      if (controller.signal.aborted) throw timeoutError();
      const spec = await readPredictionSpec(outputDir);
      validateSpec(spec);
      const result = { spec, model: config.model || "local-sewformer-cli", source: "sewformer-local-cli" };
      record({ source: "adapter", level: "info", message: "local reconstruction served", detail: { model: result.model } });
      return result;
    } catch (error) {
      const failure = controller.signal.aborted ? timeoutError() : error;
      record({
        source: "adapter",
        level: "error",
        message: failure instanceof SewformerError ? failure.message : "the local SewFormer adapter could not answer",
        detail: { code: failure?.code || "internal", status: failure?.status || 500 },
      });
      if (controller.signal.aborted) throw timeoutError();
      throw error;
    } finally {
      clearTimeout(timer);
      if (work) {
        try {
          await fs.rm(work, { recursive: true, force: true });
        } catch (cleanupError) {
          record({ source: "adapter", level: "warn", message: "could not remove temporary SewFormer files", detail: { error: cleanupError?.message } });
          log?.warn?.("could not remove temporary SewFormer files", { error: cleanupError?.message });
        }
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
    const url = new URL(req.url || "/", "http://localhost");
    const route = url.pathname;
    const incoming = String(req.headers["x-request-id"] || "");
    const id = DEBUG_REQUEST_ID.test(incoming) ? incoming : requestId();
    const log = logger?.child?.({ requestId: id }) || logger;
    try {
      if (route === "/healthz" && req.method === "GET") {
        sendJson(res, 200, { ok: true, service: "sewformer-local-adapter" });
        return;
      }
      if (route === "/health" && req.method === "GET") {
        sendJson(res, 200, health());
        return;
      }
      const isDebug = route === "/debug";
      const isReconstruct = route === "/reconstruct";
      if (!isDebug && !isReconstruct) {
        sendProblem(res, 404, { code: "not_found", detail: "not a local SewFormer route", instance: route, requestId: id });
        return;
      }
      const expectedMethod = isDebug ? "GET" : "POST";
      if (req.method !== expectedMethod) {
        res.setHeader("Allow", expectedMethod);
        sendProblem(res, 405, { code: "method_not_allowed", detail: `this route takes ${expectedMethod}`, instance: route, requestId: id });
        return;
      }
      if (config.apiKey && req.headers.authorization !== `Bearer ${config.apiKey}`) {
        sendProblem(res, 401, { code: "unauthorized", detail: "a valid bearer token is required", instance: route, requestId: id });
        return;
      }
      if (isDebug) {
        const ids = url.searchParams.getAll("requestId");
        if (ids.length !== 1 || !DEBUG_REQUEST_ID.test(ids[0])) {
          sendProblem(res, 400, { code: "bad_request", detail: "send one valid requestId query parameter", instance: route, requestId: id });
          return;
        }
        sendJson(res, 200, diagnostics.get(ids[0]));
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
      sendJson(res, 200, await reconstruct(parsed.image, { requestId: id }));
    } catch (error) {
      if (error instanceof SewformerError) {
        log?.warn?.("local SewFormer request refused", { code: error.code, status: error.status });
        sendProblem(res, error.status, {
          code: error.code,
          detail: error.message,
          hint: error.hint,
          instance: route,
          requestId: id,
        });
      } else {
        log?.error?.("local SewFormer adapter error", { error });
        if (!res.headersSent) sendProblem(res, 500, { code: "internal", detail: "the local SewFormer adapter could not answer", instance: route, requestId: id });
      }
    }
  }

  return { handler, reconstruct, health };
}
