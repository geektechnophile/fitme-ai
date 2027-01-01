import { describe, expect, it } from 'vitest';
import {
  connectUnifiedStream, parseCanonicalEvent, pipelineNotice,
  renderReadyNotice, UnifiedStreamStore, type CanonicalEvent,
} from '../src/core/unifiedStream';

const ev = (patch: Partial<CanonicalEvent> = {}): CanonicalEvent => ({
  schema_version: '1.0', id: 'e1', ts: 1, type: 'pipeline.job', source: 'fitme-agent',
  job_id: 'job-1', stage: null, payload: { status: 'DONE' }, ...patch,
});

describe('parseCanonicalEvent', () => {
  it('parses a well-formed envelope from JSON text', () => {
    const parsed = parseCanonicalEvent(JSON.stringify(ev({ type: 'conversation.speech' })));
    expect(parsed?.type).toBe('conversation.speech');
    expect(parsed?.job_id).toBe('job-1');
  });
  it('rejects garbage and non-envelopes', () => {
    expect(parseCanonicalEvent('not json')).toBeNull();
    expect(parseCanonicalEvent('{"a":1}')).toBeNull();
    expect(parseCanonicalEvent(42)).toBeNull();
    expect(parseCanonicalEvent(null)).toBeNull();
  });
  it('defaults missing optional fields instead of throwing', () => {
    const parsed = parseCanonicalEvent({ type: 'agent.run', source: 'orchestrator' });
    expect(parsed).toMatchObject({ schema_version: '1.0', payload: {}, job_id: null });
  });
});

describe('UnifiedStreamStore', () => {
  it('fans out, unsubscribes, filters snapshots by prefix', () => {
    const store = new UnifiedStreamStore(3);
    const seen: string[] = [];
    const off = store.subscribe(e => seen.push(e.type));
    store.ingest(ev({ id: '1' }));
    store.ingest(ev({ id: '2', type: 'conversation.speech' }));
    off();
    store.ingest(ev({ id: '3', type: 'render.ready' }));
    expect(seen).toEqual(['pipeline.job', 'conversation.speech']);
    expect(store.snapshot('pipeline.').map(e => e.id)).toEqual(['1']);
    expect(store.size).toBe(3);
  });
  it('ring buffer drops the oldest beyond capacity', () => {
    const store = new UnifiedStreamStore(2);
    store.ingest(ev({ id: 'a' })); store.ingest(ev({ id: 'b' })); store.ingest(ev({ id: 'c' }));
    expect(store.snapshot().map(e => e.id)).toEqual(['b', 'c']);
  });
});

describe('pipelineNotice', () => {
  it('surfaces only terminal pipeline transitions', () => {
    expect(pipelineNotice(ev({ payload: { status: 'RUNNING' } }))).toBeNull();
    expect(pipelineNotice(ev({ type: 'conversation.speech', payload: { status: 'DONE' } }))).toBeNull();
    expect(pipelineNotice(ev())?.text).toContain('finished');
    expect(pipelineNotice(ev({ stage: 'sewing', payload: { status: 'BROKE' } })))
      .toEqual({ text: 'sewing failed', kind: 'error' });
    expect(renderReadyNotice(ev({ type: 'render.ready' }))?.kind).toBe('info');
    expect(renderReadyNotice(ev())).toBeNull();
  });
});

class FakeSource {
  onmessage: ((ev: { data: string }) => void) | null = null;
  private listeners = new Map<string, ((ev: { data: string }) => void)[]>();
  closed = false;
  addEventListener(type: string, fn: (ev: { data: string }) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  emit(data: string) {
    for (const fn of this.listeners.get('message') ?? []) fn({ data });
    this.onmessage?.({ data });
  }
  close() { this.closed = true; }
}

describe('connectUnifiedStream', () => {
  it('wires source messages into the store and closes cleanly', () => {
    const fake = new FakeSource();
    const store = new UnifiedStreamStore();
    const handle = connectUnifiedStream(store, { createSource: () => fake });
    fake.emit(JSON.stringify(ev({ type: 'hitl.decision_requested' })));
    fake.emit('garbage');
    expect(store.snapshot().map(e => e.type)).toEqual(['hitl.decision_requested']);
    handle.close();
    expect(fake.closed).toBe(true);
  });
  it('passes the configured url (e.g. with ?token=) to the factory', () => {
    const urls: string[] = [];
    const handle = connectUnifiedStream(new UnifiedStreamStore(), {
      url: '/v1/events?token=abc',
      createSource: url => { urls.push(url); return new FakeSource(); },
    });
    expect(urls).toEqual(['/v1/events?token=abc']);
    handle.close();
  });
  it('survives a throwing source factory (offline/dev)', () => {
    const store = new UnifiedStreamStore();
    const handle = connectUnifiedStream(store, {
      createSource: () => { throw new Error('no backend'); },
    });
    expect(() => handle.close()).not.toThrow();
    expect(store.size).toBe(0);
  });
});
