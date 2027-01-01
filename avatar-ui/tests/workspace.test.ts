import { afterEach, describe, expect, it, vi } from 'vitest';
import { resolveShell, shellUrl, isWatchViewport, isCoreTab, isStudioTab, BOTTOM_NAV_ITEMS, bottomNavItems, bottomNavActiveId } from '../src/core/viewRouting';
import { useAppStore } from '../src/core/store';
import { getUnifiedStore, ensureUnifiedStream } from '../src/core/unifiedStream';
import { listAvatars, listGallery, listJobs, listPalette, normalizeList, createAvatar, jobProgress, avatarThumbUrl, buildFitPayload, filterGalleryByMaterial, filterGalleryForAvatar, getPipeline, pipelineProgress, pipelineStageTone, stageViewKind, outputMetaLine, jobLogLines, formatJobLogText, pipelineViewMode, backendWeightBand, PERSON_RANGES, deleteJob, deleteAllJobs, deleteAvatar, formatDuration, jobStatusTone, pipelineJobsView, pipelineLogLines, formatBytes, formatOutputDate, avatarMetaLine, avatarTitle, avatarGlbUrl, garmentCategoryFor, colorSpecs, GARMENT_CATEGORIES, parseHexRgb, nearestPaletteColorId, galleryGlbUrl, DEFAULT_PALETTE_COLORS } from '../src/ui/workspaceApi';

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

describe('jobLogLines / formatJobLogText (terminal log + copy)', () => {
  const log = {
    job_id: 'agent-abc', status: 'BROKE', workflow: 'C', seconds: 42.5,
    steps: [
      { n: 1, title: 'Avatar', status: 'done', seconds: 3.2, detail: 'built from the 360° capture',
        items: [{ label: 'avatar.glb + body.npz', source: 'created', seconds: 3.2 }] },
      { n: 2, title: 'Outfit', status: 'cached',
        items: [{ label: "gallery outfit 'tee' registered", source: 'cached' }] },
      { n: 3, title: 'Fit outfit on avatar', status: 'failed',
        attempt_history: [{ attempt: 1, outcome: 'broke', seconds: 5, faults: ['cloth exploded'] }] },
      { n: 4, title: 'Bake the walk cloth', status: 'skipped', detail: 'not part of this run' },
    ],
    errors: ['step 3 (Fit outfit on avatar): cloth exploded'],
    recommendations: ['Check the walk bake input.'],
  };
  it('renders header, steps, created/cached items, attempts and errors with tones', () => {
    const lines = jobLogLines(log);
    const text = lines.map(l => l.text).join('\n');
    expect(text).toContain('job agent-abc · BROKE · workflow C (42.5s)');
    expect(text).toContain('[1] Avatar — done (3.2s)');
    expect(text).toContain('+ avatar.glb + body.npz [created] (3.2s)');
    expect(text).toContain('[cached]');
    expect(text).toContain('attempt 1: broke (5.0s) — cloth exploded');
    expect(text).toContain('! step 3 (Fit outfit on avatar): cloth exploded');
    expect(text).toContain('> Check the walk bake input.');
    const byText = (t: string) => lines.find(l => l.text.includes(t))?.tone;
    expect(byText('[1] Avatar')).toBe('ok');
    expect(byText('[2] Outfit')).toBe('cache');
    expect(byText('[3] Fit outfit')).toBe('err');
    expect(byText('[4] Bake')).toBe('faint');
    expect(byText('attempt 1')).toBe('err');
    expect(lines[0].tone).toBe('head');
  });
  it('plain-text form is the newline join with a trailing newline', () => {
    const text = formatJobLogText(log);
    expect(text.endsWith('\n')).toBe(true);
    expect(text.split('\n')[0]).toBe('job agent-abc · BROKE · workflow C (42.5s)');
    // step errors appear once (aggregated), not duplicated inline
    expect(text.match(/cloth exploded/g)).toHaveLength(2); // attempt line + errors block
  });
  it('a null log waits; a stepless log says so', () => {
    expect(jobLogLines(null)).toEqual([{ text: '(waiting for the job log…)', tone: 'dim' }]);
    const lines = jobLogLines({ job_id: 'j9', status: 'QUEUED', steps: [] });
    expect(lines.map(l => l.text).join('\n')).toContain('(no steps recorded yet)');
  });
});

