import { recordStreamEvent, recordStreamStatus } from './processLogs';

/** Unified /v1 stream client (docs/unified-architecture.md, Phase 4 scaffold):
 * consumes the backend's single canonical SSE stream (`CanonicalEvent`
 * envelope from fitme.contracts.events) carrying both conversation events
 * (avatar speech/state) and pipeline events (job/stage/render/agent/HITL).
 *
 * The store is a tiny framework-free pub/sub ring buffer — the Dock wires
 * terminal pipeline events to the existing notice surface, and future
 * workspace routes (Library/Builder/Fitting/PLM) subscribe to the same
 * store instead of polling. Connection failure is silent by design: the
 * browser auto-retries EventSource, and a missing backend (dev preview,
 * offline demo) must never disturb the avatar session. */

export type CanonicalEventType =
  | 'conversation.message' | 'conversation.speech' | 'conversation.state' | 'conversation.error'
  | 'pipeline.job' | 'pipeline.stage' | 'pipeline.attempt'
  | 'render.ready' | 'hitl.decision_requested' | 'hitl.decided'
  | 'agent.run' | 'memory.episode';

export interface CanonicalEvent {
  schema_version: string;
  id: string;
  ts: number;
  type: CanonicalEventType | (string & {});
  source: string;
  session_id?: string | null;
  job_id?: string | null;
  stage?: string | null;
  payload: Record<string, unknown>;
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);

/** Parse one SSE `data:` payload (JSON string or already-parsed object).
 * Returns null for anything that is not a plausible canonical envelope —
 * the stream is shared infrastructure, be liberal in what we drop. */
export function parseCanonicalEvent(raw: unknown): CanonicalEvent | null {
  let value: unknown = raw;
  if (typeof raw === 'string') {
    try { value = JSON.parse(raw); } catch { return null; }
  }
  if (!isRecord(value) || typeof value.type !== 'string' || typeof value.source !== 'string') return null;
  return {
    schema_version: typeof value.schema_version === 'string' ? value.schema_version : '1.0',
    id: typeof value.id === 'string' ? value.id : '',
    ts: typeof value.ts === 'number' ? value.ts : 0,
    type: value.type,
    source: value.source,
    session_id: typeof value.session_id === 'string' ? value.session_id : null,
    job_id: typeof value.job_id === 'string' ? value.job_id : null,
    stage: typeof value.stage === 'string' ? value.stage : null,
    payload: isRecord(value.payload) ? value.payload : {},
  };
}

export class UnifiedStreamStore {
  private events: CanonicalEvent[] = [];
  private listeners = new Set<(ev: CanonicalEvent) => void>();
  constructor(private capacity = 200) {}

  ingest(ev: CanonicalEvent): void {
    this.events.push(ev);
    if (this.events.length > this.capacity) this.events.splice(0, this.events.length - this.capacity);
    for (const fn of [...this.listeners]) fn(ev);
  }

  subscribe(fn: (ev: CanonicalEvent) => void): () => void {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  }

  /** Recent events, oldest first; `typePrefix` like "pipeline." filters. */
  snapshot(typePrefix?: string): CanonicalEvent[] {
    return typePrefix
      ? this.events.filter(e => e.type.startsWith(typePrefix))
      : [...this.events];
  }

  get size(): number { return this.events.length; }
}

let sharedStore: UnifiedStreamStore | null = null;
let sharedHandle: UnifiedStreamHandle | null = null;

/** The one app-wide store: Dock and Workspace subscribe to the same event
 * spine (Phase 4: one session, two views — never two streams). */
export function getUnifiedStore(): UnifiedStreamStore {
  sharedStore ??= new UnifiedStreamStore();
  return sharedStore;
}

/** Connect the shared store exactly once (idempotent); later calls reuse it. */
export function ensureUnifiedStream(opts: { url?: string } = {}): UnifiedStreamStore {
  const store = getUnifiedStore();
  if (!sharedHandle) sharedHandle = connectUnifiedStream(store, opts);
  return store;
}

export interface StreamSource {
  onmessage: ((ev: { data: string }) => void) | null;
  addEventListener?(type: string, fn: (ev: { data: string }) => void): void;
  close(): void;
}

export interface UnifiedStreamHandle { close(): void }

/** Connect EventSource -> store. `createSource` is injectable for tests.
 * Returns a handle whose close() is always safe (incl. no-EventSource envs). */
export function connectUnifiedStream(
  store: UnifiedStreamStore,
  opts: { url?: string; createSource?: (url: string) => StreamSource } = {},
): UnifiedStreamHandle {
  const url = opts.url ?? '/v1/events';
  let source: StreamSource | null = null;
  try {
    const factory = opts.createSource
      ?? ((u: string) => {
        const ES = (globalThis as { EventSource?: new (url: string) => StreamSource }).EventSource;
        return ES ? new ES(u) : null;
      });
    source = factory(url);
  } catch { source = null; }
  if (!source) {
    recordStreamStatus('error', 'unified stream unavailable (no EventSource)');
    return { close() { /* nothing to close */ } };
  }
  const onMessage = (ev: { data: string }) => {
    const parsed = parseCanonicalEvent(ev.data);
    if (parsed) {
      recordStreamEvent(parsed.type, parsed.job_id);
      store.ingest(parsed);
    }
  };
  if (typeof source.addEventListener === 'function') source.addEventListener('message', onMessage);
  else source.onmessage = onMessage;
  const live = source as StreamSource & {
    onopen?: (() => void) | null; onerror?: ((ev: unknown) => void) | null;
  };
  try {
    live.onopen = () => recordStreamStatus('open');
    live.onerror = () => recordStreamStatus('error', 'SSE stream error');
  } catch { /* fake sources in tests may be frozen; capture is best-effort */ }
  return { close() { recordStreamStatus('closed'); try { source?.close(); } catch { /* already gone */ } } };
}

const TERMINAL_NOTICE: Record<string, { label: string; kind: 'error' | 'info' }> = {
  DONE: { label: 'finished', kind: 'info' },
  NEEDS_REVIEW: { label: 'needs review', kind: 'info' },
  BROKE: { label: 'failed', kind: 'error' },
  FAILED: { label: 'failed', kind: 'error' },
  REFUSED: { label: 'was refused', kind: 'error' },
};

/** Map a canonical event to a Dock notice, or null when it needs none.
 * Only terminal pipeline job transitions surface — progress spam stays in
 * the store for workspace views to render as they choose. */
export function pipelineNotice(ev: CanonicalEvent): { text: string; kind: 'error' | 'info' } | null {
  if (ev.type !== 'pipeline.job' && ev.type !== 'pipeline.stage') return null;
  const status = String(ev.payload.status ?? '').toUpperCase();
  const hit = TERMINAL_NOTICE[status];
  if (!hit) return null;
  const what = ev.stage || ev.job_id || 'job';
  return { text: `${what} ${hit.label}`, kind: hit.kind };
}

export function renderReadyNotice(ev: CanonicalEvent): { text: string; kind: 'error' | 'info' } | null {
  if (ev.type !== 'render.ready') return null;
  return { text: 'Render ready', kind: 'info' };
}
