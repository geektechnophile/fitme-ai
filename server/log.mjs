/**
 * Structured logging: one line per event, a correlation id on everything a request touches, and
 * secrets redacted before they can reach a log sink.
 *
 * Two formats, because two readers:
 *
 *   pretty  `2026-01-04T10:22:31.004Z  info   [loomspire-planner] plan drafted  { requestId, ms }`
 *           for a human watching `npm run planner`
 *   json    `{"ts":"…","level":"info","service":"…","msg":"plan drafted","requestId":"…","ms":812}`
 *           for anything that collects logs; the default when NODE_ENV=production
 *
 * Redaction is by key (`apiKey`, `authorization`, `cookie`, `token`, `secret`, `password`, …) and
 * by value pattern (`Bearer …`, `sk-…`, `sb_secret_…`), and it applies to nested objects,
 * arrays and error messages. `LLM_API_KEY` is never passed to the logger at all — see
 * `config.apiKey`, which is only ever read by the upstream call.
 */

const LEVELS = { debug: 10, info: 20, warn: 30, error: 40 };

const SECRET_KEY = /(api[-_]?key|authorization|cookie|password|secret|token|bearer)/i;
const SECRET_VALUE = /(bearer\s+)[A-Za-z0-9._~+/=-]{8,}|(\bsk-[A-Za-z0-9_-]{8,})|(\bsb_(?:secret|publishable)_[A-Za-z0-9_-]{8,})/gi;

export const REDACTED = "[redacted]";

const scrubString = (value) =>
  String(value).replace(SECRET_VALUE, (match, bearer) => (bearer ? `${bearer}${REDACTED}` : REDACTED));

/**
 * Deep copy with secrets removed. Depth and array length are bounded so a pathological payload
 * cannot turn a log call into a memory event.
 */
export function redact(value, depth = 0) {
  if (value === null || value === undefined) return value;
  if (depth > 6) return "[depth]";
  if (typeof value === "string") return scrubString(value);
  if (typeof value === "number" || typeof value === "boolean") return value;
  if (typeof value === "bigint") return String(value);
  if (typeof value === "function") return "[function]";
  if (value instanceof Error) {
    return { name: value.name, message: scrubString(value.message), code: value.code };
  }
  if (Array.isArray(value)) return value.slice(0, 50).map((item) => redact(item, depth + 1));
  if (typeof value === "object") {
    const out = {};
    for (const [key, item] of Object.entries(value)) {
      out[key] = SECRET_KEY.test(key) ? REDACTED : redact(item, depth + 1);
    }
    return out;
  }
  return String(value);
}

/**
 * @param {object} options
 * @param {string} options.service
 * @param {string} [options.version]
 * @param {"debug"|"info"|"warn"|"error"} [options.level]
 * @param {"json"|"pretty"} [options.format]
 * @param {(line: string) => void} [options.write]  sink; defaults to stdout
 * @param {() => number} [options.now]
 * @param {Record<string, unknown>} [options.bindings]  fields on every line (e.g. service)
 */
export function createLogger({
  service = "service",
  version = "",
  level = "info",
  format = "pretty",
  write = (line) => process.stdout.write(`${line}\n`),
  now = () => Date.now(),
  bindings = {},
} = {}) {
  const threshold = LEVELS[level] ?? LEVELS.info;

  const emit = (levelName, msg, fields = {}) => {
    if ((LEVELS[levelName] ?? 0) < threshold) return;
    const safe = redact({ ...bindings, ...fields });
    const record = {
      ts: new Date(now()).toISOString(),
      level: levelName,
      service,
      ...(version ? { version } : {}),
      msg: scrubString(msg),
      ...safe,
    };
    if (format === "json") {
      write(JSON.stringify(record));
      return;
    }
    const { ts, level: _lvl, service: _svc, version: _ver, msg: _msg, ...rest } = record;
    const tail = Object.keys(rest).length ? `  ${JSON.stringify(rest)}` : "";
    write(`${ts}  ${levelName.padEnd(5)} [${service}] ${scrubString(msg)}${tail}`);
  };

  const logger = {
    level,
    format,
    service,
    version,
    debug: (msg, fields) => emit("debug", msg, fields),
    info: (msg, fields) => emit("info", msg, fields),
    warn: (msg, fields) => emit("warn", msg, fields),
    error: (msg, fields) => emit("error", msg, fields),
    /** A logger that carries extra bindings on every line — a request id, a route. */
    child(extra = {}) {
      return createLogger({ service, version, level, format, write, now, bindings: { ...bindings, ...extra } });
    },
  };
  return logger;
}

/** A silent logger, for tests that assert behaviour rather than output. */
export function nullLogger() {
  const noop = () => {};
  const logger = { level: "error", format: "json", service: "null", version: "", debug: noop, info: noop, warn: noop, error: noop };
  logger.child = () => logger;
  return logger;
}
