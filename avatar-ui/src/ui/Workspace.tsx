import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import { NavIcon } from './icons';
import { WORKSPACE_VIEWS, type WorkspaceTab } from '../core/viewRouting';
import {
  avatarThumbUrl, createAvatar, galleryThumbUrl, getJobLog, jobProgress, listAvatars,
  listGallery, submitAgentRun, uploadFile,
  type AvatarRow, type GalleryItem, type JobLog,
} from './workspaceApi';
import { ImagePicker } from './ImagePicker';

/** Phase 4 PLM workspace: the Avatar & Fit tab of the avatar SPA
 * (Library/Builder/Fitting merged). This chunk never imports the 3D
 * stage (Stage3D stays lazy inside the Dock route of Studio), and every
 * panel reads/writes through the same-origin REST API plus the shared
 * unified stream — Edna's stage and the workspace are two views of one
 * session, not two apps. */

const TITLES: Record<WorkspaceTab, string> = {
  avatarfit: 'Avatar & Fit',
};

/** Core area panel (FitMe Core): the single Avatar & Fit tab — build an
 * avatar, then fit a wardrobe garment onto a picked avatar, with the
 * Upgrade-style popup pickers. Pipeline lives in Studio. */

function useRemote<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let off = false;
    setLoading(true);
    load().then(v => { if (!off) { setData(v); setError(null); setLoading(false); } })
      .catch((e: unknown) => { if (!off) { setError(e instanceof Error ? e.message : String(e)); setLoading(false); } });
    return () => { off = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading };
}

function LiveTicker({ s }: { s: Session }) {
  // One store, one stream (consolidation): the ticker reads the shared
  // Zustand tail instead of opening its own subscription.
  const allEvents = useAppStore(state => state.events);
  if (!s.config.unifiedStream) return null;
  const events = allEvents.slice(-3);
  return <div className="ws-ticker" aria-label="Live pipeline events">
    <strong>Live</strong>
    {events.length === 0 && <span className="ws-dim">waiting for events…</span>}
    {events.map(ev => <span key={ev.id || `${ev.ts}-${ev.type}`} className="ws-tick">
      {ev.type}{ev.stage ? ` · ${ev.stage}` : ''}{ev.job_id ? ` · ${ev.job_id}` : ''}
    </span>)}
  </div>;
}

/** Live progress for one submitted job (avatar build / fitting): polls the
 * structured job log every 1.5s and mirrors the shared SSE tail filtered to
 * this job, so the panel moves continuously instead of sitting static
 * until the result lands. Stops polling itself at a terminal status. */
