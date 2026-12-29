#!/usr/bin/env node
/**
 * `npm run lint` — the house rules, checked without a toolchain.
 *
 * There is no ESLint here on purpose: the rules this codebase actually needs are about layering,
 * secrets and one logging door, and they are cheaper to state directly than to configure. (If a
 * full ESLint config arrives later, these rules become its `no-restricted-*` entries and this
 * file becomes the "did you also run the layering check?" convenience.)
 *
 *   syntax      every .js/.mjs parses (`node --check`); .jsx is compiled by `vite build`
 *   layer       src/ never imports server/ or scripts/; server/ never imports src/
 *   cycles      no circular imports in src/
 *   logging     src/ does not touch `console` (src/lib/log.js is the one door)
 *   secrets     no key-shaped strings, no dangerouslySetInnerHTML
 *   config      src/ does not read process.env (Vite's import.meta.env is the way)
 *   hygiene     no TODO/FIXME, no empty catch, no stray debugger
 *
 * Warnings (exit 0): a file over 900 lines, a component without a default export.
 */

import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const root = process.cwd();
const out = [];
let failed = 0;
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  failed += 1;
};
const pass = (message) => out.push(`PASS  ${message}`);
const warn = (message) => out.push(`WARN  ${message}`);

const SKIP = new Set(["node_modules", "dist", ".smoke", ".probe", ".git", ".book", "books", "raw-icons", ".garment-key"]);

