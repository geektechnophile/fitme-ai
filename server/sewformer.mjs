/**
 * Optional HTTP adapter for a separately deployed SewFormer reconstruction service.
 *
 * The upstream project is a Python/PyTorch research program, not an HTTP API. This module calls
 * an explicit JSON contract that an operator can implement around their own inference pipeline.
 * The browser never receives the upstream URL or credentials.
 *
 * Browser -> adapter:  POST { image: "data:image/jpeg;base64,…", options: { … } }
 * Adapter -> upstream: POST ${SEWFORMER_BASE_URL}/reconstruct with the same JSON
 * Upstream reply:      { spec: { pattern: { panels, stitches }, … }, model?: string }
 *                      (a bare spec with `pattern` is accepted too)
 */

import { DEBUG_REQUEST_ID, MAX_DEBUG_REPLY_BYTES, sanitizeDebugEntries } from "./diagnostics.mjs";

const IMAGE = /^data:image\/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})$/;
const MAX_REPLY_BYTES = 4 * 1024 * 1024;
const DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const DEBUG_FETCH_TIMEOUT_MS = 5_000;

/** Read a debug reply without allowing an upstream to stream an unbounded response. */
async function readDebugReply(response) {
  if (!response.body) {
    const text = await response.text();
    return Buffer.byteLength(text) <= MAX_DEBUG_REPLY_BYTES ? text : null;
  }
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_DEBUG_REPLY_BYTES) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks.map((chunk) => Buffer.from(chunk))).toString("utf8");
}

export class SewformerError extends Error {
  constructor(code, status, detail, hint = "", extra = {}) {
    super(detail);
    this.name = "SewformerError";
    this.code = code;
    this.status = status;
    this.hint = hint;
    Object.assign(this, extra);
  }
}

function hasImageSignature(bytes, kind) {
  if (kind === "png") {
    return bytes.length >= 8 && bytes.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]));
  }
  if (kind === "jpeg") return bytes.length >= 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
  return bytes.length >= 12 && bytes.subarray(0, 4).toString("ascii") === "RIFF" && bytes.subarray(8, 12).toString("ascii") === "WEBP";
}

/** Validate and measure a browser-produced image data URL without retaining another copy. */
export function inspectImage(image, maxBytes = DEFAULT_MAX_IMAGE_BYTES) {
  if (typeof image !== "string" || !image) {
    throw new SewformerError("bad_image", 400, "an RGB image data URL is required", "choose a PNG, JPEG or WebP photo");
  }
  if (image.length > Math.ceil((maxBytes * 4) / 3) + 1024) {
    throw new SewformerError("image_too_large", 413, `the image is larger than ${maxBytes} bytes`, "choose a smaller photo");
  }
  const match = IMAGE.exec(image);
  if (!match) {
    throw new SewformerError("bad_image", 400, "the image must be a base64 PNG, JPEG or WebP data URL", "choose a PNG, JPEG or WebP photo");
  }
  const bytes = Buffer.from(match[2], "base64");
  if (!bytes.length) throw new SewformerError("bad_image", 400, "the image is empty", "choose a PNG, JPEG or WebP photo");
  if (bytes.length > maxBytes) {
    throw new SewformerError("image_too_large", 413, `the image is larger than ${maxBytes} bytes`, "choose a smaller photo");
  }
  if (!hasImageSignature(bytes, match[1])) {
    throw new SewformerError("bad_image", 400, "the image content does not match its PNG, JPEG or WebP type", "choose a valid photo, not a renamed file");
  }
  return { dataUrl: image, bytes: bytes.length, mimeType: `image/${match[1]}` };
}

/** Reject malformed specs before they reach the browser's decoder. */
export function validateSpec(spec) {
  const invalid = () => new SewformerError(
    "sewformer_invalid_response",
    502,
    "the SewFormer response has an invalid pattern spec",
    "expected closed panels, valid edges and stitch pairs from the upstream service",
  );
  const pattern = spec?.pattern || spec;
  const panels = pattern?.panels;
  if (!spec || typeof spec !== "object" || !pattern || typeof pattern !== "object" || !panels || typeof panels !== "object" || Array.isArray(panels)) throw invalid();
  const entries = Object.entries(panels);
  if (!entries.length || entries.length > 200) throw invalid();
  let edgeCount = 0;
  for (const [, panel] of entries) {
    if (!panel || !Array.isArray(panel.vertices) || !Array.isArray(panel.edges) || panel.vertices.length < 3 || panel.edges.length < 3 || panel.vertices.length > 1000 || panel.edges.length > 1000) throw invalid();
    edgeCount += panel.edges.length;
    if (edgeCount > 4000) throw invalid();
    if (panel.vertices.some((point) => !Array.isArray(point) || point.length < 2 || !point.slice(0, 2).every((n) => Number.isFinite(Number(n))))) throw invalid();
    for (const edge of panel.edges) {
      if (!edge || !Array.isArray(edge.endpoints) || edge.endpoints.length !== 2 || !edge.endpoints.every((id) => Number.isInteger(id) && id >= 0 && id < panel.vertices.length)) throw invalid();
      if (edge.curvature && (!Array.isArray(edge.curvature) || edge.curvature.length < 2 || !edge.curvature.slice(0, 2).every((n) => Number.isFinite(Number(n))))) throw invalid();
    }
  }
  if (pattern.stitches !== undefined && !Array.isArray(pattern.stitches)) throw invalid();
  for (const pair of pattern.stitches || []) {
    if (!Array.isArray(pair) || pair.length !== 2) throw invalid();
    for (const side of pair) {
      const panel = panels[side?.panel];
      if (!panel || !Number.isInteger(side.edge) || side.edge < 0 || side.edge >= panel.edges.length) throw invalid();
    }
  }
  return spec;
}

