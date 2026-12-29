#!/usr/bin/env node
/**
 * `npm run deploy:check` — the container files, read the way a platform reads them.
 *
 * There is no Docker in the environment this was written in, so the things that only show up in
 * a build are asserted as *text*, the way `compose-check.mjs` asserts substitution: pinned base
 * images, a non-root runtime, a healthcheck that hits a liveness route, a read-only root
 * filesystem where the process never writes, a stopped-with-grace period, and an nginx that does
 * not listen on a privileged port or invent an unprivileged one.
 *
 * Rules are per-file and structural, so they keep holding when the files are edited:
 *
 *   Dockerfile, server/Dockerfile, docker-compose.yml, deploy/nginx.conf
 */

import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const out = [];
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  process.exitCode = 1;
};
const pass = (message) => out.push(`PASS  ${message}`);
const read = (path) => fs.readFileSync(path, "utf8");
const strip = (text) => text.replace(/\s+#.*$/gm, ""); // comments never satisfy a rule

/* ------------------------------------------------------------------ Dockerfiles */

function checkDockerfile(path, { multiStage, runtimeUser }) {
  const text = strip(read(path));

  const stages = [...text.matchAll(/^FROM\s+(\S+)(?:\s+AS\s+(\S+))?/gim)];
  if (!stages.length) {
    fail(`${path}: no FROM`);
    return;
  }
  const aliases = new Set(stages.map(([, , alias]) => alias).filter(Boolean));
  const unpinned = stages.filter(([, image]) => {
    if (image === "scratch" || aliases.has(image)) return false; // a stage we built ourselves
    const tag = image.includes("@") ? image.split("@").pop() : image.split(":").pop();
    return !image.includes(":") || tag === "latest";
  });
  if (unpinned.length) fail(`${path}: base image not pinned to a version: ${unpinned.map(([, i]) => i).join(", ")}`);
  else {
    const pinned = stages.map(([, i]) => i).filter((i) => !aliases.has(i));
    pass(`${path}: every base image is pinned (${pinned.join(", ")})`);
  }

  if (multiStage && stages.length < 2) fail(`${path}: expected a multi-stage build (builder + runtime)`);
  else if (multiStage) pass(`${path}: multi-stage build, so toolchain never reaches the runtime image`);

  const users = [...text.matchAll(/^USER\s+(\S+)/gim)].map((m) => m[1]);
  if (!users.length) fail(`${path}: no USER — the container would run as root`);
  else if (users.some((u) => /^(root|0)(:|$)/.test(u))) fail(`${path}: USER ${users.join(", ")} leaves it root`);
  else pass(`${path}: runs as ${users[users.length - 1]}`);

  if (!/^HEALTHCHECK\b/im.test(text)) fail(`${path}: no HEALTHCHECK`);
  else {
    const line = text.match(/HEALTHCHECK[\s\S]*?(?=\n[A-Z]+ |\n*$)/i)?.[0] || "";
    const hitsLiveness = /\/healthz|\/health\b|:\s*8080\/healthz/.test(line);
    if (!hitsLiveness) fail(`${path}: the healthcheck does not hit a liveness route (/healthz)`);
    else pass(`${path}: HEALTHCHECK hits a liveness route`);
  }

  if (/^STOPSIGNAL\s+\S+/im.test(text)) pass(`${path}: declares STOPSIGNAL`);
  else fail(`${path}: no STOPSIGNAL`);

  if (runtimeUser && !text.includes(runtimeUser)) fail(`${path}: expected the runtime user ${runtimeUser}`);
}

checkDockerfile("Dockerfile", { multiStage: true, runtimeUser: "101" });
checkDockerfile("server/Dockerfile", { multiStage: true, runtimeUser: "node:node" });

/* ------------------------------------------------------------------- compose */

const compose = strip(read("docker-compose.yml"));
const services = [...compose.matchAll(/^ {2}([a-z][\w-]*):\s*$/gm)].map((m) => m[1]);
const block = (name) =>
  compose.slice(compose.indexOf(`\n  ${name}:`), (() => {
    const rest = compose.slice(compose.indexOf(`\n  ${name}:`) + 4);
    const next = rest.search(/\n {2}[a-z][\w-]*:\s*\n/);
    return next === -1 ? compose.length : compose.indexOf(`\n  ${name}:`) + 4 + next;
  })());

const images = [...compose.matchAll(/^\s+image:\s*(\S+)/gm)].map((m) => m[1]);
const floating = images.filter((image) => !/\$\{[A-Z_]+:-[^}]+\}/.test(image) && (!image.includes(":") || image.endsWith(":latest")));
if (floating.length) fail(`docker-compose.yml: floating image tag(s): ${floating.join(", ")}`);
else pass(`docker-compose.yml: ${images.length} images, every one pinned (a version or a ${"${VAR:-default}"} tag)`);

