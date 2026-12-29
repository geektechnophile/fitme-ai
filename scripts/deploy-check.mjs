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
console.log(out.join("\n"));
console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
process.exit(process.exitCode || 0);
