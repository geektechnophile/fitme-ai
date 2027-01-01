import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveShell, shellUrl, isWatchViewport, isCoreTab, isStudioTab } from '../src/core/viewRouting';
import { useAppStore } from '../src/core/store';
import { getUnifiedStore, ensureUnifiedStream } from '../src/core/unifiedStream';
import { listAvatars, listGallery, listJobs, normalizeList, createAvatar, fitWithin, jobProgress, prepareUpload, avatarThumbUrl } from '../src/ui/workspaceApi';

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
    stubFetch(url => { expect(url).toContain('/v1/gallery'); return jsonRes([{ outfit_id: 'tee-1' }]); });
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
  it('listAvatars unwraps /v1/avatars rows for the picker', async () => {
    stubFetch(url => { expect(url).toContain('/v1/avatars'); return jsonRes([{ avatar_id: 'av-1', sex: 'female', artifacts: [] }]); });
    await expect(listAvatars()).resolves.toEqual([{ avatar_id: 'av-1', sex: 'female', artifacts: [] }]);
    stubFetch(() => jsonRes({ items: [{ avatar_id: 'av-2' }] }));
    await expect(listAvatars()).resolves.toEqual([{ avatar_id: 'av-2' }]);
  });
  it('avatarThumbUrl prefers real preview artifacts, else None', () => {
    expect(avatarThumbUrl({ avatar_id: 'av 1', artifacts: ['avatar.glb', 'face.png'] }))
      .toBe('/api/avatars/av%201/artifacts/face.png');
    expect(avatarThumbUrl({ avatar_id: 'av-2', artifacts: ['avatar.glb'] })).toBeNull();
  });
});