for (const name of ["ollama", "planner", "app"]) {
  const service = block(name);
  if (/healthcheck:/.test(service)) pass(`compose: ${name} has a healthcheck`);
  else fail(`compose: ${name} has no healthcheck`);
  if (/no-new-privileges:true/.test(service)) pass(`compose: ${name} drops privilege escalation (no-new-privileges)`);
  else fail(`compose: ${name} does not set no-new-privileges`);
}

for (const name of ["planner", "app"]) {
  const service = block(name);
  if (/read_only:\s*true/.test(service)) pass(`compose: ${name} runs with a read-only root filesystem`);
  else fail(`compose: ${name} is not read_only`);
  const grace = service.match(/stop_grace_period:\s*(\d+)s/);
  if (grace && Number(grace[1]) >= 10) pass(`compose: ${name} is given ${grace[1]}s to drain on stop`);
  else fail(`compose: ${name} has no stop_grace_period of at least 10s`);
}

if (/ALLOWED_ORIGINS:\s*"\*"/.test(compose)) {
  fail('compose: ALLOWED_ORIGINS is "*" — the planner refuses that in production');
} else pass("compose: the planner is same-origin (no wildcard CORS)");

if (/NODE_ENV:\s*production/.test(block("planner"))) pass("compose: the planner runs with NODE_ENV=production");
else fail("compose: the planner does not set NODE_ENV=production (config validation and JSON logs depend on it)");

/* --------------------------------------------------- the build context, resolved
 *
 * A Dockerfile's `COPY` paths are relative to the *build context*, and the context is chosen in
 * `docker-compose.yml` and in CI — not in the Dockerfile. That is how `server/Dockerfile` came to
 * name `server/app.mjs` while its context was `./server`, i.e. `server/server/app.mjs`: the text
 * looked perfectly reasonable, CI never ran, and the first `docker compose up --build` on a real
 * machine failed at `COPY`.
 *
 * So the files are now read the way a builder reads them: resolve the context, resolve every COPY
 * source against it, and then — because a file set can be complete and still not boot — copy
 * exactly what the image would contain into a temporary directory and *run* the entrypoint there.
 */

