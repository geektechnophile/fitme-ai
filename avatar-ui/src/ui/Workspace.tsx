import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import { NavIcon } from './icons';
import { WORKSPACE_VIEWS, type WorkspaceTab } from '../core/viewRouting';
import {
  createAvatar, galleryThumbUrl, getHealth, getJobLog, jobProgress, listGallery, listJobs,
  submitAgentRun, uploadFile, type GalleryItem, type JobLog, type JobRow,
} from './workspaceApi';

/** Phase 4 PLM workspace: Library / Builder / Fitting / Pipeline as routes
 * of the avatar SPA. This chunk never imports the 3D stage (Stage3D stays
 * lazy inside the Dock route), and every panel reads/writes through the
 * same-origin REST API plus the shared unified stream — Edna's stage and
 * the workspace are two views of one session, not two apps. */

const TITLES: Record<WorkspaceTab, string> = {
  library: 'Library', builder: 'Avatar Builder', fitting: 'Fitting', pipeline: 'Pipeline / PLM',
};

/** Core area panels (FitMe Core): Library / Builder / Fitting are owned by
 * the AppShell nav rail now (controlled `tab`); Pipeline lives in Studio.
 * The legacy `?view=<tab>` deep links still land here via resolveShell. */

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

function LibraryPanel() {
  const [q, setQ] = useState('');
  const { data, error, loading } = useRemote<GalleryItem[]>(() => listGallery(q), [q]);
  return <section aria-label="Garment library">
    <form className="ws-search" onSubmit={(e: FormEvent) => e.preventDefault()}>
      <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search garments…" aria-label="Search garments" />
    </form>
    {loading && <p className="ws-dim">Loading library…</p>}
    {error && <p className="ws-error" role="alert">Library unavailable: {error}</p>}
    {data && data.length === 0 && <p className="ws-dim">No garments yet. Build one in Avatar Builder.</p>}
    <div className="ws-grid">
      {(data ?? []).map(item => {
        const thumb = galleryThumbUrl(item);
        return <article className="ws-card" key={item.outfit_id}>
          {thumb && <img src={thumb} alt="" loading="lazy" />}
          <h3>{item.name || item.outfit_id}</h3>
          <p className="ws-dim">{item.category || 'garment'} · {item.built ? 'built' : 'not built'}</p>
        </article>;
      })}
    </div>
  </section>;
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

function BuilderPanel() {
  const [form, setForm] = useState({ sex: 'female', age: '25', height: '165', avatar_id: '' });
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trackJob, setTrackJob] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploadState, setUploadState] = useState<string | null>(null);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm(f => ({ ...f, [k]: e.target.value }));
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null); setResult(null); setTrackJob(null); setBusy(true);
    try {
      const out = await createAvatar({
        sex: form.sex, age: Number(form.age), height: Number(form.height),
        ...(form.avatar_id.trim() ? { avatar_id: form.avatar_id.trim() } : {}),
      });
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      if (jobId) setTrackJob(jobId); else setBusy(false);
      setResult(JSON.stringify(out, null, 1).slice(0, 600));
    } catch (err) { setBusy(false); setError(err instanceof Error ? err.message : String(err)); }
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
  return <section aria-label="Avatar builder">
    <form className="ws-form" onSubmit={submit}>
      <label>Sex <select value={form.sex} onChange={set('sex')}><option value="female">female</option><option value="male">male</option></select></label>
      <label>Age <input type="number" min="1" max="120" value={form.age} onChange={set('age')} required /></label>
      <label>Height (cm) <input type="number" min="50" max="250" value={form.height} onChange={set('height')} required /></label>
      <label>Avatar ID (optional) <input value={form.avatar_id} onChange={set('avatar_id')} placeholder="auto-generated when empty" /></label>
      <button type="submit" disabled={busy}>{busy ? 'Building…' : 'Build avatar'}</button>
    </form>
    {trackJob && <JobProgress jobId={trackJob} label="Building avatar" onDone={() => setBusy(false)} />}
    <label className="ws-upload">Capture/photo upload <input type="file" accept="image/*,video/*" onChange={onFile} /></label>
    {uploadState && <p className="ws-dim">{uploadState}</p>}
    {error && <p className="ws-error" role="alert">{error}</p>}
    {result && <pre className="ws-result">{result}</pre>}
  </section>;
}

