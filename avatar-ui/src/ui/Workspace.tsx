import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import { FitIcon } from './icons';
import {
  avatarThumbUrl, backendWeightBand, buildFitPayload, createAvatar, DEFAULT_GARMENT_MATERIALS, deleteAvatar, PERSON_RANGES,
  filterGalleryByMaterial, filterGalleryForAvatar, galleryThumbUrl,
  getJobLog, jobProgress, listAvatars, listGallery, listPaletteCatalogue, submitAgentRun,
  type AvatarRow, type FitMode, type GalleryItem, type JobLog,
} from './workspaceApi';
import { ImagePicker } from './ImagePicker';
import { LogButtons } from './JobLogPanel';
import { ConfirmDialog } from './ConfirmDialog';
import { ColorPalettePicker, GarmentPalettePicker } from './PalettePickers';

/** Phase 4 PLM workspace: the Avatar & Fit tab of the avatar SPA
 * (Library/Builder/Fitting merged). This chunk never imports the 3D
 * stage (Stage3D stays lazy inside the Dock route of Studio); every panel
 * reads/writes through the same-origin REST API — job progress polls the
 * structured job log, and the shared unified stream feeds the Dock only. */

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

/** Live progress for one submitted job (avatar build / fitting): polls the
 * structured job log every 1.5s, so the panel moves continuously instead of sitting static
 * until the result lands. Stops polling itself at a terminal status. */