/** The service → `{ context, dockerfile }` map, read out of the compose file. */
function buildStanzas(text, names) {
  const stanzas = [];
  for (const name of names) {
    const service = (() => {
      const start = text.indexOf(`\n  ${name}:`);
      if (start === -1) return "";
      const rest = text.slice(start + 4);
      const next = rest.search(/\n {2}[a-z][\w-]*:\s*\n/);
      return next === -1 ? text.slice(start) : text.slice(start, start + 4 + next);
    })();
    const context = service.match(/^\s+context:\s*(\S+)/m)?.[1];
    if (!context) continue;
    const dockerfile = service.match(/^\s+dockerfile:\s*(\S+)/m)?.[1];
    stanzas.push({ name, context: context.replace(/^\.\//, "").replace(/\/$/, "") || ".", dockerfile });
  }
  return stanzas;
}

/** `COPY` / `ADD` instructions, with their sources and destination, continuations joined. */
function copyInstructions(file) {
  const text = read(file).replace(/\\\r?\n/g, " ");
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => /^(COPY|ADD)\s/.test(line))
    .map((line) => {
      const words = line.split(/\s+/).slice(1);
      const fromStage = words.some((word) => /^--from=/.test(word));
      const rest = words.filter((word) => !word.startsWith("--"));
      return { fromStage, sources: rest.slice(0, -1), dest: rest[rest.length - 1] };
    });
}

/** Docker ignores what a `.dockerignore` in the context names; a COPY of one of those fails. */
function ignorePatterns(context) {
  const file = path.join(context, ".dockerignore");
  if (!fs.existsSync(file)) return [];
  return read(file)
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#"));
}

const globToRegExp = (glob) => new RegExp(`^${glob.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[^/]*")}$`);

/**
 * Resolves every COPY source of a stanza against its own context.
 *
 * @returns {{missing: string[], ignored: string[], files: Array<{from: string, to: string}>}}
 */
function resolveCopies(stanza) {
  const dockerfile = path.join(stanza.context, stanza.dockerfile || "Dockerfile");
  const ignore = ignorePatterns(stanza.context);
  const missing = [];
  const ignored = [];
  const files = [];

  if (!fs.existsSync(dockerfile)) {
    missing.push(dockerfile);
    return { missing, ignored, files };
  }

  for (const instruction of copyInstructions(dockerfile)) {
    if (instruction.fromStage) continue; // built by an earlier stage, not in the context
    for (const source of instruction.sources) {
      const relative = source.replace(/^\.\//, "");
      const full = path.join(stanza.context, relative);
      const globbed = /[*?]/.test(relative);
      const matches = globbed
        ? fs.existsSync(path.dirname(full) || ".")
          ? fs.readdirSync(fs.existsSync(path.dirname(full)) ? path.dirname(full) : ".").filter((entry) =>
              globToRegExp(path.basename(relative)).test(entry),
            )
          : []
        : [];

      if (globbed ? matches.length === 0 : !fs.existsSync(full)) missing.push(`${stanza.context}/${relative}`);
      if (ignore.some((pattern) => globToRegExp(pattern).test(path.basename(relative)) || pattern === relative)) {
        ignored.push(`${stanza.context}/${relative}`);
      }
      files.push({ from: full, to: instruction.dest, name: path.basename(relative) });
    }
  }
  return { missing, ignored, files };
}

/** A free TCP port, so the simulated container never collides with anything. */
const freePort = () =>
  new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.unref();
    probe.on("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => resolve(port));
    });
  });

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Copies exactly the files the image would contain into a temp directory and boots it.
 *
 * This is the check that a *list of files* cannot make: the planner image is six modules and no
 * package manager, so if one module is missing — or a new import is added and not copied — the
 * container dies on start. Here it either answers its liveness route or it does not.
 */
