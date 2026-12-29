import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { CONFIG_KEYS, CONFIG_DEFAULTS, loadConfig } from "../server/config.mjs";

const root = path.resolve(import.meta.dirname, "..");
const read = (file) => fs.readFileSync(path.join(root, file), "utf8");
const example = read(".env.example");

/** `NAME=` or `# NAME=` — a documented example, live or commented. */
const documents = (name) => new RegExp(`^\\s*#?\\s*${name}=`, "m").test(example);

test("every variable the planner reads is documented in .env.example", () => {
  const missing = CONFIG_KEYS.filter((key) => !documents(key));
  assert.deepEqual(missing, [], `.env.example does not mention: ${missing.join(", ")}`);
});

test("the page's own variables and the compose knobs are documented too", () => {
  for (const name of [
    "VITE_PLANNER_URL",
    "VITE_PLANNER_KEY",
    "VITE_PLANNER_TIMEOUT_MS",
    "APP_PORT",
    "OLLAMA_TAG",
    "LLM_MODEL",
    "LLM_TIMEOUT_MS",
    "ALLOWED_ORIGINS",
  ]) {
    assert.ok(documents(name), `.env.example is missing ${name}`);
  }
});

test(".env.example holds no values — it is a template", () => {
  const assignments = example
    .split("\n")
    .filter((line) => line.trim() && !line.trim().startsWith("#"))
    .map((line) => line.split("=")[0].trim());
  for (const name of assignments) assert.match(name, /^[A-Z][A-Z0-9_]*$/, `${name} is not a variable name`);
  // the only values that may be set in the template are non-secret defaults and the URL the
  // page is built with by default
  for (const line of example.split("\n").filter((l) => l.trim() && !l.trim().startsWith("#"))) {
    const [name, ...rest] = line.split("=");
    const value = rest.join("=").trim();
    if (!value) continue;
    assert.ok(!/sk-|sb_secret|BEGIN .*PRIVATE KEY|password/i.test(value), `${name} carries something secret-looking`);
  }
});

test("loading the defaults reproduces the documented defaults", () => {
  const config = loadConfig({});
  assert.equal(config.port, CONFIG_DEFAULTS.PORT);
  assert.equal(config.timeoutMs, CONFIG_DEFAULTS.LLM_TIMEOUT_MS);
  assert.equal(config.model, CONFIG_DEFAULTS.LLM_MODEL);
});

test("nothing in src/ or server/ reads process.env outside the config module", () => {
  const files = [];
  const walk = (dir) => {
    for (const entry of fs.readdirSync(path.join(root, dir), { withFileTypes: true })) {
      const rel = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(rel);
      else if (/\.(js|jsx|mjs)$/.test(entry.name)) files.push(rel);
    }
  };
  walk("src");
  walk("server");

  // allowed: the config module itself, the entrypoint (which hands `process.env` to loadConfig
  // exactly once), and the fake model server — a test fixture with its own FAKE_LLM_* knobs,
  // never shipped.
  const allowed = ["server/config.mjs", "server/planner.mjs", path.join("server", "fake-llm.mjs")];
  const offenders = files.filter(
    (file) => !allowed.some((ok) => file.endsWith(ok.replace(/^server[\\/]/, ""))) && /process\.env/.test(read(file)),
  );
  assert.deepEqual(offenders, [], `these read process.env directly: ${offenders.join(", ")}`);
  assert.equal((read("server/planner.mjs").match(/process\.env/g) || []).length, 1, "the entrypoint reads it once");
});

test("a .env file is never committed", () => {
  const gitignore = read(".gitignore");
  assert.match(gitignore, /^\.env$/m);
  assert.match(gitignore, /^\.env\.\*/m);
  assert.match(gitignore, /^!\.env\.example$/m);
});

test("no tracked file carries a private key or a secret-shaped string", () => {
  const files = [".env.example", "README.md", "docker-compose.yml", "deploy/nginx.conf", "server/planner.mjs"];
  const patterns = [/sk-[A-Za-z0-9]{20,}/, /sb_secret_[A-Za-z0-9_-]{10,}/, /-----BEGIN [A-Z ]*PRIVATE KEY-----/];
  for (const file of files) {
    const text = read(file);
    for (const pattern of patterns) assert.doesNotMatch(text, pattern, `${file} looks like it holds a secret`);
  }
});
