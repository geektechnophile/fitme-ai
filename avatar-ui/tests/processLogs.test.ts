import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  ProcessLogRing, buildAndCopyLogs, copyTextToClipboard, formatLogReport,
  jobIdFromPath, processLogs, recordApi, recordUi, redactSensitive,
} from '../src/core/processLogs';

describe('redactSensitive', () => {
  it('scrubs token query params, auth headers, api keys and db urls', () => {
    expect(redactSensitive('GET /v1/events?token=supersecret&x=1')).not.toContain('supersecret');
    expect(redactSensitive('Authorization: Bearer abc.def.ghi')).not.toContain('abc.def.ghi');
    expect(redactSensitive('api_key=KEY123 done')).not.toContain('KEY123');
    expect(redactSensitive('postgres://user:pw@host/db')).not.toContain('user:pw@');
    expect(redactSensitive('SUPABASE_DB_URL=postgres://u:p@h/db')).not.toContain('u:p@');
    expect(redactSensitive('password=hunter2')).not.toContain('hunter2');
    expect(redactSensitive('clean line stays')).toBe('clean line stays');
  });
});

describe('ProcessLogRing', () => {
  it('indexes by job, trace and feature; caps at 500', () => {
    const ring = new ProcessLogRing();
    ring.push({ level: 'INFO', component: 'api', operation: 'GET /a', job_id: 'job-1', trace_id: 't1', feature: 'fit', message: 'ok' });
    ring.push({ level: 'ERROR', component: 'api', operation: 'POST /b', job_id: 'job-2', trace_id: 't2', feature: 'stitch', message: 'boom' });
    expect(ring.query({ jobId: 'job-1' })).toHaveLength(1);
    expect(ring.query({ traceId: 't2' })).toHaveLength(1);
    expect(ring.query({ feature: 'fit' })).toHaveLength(1);
    expect(ring.query({ levelMin: 'ERROR' })).toHaveLength(1);
    for (let i = 0; i < 520; i++) {
      ring.push({ level: 'DEBUG', component: 'api', operation: `GET /${i}`, message: 'x' });
    }
    expect(ring.size).toBe(500);
    expect(ring.query({ jobId: 'job-1' })).toHaveLength(0); // aged out of the ring
  });

  it('recordApi maps statuses to levels and keeps the trace id', () => {
    processLogs.clear();
    recordApi({ method: 'get', path: '/api/jobs/j1?token=secretpath', status: 500, traceId: 'trace-9', durationMs: 42 });
    recordApi({ method: 'GET', path: '/api/jobs/j1', status: 404, traceId: 'trace-9' });
    recordApi({ method: 'POST', path: '/api/jobs', status: 201, traceId: 'trace-10' });
    const entries = processLogs.snapshot();
    expect(entries[0]!.level).toBe('ERROR');
    expect(entries[0]!.operation).not.toContain('secretpath');
    expect(entries[0]!.trace_id).toBe('trace-9');
    expect(entries[1]!.level).toBe('WARN');
    expect(entries[2]!.level).toBe('INFO');
    expect(processLogs.query({ traceId: 'trace-9' })).toHaveLength(2);
    expect(entries[0]!.job_id).toBe('j1'); // stamped from the path
    processLogs.clear();
  });

  it('jobIdFromPath reads job-scoped routes only', () => {
    expect(jobIdFromPath('/api/jobs/abc-1/artifacts/trace.jsonl')).toBe('abc-1');
    expect(jobIdFromPath('/api/stages/abc-1')).toBe('abc-1');
    expect(jobIdFromPath('/api/jobs')).toBeUndefined();
    expect(jobIdFromPath('/api/gallery/x')).toBeUndefined();
  });

  it('recordUi lifts job/trace ids out of meta; job scope ignores feature', () => {
    processLogs.clear();
    recordUi('stage', 'opened 2D pattern popup', { job_id: 'job-9' });
    recordApi({ method: 'GET', path: '/api/jobs/job-9/pipeline/stage2/dimensioned.svg', status: 200, traceId: 'tr-9' });
    expect(processLogs.query({ jobId: 'job-9' })).toHaveLength(2);
    // feature is advisory under a job scope (api entries are untagged)
    expect(processLogs.query({ jobId: 'job-9', feature: 'stage' })).toHaveLength(2);
    expect(processLogs.query({ feature: 'stage' })).toHaveLength(1);
    expect(processLogs.query({ traceId: 'tr-9' })).toHaveLength(1);
    processLogs.clear();
  });
});