describe('pipelineViewMode (stage view types)', () => {
  it('accepts the four known modes and defaults to list', () => {
    expect(pipelineViewMode('list')).toBe('list');
    expect(pipelineViewMode('grid')).toBe('grid');
    expect(pipelineViewMode('timeline')).toBe('timeline');
    expect(pipelineViewMode('compact')).toBe('compact');
    expect(pipelineViewMode(null)).toBe('timeline');
    expect(pipelineViewMode(undefined)).toBe('timeline');
    expect(pipelineViewMode('kanban')).toBe('timeline');
  });
});

describe('backendWeightBand (Person BMI 9-75 at the current height)', () => {
  it('mirrors the backend Person field ranges', () => {
    expect(PERSON_RANGES.age).toEqual([0, 80]);
    expect(PERSON_RANGES.height).toEqual([45, 230]);
    expect(PERSON_RANGES.weight).toEqual([2, 300]);
    expect(PERSON_RANGES.bmi).toEqual([9, 75]);
  });
  it('intersects BMI 9-75 with the 2-300 kg field range', () => {
    expect(backendWeightBand(170)).toEqual({ min: 27, max: 216 }); // 9*2.89=26.01, 75*2.89=216.75
    expect(backendWeightBand(165)).toEqual({ min: 25, max: 204 }); // 9*2.7225=24.5, 75*2.7225=204.19
    expect(backendWeightBand(100)).toEqual({ min: 9, max: 75 });
    expect(backendWeightBand(45)).toEqual({ min: 2, max: 15 });    // field floor wins below, BMI cap above
    expect(backendWeightBand(230)).toEqual({ min: 48, max: 300 }); // 9*5.29=47.61, field cap wins above
  });
  it('every height in the slider range has a non-empty band inside 2-300', () => {
    for (let h = 45; h <= 230; h++) {
      const band = backendWeightBand(h);
      expect(band.min).toBeLessThanOrEqual(band.max);
      expect(band.min).toBeGreaterThanOrEqual(2);
      expect(band.max).toBeLessThanOrEqual(300);
      const bmiAt = (w: number) => w / (h / 100) ** 2;
      expect(bmiAt(band.min)).toBeGreaterThanOrEqual(9);
      expect(bmiAt(band.max)).toBeLessThanOrEqual(75);
    }
  });
});