describe('resolveShell (single-shell consolidation)', () => {
  const q = (s: string) => new URLSearchParams(s);
  it('Core holds only the merged Avatar & Fit tab; Edna lives under Studio', () => {
    expect(resolveShell(q('view=core&tab=fitting'), false)).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(resolveShell(q('view=core'), false)).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(resolveShell(q('view=studio&tab=dock'), false)).toEqual({ area: 'studio', tab: 'dock' });
    expect(resolveShell(q('view=edna'), false)).toEqual({ area: 'studio', tab: 'dock' });
    expect(resolveShell(q('view=edna&tab=watch'), false)).toEqual({ area: 'studio', tab: 'watch' });
    expect(resolveShell(q('view=watch'), false)).toEqual({ area: 'studio', tab: 'watch' });
    expect(isCoreTab('avatarfit')).toBe(true);
    expect(isCoreTab('library')).toBe(false);
    expect(isCoreTab('fitting')).toBe(false);
    expect(isStudioTab('dock')).toBe(true);
    expect(isStudioTab('brain')).toBe(false);
  });
  it('migrates legacy deep links (Library/Builder/Fitting → Avatar & Fit)', () => {
    expect(resolveShell(q('view=library'), false)).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(resolveShell(q('view=builder'), false)).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(resolveShell(q('view=fitting'), false)).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(resolveShell(q('view=pipeline'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    expect(resolveShell(q('view=brain'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    expect(resolveShell(q('view=upgrade'), false)).toEqual({ area: 'studio', tab: 'upgrade' });
    expect(resolveShell(q('view=page'), false)).toEqual({ area: 'studio', tab: 'page' });
  });
  it('defaults preserve pre-restructure behaviour inside Studio', () => {
    expect(resolveShell(q(''), false)).toEqual({ area: 'studio', tab: 'dock' });
    expect(resolveShell(q(''), true)).toEqual({ area: 'studio', tab: 'watch' });
    expect(resolveShell(q('view=bogus'), true)).toEqual({ area: 'studio', tab: 'watch' });
  });
  it('shellUrl round-trips through resolveShell', () => {
    const url = shellUrl({ area: 'studio', tab: 'upgrade' });
    expect(url).toBe('?view=studio&tab=upgrade');
    expect(resolveShell(new URLSearchParams(url), false)).toEqual({ area: 'studio', tab: 'upgrade' });
    expect(shellUrl({ area: 'studio', tab: 'dock' })).toBe('?view=studio&tab=dock');
    expect(shellUrl({ area: 'core', tab: 'avatarfit' })).toBe('?view=core&tab=avatarfit');
  });
});

describe('app store (one Zustand store)', () => {
  it('navigate updates route state', () => {
    useAppStore.getState().navigate({ area: 'studio', tab: 'upgrade' });
    expect(useAppStore.getState().area).toBe('studio');
    expect(useAppStore.getState().tab).toBe('upgrade');
    useAppStore.getState().navigate({ area: 'studio', tab: 'dock' });
  });
  it('pushEvent keeps a bounded tail', () => {
    useAppStore.setState({ events: [] });
    for (let i = 0; i < 60; i++) {
      useAppStore.getState().pushEvent({ schema_version: '1.0', id: String(i), ts: i, type: 'pipeline.job', source: 'test', payload: {} });
    }
    expect(useAppStore.getState().events.length).toBeLessThanOrEqual(50);
    expect(useAppStore.getState().events.at(-1)?.id).toBe('59');
  });
});

describe('upload downscale (bandwidth discipline)', () => {
  it('fitWithin caps the long edge and preserves aspect', () => {
    expect(fitWithin(4000, 2000)).toEqual({ width: 2048, height: 1024 });
    expect(fitWithin(2000, 4000)).toEqual({ width: 1024, height: 2048 });
    expect(fitWithin(800, 600)).toEqual({ width: 800, height: 600 });
    expect(fitWithin(0, 0)).toEqual({ width: 0, height: 0 });
    expect(fitWithin(3000, 1000, 1500)).toEqual({ width: 1500, height: 500 });
  });
  it('prepareUpload passes non-images (and everything without DOM APIs) through', async () => {
    const f = new File(['x'], 'capture.mp4', { type: 'video/mp4' });
    await expect(prepareUpload(f)).resolves.toBe(f);
    const img = new File(['x'], 'photo.jpg', { type: 'image/jpeg' });
    await expect(prepareUpload(img)).resolves.toBe(img); // no createImageBitmap in node env
  });
});

describe('isWatchViewport (smartwatch sizing)', () => {
  it('matches wrist-sized viewports, not phones or desktops', () => {
    expect(isWatchViewport(396, 484)).toBe(true);   // typical smartwatch
    expect(isWatchViewport(520, 620)).toBe(true);   // boundary
    expect(isWatchViewport(390, 844)).toBe(false);  // phone portrait (tall)
    expect(isWatchViewport(1920, 1080)).toBe(false);
    expect(isWatchViewport(768, 1024)).toBe(false); // tablet
  });
});

describe('jobProgress (live Builder/Fitting progress)', () => {
  const step = (n: number, status: string) => ({ n, title: `Step ${n}`, status });
  it('is zero before the first poll lands', () => {
    expect(jobProgress(null)).toEqual({ percent: 0, current: null, included: 0, done: 0, terminal: false });
  });
  it('counts done+cached over included steps and names the running one', () => {
    const view = jobProgress({
      job_id: 'j1', status: 'RUNNING',
      steps: [step(1, 'done'), step(2, 'cached'), step(3, 'running'), step(4, 'pending'), step(5, 'skipped')],
    });
    expect(view.included).toBe(4);
    expect(view.done).toBe(2);
    expect(view.percent).toBe(50);
    expect(view.current?.n).toBe(3);
    expect(view.terminal).toBe(false);
  });
  it('reads 100% and terminal at a finished status', () => {
    const view = jobProgress({ job_id: 'j1', status: 'DONE', steps: [step(1, 'done'), step(2, 'review')] });
    expect(view.percent).toBe(100);
    expect(view.terminal).toBe(true);
  });
});