describe('formatLogReport', () => {
  it('writes the header with correlation ids and ordered timeline', () => {
    const ring = new ProcessLogRing();
    ring.push({ level: 'INFO', component: 'ui', operation: 'ui_action', feature: 'stitch', job_id: 'job-7', trace_id: 'tr-1', message: 'opened' });
    ring.push({ level: 'WARN', component: 'api', operation: 'GET /api/jobs/job-7', feature: 'stitch', job_id: 'job-7', trace_id: 'tr-1', message: 'HTTP 404' });
    const report = formatLogReport({ entries: ring.snapshot(), route: '/avatar/?view=pipeline', jobId: 'job-7' });
    expect(report).toContain('trace_id: tr-1');
    expect(report).toContain('job_id: job-7');
    expect(report).toContain('INFO 1');
    expect(report).toContain('WARN 1');
    expect(report.indexOf('opened')).toBeLessThan(report.indexOf('HTTP 404'));
  });
});

function stubGlobal(name: string, value: unknown) {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
}

describe('copyTextToClipboard fallback (no navigator.clipboard)', () => {
  afterEach(() => {
    delete (globalThis as { navigator?: unknown }).navigator;
    delete (globalThis as { document?: unknown }).document;
    vi.restoreAllMocks();
  });

  it('copies via a hidden textarea when clipboard is unavailable', async () => {
    stubGlobal('navigator', {}); // clipboard missing (LAN http)
    let captured = '';
    let removed = false;
    const ta: Record<string, unknown> = {
      value: '', style: {} as Record<string, string>,
      setAttribute: vi.fn(),
      focus: vi.fn(), select: vi.fn(),
      parentNode: null as unknown,
      remove: vi.fn(() => { removed = true; }),
    };
    const body = { appendChild: vi.fn((child: unknown) => { ta.parentNode = { removeChild: vi.fn(() => { removed = true; }) }; return child; }) };
    (globalThis as { document?: unknown }).document = {
      createElement: vi.fn(() => ta),
      body,
      execCommand: vi.fn((_cmd: string) => { captured = String(ta.value); return true; }),
    };
    const ok = await copyTextToClipboard('hello trace');
    expect(ok).toBe(true);
    expect(captured).toBe('hello trace');
    expect(removed).toBe(true);
  });

  it('returns false instead of throwing when no DOM exists', async () => {
    stubGlobal('navigator', {});
    delete (globalThis as { document?: unknown }).document;
    await expect(copyTextToClipboard('x')).resolves.toBe(false);
  });
});

describe('buildAndCopyLogs', () => {
  afterEach(() => {
    delete (globalThis as { navigator?: unknown }).navigator;
    delete (globalThis as { fetch?: unknown }).fetch;
    processLogs.clear();
  });

  it('merges UI ring entries with the backend trace.jsonl', async () => {
    processLogs.push({
      level: 'INFO', component: 'ui', operation: 'ui_action', feature: 'stitch',
      job_id: 'job-9', message: 'opened stitch',
    });
    (globalThis as { fetch?: unknown }).fetch = vi.fn(async () => ({
      ok: true,
      text: async () => [
        JSON.stringify({ level: 'INFO', component: 'pattern', operation: 'draft_layer', status: 'passed' }),
        JSON.stringify({ level: 'ERROR', component: 'worker', operation: 'run_job', status: 'failed' }),
      ].join('\n'),
    }));
    let copied = '';
    stubGlobal('navigator', {
      clipboard: { writeText: vi.fn(async (t: string) => { copied = t; }) },
    });
    const res = await buildAndCopyLogs({ jobId: 'job-9', feature: 'stitch' });
    expect(res.ok).toBe(true);
    expect(res.text).toContain('opened stitch');
    expect(res.text).toContain('backend trace.jsonl (2 lines)');
    expect(res.text).toContain('draft_layer');
    expect(copied).toBe(res.text);

    const warned = await buildAndCopyLogs({ jobId: 'job-9', warnErrorOnly: true });
    expect(warned.text).toContain('run_job');
    expect(warned.text).not.toContain('draft_layer');
  });
});
