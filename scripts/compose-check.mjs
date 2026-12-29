#!/usr/bin/env node
/**
 * `npm run compose:check` — the compose file, read the way compose reads it.
 *
 * Two bugs live in this file and nowhere else, because nothing else parses it:
 *
 *   1. a variable with no default — `${LLM_MODEL}` — which compose fills with "" and reports only
 *      as `WARN[0000] The "LLM_MODEL" variable is not set. Defaulting to a blank string.` before
 *      scrolling away. The container then runs `ollama pull ""`;
 *   2. the same variable written twice with different defaults, so the puller and the planner
 *      disagree about which model the stack is for.
 *
 * So: no `${VAR}` without a default, and the model tag is defined once, in `x-model`, and
 * referenced by both services that care. No Docker, no YAML library, no network — the rules are
 * about how the text is substituted, which is a textual question.
 *
 *   npm run compose:check
 */

import fs from "node:fs";

const path = "docker-compose.yml";
const text = fs.readFileSync(path, "utf8");
const lines = text.split("\n");

const out = [];
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  process.exitCode = 1;
};
const pass = (message) => out.push(`PASS  ${message}`);

const strip = (line) => line.replace(/\s+#.*$/, "");
const isComment = (line) => /^\s*#/.test(line);

/* ------------------------------------------------------------ 1. every ${VAR} has a default */
// `$$` is compose escaping a literal dollar for the shell, and `${VAR:?message}` is a deliberate
// hard stop — both are fine. A bare substitution is not.
const bare = [];
lines.forEach((line, i) => {
  if (isComment(line)) return;
  const body = strip(line).replace(/\$\$/g, "\u0000");
  const hits = [...body.matchAll(/\$\{?([A-Za-z_][A-Za-z0-9_]*)([^}]*)\}?/g)];
  for (const [whole, name, rest] of hits) {
    const guarded = /^(:?[-?])/.test(rest || "");
    if (!guarded) bare.push(`${path}:${i + 1} ${name} → ${whole.trim()}`);
  }
});
if (bare.length) fail(`a variable with no default would be substituted as an empty string:\n        ${bare.join("\n        ")}`);
else pass("every ${VAR} in docker-compose.yml carries a default (or an explicit :? guard)");

/* ------------------------------------------------ 2. the model tag is defined exactly once */
const anchor = lines.find((line) => /^x-model:\s*&model\s+\S/.test(line));
if (!anchor) {
  fail("no `x-model: &model` — the model tag has no single definition");
} else {
  pass(`the model tag is defined once: ${anchor.replace(/^x-model:\s*&model\s+/, "").trim()}`);
  const refs = lines.filter((line) => /^\s*LLM_MODEL:\s*\*model\s*$/.test(line)).length;
  if (refs === 2) pass("both the puller and the planner read that one definition");
  else fail(`LLM_MODEL: *model is referenced ${refs}× — the puller and the planner must both use it`);
}

/* ---------------------------------------- 3. the fallback of the model tag is a real ollama tag */
{
  const fallback = (anchor?.match(/\$\{LLM_MODEL:-([^}]+)\}/) || [])[1];
  const realTag = /^[a-z0-9][a-z0-9._-]*:[a-z0-9._-]+$/i.test(fallback || "");
  if (fallback && realTag) pass(`the default model tag is fully qualified: ${fallback}`);
  else fail(`the default model tag is not a name:tag pair (${fallback || "missing"})`);
}

/* ------------------------------------ 4. the one-shot pull is never wired to run forever again */
{
  const pullBlock = text.slice(text.indexOf("model-pull:"), text.indexOf("planner:"));
  if (/restart:\s*["']?no["']?/.test(pullBlock)) pass("the model-pull job is one-shot (restart: no)");
  else fail("model-pull must not restart: it is a one-shot pull");

  if (/entrypoint:[\s\S]*ollama pull "?\$\$LLM_MODEL/.test(pullBlock)) {
    pass("the pull reads the tag at run time ($$LLM_MODEL), so a blank parse can never reach ollama");
  } else fail("the pull command must pass the tag at run time ($$LLM_MODEL), not at parse time");
}

console.log("[compose] the local stack, read the way compose reads it");
console.log(out.join("\n"));
console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
process.exit(process.exitCode || 0);