function JobProgress({ jobId, label, onDone }: {
  jobId: string; label: string; onDone?: () => void;
}) {
  const [log, setLog] = useState<JobLog | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const events = useAppStore(state => state.events);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  useEffect(() => {
    let off = false;
    let finished = false;
    setLog(null); setErr(null); setElapsed(0);
    const t0 = Date.now();
    const tick = window.setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000);
    const load = () => {
      getJobLog(jobId).then(v => {
        if (off) return;
        setLog(v); setErr(null);
        if (!finished && jobProgress(v).terminal) {
          finished = true;
          window.clearInterval(iv);
          doneRef.current?.();
        }
      }).catch((e: unknown) => {
        if (!off) setErr(e instanceof Error ? e.message : String(e));
      });
    };
    load();
    const iv = window.setInterval(load, 1500);
    return () => { off = true; window.clearInterval(iv); window.clearInterval(tick); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  const view = jobProgress(log);
  const mine = [...events].reverse().find(ev => ev.job_id === jobId);
  const mineDetail = mine && typeof mine.payload?.detail === 'string' ? mine.payload.detail : '';
  const mmss = `${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}`;
  const terminalText: Record<string, string> = {
    DONE: 'Completed', BROKE: 'Stopped with errors — see below',
    REFUSED: 'Refused', NEEDS_REVIEW: 'Finished — needs review', CANCELLED: 'Cancelled',
  };
  const steps = (log?.steps ?? []).filter(st => st.status !== 'skipped');
  return <div className="job-progress" aria-live="polite">
    <div className="job-progress-head">
      <span className={`job-spin${view.terminal ? ' done' : ''}`} aria-hidden="true" />
      <strong>{label}</strong>
      <span className="ws-dim">job {jobId} · {mmss}{view.terminal ? '' : ' · live'}</span>
      {mine && !view.terminal && <span className="ws-dim">· {mine.type}{mine.stage ? ` · ${mine.stage}` : ''}{mineDetail ? ` — ${mineDetail}` : ''}</span>}
    </div>
    <div className="job-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={view.percent} aria-label={`${label} progress`}>
      <div className="job-bar-fill" style={{ width: `${view.percent}%` }} />
    </div>
    {view.terminal
      ? <p className="ws-dim">{terminalText[String(log?.status ?? '').toUpperCase()] ?? log?.status}</p>
      : <p className="ws-dim">{view.current
          ? `${view.current.title}${view.current.detail ? ` — ${view.current.detail}` : ''}`
          : 'Queued…'}{view.included > 0 && !view.terminal ? ` · ${view.percent}%` : ''}</p>}
    {steps.length > 0 && <ol className="job-steps">
      {steps.map(st => <li key={st.n} className={`job-step is-${st.status}`}>
        {st.status === 'done' || st.status === 'cached' ? '✓ ' : st.status === 'running' ? '● ' : '○ '}
        {st.title}
      </li>)}
    </ol>}
    {err && <p className="ws-dim">progress temporarily unavailable: {err}</p>}
    {(log?.errors ?? []).slice(0, 4).map((e, i) => <p key={i} className="ws-error">{e}</p>)}
  </div>;
}

function AvatarFitPanel() {
  // --- build an avatar
  const [form, setForm] = useState({ sex: 'female', age: '25', height: '165', avatar_id: '' });
  const [buildResult, setBuildResult] = useState<string | null>(null);
  const [buildError, setBuildError] = useState<string | null>(null);
  const [uploadState, setUploadState] = useState<string | null>(null);
  const [buildJob, setBuildJob] = useState<string | null>(null);
  const [busyBuild, setBusyBuild] = useState(false);
  const [builtId, setBuiltId] = useState('');
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm(f => ({ ...f, [k]: e.target.value }));

  // --- pickers: created avatars + wardrobe (Upgrade-style popup pickers)
  const [avatarRows, setAvatarRows] = useState<AvatarRow[]>([]);
  const [avatarsError, setAvatarsError] = useState<string | null>(null);
  const [selAvatar, setSelAvatar] = useState('');
  const [selOutfit, setSelOutfit] = useState('');
  const gallery = useRemote<GalleryItem[]>(() => listGallery(''), []);
  const loadAvatars = () => listAvatars()
    .then(rows => { setAvatarRows(rows); setAvatarsError(null); })
    .catch((e: unknown) => setAvatarsError(e instanceof Error ? e.message : String(e)));
  useEffect(() => { void loadAvatars(); }, []);
  useEffect(() => {
    if (!selAvatar && avatarRows.length) setSelAvatar(avatarRows[0]!.avatar_id);
  }, [avatarRows, selAvatar]);
  useEffect(() => {
    const items = gallery.data ?? [];
    if (!selOutfit && items.length) {
      setSelOutfit(items.find(i => i.built)?.outfit_id ?? items[0]!.outfit_id);
    }
  }, [gallery.data, selOutfit]);

  // --- fit
  const [fitForm, setFitForm] = useState({ workflow: 'C', video: false });
  const [fitResult, setFitResult] = useState<string | null>(null);
  const [fitError, setFitError] = useState<string | null>(null);
  const [fitJob, setFitJob] = useState<string | null>(null);
  const [busyFit, setBusyFit] = useState(false);

  const buildSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBuildError(null); setBuildResult(null); setBuildJob(null); setBusyBuild(true); setBuiltId('');
    try {
      const out = await createAvatar({
        sex: form.sex, age: Number(form.age), height: Number(form.height),
        ...(form.avatar_id.trim() ? { avatar_id: form.avatar_id.trim() } : {}),
      });
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      setBuiltId(String((out as Record<string, unknown>).avatar_id ?? ''));
      if (jobId) setBuildJob(jobId); else setBusyBuild(false);
      setBuildResult(JSON.stringify(out, null, 1).slice(0, 600));
    } catch (err) { setBusyBuild(false); setBuildError(err instanceof Error ? err.message : String(err)); }
  };
  const onFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadState('uploading…');
    try {
      const out = await uploadFile(file);
      setUploadState(`uploaded: ${JSON.stringify(out).slice(0, 200)}`);
    } catch (err) { setUploadState(`upload failed: ${err instanceof Error ? err.message : String(err)}`); }
    e.target.value = '';
  };
  const fitSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFitError(null); setFitResult(null); setFitJob(null); setBusyFit(true);
    try {
      const out = await submitAgentRun({
        workflow: fitForm.workflow, avatar: selAvatar,
        ...(selOutfit ? { outfit: selOutfit } : {}),
        ...(fitForm.video ? { video: true } : {}),
      });
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      if (jobId) setFitJob(jobId); else setBusyFit(false);
      setFitResult(`job ${jobId} queued — live progress below.`);
    } catch (err) { setBusyFit(false); setFitError(err instanceof Error ? err.message : String(err)); }
  };

  const avatarItems = avatarRows.map(row => {
    const m = (row.measurements ?? {}) as Record<string, unknown>;
    const bits = [row.avatar_id,
      row.sex ?? (typeof m.sex === 'string' ? m.sex : ''),
      m.height ? `${m.height}cm` : '', m.age ? `${m.age}y` : ''].filter(Boolean);
    return { value: row.avatar_id, label: bits.join(' · '), imageUrl: avatarThumbUrl(row) };
  });
  const outfitItems = (gallery.data ?? []).map(item => ({
    value: item.outfit_id,
    label: `${item.name || item.outfit_id}${item.category ? ` · ${item.category}` : ''}${item.built ? '' : ' · not built'}`,
    imageUrl: galleryThumbUrl(item),
  }));

  return <div className="avatarfit">
    <section className="avatarfit-sec" aria-label="Build avatar">
      <h2>Build avatar</h2>
      <form className="ws-form" onSubmit={buildSubmit}>
        <label>Sex <select value={form.sex} onChange={set('sex')}><option value="female">female</option><option value="male">male</option></select></label>
        <label>Age <input type="number" min="1" max="120" value={form.age} onChange={set('age')} required /></label>
        <label>Height (cm) <input type="number" min="50" max="250" value={form.height} onChange={set('height')} required /></label>
        <label>Avatar ID (optional) <input value={form.avatar_id} onChange={set('avatar_id')} placeholder="auto-generated when empty" /></label>
        <button type="submit" disabled={busyBuild}>{busyBuild ? 'Building…' : 'Build avatar'}</button>
      </form>
      <label className="ws-upload">Capture/photo upload <input type="file" accept="image/*,video/*" onChange={onFile} /></label>
      {uploadState && <p className="ws-dim">{uploadState}</p>}
      {buildError && <p className="ws-error" role="alert">{buildError}</p>}
      {buildJob && <JobProgress jobId={buildJob} label="Building avatar" onDone={() => {
        setBusyBuild(false);
        void loadAvatars();
        if (builtId) setSelAvatar(builtId);
      }} />}
      {buildResult && <pre className="ws-result">{buildResult}</pre>}
    </section>
    <section className="avatarfit-sec" aria-label="Fit garment">
      <h2>Fit garment</h2>
      <div className="picker-field">
        <span>Avatar</span>
        <ImagePicker ariaLabel="Choose avatar" items={avatarItems} value={selAvatar}
          onChange={setSelAvatar} emptyText="No saved avatars — create one first." />
        {avatarsError && <p className="ws-error">Avatars unavailable: {avatarsError}</p>}
        {!avatarRows.length && !avatarsError && <p className="ws-dim">No saved avatars yet — build one above and it will appear here.</p>}
      </div>
      <div className="picker-field">
        <span>Wardrobe</span>
        <ImagePicker ariaLabel="Choose wardrobe" items={outfitItems} value={selOutfit}
          onChange={setSelOutfit} emptyText="No garments in the wardrobe yet." />
        {gallery.loading && <p className="ws-dim">Loading wardrobe…</p>}
        {gallery.error && <p className="ws-error">Wardrobe unavailable: {gallery.error}</p>}
      </div>
      <form className="ws-form" onSubmit={fitSubmit}>
        <label>Workflow <select value={fitForm.workflow} onChange={e => setFitForm(f => ({ ...f, workflow: e.target.value }))}>
          <option value="A">A — video → avatar</option><option value="B">B — photo → asset</option><option value="C">C — fit (+walk)</option>
        </select></label>
        <label><input type="checkbox" checked={fitForm.video} onChange={e => setFitForm(f => ({ ...f, video: e.target.checked }))} /> Render walk video</label>
        <button type="submit" disabled={busyFit || !selAvatar}>{busyFit ? 'Fitting…' : 'Run fitting'}</button>
      </form>
      {!selAvatar && <p className="ws-dim">Build or pick an avatar first — fitting needs a body to dress.</p>}
      {fitError && <p className="ws-error" role="alert">{fitError}</p>}
      {fitResult && <p className="ws-result-text" role="status">{fitResult}</p>}
      {fitJob && <JobProgress jobId={fitJob} label="Fitting garment" onDone={() => setBusyFit(false)} />}
    </section>
  </div>;
}

