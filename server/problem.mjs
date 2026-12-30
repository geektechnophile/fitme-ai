/**
 * Error responses: RFC 9457 Problem Details, plus the fields this API already published.
 *
 *   {
 *     "type": "https://loomspire.dev/problems/model_missing",
 *     "title": "Model not pulled",
 *     "status": 503,
 *     "detail": "the configured model is not on the upstream server",
 *     "code": "model_missing",              // the stable machine handle (unchanged)
 *     "error": "model not pulled",           // kept for clients written against v0.1
 *     "hint": "ollama pull qwen2.5:…",       // actionable, never a stack trace
 *     "instance": "/plan",
 *     "requestId": "req_…"
 *   }
 *
 * Clients keep working because `code` and `error` are still here; new ones get a standard body
 * with a stable `type`. Internal detail — upstream URLs, upstream response bodies, stack traces —
 * goes to the log with the request id and never into the response.
 */

export const PROBLEM_BASE = "https://loomspire.dev/problems";

const TITLES = {
  not_found: "Not found",
  method_not_allowed: "Method not allowed",
  unsupported_media_type: "Unsupported media type",
  bad_body: "Malformed request body",
  bad_request: "Invalid request",
  no_brief: "No brief",
  too_large: "Request body too large",
  image_too_large: "Image too large",
  bad_image: "Invalid image",
  sewformer_not_configured: "SewFormer service not configured",
  sewformer_unavailable: "SewFormer service unavailable",
  sewformer_upstream: "SewFormer upstream error",
  sewformer_invalid_response: "Invalid SewFormer response",
  rate: "Rate limited",
  model_missing: "Model not pulled",
  not_json: "Model did not answer with JSON",
  upstream: "Upstream model error",
  upstream_json: "Upstream model error",
  timeout: "Upstream model timed out",
  not_ready: "Not ready",
  origin_not_allowed: "Origin not allowed",
  unauthorized: "Unauthorized",
  internal: "Internal error",
};

export const titleFor = (code) => TITLES[code] || "Request failed";

/**
 * @param {object} options
 * @param {string} options.code stable machine handle
 * @param {number} options.status HTTP status
 * @param {string} [options.detail] what happened, in one safe sentence
 * @param {string} [options.hint] what the operator can do about it
 * @param {string} [options.instance] request path
 * @param {string} [options.requestId]
 * @param {Record<string, unknown>} [options.extra] published fields (e.g. `models`)
 */
export function problemBody({ code, status, detail, hint, instance, requestId, extra = {} }) {
  const title = titleFor(code);
  return {
    type: `${PROBLEM_BASE}/${code}`,
    title,
    status,
    detail: detail || title,
    code,
    // v0.1 compatibility: the same message under the key the first clients read
    error: detail || title,
    ...(hint ? { hint } : {}),
    ...(instance ? { instance } : {}),
    ...(requestId ? { requestId } : {}),
    ...extra,
  };
}

/** Headers every response carries, whatever its status. */
export const SECURITY_HEADERS = Object.freeze({
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "Cross-Origin-Resource-Policy": "same-origin",
  // this is an API: nothing here is worth caching, and a cached plan would be a stale plan
  "Cache-Control": "no-store",
});

export function sendJson(res, status, body, headers = {}) {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    ...SECURITY_HEADERS,
    ...headers,
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(payload),
  });
  res.end(payload);
}

export function sendProblem(res, status, options, headers = {}) {
  const body = problemBody({ ...options, status });
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    ...SECURITY_HEADERS,
    ...headers,
    "Content-Type": "application/problem+json; charset=utf-8",
    "Content-Length": Buffer.byteLength(payload),
  });
  res.end(payload);
}
