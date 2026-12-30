#!/usr/bin/env node
/**
 * Host-only entrypoint for the optional local SewFormer CLI adapter.
 *
 * Configure SEWFORMER_LOCAL_REPO and SEWFORMER_LOCAL_PYTHON before starting it. See
 * docs/sewformer.md for the upstream installation and the planner's SEWFORMER_BASE_URL setting.
 */

import fs from "node:fs";
import http from "node:http";
import { createLocalSewformerAdapter, loadLocalSewformerConfig } from "../server/sewformer-local.mjs";
import { createLogger } from "../server/log.mjs";

let config;
try {
  config = loadLocalSewformerConfig(process.env);
} catch (error) {
  console.error(`[sewformer-local] ${error.message}`);
  console.error("[sewformer-local] see docs/sewformer.md — local upstream installation");
  process.exit(78);
}

const missing = [
  ["upstream inference.py", config.inferencePath],
  ["upstream test config", config.configPath],
].filter(([, filename]) => !fs.existsSync(filename));
if (missing.length) {
  for (const [label, filename] of missing) console.error(`[sewformer-local] missing ${label}: ${filename}`);
  console.error("[sewformer-local] install the upstream repository and checkpoint first; see docs/sewformer.md");
  process.exit(78);
}

const logger = createLogger({ service: "sewformer-local", level: "info", format: "pretty" });
const adapter = createLocalSewformerAdapter({ config, logger, env: process.env });
const server = http.createServer(adapter.handler);
server.headersTimeout = 10_000;
server.requestTimeout = Math.max(15_000, config.timeoutMs + 5_000);
server.keepAliveTimeout = 15_000;
server.maxRequestsPerSocket = 1000;

server.on("error", (error) => {
  console.error(`[sewformer-local] cannot listen on ${config.host}:${config.port}: ${error.message}`);
  process.exit(1);
});
server.listen(config.port, config.host, () => {
  console.log(`[sewformer-local] listening on http://${config.host}:${config.port}`);
  console.log(`[sewformer-local] model label: ${config.model}; inference is CLI-based, not a bundled model`);
});

let stopping = false;
function shutdown(signal) {
  if (stopping) process.exit(1);
  stopping = true;
  const force = setTimeout(() => {
    server.closeAllConnections?.();
    process.exit(1);
  }, 10_000);
  server.close(() => {
    clearTimeout(force);
    process.exit(0);
  });
  server.closeIdleConnections?.();
  console.log(`[sewformer-local] ${signal} received; draining`);
}
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => shutdown(signal));
