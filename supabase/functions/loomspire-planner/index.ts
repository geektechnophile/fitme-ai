// Loomspire planner — Supabase Edge Function (Deno).
//
// The pattern agent's brain, server-side. The browser never holds a model key: it posts a
// structured *brief* (garment, body, layer, fabric, engine) and this function composes the
// prompt, calls the model, and returns the JSON plan contract the agent validates.
//
// Deliberate design choices:
//   * The caller cannot send arbitrary prompts — only a `brief` object. That keeps this from
//     becoming a general-purpose model proxy on your account.
//   * The system contract lives here (and in src/agents/patternAgent.js); the two must agree.
//   * Answers are forced to JSON, and the first JSON object is extracted defensively.
//   * `GET` returns a health/diagnostic object (`hasKey`) so deployment can be verified
//     without spending a token; `POST` returns 503 `missing_key` until the secret is set,
//     which the client treats as "fall back to the deterministic mock".
//
// Secrets (Supabase dashboard → Edge Functions → Secrets, or `supabase secrets set`):
//   LLM_API_KEY   required — provider key, never seen by the browser
//   LLM_MODEL     optional — default "gpt-4o-mini"
//   LLM_BASE_URL  optional — default "https://api.openai.com/v1" (any OpenAI-compatible API)
//   ALLOWED_ORIGINS optional — comma-separated origins; default "*"

const VERSION = "0.1.0";

const SYSTEM = [
  "You are Loomspire's pattern planner.",
  "Answer with one JSON object only:",
  '{"engine":string,"kind":string,"style":string,"adjust":{"ease_cm":number,"sa_cm":number},',
  '"expect":string[],"rationale":string,"confidence":number}.',
  "No prose, no markdown. Numbers are centimetres.",
  "ease_cm must be between 0 and 24, sa_cm between 0 and 3.",
  "An outer layer needs at least 10 cm of wearing ease; an inner layer at least 4.",
  "Choose kind from the brief's candidates — that garment is what gets cut.",
  "The rationale is one short sentence.",
].join(" ");

const MAX_BRIEF = 8 * 1024;

function cors(origin: string, allowed: string) {
  const list = allowed.split(",").map((s) => s.trim()).filter(Boolean);
  const allow = allowed.trim() === "*" || list.includes(origin) ? origin || "*" : list[0] || "*";
  return {
    "Access-Control-Allow-Origin": allow,
    "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Vary": "Origin",
  };
}

/** FNV-1a, matching the client's hash so logs on both sides line up. */
function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const tokens = (text: string) => Math.max(1, Math.round(text.length / 3.6));

/** Pulls the first balanced JSON object out of a model answer. */
function extractJson(text: string): string | null {
  const start = text.indexOf("{");
  if (start < 0) return null;
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let i = start; i < text.length; i += 1) {
    const ch = text[i];
    if (inString) {
      if (escaped) escaped = false;
      else if (ch === "\\") escaped = true;
      else if (ch === '"') inString = false;
      continue;
    }
    if (ch === '"') inString = true;
    else if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) return text.slice(start, i + 1);
    }
  }
  return null;
}

/** Best-effort per-instance rate limit: 20 planner calls a minute per client address. */
const WINDOW_MS = 60_000;
const LIMIT = 20;
const hits = new Map<string, number[]>();
function rateLimited(ip: string): boolean {
  const now = Date.now();
  const list = (hits.get(ip) || []).filter((t) => now - t < WINDOW_MS);
  list.push(now);
  hits.set(ip, list);
  if (hits.size > 500) hits.clear();
  return list.length > LIMIT;
}

Deno.serve(async (req: Request) => {
  const origin = req.headers.get("origin") || "";
  const headers = {
    ...cors(origin, Deno.env.get("ALLOWED_ORIGINS") ?? "*"),
    "Content-Type": "application/json",
  };

  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers });

  const apiKey = Deno.env.get("LLM_API_KEY") ?? "";
  const model = Deno.env.get("LLM_MODEL") ?? "gpt-4o-mini";
  const baseUrl = (Deno.env.get("LLM_BASE_URL") ?? "https://api.openai.com/v1").replace(/\/$/, "");

  if (req.method === "GET") {
    return new Response(
      JSON.stringify({ ok: true, function: "loomspire-planner", version: VERSION, model, hasKey: Boolean(apiKey) }),
      { status: 200, headers }
    );
  }

  if (req.method !== "POST") {
    return new Response(JSON.stringify({ error: "method not allowed", code: "method" }), { status: 405, headers });
  }

  // A key header is required, but it is the project's *publishable* key: it is public by
  // design. It stops a stray browser tab from finding an open endpoint; the rate limit
  // above is the real guard.
  const sentKey = req.headers.get("apikey") || (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!sentKey) {
    return new Response(JSON.stringify({ error: "apikey header required", code: "apikey" }), { status: 401, headers });
  }

  const ip = req.headers.get("x-forwarded-for")?.split(",")[0].trim() || "unknown";
  if (rateLimited(ip)) {
    return new Response(JSON.stringify({ error: "rate limited", code: "rate" }), { status: 429, headers });
  }

  if (!apiKey) {
    return new Response(
      JSON.stringify({ error: "planner has no model key configured", code: "missing_key", hasKey: false }),
      { status: 503, headers }
    );
  }

  let body: { brief?: unknown; pass?: number } = {};
  try {
    const raw = await req.text();
    if (raw.length > MAX_BRIEF) throw new Error("brief too large");
    body = JSON.parse(raw || "{}");
  } catch (error) {
    return new Response(JSON.stringify({ error: String(error), code: "bad_body" }), { status: 400, headers });
  }
  if (!body.brief || typeof body.brief !== "object") {
    return new Response(JSON.stringify({ error: "brief object required", code: "no_brief" }), { status: 400, headers });
  }

  const user = JSON.stringify(body.brief);
  const system = body.pass ? `${SYSTEM} A previous answer was rejected; answer strictly.` : SYSTEM;
  const started = Date.now();

  let payload: any;
  try {
    const upstream = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({
        model,
        temperature: 0,
        max_tokens: 400,
        response_format: { type: "json_object" },
        messages: [
          { role: "system", content: system },
          { role: "user", content: user },
        ],
      }),
    });
    const text = await upstream.text();
    if (!upstream.ok) {
      return new Response(JSON.stringify({ error: `upstream ${upstream.status}: ${text.slice(0, 200)}`, code: "upstream" }), {
        status: 502,
        headers,
      });
    }
    payload = JSON.parse(text);
  } catch (error) {
    return new Response(JSON.stringify({ error: String(error), code: "upstream" }), { status: 502, headers });
  }

  const answer = payload?.choices?.[0]?.message?.content ?? "";
  const json = extractJson(answer);
  if (!json) {
    return new Response(JSON.stringify({ error: "model did not answer with JSON", code: "not_json" }), { status: 502, headers });
  }

  const usage = {
    prompt_tokens: payload?.usage?.prompt_tokens ?? tokens(system + user),
    completion_tokens: payload?.usage?.completion_tokens ?? tokens(json),
  };

  return new Response(
    JSON.stringify({
      text: json,
      usage,
      hash: hash(json),
      model: payload?.model ?? model,
      provider: "supabase-edge",
      latency: Date.now() - started,
      version: VERSION,
    }),
    { status: 200, headers }
  );
});