function WorkspaceInner({ s, initial, tab: controlledTab, onTabChange }: {
  s: Session; initial?: WorkspaceTab; tab?: WorkspaceTab;
  onTabChange?: (tab: WorkspaceTab) => void;
}) {
  const [internalTab, setInternalTab] = useState<WorkspaceTab>(initial ?? 'avatarfit');
  const navigate = useAppStore(state => state.navigate);
  const tab = controlledTab ?? internalTab;
  const setTab = (next: WorkspaceTab) => { setInternalTab(next); onTabChange?.(next); };
  return <main className="workspace">
    <header className="ws-head">
      <h1>{TITLES[tab]}</h1>
      <nav aria-label="Workspace">
        {WORKSPACE_VIEWS.map(v => <button key={v} type="button" aria-pressed={tab === v} onClick={() => setTab(v)}><span className="nav-ic" aria-hidden="true"><NavIcon name={v} /></span><span>{TITLES[v]}</span></button>)}
        <button type="button" className="ws-edna" onClick={() => navigate({ area: 'studio', tab: 'dock' })}>Edna stage</button>
      </nav>
      <LiveTicker s={s} />
    </header>
    {tab === 'avatarfit' && <AvatarFitPanel />}
  </main>;
}

export const Workspace = WorkspaceInner;
export default WorkspaceInner;