function FittingPanel() {
  const [form, setForm] = useState({ avatar: '', outfit: '', workflow: 'C', video: false });
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trackJob, setTrackJob] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null); setResult(null); setTrackJob(null); setBusy(true);
    try {
      const out = await submitAgentRun({
        workflow: form.workflow, avatar: form.avatar.trim(), outfit: form.outfit.trim(),
        ...(form.video ? { video: true } : {}),
      });
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      if (jobId) setTrackJob(jobId); else setBusy(false);
      setResult(`job ${jobId} queued — live progress below.`);
    } catch (err) { setBusy(false); setError(err instanceof Error ? err.message : String(err)); }
  };
  return <section aria-label="Fitting">
    <form className="ws-form" onSubmit={submit}>
      <label>Workflow <select value={form.workflow} onChange={e => setForm(f => ({ ...f, workflow: e.target.value }))}>
        <option value="A">A — video → avatar</option><option value="B">B — photo → asset</option><option value="C">C — fit (+walk)</option>
      </select></label>
      <label>Avatar ID <input value={form.avatar} onChange={e => setForm(f => ({ ...f, avatar: e.target.value }))} required /></label>
      <label>Outfit ID <input value={form.outfit} onChange={e => setForm(f => ({ ...f, outfit: e.target.value }))} /></label>
      <label><input type="checkbox" checked={form.video} onChange={e => setForm(f => ({ ...f, video: e.target.checked }))} /> Render walk video</label>
      <button type="submit" disabled={busy}>{busy ? 'Fitting…' : 'Run fitting'}</button>
    </form>
    {error && <p className="ws-error" role="alert">{error}</p>}
    {result && <p className="ws-result-text" role="status">{result}</p>}
    {trackJob && <JobProgress jobId={trackJob} label="Fitting garment" onDone={() => setBusy(false)} />}
  </section>;
}

function PipelinePanel() {
  const health = useRemote(() => getHealth());
  const jobs = useRemote<JobRow[]>(() => listJobs());
  return <section aria-label="Pipeline and jobs">
    {health.error && <p className="ws-error" role="alert">API unavailable: {health.error}</p>}
    {health.data && <p className="ws-dim">API {String(health.data.status ?? 'ok')}
      {typeof health.data.queued === 'number' ? ` · queued ${health.data.queued}` : ''}
      {typeof health.data.running === 'number' ? ` · running ${health.data.running}` : ''}</p>}
    {jobs.loading && <p className="ws-dim">Loading jobs…</p>}
    {jobs.error && <p className="ws-error" role="alert">Jobs unavailable: {jobs.error}</p>}
    {jobs.data && jobs.data.length === 0 && <p className="ws-dim">No jobs yet — run a fitting first.</p>}
    <ol className="ws-jobs">
      {(jobs.data ?? []).map(job => <li key={job.job_id}>
        <strong>{job.job_id}</strong> <span className="ws-dim">{job.template ?? 'job'} · {job.status ?? '?'}</span>
      </li>)}
    </ol>
  </section>;
}

function WorkspaceInner({ s, initial, tab: controlledTab, onTabChange }: {
  s: Session; initial?: WorkspaceTab; tab?: WorkspaceTab;
  onTabChange?: (tab: WorkspaceTab) => void;
}) {
  const [internalTab, setInternalTab] = useState<WorkspaceTab>(initial ?? 'library');
  const navigate = useAppStore(state => state.navigate);
  const tab = controlledTab ?? internalTab;
  const setTab = (next: WorkspaceTab) => { setInternalTab(next); onTabChange?.(next); };
  return <main className="workspace">
    <header className="ws-head">
      <h1>{TITLES[tab]}</h1>
      <nav aria-label="Workspace">
        {WORKSPACE_VIEWS.map(v => <button key={v} type="button" aria-pressed={tab === v} onClick={() => setTab(v)}><span className="nav-ic" aria-hidden="true"><NavIcon name={v} /></span><span>{TITLES[v]}</span></button>)}
        <button type="button" className="ws-edna" onClick={() => navigate({ area: 'edna', tab: 'dock' })}>Edna stage</button>
      </nav>
      <LiveTicker s={s} />
    </header>
    {tab === 'library' && <LibraryPanel />}
    {tab === 'builder' && <BuilderPanel />}
    {tab === 'fitting' && <FittingPanel />}
    {tab === 'pipeline' && <PipelinePanel />}
  </main>;
}

export const Workspace = WorkspaceInner;
export default WorkspaceInner;
