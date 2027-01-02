/** Client-side process log ring buffer for the unified trace (Copy Logs).
 *
 * Zero imports — deliberately dependency-free (and Three.js-free, so the
 * Workspace/Studio chunks stay light; tools/check-chunks.mjs guards it).
 * A 500-entry ring indexed by job_id / trace_id / feature captures API
 * calls (via the workspaceApi fetch wrappers), unified-stream SSE
 * events, UI actions and window errors. Everything is redacted before
 * it is stored or copied: tokens, Authorization headers, api keys and
 * database URLs never reach a log line. */

export type ProcessLogLevel = 'DEBUG' | 'INFO' | 'WARN' | 'ERROR';

export interface ProcessLogEntry {
  seq: number;
  ts: string;
  level: ProcessLogLevel;
  component: string;
  operation: string;
  feature?: string;
  job_id?: string;
  trace_id?: string;
  run_id?: string;
  message: string;
  duration_ms?: number;
  status_code?: number;
  meta?: Record<string, unknown>;
}

export interface ProcessLogFilter {
  jobId?: string;
  traceId?: string;
  feature?: string;
  levelMin?: ProcessLogLevel;
}

const LEVEL_ORDER: Record<ProcessLogLevel, number> = { DEBUG: 0, INFO: 1, WARN: 2, ERROR: 3 };
export const RING_CAPACITY = 500;