/**
 * @param {object} options
 * @param {object} options.config validated planner config
 * @param {Function} [options.fetchImpl] injectable transport
 * @param {object} [options.logger] structured logger
 */
export function createSewformerReconstructor({ config, fetchImpl = globalThis.fetch, logger = null } = {}) {
  const settings = config?.sewformer || {};
  const enabled = Boolean(settings.upstream);
  const timeoutMs = settings.timeoutMs || 120000;
  const maxImageBytes = settings.maxImageBytes || DEFAULT_MAX_IMAGE_BYTES;

  const health = () => ({ ok: true, service: "sewformer-adapter", configured: enabled });

  async function reconstruct(image, options = {}, { requestId } = {}) {
    const inspected = inspectImage(image, maxImageBytes);
    if (!enabled) {
      throw new SewformerError(
        "sewformer_not_configured",
        503,
        "the SewFormer upstream adapter is not configured",
        "set SEWFORMER_BASE_URL to a running reconstruction service, or use the labelled local preview",
      );
    }
    if (typeof fetchImpl !== "function") {
      throw new SewformerError("sewformer_unavailable", 503, "no HTTP transport is available", "check the planner runtime");
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let response;
    let text;
    try {
      response = await fetchImpl(`${settings.upstream}/reconstruct`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(requestId && DEBUG_REQUEST_ID.test(requestId) ? { "X-Request-Id": requestId } : {}),
          ...(settings.apiKey ? { Authorization: `Bearer ${settings.apiKey}` } : {}),
        },
        body: JSON.stringify({ image: inspected.dataUrl, options }),
        signal: controller.signal,
      });
      text = await response.text();
    } catch (error) {
      if (error?.name === "AbortError") {
        throw new SewformerError("timeout", 504, "the SewFormer service did not answer in time", "try a smaller image or increase SEWFORMER_TIMEOUT_MS");
      }
      throw new SewformerError("sewformer_unavailable", 503, "the SewFormer service is unreachable", "check SEWFORMER_BASE_URL and the service logs");
    } finally {
      clearTimeout(timer);
    }

    if (!response.ok) {
      logger?.warn?.("SewFormer upstream rejected a reconstruction", { status: response.status });
      throw new SewformerError(
        "sewformer_upstream",
        502,
        "the SewFormer service could not reconstruct this photo",
        "check the upstream service logs",
        { upstreamStatus: response.status },
      );
    }
    if (Buffer.byteLength(text) > MAX_REPLY_BYTES) {
      throw new SewformerError("sewformer_invalid_response", 502, "the SewFormer response is too large", "check the upstream response contract");
    }

    let body;
    try {
      body = JSON.parse(text);
    } catch {
      throw new SewformerError("sewformer_invalid_response", 502, "the SewFormer service returned non-JSON", "check the upstream response contract");
    }
    const spec = body?.spec || body?.data?.spec || (body?.pattern ? body : body?.data?.pattern ? body.data : null);
    validateSpec(spec);

    return {
      spec,
      model: String(body?.model || body?.data?.model || "sewformer-upstream").slice(0, 200),
      upstreamRequestId: typeof body?.requestId === "string" ? body.requestId.slice(0, 80) : undefined,
    };
  }

  /** Fetch only the adapter's bounded, request-scoped debug journal; never return its URL or body. */
  async function debug(requestId) {
    const empty = { configured: enabled, available: false, found: false, entries: [], truncated: false };
    if (!enabled || typeof fetchImpl !== "function") return empty;
    if (!DEBUG_REQUEST_ID.test(requestId || "")) {
      throw new SewformerError("bad_request", 400, "a valid debug requestId is required");
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), DEBUG_FETCH_TIMEOUT_MS);
    try {
      const response = await fetchImpl(`${settings.upstream}/debug?requestId=${encodeURIComponent(requestId)}`, {
        headers: {
          Accept: "application/json",
          "X-Request-Id": requestId,
          ...(settings.apiKey ? { Authorization: `Bearer ${settings.apiKey}` } : {}),
        },
        signal: controller.signal,
      });
      if (!response.ok) {
        logger?.warn?.("SewFormer debug details unavailable", { status: response.status });
        return { ...empty, upstreamStatus: response.status };
      }
      const text = await readDebugReply(response);
      if (text === null) return { ...empty, invalidReply: true };
      let body;
      try {
        body = JSON.parse(text);
      } catch {
        return { ...empty, invalidReply: true };
      }
      if (body?.requestId !== requestId || !Array.isArray(body.entries)) return { ...empty, invalidReply: true };
      const clean = sanitizeDebugEntries(body.entries, { sourcePrefix: "adapter" });
      return {
        configured: true,
        available: true,
        found: body.found === true,
        entries: clean.entries,
        truncated: clean.truncated || body.truncated === true,
      };
    } catch (error) {
      const reason = error?.name === "AbortError" ? "timeout" : "unavailable";
      logger?.warn?.("SewFormer debug details unavailable", { reason });
      return { ...empty, unavailableReason: reason };
    } finally {
      clearTimeout(timer);
    }
  }

  return { health, reconstruct, debug, configured: enabled };
}

export default createSewformerReconstructor;
