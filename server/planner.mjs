#!/usr/bin/env node
/**
 * Loomspire planner — the local model service.
 *
 * The pattern agent asks one question per draft: "what fit numbers and checks do you expect for
 * this garment?". This process answers it with a model running on *your* machine — no cloud, no
 * account, no key — and speaks the exact contract the agent already validates:
 *
 *   GET  /health          → { ok, service, version, model, upstreamUp, modelPresent, … }
 *   GET  /healthz         → liveness (never probes the model)
 *   GET  /readyz          → 503 until a plan could actually be served
 *   GET  /metrics         → Prometheus text
 *   POST /plan {brief,pass} → { text, usage, hash, model, provider, latency, requestId }
 *   GET  /sewformer/debug?requestId=… → sanitized diagnostics for one RGB reconstruction
 *
 * This file is startup and shutdown only. The routes live in `app.mjs`, the configuration schema
 * in `config.mjs`, the log format in `log.mjs`, the error format in `problem.mjs` — each one
 * testable without a process.
 *
 * Design rules, unchanged:
 *   * Only a structured `brief` is accepted. There is no way to send a system prompt, so this is
 *     not a general-purpose model proxy.
 *   * Answers are forced to JSON (`response_format: json_object`), and the first balanced JSON
 *     object is extracted from the reply anyway — small local models wander.
 *   * If the model server is down, slow, or answers in prose, this returns 502/503/504 and the
 *     browser falls back to its deterministic mock. A missing model never breaks a screen —
 *     and it says so plainly (`503 model_missing`), because "the model was never pulled" and
 *     "the model server is down" look identical from the browser and are not the same bug.
 *
 * Any OpenAI-compatible server works: Ollama (default), llama.cpp's server, LM Studio, vLLM.
 * Zero dependencies — plain node:http, so the container is a few MB of runtime.
 *
 * Environment: see server/config.mjs (validated there) and docs/operations.md.
 */

import http from "node:http";
import { loadConfig, ConfigError } from "./config.mjs";
import { createLogger } from "./log.mjs";
import { createPlannerApp } from "./app.mjs";

let config;
try {
  config = loadConfig(process.env);
} catch (error) {
  // The one place a plain console write is right: the logger's own configuration may be the
  // thing that failed, and this message has to survive whatever LOG_FORMAT said.
  if (error instanceof ConfigError) {
    console.error(`[loomspire-planner] refusing to start — ${error.message}`);
    console.error("[loomspire-planner] see .env.example and docs/operations.md");
    process.exit(78); // EX_CONFIG
  }
  throw error;
}

const logger = createLogger({
  service: config.service,
  version: "0.3.0",
  level: config.log.level,
  format: config.log.format,
});

const app = createPlannerApp({ config, logger });

const server = http.createServer(app.handler);

// Bounded sockets: a client that sends half a request must not hold a connection (or a worker)
// open for the kernel default of two minutes.
server.headersTimeout = 10_000;
// Keep the planner's existing socket bound when the optional adapter is absent. When a
// reconstruction service is configured, allow its own bounded upstream wait to finish; the
// route still has its own timeout and body/rate limits.
const reconstructionSocketTimeout = config.sewformer.upstream ? config.sewformer.timeoutMs + 5_000 : 0;
server.requestTimeout = Math.max(15_000, config.timeoutMs + 5_000, reconstructionSocketTimeout);
server.keepAliveTimeout = 15_000;
server.maxRequestsPerSocket = 1000;

server.on("clientError", (error, socket) => {
  logger.warn("client error", { code: error.code });
  if (socket.writable) socket.end("HTTP/1.1 400 Bad Request\r\n\r\n");
});

let shuttingDown = false;

/** Stop accepting, let in-flight requests finish, then leave. Twice in a row: hang up now. */
async function shutdown(signal) {
  if (shuttingDown) {
    logger.warn("second signal — exiting immediately", { signal });
    process.exit(1);
  }
  shuttingDown = true;
  logger.info("shutting down", { signal, graceMs: config.shutdownGraceMs });

  const force = setTimeout(() => {
    logger.error("grace period expired — closing remaining connections", { signal });
    server.closeAllConnections?.();
    process.exit(1);
  }, config.shutdownGraceMs);
  force.unref();

  server.close((error) => {
    clearTimeout(force);
    app.close();
    if (error) {
      logger.error("shutdown failed", { error });
      process.exit(1);
    }
    logger.info("stopped");
    process.exit(0);
  });
  server.closeIdleConnections?.();
}

for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => void shutdown(signal));

server.on("error", (error) => {
  if (error.code === "EADDRINUSE") {
    logger.error(`cannot listen on ${config.host}:${config.port} — the port is already taken`, { error });
  } else {
    logger.error("server error", { error });
  }
  process.exit(1);
});

server.listen(config.port, config.host, () => {
  logger.info(`listening on ${config.host}:${config.port}`, {
    model: config.model,
    upstream: config.upstream,
    timeoutMs: config.timeoutMs,
    rateLimit: `${config.rateLimit.max}/${Math.round(config.rateLimit.windowMs / 1000)}s`,
    cors: config.allowedOrigins.length ? config.allowedOrigins.join(",") : "same-origin only",
    nodeEnv: config.nodeEnv,
  });
  app
    .probeUpstream(true)
    .then((upstream) => {
      const presence = app.modelPresence(upstream.models);
      logger.info(
        `upstream ${upstream.up ? "reachable" : "NOT reachable"}` +
          `${upstream.models.length ? ` · ${upstream.models.slice(0, 4).join(", ")}` : ""}` +
          `${presence === null ? "" : ` · ${config.model} ${presence ? "present" : "NOT pulled"}`}`,
      );
      if (upstream.up) return app.warmUp();
      return undefined;
    })
    .catch((error) => logger.warn("startup probe failed", { error }));
});