function walk(dir, files = []) {
  for (const entry of fs.readdirSync(path.join(root, dir), { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (!SKIP.has(entry.name)) walk(path.join(dir, entry.name), files);
    } else if (/\.(js|jsx|mjs)$/.test(entry.name)) files.push(path.join(dir, entry.name));
  }
  return files;
}

const source = walk("src");
const server = walk("server");
const scripts = walk("scripts");
const all = [...source, ...server, ...scripts, "vite.config.js"];
const text = new Map(all.map((file) => [file, fs.readFileSync(path.join(root, file), "utf8")]));

/* ---------------------------------------------------------------------- syntax */
{
  const broken = [];
  for (const file of all.filter((f) => !f.endsWith(".jsx"))) {
    try {
      execFileSync(process.execPath, ["--check", file], { stdio: "pipe" });
    } catch (error) {
      broken.push(`${file}${String(error.stderr || "").split("\n").slice(0, 2).join(" ")}`);
    }
  }
  if (broken.length) fail(`these do not parse:\n        ${broken.join("\n        ")}`);
  else pass(`${all.filter((f) => !f.endsWith(".jsx")).length} modules parse (JSX is compiled by vite build)`);
}

/* ----------------------------------------------------------------------- layer */
{
  const violations = [];
  for (const [file, body] of text) {
    const imports = [...body.matchAll(/from\s+["']([^"']+)["']/g)].map((m) => m[1]);
    for (const spec of imports) {
      const resolved = spec.startsWith(".") ? path.normalize(path.join(path.dirname(file), spec)) : spec;
      if (file.startsWith("src/") && /^server[\\/]/.test(resolved)) violations.push(`${file} → ${spec} (the page must not import the service)`);
      if (file.startsWith("server/") && /(^|[\\/])src[\\/]/.test(resolved)) violations.push(`${file} → ${spec} (the service must not import the page)`);
    }
  }
  if (violations.length) fail(`layer violations:\n        ${violations.join("\n        ")}`);
  else pass("src/ and server/ do not import each other");
}

/* ---------------------------------------------------------------------- cycles */
{
  const graph = new Map();
  const norm = (file) => file.replace(/\.(js|jsx)$/, "");
  for (const file of source) {
    const imports = [...text.get(file).matchAll(/from\s+["'](\.[^"']+)["']/g)].map((m) =>
      norm(path.normalize(path.join(path.dirname(file), m[1]))),
    );
    graph.set(norm(file), imports);
  }
  const state = new Map();
  const cycles = [];
  const visit = (node, trail) => {
    if (state.get(node) === "done") return;
    if (state.get(node) === "open") {
      cycles.push([...trail.slice(trail.indexOf(node)), node].join(" → "));
      return;
    }
    state.set(node, "open");
    for (const next of graph.get(node) || []) if (graph.has(next)) visit(next, [...trail, node]);
    state.set(node, "done");
  };
  for (const node of graph.keys()) visit(node, []);
  if (cycles.length) fail(`circular imports:\n        ${cycles.join("\n        ")}`);
  else pass(`no circular imports in src/ (${graph.size} modules)`);
}

/* --------------------------------------------------------------------- logging */
{
  const offenders = source.filter((file) => file !== "src/lib/log.js" && /console\.(log|info|warn|error|debug|trace)/.test(text.get(file)));
  if (offenders.length) fail(`these reach for console directly (src/lib/log.js is the one door):\n        ${offenders.join("\n        ")}`);
  else pass("src/ logs through src/lib/log.js only");
}

/* --------------------------------------------------------------------- secrets */
{
  const patterns = [
    [/\bsk-[A-Za-z0-9_-]{20,}/, "an API key"],
    [/\bsb_secret_[A-Za-z0-9_-]{10,}/, "a Supabase secret key"],
    [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, "a private key"],
    [/AKIA[0-9A-Z]{16}/, "an AWS access key id"],
  ];
  const hits = [];
  for (const [file, body] of text) for (const [pattern, label] of patterns) if (pattern.test(body)) hits.push(`${file}: ${label}`);
  if (hits.length) fail(`secret-shaped strings in source:\n        ${hits.join("\n        ")}`);
  else pass("no key-shaped strings in src/, server/ or scripts/");

  const html = source.filter((file) => /dangerouslySetInnerHTML/.test(text.get(file)));
  if (html.length) fail(`dangerouslySetInnerHTML in ${html.join(", ")} — nothing needs it any more`);
  else pass("no dangerouslySetInnerHTML: the page renders elements, not markup");
}

/* ---------------------------------------------------------------------- config */
{
  const offenders = source.filter((file) => /process\.env/.test(text.get(file)));
  if (offenders.length) fail(`src/ reads process.env (use import.meta.env through src/lib/log.js or a VITE_*):\n        ${offenders.join("\n        ")}`);
  else pass("src/ reads no process.env");
}

/* --------------------------------------------------------------------- hygiene */
{
  const markers = [];
  const bareCatch = [];
  const debuggers = [];
  // the rulebook names the things it forbids; scanning itself would always fail
  const RULES = new Set(["scripts/lint.mjs"]);
  for (const [file, body] of text) {
    if (RULES.has(file)) continue;
    if (/\b(TODO|FIXME|XXX|HACK)\b/.test(body)) markers.push(file);
    if (/catch\s*(\([^)]*\))?\s*\{\s*\}/.test(body)) bareCatch.push(file);
    if (/\bdebugger\b/.test(body)) debuggers.push(file);
  }
  if (markers.length) fail(`unfinished markers in ${markers.join(", ")}`);
  else pass("no TODO/FIXME/XXX/HACK left in the source");
  if (bareCatch.length) fail(`empty catch in ${bareCatch.join(", ")} — say why it is safe to swallow`);
  else pass("no empty catch blocks");
  if (debuggers.length) fail(`stray debugger in ${debuggers.join(", ")}`);
}

/* --------------------------------------------------------------------- advisory */
{
  const big = all.filter((file) => text.get(file).split("\n").length > 900);
  for (const file of big) warn(`${file} is ${text.get(file).split("\n").length} lines — a candidate for splitting`);
  if (!big.length) pass("no module is over 900 lines");

  const components = source.filter((file) => file.startsWith("src/components/") && file.endsWith(".jsx"));
  const noDefault = components.filter((file) => !/export default/.test(text.get(file)));
  for (const file of noDefault) warn(`${file} has no default export — check it is still a component`);
  if (!noDefault.length) pass(`every component (${components.length}) exports a default`);
}

console.log("[lint] the house rules");
console.log(out.join("\n"));
console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} passed, ${failed} failed, ${out.filter((l) => l.startsWith("WARN")).length} warnings`);
process.exit(failed ? 1 : 0);