async function bootSimulated(stanza, { entrypoint, env }) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "loomspire-"));

  for (const file of stanza.files) {
    if (!fs.existsSync(file.from)) continue;
    const stat = fs.statSync(file.from);
    const destDir = file.to.endsWith("/") || file.to === "." ? path.join(tmp, file.to) : path.dirname(path.join(tmp, file.to));
    fs.mkdirSync(destDir, { recursive: true });
    const target = file.to.endsWith("/") || file.to === "." ? path.join(destDir, file.name) : path.join(tmp, file.to);
    if (stat.isDirectory()) fs.cpSync(file.from, path.join(destDir, path.basename(file.from)), { recursive: true });
    else fs.copyFileSync(file.from, target);
  }

  const port = await freePort();
  const child = spawn(process.execPath, [path.join(tmp, entrypoint)], {
    cwd: tmp,
    env: { ...process.env, ...env, PORT: String(port) },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let stderr = "";
  child.stderr.on("data", (chunk) => {
    stderr += String(chunk);
  });
  child.stdout.on("data", () => {});

  const url = (route) => `http://127.0.0.1:${port}${route}`;
  const status = async (route) => {
    try {
      const response = await fetch(url(route));
      return response.status;
    } catch {
      return 0;
    }
  };

  let health = 0;
  for (let attempt = 0; attempt < 60 && health !== 200; attempt += 1) {
    if (child.exitCode !== null) break;
    health = await status("/healthz");
    if (health !== 200) await wait(100);
  }
  const ready = health === 200 ? await status("/readyz") : 0;
  const died = child.exitCode;

  child.kill("SIGTERM");
  await Promise.race([new Promise((resolve) => child.once("exit", resolve)), wait(2000)]);
  if (child.exitCode === null) child.kill("SIGKILL");
  fs.rmSync(tmp, { recursive: true, force: true });

  return { health, ready, died, stderr: stderr.trim().split("\n").slice(0, 4).join(" · ") };
}

async function checkBuildContexts() {
  const stanzas = buildStanzas(compose, ["planner", "app"]);
  if (!stanzas.length) {
    fail("docker-compose.yml: no build stanza carries a context");
    return;
  }

  for (const stanza of stanzas) {
    if (!fs.existsSync(stanza.context)) {
      fail(`compose: ${stanza.name} builds from ${stanza.context}, which does not exist`);
      continue;
    }
    const resolved = resolveCopies(stanza);
    stanza.files = resolved.files;

    if (resolved.missing.length) {
      fail(
        `compose: ${stanza.name} COPYs ${resolved.missing.join(", ")} — not in its build context ` +
          `(${stanza.context === "." ? "the repository root" : stanza.context}); COPY paths are context-relative`,
      );
    } else {
      pass(
        `compose: ${stanza.name} builds from ${stanza.context === "." ? "the repository root" : `./${stanza.context}`} ` +
          `and every COPY source is there`,
      );
    }
    if (resolved.ignored.length) {
      fail(`compose: ${stanza.name}'s .dockerignore excludes a file it COPYs: ${resolved.ignored.join(", ")}`);
    }
  }

  /* the planner image is the one that can be booted here: plain node, no build artefacts */
  const planner = stanzas.find((stanza) => stanza.name === "planner");
  if (!planner) return;

  const dockerfile = read(path.join(planner.context, planner.dockerfile || "Dockerfile"));
  const cmd = dockerfile.match(/^CMD\s+\[(.*)\]\s*$/m);
  const entrypoint = cmd ? JSON.parse(`[${cmd[1]}]`).slice(-1)[0] : null;
  if (!entrypoint) {
    fail("server/Dockerfile: no CMD to boot");
    return;
  }
  if (!planner.files.some((file) => file.name === path.basename(entrypoint))) {
    fail(`server/Dockerfile: CMD runs ${entrypoint}, which the image does not copy in`);
    return;
  }

  const boot = await bootSimulated(planner, {
    entrypoint,
    env: {
      NODE_ENV: "production",
      LOG_FORMAT: "json",
      ALLOWED_ORIGINS: "",
      /* nothing is listening on this: readiness must say so rather than hang */
      LLM_BASE_URL: "http://127.0.0.1:1/v1",
      LLM_TIMEOUT_MS: "2000",
    },
  });

  if (boot.health === 200) {
    pass(`the planner image's file set boots and answers /healthz 200 (${planner.files.length} files, no model)`);
  } else {
    fail(
      `the planner image's file set does not boot: /healthz ${boot.health || "no answer"}` +
        `${boot.died !== null ? ` · exited ${boot.died}` : ""}${boot.stderr ? ` · ${boot.stderr}` : ""}`,
    );
  }
  if (boot.health === 200 && boot.ready === 503) {
    pass("with no model upstream the same image reports /readyz 503 — ready to serve, not ready to plan");
  } else if (boot.health === 200) {
    fail(`the simulated planner answered /readyz ${boot.ready} with no model configured (expected 503)`);
  }
}

/* --------------------------------------------------------------------- nginx */

const nginx = strip(read("deploy/nginx.conf"));
const listen = nginx.match(/listen\s+(\d+)/);
if (!listen) fail("nginx: no listen directive");
else if (Number(listen[1]) < 1024) fail(`nginx: listens on ${listen[1]}, which needs root — run unprivileged on >=1024`);
else pass(`nginx: listens on ${listen[1]} as an unprivileged process`);

for (const [needle, label] of [
  ["Content-Security-Policy", "a CSP"],
  ["X-Content-Type-Options", "nosniff"],
  ["Referrer-Policy", "a referrer policy"],
]) {
  if (nginx.includes(needle)) pass(`nginx: sets ${label}`);
  else fail(`nginx: does not set ${label}`);
}

if (/location\s*=\s*\/healthz/.test(nginx)) pass("nginx: answers /healthz itself (container liveness)");
else fail("nginx: no /healthz location for the container healthcheck");

if (/proxy_set_header\s+X-Request-Id/.test(nginx)) pass("nginx: forwards a request id to the planner (log correlation)");
else fail("nginx: does not forward X-Request-Id, so planner logs cannot be tied to a page load");

if (/try_files\s+\$uri\s+\$uri\/\s+\/index\.html/.test(nginx)) pass("nginx: falls back to the SPA shell");

/* ---------------------------------------------------------------- suppression */

if (/server_tokens\s+off/.test(nginx)) pass("nginx: does not advertise its version");
else fail("nginx: server_tokens is on — the version leaks");

console.log("[deploy] the container files, read the way a platform reads them");

checkBuildContexts()
  .catch((error) => fail(`could not resolve the build contexts: ${error.message}`))
  .finally(() => {
    console.log(out.join("\n"));
    console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
    process.exit(process.exitCode || 0);
  });