const SECRET_PATTERNS: RegExp[] = [
  /([?&](?:token|access_token|api_key|password)=)[^&\s'"]+/gi,
  /(Authorization\s*[:=]\s*(?:Bearer|Basic)\s+)[^\s'"]+/gi,
  /((?:api_key|apikey|password|passwd|secret|access_token)\s*[:=]\s*)[^\s'",;}]+/gi,
  /(postgres(?:ql)?:\/\/)[^/\s'"]+/gi,
  /((?:SUPABASE_DB_URL|DATABASE_URL)\s*=\s*)[^\s'"]+/g,
];

/** Scrub credentials from any text that might enter a log line. */
export function redactSensitive(text: unknown): string {
  let out = String(text ?? '');
  for (const pattern of SECRET_PATTERNS) out = out.replace(pattern, '$1REDACTED');
  return out;
}

function sanitizePath(url: string): string {
  return redactSensitive(url).slice(0, 300);
}

function redactMeta(meta?: Record<string, unknown>): Record<string, unknown> | undefined {
  if (!meta) return undefined;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(meta).slice(0, 20)) {
    out[k] = typeof v === 'string' ? redactSensitive(v).slice(0, 500) : v;
  }
  return out;
}

export class ProcessLogRing {
  private entries: ProcessLogEntry[] = [];
  private byJob = new Map<string, ProcessLogEntry[]>();
  private byTrace = new Map<string, ProcessLogEntry[]>();
  private byFeature = new Map<string, ProcessLogEntry[]>();
  private listeners = new Set<() => void>();
  private seq = 0;

  push(partial: Omit<ProcessLogEntry, 'seq' | 'ts'> & { ts?: string }): ProcessLogEntry {
    const entry: ProcessLogEntry = {
      ...partial,
      seq: ++this.seq,
      ts: partial.ts ?? new Date().toISOString(),
      level: LEVEL_ORDER[partial.level] !== undefined ? partial.level : 'INFO',
      component: redactSensitive(partial.component).slice(0, 60),
      operation: redactSensitive(partial.operation).slice(0, 240),
      feature: partial.feature ? redactSensitive(partial.feature).slice(0, 60) : undefined,
      job_id: partial.job_id || undefined,
      trace_id: partial.trace_id || undefined,
      run_id: partial.run_id || undefined,
      message: redactSensitive(partial.message).slice(0, 500),
      meta: redactMeta(partial.meta),
    };
    this.entries.push(entry);
    this.index(entry);
    if (this.entries.length > RING_CAPACITY) {
      this.entries.splice(0, this.entries.length - RING_CAPACITY);
      this.rebuildIndexes();
    }
    for (const fn of [...this.listeners]) {
      try { fn(); } catch { /* a broken listener must not break logging */ }
    }
    return entry;
  }

  private index(entry: ProcessLogEntry): void {
    const add = (map: Map<string, ProcessLogEntry[]>, key?: string) => {
      if (!key) return;
      const list = map.get(key);
      if (list) list.push(entry);
      else map.set(key, [entry]);
    };
    add(this.byJob, entry.job_id);
    add(this.byTrace, entry.trace_id);
    add(this.byFeature, entry.feature);
  }

  private rebuildIndexes(): void {
    this.byJob.clear();
    this.byTrace.clear();
    this.byFeature.clear();
    for (const entry of this.entries) this.index(entry);
  }

  query(filter: ProcessLogFilter = {}): ProcessLogEntry[] {
    let base = this.entries;
    if (filter.jobId) base = this.byJob.get(filter.jobId) ?? [];
    else if (filter.traceId) base = this.byTrace.get(filter.traceId) ?? [];
    else if (filter.feature) base = this.byFeature.get(filter.feature) ?? [];
    const min = filter.levelMin ? LEVEL_ORDER[filter.levelMin] : 0;
    // A job/trace scope is already precise: feature stays advisory there
    // (most api entries carry no feature tag). Feature only narrows when
    // it is the primary scope.
    const scoped = Boolean(filter.jobId || filter.traceId);
    return base.filter(e =>
      (!filter.jobId || e.job_id === filter.jobId) &&
      (!filter.traceId || e.trace_id === filter.traceId) &&
      (!filter.feature || scoped || e.feature === filter.feature) &&
      LEVEL_ORDER[e.level] >= min);
  }

  snapshot(): ProcessLogEntry[] {
    return [...this.entries];
  }

  subscribe(fn: () => void): () => void {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  }

  clear(): void {
    this.entries = [];
    this.rebuildIndexes();
    for (const fn of [...this.listeners]) {
      try { fn(); } catch { /* ignore */ }
    }
  }

  get size(): number {
    return this.entries.length;
  }
}

/** The one client ring buffer for the whole session. */
export const processLogs = new ProcessLogRing();

/** Job id embedded in job-scoped API paths (`/api/jobs/<id>/…`,
 * `/api/stages/<id>/…`), so api entries index under their job. */
export function jobIdFromPath(path: string): string | undefined {
  const m = /^\/api\/(?:jobs|stages)\/([A-Za-z0-9_-]+)/.exec(path.split('?')[0] ?? path);
  return m?.[1];
}

export function recordApi(input: {
  method: string; path: string; status?: number; durationMs?: number;
  traceId?: string | null; error?: string; feature?: string; jobId?: string;
}): ProcessLogEntry {
  try {
    const status = input.status;
    const level: ProcessLogLevel = input.error || (status !== undefined && status >= 500)
      ? 'ERROR' : status !== undefined && status >= 400 ? 'WARN' : 'INFO';
    return processLogs.push({
      level, component: 'api',
      operation: `${input.method.toUpperCase()} ${sanitizePath(input.path)}`,
      job_id: input.jobId ?? jobIdFromPath(input.path),
      feature: input.feature,
      trace_id: input.traceId ?? undefined,
      duration_ms: input.durationMs !== undefined ? Math.round(input.durationMs * 10) / 10 : undefined,
      status_code: status,
      message: input.error ? redactSensitive(input.error).slice(0, 300) : `HTTP ${status ?? '?'}`,
    });
  } catch {
    // logging must never break the caller; synthesize a minimal entry shape
    return { seq: 0, ts: new Date().toISOString(), level: 'INFO', component: 'api', operation: 'api', message: '' };
  }
}

export function recordUi(feature: string, message: string, meta?: Record<string, unknown>): void {
  try {
    const jobId = meta?.job_id ?? meta?.jobId;
    const traceId = meta?.trace_id ?? meta?.traceId;
    processLogs.push({
      level: 'INFO', component: 'ui', operation: 'ui_action', feature, message, meta,
      job_id: typeof jobId === 'string' ? jobId : undefined,
      trace_id: typeof traceId === 'string' ? traceId : undefined,
      run_id: typeof meta?.run_id === 'string' ? meta.run_id : undefined,
    });
  } catch { /* never break the UI */ }
}

export function recordStreamEvent(type: string, jobId?: string | null, source = 'sse'): void {
  try {
    processLogs.push({
      level: 'INFO', component: source, operation: `stream:${type}`,
      job_id: jobId || undefined, message: `SSE ${type}`,
    });
  } catch { /* ignore */ }
}

export function recordStreamStatus(status: 'open' | 'error' | 'closed', detail = ''): void {
  try {
    processLogs.push({
      level: status === 'error' ? 'WARN' : 'INFO', component: 'sse',
      operation: `stream_${status}`, message: detail || `SSE ${status}`,
    });
  } catch { /* ignore */ }
}

export function recordClientError(message: string, detail = ''): void {
  try {
    processLogs.push({
      level: 'ERROR', component: 'client', operation: 'window_error',
      message: redactSensitive(message).slice(0, 300),
      meta: detail ? { detail: redactSensitive(detail).slice(0, 500) } : undefined,
    });
  } catch { /* ignore */ }
}

let captureInstalled = false;

interface ErrorEventLike { message?: string; filename?: string; lineno?: number }
interface RejectionEventLike { reason?: unknown }

/** Capture window.onerror / unhandledrejections into the ring (once).
 * Structural typing only: core/ builds without DOM lib types. */
export function installProcessLogCapture(): void {
  if (captureInstalled) return;
  const win = (globalThis as unknown as {
    window?: { addEventListener?: (type: string, fn: (ev: never) => void) => void };
  }).window;
  if (!win || typeof win.addEventListener !== 'function') return;
  captureInstalled = true;
  win.addEventListener('error', (ev: ErrorEventLike) => {
    recordClientError(ev.message || 'window error', ev.filename ? `${ev.filename}:${ev.lineno}` : '');
  });
  win.addEventListener('unhandledrejection', (ev: RejectionEventLike) => {
    const reason = ev.reason;
    recordClientError('unhandled rejection', reason instanceof Error ? reason.message : String(reason ?? ''));
  });
}

function formatEntryLine(e: ProcessLogEntry): string {
  const time = e.ts.slice(11, 23);
  const ids = [
    e.job_id ? `job=${e.job_id}` : '',
    e.trace_id ? `trace=${e.trace_id}` : '',
    e.feature ? `feature=${e.feature}` : '',
  ].filter(Boolean).join(' ');
  const dur = e.duration_ms !== undefined ? ` (${e.duration_ms}ms)` : '';
  const meta = e.meta && Object.keys(e.meta).length ? ` ${redactSensitive(JSON.stringify(e.meta)).slice(0, 300)}` : '';
  return `[${time}] #${e.seq} ${e.level} [${e.component}] ${e.operation}${ids ? ` ${ids}` : ''} — ${e.message}${dur}${meta}`;
}

/** One paste-ready report: header with correlation ids + level counts,
 * then the ordered UI timeline and (optionally) the backend trace. */
export function formatLogReport(opts: {
  entries: ProcessLogEntry[];
  backendLines?: string[];
  route?: string;
  traceId?: string;
  jobId?: string;
  runId?: string;
  feature?: string;
}): string {
  const counts: Record<ProcessLogLevel, number> = { DEBUG: 0, INFO: 0, WARN: 0, ERROR: 0 };
  for (const e of opts.entries) counts[e.level] = (counts[e.level] ?? 0) + 1;
  const loc = (globalThis as { location?: { pathname: string; search: string } }).location;
  const route = opts.route ?? (loc ? sanitizePath(loc.pathname + loc.search) : '');
  const lines: string[] = [
    'FitMe trace report',
    `generated: ${new Date().toISOString()}`,
    `route: ${route}`,
    `trace_id: ${opts.traceId ?? opts.entries.find(e => e.trace_id)?.trace_id ?? '(none)'}`,
    `job_id: ${opts.jobId ?? opts.entries.find(e => e.job_id)?.job_id ?? '(none)'}`,
    `run_id: ${opts.runId ?? '(none)'}`,
    `feature: ${opts.feature ?? '(session)'}`,
    `ui entries: ${opts.entries.length} (DEBUG ${counts.DEBUG} · INFO ${counts.INFO} · WARN ${counts.WARN} · ERROR ${counts.ERROR})`,
    '--- UI timeline (newest last) ---',
    ...opts.entries.map(formatEntryLine),
  ];
  if (opts.backendLines && opts.backendLines.length) {
    lines.push(`--- backend trace.jsonl (${opts.backendLines.length} lines) ---`, ...opts.backendLines);
  }
  return lines.join('\n');
}

/** Fetch a job's backend trace lines (empty when the job has none yet). */
export async function fetchJobTraceLines(jobId: string): Promise<string[]> {
  try {
    const fetchFn = (globalThis as unknown as {
      fetch?: (url: string, init?: unknown) => Promise<{ ok: boolean; text: () => Promise<string> }>;
    }).fetch;
    if (!fetchFn) return [];
    const res = await fetchFn(`/api/jobs/${encodeURIComponent(jobId)}/artifacts/trace.jsonl`, { cache: 'no-store' });
    if (!res.ok) return [];
    const text = await res.text();
    return text.split('\n').map((l: string) => l.trim()).filter(Boolean);
  } catch {
    return [];
  }
}

function backendLineLevel(line: string): ProcessLogLevel {
  try {
    const parsed = JSON.parse(line) as { level?: string };
    return LEVEL_ORDER[parsed.level as ProcessLogLevel] !== undefined ? parsed.level as ProcessLogLevel : 'INFO';
  } catch {
    return 'INFO';
  }
}

export interface CopyLogsResult {
  ok: boolean;
  lines: number;
  text: string;
}

/** Merge the filtered UI ring + the job's backend trace.jsonl (when a
 * jobId is given) into one report and copy it to the clipboard. */
export async function buildAndCopyLogs(opts: {
  jobId?: string;
  runId?: string;
  traceId?: string;
  feature?: string;
  warnErrorOnly?: boolean;
}): Promise<CopyLogsResult> {
  const entries = processLogs.query({
    jobId: opts.jobId, traceId: opts.traceId, feature: opts.feature,
    levelMin: opts.warnErrorOnly ? 'WARN' : undefined,
  });
  let backendLines: string[] = [];
  if (opts.jobId) {
    backendLines = await fetchJobTraceLines(opts.jobId);
    if (opts.warnErrorOnly) {
      backendLines = backendLines.filter(l => LEVEL_ORDER[backendLineLevel(l)] >= LEVEL_ORDER.WARN);
    }
  }
  const text = formatLogReport({
    entries, backendLines,
    traceId: opts.traceId, jobId: opts.jobId, runId: opts.runId, feature: opts.feature,
  });
  const ok = await copyTextToClipboard(text);
  return { ok, lines: text.split('\n').length, text };
}

interface TextAreaLike {
  value: string;
  style: Record<string, string>;
  setAttribute(name: string, value: string): void;
  focus(): void;
  select(): void;
  parentNode: { removeChild(child: unknown): unknown } | null;
  remove(): void;
}
interface DocumentLike {
  createElement(tag: string): TextAreaLike;
  body: { appendChild(child: unknown): unknown } | null;
  execCommand?: (command: string) => boolean;
}

/** Clipboard with the mandatory hidden-textarea fallback for LAN http://
 * origins (where navigator.clipboard is unavailable). Never throws. */
export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    const nav = (globalThis as {
      navigator?: { clipboard?: { writeText?: (t: string) => Promise<unknown> } };
    }).navigator;
    if (nav?.clipboard?.writeText) {
      await nav.clipboard.writeText(text);
      return true;
    }
  } catch { /* fall through to the textarea path */ }
  try {
    const doc = (globalThis as { document?: DocumentLike }).document;
    if (!doc || typeof doc.createElement !== 'function' || !doc.body) return false;
    const ta = doc.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    doc.body.appendChild(ta);
    try {
      ta.focus();
      ta.select();
      const exec = doc.execCommand;
      return typeof exec === 'function'
        ? !!(exec as (this: unknown, command: string) => boolean).call(doc, 'copy')
        : false;
    } finally {
      try {
        if (ta.parentNode) ta.parentNode.removeChild(ta);
        else ta.remove();
      } catch { /* already gone */ }
    }
  } catch {
    return false;
  }
}
