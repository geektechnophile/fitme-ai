import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveShell, shellUrl, isWatchViewport, isCoreTab, isStudioTab } from '../src/core/viewRouting';
import { useAppStore } from '../src/core/store';
import { getUnifiedStore, ensureUnifiedStream } from '../src/core/unifiedStream';
import { listAvatars, listGallery, listJobs, listPalette, normalizeList, createAvatar, jobProgress, avatarThumbUrl, buildFitPayload, filterGalleryByMaterial, filterGalleryForAvatar, getPipeline, pipelineProgress, pipelineStageTone } from '../src/ui/workspaceApi';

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
    await expect(createAvatar({ sex: 'female', age: 25, height: 165, weight: 65 })).resolves.toEqual({ avatar_id: 'a1' });
    expect(JSON.parse(seenBody)).toMatchObject({ sex: 'female', age: 25, height: 165, weight: 65 });
  });
  it('listAvatars unwraps /v1/avatars rows for the picker', async () => {
    stubFetch(url => { expect(url).toContain('/v1/avatars'); return jsonRes([{ avatar_id: 'av-1', sex: 'female', artifacts: [] }]); });
    await expect(listAvatars()).resolves.toEqual([{ avatar_id: 'av-1', sex: 'female', artifacts: [] }]);
    stubFetch(() => jsonRes({ items: [{ avatar_id: 'av-2' }] }));
    await expect(listAvatars()).resolves.toEqual([{ avatar_id: 'av-2' }]);
  });
  it('listPalette unwraps the enterprise colourways from /v1/palette', async () => {
    stubFetch(url => { expect(url).toContain('/v1/palette'); return jsonRes({ palette: [{ id: 'sage', name: 'Sage', hex: '#9caf88', family: 'green' }, { nope: 1 }], fabrics: [] }); });
    await expect(listPalette()).resolves.toEqual([{ id: 'sage', name: 'Sage', hex: '#9caf88', family: 'green' }]);
  });
  it('getPipeline fetches the 12-stage projection for one job', async () => {
    stubFetch(url => { expect(url).toContain('/api/jobs/job-1/pipeline'); return jsonRes({ job_id: 'job-1', overall_status: 'RUNNING', active_stage: 6, stages: [{ stage_number: 6, name: 'Simulation & Draping', status: 'RUNNING', activity_summary: 'Fitting…' }] }); });
    const view = await getPipeline('job-1');
    expect(view.active_stage).toBe(6);
    expect(view.stages).toHaveLength(1);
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

describe('fit payload + garment palette (icon actions)', () => {
  it('wear mode fits only (3D dressed avatar) and carries colour + material look', () => {
    expect(buildFitPayload({ avatar: 'av-1', outfit: 'dress-1', colorPaletteId: 'sage', materialId: 'silk', mode: 'wear' })).toEqual({
      avatar: 'av-1', outfit: 'dress-1',
      look: { palette_id: 'sage', fabric: 'silk' },
      fit_only: true,
    });
  });
  it('walk mode requests the 15-second ramp walk and never a workflow', () => {
    const payload = buildFitPayload({ avatar: 'av-1', outfit: 'suit-1', mode: 'walk' });
    expect(payload).toMatchObject({ avatar: 'av-1', outfit: 'suit-1', video: true, seconds: 15 });
    expect(payload).not.toHaveProperty('workflow');
    expect(payload).not.toHaveProperty('look');
  });
  it('wardrobe shows only garments valid for the avatar age + gender (backend catalogue rules)', () => {
    const items = [
      { outfit_id: 'dress-f', name: 'Maxi Dress', sex: 'female', min_age: 18, max_age: 80, default_fabric: 'silk' },
      { outfit_id: 'shirt-f', name: 'Dress Shirt', sex: 'female', min_age: 18, max_age: 80, default_fabric: 'cotton' },
      { outfit_id: 'suit-m', name: 'Business Suit', sex: 'male', min_age: 18, max_age: 80, default_fabric: 'wool' },
      { outfit_id: 'kids-f', name: 'Party Frock', sex: 'female', min_age: 4, max_age: 12, default_fabric: 'cotton' },
      { outfit_id: 'uni', name: 'Rain Jacket', sex: 'unisex', min_age: 0, max_age: 120, default_fabric: 'polyester' },
    ];
    const adult = filterGalleryForAvatar(items, { sex: 'female', age: 25 }).map(i => i.outfit_id);
    expect(adult).toEqual(['dress-f', 'shirt-f', 'uni']);
    expect(filterGalleryForAvatar(items, { sex: 'male', age: 30 }).map(i => i.outfit_id)).toEqual(['suit-m', 'uni']);
    expect(filterGalleryForAvatar(items, null)).toHaveLength(5);
    // material palette then narrows the valid set by fabric
    const valid = filterGalleryForAvatar(items, { sex: 'female', age: 25 });
    expect(filterGalleryByMaterial(valid, 'silk').map(i => i.outfit_id)).toEqual(['dress-f']);
    expect(filterGalleryByMaterial(valid, '')).toHaveLength(3);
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

describe('pipelineProgress (live 1-12 stages)', () => {
  const stage = (n: number, status: string) => ({ stage_number: n, name: `Stage ${n}`, status });
  it('is zero before the first poll lands', () => {
    expect(pipelineProgress(null)).toEqual({ percent: 0, done: 0, total: 0, active: null, terminal: false });
  });
  it('counts done-ish stages, names the active one and sorts 1..12', () => {
    const view = pipelineProgress({
      job_id: 'j1', overall_status: 'RUNNING', active_stage: 6,
      stages: [stage(6, 'RUNNING'), stage(1, 'DONE'), stage(2, 'OBSERVED'), stage(3, 'PENDING'), stage(4, 'NOT RECORDED')],
    });
    expect(view.done).toBe(2);
    expect(view.total).toBe(5);
    expect(view.active?.stage_number).toBe(6);
    expect(view.terminal).toBe(false);
    expect(view.percent).toBe(50); // (2 done + 0.5 active) / 5
  });
  it('reads 100% and terminal at COMPLETED, tones map to chips', () => {
    const view = pipelineProgress({ job_id: 'j1', overall_status: 'COMPLETED', stages: [stage(1, 'DONE'), stage(12, 'READY')] });
    expect(view.percent).toBe(100);
    expect(view.terminal).toBe(true);
    expect(pipelineStageTone('RUNNING')).toBe('running');
    expect(pipelineStageTone('READY')).toBe('done');
    expect(pipelineStageTone('FAILED')).toBe('failed');
    expect(pipelineStageTone('NEEDS REVIEW')).toBe('review');
    expect(pipelineStageTone('NOT RECORDED')).toBe('pending');
  });
});