describe('delete helpers (jobs + avatars)', () => {
  afterEach(() => vi.unstubAllGlobals());
  const stubFetch = (impl: (url: string, init?: RequestInit) => Promise<Response>) => {
    vi.stubGlobal('fetch', vi.fn(impl));
  };
  const jsonRes = (body: unknown, status = 200) => Promise.resolve(
    new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
  it('deleteJob issues DELETE /api/jobs/<id>', async () => {
    let seen: { url: string; method: string } | null = null;
    stubFetch((url, init) => { seen = { url: String(url), method: String(init?.method) }; return jsonRes({ deleted: 'job-1' }); });
    await deleteJob('job-1');
    expect(seen).toEqual({ url: '/api/jobs/job-1', method: 'DELETE' });
  });
  it('deleteAllJobs issues DELETE /api/jobs and returns the bulk result', async () => {
    let seen: { url: string; method: string } | null = null;
    stubFetch((url, init) => {
      seen = { url: String(url), method: String(init?.method) };
      return jsonRes({ deleted: ['j1', 'j2'], skipped_active: ['j3'], errors: [] });
    });
    const res = await deleteAllJobs();
    expect(seen).toEqual({ url: '/api/jobs', method: 'DELETE' });
    expect(res.deleted).toEqual(['j1', 'j2']);
    expect(res.skipped_active).toEqual(['j3']);
  });
  it('deleteAvatar issues DELETE /api/avatars/<id>', async () => {
    let seen: { url: string; method: string } | null = null;
    stubFetch((url, init) => { seen = { url: String(url), method: String(init?.method) }; return jsonRes({ deleted: 'a1' }); });
    await deleteAvatar('a1');
    expect(seen).toEqual({ url: '/api/avatars/a1', method: 'DELETE' });
  });
  it('a refused delete (live job) surfaces the server error text', async () => {
    stubFetch(() => jsonRes({ error: 'agent-x is still running — cancel it first' }, 409));
    await expect(deleteJob('agent-x')).rejects.toThrow('still running');
  });
});

describe('formatDuration + jobStatusTone (live timer + job dots)', () => {
  it('formats m:ss, rolling into h:mm:ss past an hour', () => {
    expect(formatDuration(0)).toBe('0:00');
    expect(formatDuration(7)).toBe('0:07');
    expect(formatDuration(65)).toBe('1:05');
    expect(formatDuration(3599)).toBe('59:59');
    expect(formatDuration(3600)).toBe('1:00:00');
    expect(formatDuration(3661)).toBe('1:01:01');
    expect(formatDuration(-5)).toBe('0:00');
  });
  it('maps job statuses to tones', () => {
    expect(jobStatusTone('RUNNING')).toBe('running');
    expect(jobStatusTone('DONE')).toBe('done');
    expect(jobStatusTone('COMPLETED')).toBe('done');
    expect(jobStatusTone('BROKE')).toBe('failed');
    expect(jobStatusTone('FAILED')).toBe('failed');
    expect(jobStatusTone('NEEDS_REVIEW')).toBe('review');
    expect(jobStatusTone('QUEUED')).toBe('pending');
    expect(jobStatusTone(undefined)).toBe('pending');
  });
});

describe('pipelineJobsView (job-list view types)', () => {
  it('accepts the four known modes and defaults to chips', () => {
    expect(pipelineJobsView('chips')).toBe('compact'); // legacy stored value migrates
    expect(pipelineJobsView('list')).toBe('list');
    expect(pipelineJobsView('grid')).toBe('grid');
    expect(pipelineJobsView('compact')).toBe('compact');
    expect(pipelineJobsView(null)).toBe('compact');
    expect(pipelineJobsView('kanban')).toBe('compact');
  });
});

describe('pipelineLogLines (detailed stages 1-12 in the terminal)', () => {
  it('tones stage headers by status and flags ! error lines', () => {
    const lines = pipelineLogLines({
      job_id: 'j1', overall_status: 'RUNNING',
      stages: [
        { stage_number: 2, name: 'Outfit', status: 'PENDING' },
        { stage_number: 1, name: 'Avatar', status: 'DONE',
          log: ['[1] Avatar — done (3.2s)', '    + body + measurements [cached]'] },
        { stage_number: 6, name: 'Simulation & Draping', status: 'FAILED',
          log: ['[3] Fit outfit on avatar — failed', '    ! 7 vertices are inside the skin'] },
      ],
    });
    expect(lines[0]).toEqual({ text: 'stages 1-3', tone: 'head' });
    const byText = (t: string) => lines.find(l => l.text === t)?.tone;
    expect(byText('[1] Avatar — DONE')).toBe('ok');
    expect(byText('[2] Outfit — PENDING')).toBe('dim');
    expect(byText('[6] Simulation & Draping — FAILED')).toBe('err');
    expect(byText('    ! 7 vertices are inside the skin')).toBe('err');
    expect(byText('    + body + measurements [cached]')).toBe('dim');
    // sorted 1..12 regardless of payload order
    expect(lines[1].text).toContain('[1] Avatar');
  });
  it('a null view renders nothing', () => {
    expect(pipelineLogLines(null)).toEqual([]);
  });
});

describe('jobLogLines backend log (UI steps + backend record in one terminal)', () => {
  it('appends the chronological backend section with clock times and tones', () => {
    const lines = jobLogLines({
      job_id: 'j1', status: 'BROKE', steps: [],
      backend_log: [
        { at: 0, kind: 'operation', status: 'done', text: '2D pattern visualization — 2D pattern generated' },
        { at: 3661, kind: 'operation', status: 'failed', text: 'Garment settling — No settled garment produced' },
        { kind: 'job', status: 'RUNNING', text: 'fit_outfit starting' },
      ],
    });
    const head = lines.find(l => l.text === 'backend log:');
    expect(head?.tone).toBe('head');
    const done = lines.find(l => l.text.includes('[operation] 2D pattern visualization'));
    expect(done?.text).toContain('00:00:00');
    expect(done?.tone).toBe('ok');
    const failed = lines.find(l => l.text.includes('No settled garment'));
    expect(failed?.text).toContain('01:01:01');
    expect(failed?.tone).toBe('err');
    const running = lines.find(l => l.text.includes('[job] fit_outfit starting'));
    expect(running?.tone).toBe('run');
  });
  it('no backend section when the backend sent none', () => {
    const lines = jobLogLines({ job_id: 'j1', status: 'DONE', steps: [] });
    expect(lines.some(l => l.text === 'backend log:')).toBe(false);
  });
});

describe('bottom navigation (fixed bar over internal SPA blocks)', () => {
  it('covers Core + every Studio tab exactly once, in order', () => {
    expect(BOTTOM_NAV_ITEMS.map(i => i.id)).toEqual(['core', 'pipeline', 'outputs', 'upgrade', 'page', 'dock', 'watch']);
    for (const item of BOTTOM_NAV_ITEMS) {
      expect(['core', 'studio']).toContain(item.route.area);
      expect(item.label.length).toBeGreaterThan(0);
      expect(item.icon.length).toBeGreaterThan(0);
    }
    // internal routes only — tapping a nav item never loads a separate page
    expect(BOTTOM_NAV_ITEMS.find(i => i.id === 'core')?.route).toEqual({ area: 'core', tab: 'avatarfit' });
    expect(BOTTOM_NAV_ITEMS.find(i => i.id === 'pipeline')?.route).toEqual({ area: 'studio', tab: 'pipeline' });
    // the Pipeline tab is presented as Stitch; Outputs sits right after it
    expect(BOTTOM_NAV_ITEMS.find(i => i.id === 'pipeline')?.label).toBe('Stitch');
    expect(resolveShell(new URLSearchParams('view=stitch'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    expect(resolveShell(new URLSearchParams('tab=stitch'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    // legacy 'jobs' aliases keep working
    expect(resolveShell(new URLSearchParams('view=jobs'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    expect(resolveShell(new URLSearchParams('tab=jobs'), false)).toEqual({ area: 'studio', tab: 'pipeline' });
    expect(BOTTOM_NAV_ITEMS.find(i => i.id === 'outputs')?.route).toEqual({ area: 'studio', tab: 'outputs' });
    expect(resolveShell(new URLSearchParams('view=outputs'), false)).toEqual({ area: 'studio', tab: 'outputs' });
  });
  it('swaps Dock/Watch by viewport size, like the shell watch rules', () => {
    expect(bottomNavItems(false).map(i => i.id)).toContain('dock');
    expect(bottomNavItems(false).map(i => i.id)).not.toContain('watch');
    expect(bottomNavItems(true).map(i => i.id)).toContain('watch');
    expect(bottomNavItems(true).map(i => i.id)).not.toContain('dock');
  });
  it('marks the active block: Core by area, Studio by tab, fallback Pipeline', () => {
    expect(bottomNavActiveId('core', 'avatarfit')).toBe('core');
    expect(bottomNavActiveId('studio', 'upgrade')).toBe('upgrade');
    expect(bottomNavActiveId('studio', 'dock')).toBe('dock');
    expect(bottomNavActiveId('studio', 'bogus')).toBe('pipeline');
  });
});

describe('Outputs helpers (dates, sizes, avatar meta)', () => {
  it('formats epoch seconds as dd/mm/yyyy, hh:mm:ss (UTC)', () => {
    expect(formatOutputDate(86400)).toBe('02/01/1970, 00:00:00');
    expect(formatOutputDate(0)).toBe('—');
    expect(formatOutputDate(undefined)).toBe('—');
    expect(formatOutputDate('86400')).toBe('02/01/1970, 00:00:00');
  });
  it('formats file sizes', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(2048)).toBe('2.0 KB');
    expect(formatBytes(7_000_000)).toBe('6.7 MB');
    expect(formatBytes(undefined)).toBe('');
  });
  it('builds the avatar title + meta line from row or measurements fields', () => {
    const row = { avatar_id: 'a1', sex: 'female', age: 28,
      measurements: { height: 160, weight: 68, chest: 93.7, waist: 85.1, hip: 106.5 } };
    expect(avatarTitle(row)).toBe('Female avatar');
    expect(avatarMetaLine(row)).toBe('female · 28 years · 160 cm · 68 kg · chest 93.7 · waist 85.1 · hip 106.5');
    expect(avatarTitle({ avatar_id: 'a2', measurements: { sex: 'male' } })).toBe('Male avatar');
    expect(avatarTitle({ avatar_id: 'a3' })).toBe('Avatar');
    expect(avatarMetaLine({ avatar_id: 'a3' })).toBe('');
    expect(avatarGlbUrl({ avatar_id: 'a 1' })).toBe('/api/avatars/a%201/artifacts/avatar.glb');
  });
});

describe('stageViewKind (Stitch stage viewer icons)', () => {
  it('offers the pattern viewer on a produced stage 2 only', () => {
    expect(stageViewKind({ stage_number: 2, status: 'OBSERVED' })).toBe('pattern');
    expect(stageViewKind({ stage_number: 2, status: 'READY' })).toBe('pattern');
    expect(stageViewKind({ stage_number: 2, status: 'RUNNING' })).toBeNull();
    expect(stageViewKind({ stage_number: 2, status: 'PENDING' })).toBeNull();
  });
  it('offers fabric on stage 5 and front/back+3D on stage 6', () => {
    expect(stageViewKind({ stage_number: 5, status: 'OBSERVED' })).toBe('fabric');
    expect(stageViewKind({ stage_number: 6, status: 'DONE' })).toBe('drape');
    expect(stageViewKind({ stage_number: 6, status: 'NEEDS REVIEW' })).toBe('drape');
  });
  it('offers nothing on other stages or without status', () => {
    expect(stageViewKind({ stage_number: 3, status: 'DONE' })).toBeNull();
    expect(stageViewKind({ stage_number: 12, status: 'DONE' })).toBeNull();
    expect(stageViewKind({ stage_number: 2 })).toBeNull();
    expect(stageViewKind(null)).toBeNull();
    expect(stageViewKind(undefined)).toBeNull();
  });
});

describe('outputMetaLine (per-output provenance)', () => {
  it('shows garment, colour, fabric and avatar when recorded', () => {
    expect(outputMetaLine({ job_id: 'j1', kind: 'fit', label: 'Fitted outfit (Output 2)', file: 'output2.glb', url: '/x',
      outfit_name: 'Young Adults Female Trousers', color_name: 'Sage', color_hex: '#9caf88',
      fabric_name: 'Linen', avatar_id: '05fa16c09031' }))
      .toBe('Garment: Young Adults Female Trousers · Colour: Sage #9caf88 · Fabric: Linen · Avatar: 05fa16c09031');
  });
  it('falls back to ids and stays empty without provenance', () => {
    expect(outputMetaLine({ job_id: 'j1', kind: 'fit', label: 'x', file: 'output2.glb', url: '/x',
      outfit_id: 'young-adults-female-trousers-m', fabric: 'denim' }))
      .toBe('Garment: young-adults-female-trousers-m · Fabric: denim');
    expect(outputMetaLine({ job_id: 'j1', kind: 'walk', label: 'x', file: 'output3.mp4', url: '/x' })).toBe('');
  });
});

describe('garmentCategoryFor (Fit garment browser screen)', () => {
  it('maps recorded garments onto the reference categories', () => {
    expect(garmentCategoryFor({ name: 'Blazer' })).toBe('Outerwear');
    expect(garmentCategoryFor({ name: 'Trench Coat' })).toBe('Outerwear');
    expect(garmentCategoryFor({ name: 'T-Shirt', category: 'tops' })).toBe('Tops');
    expect(garmentCategoryFor({ name: 'Oxford Shirt' })).toBe('Tops');
    expect(garmentCategoryFor({ name: 'Comfy Trousers' })).toBe('Bottoms');
    expect(garmentCategoryFor({ name: 'Evening Gown' })).toBe('Dresses & Jumpsuits');
    expect(garmentCategoryFor({ name: 'Sports Leggings' })).toBe('Activewear & Swim');
    expect(garmentCategoryFor({ name: 'Saree' })).toBe('Ethnic & Traditional');
    expect(garmentCategoryFor({ name: 'Silk Scarf' })).toBe('Intimates & Accessories');
    expect(garmentCategoryFor({ name: 'Mystery Item' })).toBe('Other');
    expect(GARMENT_CATEGORIES).toContain('Outerwear');
  });
});

describe('colorSpecs (colour screen specs panel)', () => {
  it('converts hex to RGB/CMYK/Lab', () => {
    const red = colorSpecs('#ff0000')!;
    expect(red.rgb).toBe('255, 0, 0');
    expect(red.cmyk).toBe('0%, 100%, 100%, 0%');
    expect(red.lab.startsWith('53.')).toBe(true);
    expect(colorSpecs('#000000')!.cmyk).toBe('0%, 0%, 0%, 100%');
    expect(colorSpecs('#9CAF88')!.hex).toBe('#9caf88');
    expect(colorSpecs('not-a-colour')).toBeNull();
  });
});

describe('nearestPaletteColorId (colour wheel snap)', () => {
  const palette = [
    { id: 'ink-navy', name: 'Ink navy', hex: '#1f2a44' },
    { id: 'sky', name: 'Sky blue', hex: '#8fb8de' },
    { id: 'jet-black', name: 'Jet black', hex: '#15151a' },
    { id: 'ivory', name: 'Ivory', hex: '#f5f1e6' },
    { id: 'sage', name: 'Sage', hex: '#9caf88' },
  ];
  it('parses hex and snaps to the nearest standard colourway', () => {
    expect(parseHexRgb('#ff0000')).toEqual({ r: 255, g: 0, b: 0 });
    expect(parseHexRgb('junk')).toBeNull();
    expect(nearestPaletteColorId('#1c2742', palette)).toBe('ink-navy');
    expect(nearestPaletteColorId('#f2ead8', palette)).toBe('ivory');
    expect(nearestPaletteColorId('#93a983', palette)).toBe('sage');
    expect(nearestPaletteColorId('#zzzzzz', palette)).toBeNull();
  });
  it('galleryGlbUrl only for recorded outfit.glb previews', () => {
    expect(galleryGlbUrl({ outfit_id: 'tee-1', preview: 'outfit.glb' }))
      .toBe('/v1/gallery/tee-1/artifacts/outfit.glb');
    expect(galleryGlbUrl({ outfit_id: 'tee-1' })).toBeNull();
  });
});

describe('DEFAULT_PALETTE_COLORS (colour fan always opens)', () => {
  it('mirrors the backend catalogue colourways with unique ids and valid hex', () => {
    expect(DEFAULT_PALETTE_COLORS.length).toBe(14);
    expect(new Set(DEFAULT_PALETTE_COLORS.map(c => c.id)).size).toBe(14);
    for (const c of DEFAULT_PALETTE_COLORS) {
      expect(parseHexRgb(c.hex)).not.toBeNull();
      expect(c.family).toBeTruthy();
    }
    expect(DEFAULT_PALETTE_COLORS.map(c => c.id)).toContain('ink-navy');
    expect(DEFAULT_PALETTE_COLORS.map(c => c.id)).toContain('sage');
  });
});
