import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveView, isWorkspaceView, type WorkspaceTab } from '../src/core/viewRouting';
import { getUnifiedStore, ensureUnifiedStream } from '../src/core/unifiedStream';
import { listGallery, listJobs, normalizeList, createAvatar } from '../src/ui/workspaceApi';

describe('resolveView', () => {
  const q = (s: string) => new URLSearchParams(s);
  it('explicit views always win', () => {
    expect(resolveView(q('view=watch'), false)).toBe('watch');
    expect(resolveView(q('view=dock'), true)).toBe('dock');
    expect(resolveView(q('view=library'), true)).toBe('library');
    expect(resolveView(q('view=pipeline'), false)).toBe('pipeline');
    expect(resolveView(q('view=workspace'), false)).toBe('library');
  });
  it('defaults preserve pre-workspace behaviour', () => {
    expect(resolveView(q(''), false)).toBe('dock');
    expect(resolveView(q(''), true)).toBe('watch');
    expect(resolveView(q('view=bogus'), true)).toBe('watch');
  });
  it('isWorkspaceView guards the lazy route set', () => {
    expect(isWorkspaceView('builder' as WorkspaceTab)).toBe(true);
    expect(isWorkspaceView('dock')).toBe(false);
    expect(isWorkspaceView(null)).toBe(false);
  });
});

describe('unified store singleton', () => {
  it('Dock and Workspace share one store instance', () => {
    expect(getUnifiedStore()).toBe(getUnifiedStore());
    expect(ensureUnifiedStream()).toBe(getUnifiedStore());
  });
});

describe('workspaceApi', () => {
  afterEach(() => vi.unstubAllGlobals());
  const stubFetch = (impl: (url: string, init?: RequestInit) => Promise<Response>) => {
    vi.stubGlobal('fetch', vi.fn(impl));
  };
  const jsonRes = (body: unknown, status = 200) => Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));

  it('normalizeList handles array and wrapped shapes', () => {
    expect(normalizeList([1, 2])).toEqual([1, 2]);
    expect(normalizeList({ items: [3] })).toEqual([3]);
    expect(normalizeList({ nope: true })).toEqual([]);
    expect(normalizeList(null)).toEqual([]);
  });
  it('listGallery passes through and unwraps', async () => {
    stubFetch(url => { expect(url).toContain('/api/gallery'); return jsonRes([{ outfit_id: 'tee-1' }]); });
    await expect(listGallery()).resolves.toEqual([{ outfit_id: 'tee-1' }]);
    stubFetch(() => jsonRes({ items: [{ outfit_id: 'tee-2' }] }));
    await expect(listGallery('tee')).resolves.toEqual([{ outfit_id: 'tee-2' }]);
  });
  it('listJobs surfaces HTTP errors honestly', async () => {
    stubFetch(() => jsonRes({ error: 'down' }, 503));
    await expect(listJobs()).rejects.toThrow('HTTP 503');
  });
  it('createAvatar posts typed JSON', async () => {
    let seenBody = '';
    stubFetch((_url, init) => { seenBody = String(init?.body ?? ''); return jsonRes({ avatar_id: 'a1' }); });
    await expect(createAvatar({ sex: 'female', age: 25, height: 165 })).resolves.toEqual({ avatar_id: 'a1' });
    expect(JSON.parse(seenBody)).toMatchObject({ sex: 'female', age: 25, height: 165 });
  });
});