function JobProgress({ jobId, label, onDone }: {
  jobId: string; label: string; onDone?: (status: string) => void;
}) {
  const [log, setLog] = useState<JobLog | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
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
          doneRef.current?.(String(v.status ?? ''));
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
      <LogButtons jobId={jobId} />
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

/** Progress-style numeric selector: a slider with a live readout (the
 * feedback is the number itself), replacing free-typed number inputs. */
function SliderField({ label, value, min, max, unit, onChange, hint }: {
  label: string; value: number; min: number; max: number; unit: string;
  onChange: (value: number) => void; hint?: string;
}) {
  return <label className="slider-field">
    <span className="slider-head"><span>{label}</span><output aria-live="polite">{value}{unit}</output></span>
    <input type="range" min={min} max={max} step="1" value={value} aria-label={label}
      aria-valuetext={`${value}${unit}`} onChange={e => onChange(Number(e.target.value))} />
    {hint && <span className="slider-hint" role="note">{hint}</span>}
  </label>;
}

function AvatarFitPanel() {
  // --- build an avatar
  const [form, setForm] = useState({ sex: 'female', age: 25, height: 165, weight: 65 });
  const [buildResult, setBuildResult] = useState<string | null>(null);
  const [buildError, setBuildError] = useState<string | null>(null);
  const [buildJob, setBuildJob] = useState<string | null>(null);
  const [busyBuild, setBusyBuild] = useState(false);
  const [builtId, setBuiltId] = useState('');
  // Sliders use the backend Person ranges (age 0–80, height 45–230 cm;
  // weight follows the server's BMI 9–75 band for the current height).
  // Moving one slider never touches another value: a weight outside the
  // band is flagged under its slider and refused by the server with a
  // plain message if submitted anyway.
  const setNumber = (k: 'age' | 'height' | 'weight') => (value: number) =>
    setForm(f => ({ ...f, [k]: value }));
  const weightBand = backendWeightBand(form.height);
  const weightHint = form.weight < weightBand.min || form.weight > weightBand.max
    ? `backend accepts ${weightBand.min}–${weightBand.max} kg at ${form.height} cm`
    : undefined;

  // --- pickers: created avatars + wardrobe (Upgrade-style popup pickers)
  const [avatarRows, setAvatarRows] = useState<AvatarRow[]>([]);
  const [avatarsError, setAvatarsError] = useState<string | null>(null);
  const [selAvatar, setSelAvatar] = useState('');
  const [selOutfit, setSelOutfit] = useState('');
  const gallery = useRemote<GalleryItem[]>(() => listGallery(''), []);
  const palette = useRemote(() => listPaletteCatalogue(), []);
  const [selColor, setSelColor] = useState('');
  const [selMaterial, setSelMaterial] = useState('');
  const [fitMode, setFitMode] = useState<FitMode>('wear');
  const loadAvatars = () => listAvatars()
    .then(rows => { setAvatarRows(rows); setAvatarsError(null); })
    .catch((e: unknown) => setAvatarsError(e instanceof Error ? e.message : String(e)));
  useEffect(() => { void loadAvatars(); }, []);
  useEffect(() => {
    if (!selAvatar && avatarRows.length) setSelAvatar(avatarRows[0]!.avatar_id);
  }, [avatarRows, selAvatar]);

  // --- delete saved avatars: one from the picker popup, or all of them ---
  const [confirmAvatarId, setConfirmAvatarId] = useState<string | null>(null);
  const [confirmAllAvatars, setConfirmAllAvatars] = useState(false);
  const [busyAvatars, setBusyAvatars] = useState(false);
  const removeAvatar = async (id: string) => {
    setConfirmAvatarId(null);
    try {
      await deleteAvatar(id);
      if (id === selAvatar) setSelAvatar('');
      await loadAvatars();
      setAvatarsError(null);
    } catch (e) {
      setAvatarsError(e instanceof Error ? e.message : String(e));
    }
  };
  const removeAllAvatars = async () => {
    setConfirmAllAvatars(false);
    setBusyAvatars(true);
    let firstError = '';
    for (const row of avatarRows) {
      try { await deleteAvatar(row.avatar_id); }
      catch (e) { if (!firstError) firstError = e instanceof Error ? e.message : String(e); }
    }
    setBusyAvatars(false);
    setSelAvatar('');
    await loadAvatars();
    setAvatarsError(firstError || null);
  };
  const selectedAvatarRow = avatarRows.find(r => r.avatar_id === selAvatar) ?? null;
  const selectedAvatar = selectedAvatarRow ? {
    sex: selectedAvatarRow.sex
      ?? (typeof selectedAvatarRow.measurements?.sex === 'string' ? selectedAvatarRow.measurements.sex : null),
    age: selectedAvatarRow.age
      ?? (selectedAvatarRow.measurements?.age as number | string | undefined),
  } : null;
  const avatarValidOutfits = filterGalleryForAvatar(gallery.data ?? [], selectedAvatar);
  const visibleOutfits = filterGalleryByMaterial(avatarValidOutfits, selMaterial);
  useEffect(() => {
    if (!visibleOutfits.length) {
      if ((selMaterial || selectedAvatar) && selOutfit) setSelOutfit('');
    } else if (!visibleOutfits.some(i => i.outfit_id === selOutfit)) {
      setSelOutfit(visibleOutfits.find(i => i.built)?.outfit_id ?? visibleOutfits[0]!.outfit_id);
    }
  }, [visibleOutfits, selMaterial, selectedAvatar, selOutfit]);

  // --- fit
  const [fitResult, setFitResult] = useState<string | null>(null);
  const [fitError, setFitError] = useState<string | null>(null);
  const [fitJob, setFitJob] = useState<string | null>(null);
  const [busyFit, setBusyFit] = useState(false);
  const [fitOutcome, setFitOutcome] = useState('');
  const [lastFitMode, setLastFitMode] = useState<FitMode>('wear');
  const navigate = useAppStore(state => state.navigate);

  const buildSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setBuildError(null); setBuildResult(null); setBuildJob(null); setBusyBuild(true); setBuiltId('');
    try {
      const out = await createAvatar({
        sex: form.sex, age: form.age, height: form.height, weight: form.weight,
      });
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      setBuiltId(String((out as Record<string, unknown>).avatar_id ?? ''));
      if (jobId) setBuildJob(jobId); else setBusyBuild(false);
      setBuildResult(JSON.stringify(out, null, 1).slice(0, 600));
    } catch (err) { setBusyBuild(false); setBuildError(err instanceof Error ? err.message : String(err)); }
  };
  const fitSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFitError(null); setFitResult(null); setFitJob(null); setBusyFit(true); setFitOutcome('');
    setLastFitMode(fitMode);
    try {
      const out = await submitAgentRun(buildFitPayload({
        avatar: selAvatar, outfit: selOutfit,
        colorPaletteId: selColor, materialId: selMaterial, mode: fitMode,
      }));
      const jobId = String((out as Record<string, unknown>).job_id ?? '');
      if (jobId) setFitJob(jobId); else setBusyFit(false);
      setFitResult(fitMode === 'walk'
        ? `job ${jobId} queued — generating the 15-second ramp walk.`
        : `job ${jobId} queued — generating the dressed avatar (3D).`);
      // Straight to the Pipeline tab to watch the 1–12 stages advance.
      if (jobId) navigate({ area: 'studio', tab: 'pipeline' });
    } catch (err) { setBusyFit(false); setFitError(err instanceof Error ? err.message : String(err)); }
  };

  const avatarItems = avatarRows.map(row => {
    const m = (row.measurements ?? {}) as Record<string, unknown>;
    const bits = [row.avatar_id,
      row.sex ?? (typeof m.sex === 'string' ? m.sex : ''),
      m.height ? `${m.height}cm` : '', m.weight ? `${m.weight}kg` : '',
      m.age ? `${m.age}y` : ''].filter(Boolean);
    return { value: row.avatar_id, label: bits.join(' · '), imageUrl: avatarThumbUrl(row) };
  });
  const materials = palette.data?.fabrics?.length ? palette.data.fabrics : DEFAULT_GARMENT_MATERIALS;
  const outfitItems = visibleOutfits.map(item => ({
    value: item.outfit_id,
    label: `${item.name || item.outfit_id}${item.category ? ` · ${item.category}` : ''}${item.built ? '' : ' · not built'}`,
    imageUrl: galleryThumbUrl(item),
  }));

  return <div className="avatarfit">
    <section className="avatarfit-sec" aria-label="Build avatar">
      <h2>Build avatar</h2>
      <form className="ws-form avatar-form" onSubmit={buildSubmit}>
        <div className="sex-field">
          <span>Sex</span>
          <div className="sex-select" role="group" aria-label="Sex">
            <button type="button" className="sex-btn" aria-pressed={form.sex === 'female'}
              aria-label="Female" title="Female" onClick={() => setForm(f => ({ ...f, sex: 'female' }))}>
              <FitIcon name="female" /><span className="sr">Female</span>
            </button>
            <button type="button" className="sex-btn" aria-pressed={form.sex === 'male'}
              aria-label="Male" title="Male" onClick={() => setForm(f => ({ ...f, sex: 'male' }))}>
              <FitIcon name="male" /><span className="sr">Male</span>
            </button>
          </div>
        </div>
        <SliderField label="Age" value={form.age} min={PERSON_RANGES.age[0]} max={PERSON_RANGES.age[1]} unit="y" onChange={setNumber('age')} />
        <SliderField label="Height" value={form.height} min={PERSON_RANGES.height[0]} max={PERSON_RANGES.height[1]} unit="cm" onChange={setNumber('height')} />
        <SliderField label="Weight" value={form.weight} min={weightBand.min} max={weightBand.max} unit="kg"
          hint={weightHint} onChange={setNumber('weight')} />
        <button type="submit" disabled={busyBuild}>{busyBuild ? 'Building…' : 'Build avatar'}</button>
      </form>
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
      <form className="fit-line" onSubmit={fitSubmit}>
        <ImagePicker ariaLabel="Choose avatar" items={avatarItems} value={selAvatar}
          onChange={setSelAvatar} emptyText="No saved avatars — create one first."
          disabled={busyAvatars}
          onDeleteItem={id => setConfirmAvatarId(id)}
          onDeleteAll={avatarRows.length > 1 ? () => setConfirmAllAvatars(true) : undefined}
          triggerIcon={<FitIcon name="user" />} />
        <ImagePicker ariaLabel="Choose wardrobe" items={outfitItems} value={selOutfit}
          onChange={setSelOutfit} triggerIcon={<FitIcon name="shirt" />}
          emptyText={selMaterial
            ? 'No garments in this material for this avatar yet.'
            : selectedAvatar
              ? 'No garments valid for this avatar (age/gender) yet.'
              : 'No garments in the wardrobe yet.'} />
        <ColorPalettePicker colors={palette.data?.colors ?? []} value={selColor}
          onChange={setSelColor} loading={palette.loading} />
        <GarmentPalettePicker materials={materials} items={avatarValidOutfits}
          value={selMaterial} onChange={setSelMaterial} />
        <span className="fit-controls-sep" aria-hidden="true" />
        <button type="button" className="fit-icon-btn mode-btn" aria-pressed={fitMode === 'wear'}
          aria-label="Generate avatar wearing garment in 3D view"
          title="Avatar wearing garment — 3D view"
          disabled={busyFit} onClick={() => setFitMode('wear')}>
          <FitIcon name="wear3d" />
        </button>
        <button type="button" className="fit-icon-btn mode-btn" aria-pressed={fitMode === 'walk'}
          aria-label="Generate 15-second avatar ramp walk wearing the garment"
          title="Avatar walking — 15-second ramp walk"
          disabled={busyFit} onClick={() => setFitMode('walk')}>
          <FitIcon name="walk" />
        </button>
        <button type="submit" className="fit-icon-btn fit-generate"
          aria-label={fitMode === 'walk' ? 'Generate 15-second ramp walk' : 'Generate dressed avatar in 3D view'}
          title={fitMode === 'walk' ? 'Generate 15-second ramp walk' : 'Generate dressed avatar (3D view)'}
          disabled={busyFit || !selAvatar || !selOutfit}>
          <FitIcon name="generate" />
        </button>
      </form>
      {avatarsError && <p className="ws-error">Avatars unavailable: {avatarsError}</p>}
      {!avatarRows.length && !avatarsError && <p className="ws-dim">No saved avatars yet — build one above and it will appear here.</p>}
      {gallery.loading && <p className="ws-dim">Loading wardrobe…</p>}
      {gallery.error && <p className="ws-error">Wardrobe unavailable: {gallery.error}</p>}
      {palette.error && <p className="ws-dim">Palettes unavailable: {palette.error}</p>}
      {!selAvatar && <p className="ws-dim">Build or pick an avatar first — fitting needs a body to dress.</p>}
      {fitError && <p className="ws-error" role="alert">{fitError}</p>}
      {fitResult && <p className="ws-result-text" role="status">{fitResult}</p>}
      {fitJob && <JobProgress jobId={fitJob} label="Fitting garment" onDone={status => {
        setBusyFit(false);
        setFitOutcome(status.toUpperCase());
      }} />}
      {fitJob && (fitOutcome === 'DONE' || fitOutcome === 'NEEDS_REVIEW') && (lastFitMode === 'walk'
        ? <video className="fit-walk-video" controls preload="metadata"
            src={`/api/jobs/${encodeURIComponent(fitJob)}/artifacts/output3.mp4`}
            aria-label="Generated 15-second ramp walk" />
        : <a className="fit-artifact-link"
            href={`/api/jobs/${encodeURIComponent(fitJob)}/artifacts/output2.glb`}
            aria-label="Open the dressed avatar 3D model (Output 2)"
            title="Dressed avatar — 3D model (Output 2)">
            <FitIcon name="wear3d" />
          </a>)}
    </section>
    {confirmAvatarId && <ConfirmDialog title="Delete avatar"
      body={`Delete avatar ${confirmAvatarId}? Its record and files are removed. This cannot be undone.`}
      confirmLabel="Delete avatar"
      onConfirm={() => { void removeAvatar(confirmAvatarId); }}
      onCancel={() => setConfirmAvatarId(null)} />}
    {confirmAllAvatars && <ConfirmDialog title="Delete all avatars"
      body={`Delete all ${avatarRows.length} saved avatars and their files? This cannot be undone.`}
      confirmLabel="Delete all avatars"
      onConfirm={() => { void removeAllAvatars(); }}
      onCancel={() => setConfirmAllAvatars(false)} />}
  </div>;
}

function WorkspaceInner({ s: _s }: { s: Session }) {
  return <main className="workspace">
    <header className="ws-head">
      <h1>Avatar &amp; Fit</h1>
    </header>
    <AvatarFitPanel />
  </main>;
}

export const Workspace = WorkspaceInner;
export default WorkspaceInner;
