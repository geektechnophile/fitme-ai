#!/usr/bin/env node
/**
 * A stand-in for the model server, for tests and for demos on a machine with no model.
 *
 * Speaks just enough of the OpenAI chat-completions surface for `server/planner.mjs`, and answers
 * with a *well-shaped* plan that reflects the brief it was given (outer layer gets more ease, a
 * fitted kind gets darts in `expect`). It is not a model and does not pretend to be: it exists so
 * `npm run planner:check` can prove the whole chain — browser transport → planner → "upstream" —
 * over real HTTP.
 *
 *   node server/fake-llm.mjs            # port 8799
 *   FAKE_LLM_PORT=9000 node server/fake-llm.mjs
 *
 * Faults for testing, by header or query:
 *   ?mode=prose    → answers in prose (the planner must reject it)
 *   ?mode=slow     → never answers in time (planner must time out)
 *   ?mode=500      → answers 500 (planner must report upstream)
 */

import http from "node:http";

const port = Number(process.env.FAKE_LLM_PORT || 8799);
const defaultMode = process.env.FAKE_LLM_MODE || "";

function planFor(brief, mode) {
  if (mode === "prose") return "I would cut this coat with a bit more room, maybe twelve centimetres, and use a firmer interfacing.";
  const outer = brief?.layer === "outer";
  const shortlist = Array.isArray(brief?.candidates) ? brief.candidates.map((c) => c.kind || c).filter(Boolean) : [];
  const kind = shortlist.length ? shortlist[0] : brief?.kind || "garment";
  const fitted = /dress|vest|skirt|trousers|jumpsuit/.test(String(kind));
  return JSON.stringify({
    engine: brief?.engine || "atelier",
    kind,
    style: outer ? "relaxed" : "classic",
    adjust: { ease_cm: outer ? 12 : 6, sa_cm: outer ? 1.5 : 1 },
    expect: fitted ? ["closed", "min-size", "darts", "ease-floor"] : ["closed", "min-size", "notches", "balance", "ease-floor"],
    rationale: `${kind} in ${brief?.fabric || "cloth"} → ${outer ? "room for layering" : "close to the body"}`,
    confidence: 0.82,
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", "http://localhost");
  const mode = url.searchParams.get("mode") || defaultMode;

  if (req.method === "GET" && url.pathname.endsWith("/models")) {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ object: "list", data: [{ id: "fake-planner-1", object: "model" }] }));
    return;
  }

  if (mode === "slow") {
    await new Promise((r) => setTimeout(r, 60_000));
  }
  if (mode === "500") {
    res.writeHead(500, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "upstream exploded" }));
    return;
  }

  let raw = "";
  for await (const chunk of req) raw += chunk;
  let body = {};
  try {
    body = JSON.parse(raw || "{}");
  } catch {
    /* ignore */
  }
  const userMessage = (body.messages || []).find((m) => m.role === "user")?.content || "{}";
  let brief = {};
  try {
    brief = JSON.parse(userMessage);
  } catch {
    /* ignore */
  }

  const content = planFor(brief, mode);
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(
    JSON.stringify({
      id: "chatcmpl-fake",
      object: "chat.completion",
      model: "fake-planner-1",
      choices: [{ index: 0, message: { role: "assistant", content }, finish_reason: "stop" }],
      usage: { prompt_tokens: 180, completion_tokens: 70, total_tokens: 250 },
    })
  );
});

server.listen(port, "0.0.0.0", () => {
  console.log(`[fake-llm] listening on :${port} (OpenAI-compatible, not a model)`);
});
