import { useEffect, useRef, useState } from 'react';
import type { Session } from '../platform/session';
import type { StudioTab } from '../core/viewRouting';
import {
  deleteAllJobs, deleteJob, getHealth, getPipeline, listJobs, PAGE_EMBED_URL, pipelineProgress, pipelineStageTone,
  pipelineViewMode, PIPELINE_VIEW_MODES, UPGRADE_FRAME_URL,
  type JobRow, type PipelineStage, type PipelineView, type PipelineViewMode,
} from './workspaceApi';
import { FitIcon } from './icons';
import { LogButtons } from './JobLogPanel';
import { ConfirmDialog } from './ConfirmDialog';
import { Dock } from './Dock';
import { Watch } from './Watch';

/** FitMe Studio (consolidation): the migrated client/ surfaces as lazy
 * routes of the one SPA — Pipeline (health/jobs over /v1, the live 1–12 stage
 * projection per job from /api/jobs/<id>/pipeline, with list/grid/timeline/
 * compact stage views and a terminal job-log popup), Upgrade (the prebuilt bundle from
 * avatar-ui/upgrade, embedded at /upgrade/ — its /v1 calls ride the same
 * gateway), and Page (the server-rendered gallery document at
 * /page?embed=1). This chunk never imports the 3D Dock stage. */

/** The full body of one pipeline stage (used by the list view and the
 * timeline detail box): name, live activity, actual inputs, warnings. */
function StageDetail({ stage }: { stage: PipelineStage }) {
  return <>
    <strong>{stage.name}</strong>
    {stage.activity_summary && <p>{stage.activity_summary}</p>}
    {(stage.actual_inputs ?? []).length > 0 &&
      <p className="ws-dim">{(stage.actual_inputs ?? []).join(' · ')}</p>}
    {(stage.warnings ?? []).slice(0, 2).map((w, i) => <p key={i} className="pipeline-warning">{w}</p>)}
  </>;
}

const VIEW_ICONS: Record<PipelineViewMode, string> = {
  list: 'viewList', grid: 'viewGrid', timeline: 'viewTimeline', compact: 'viewCompact',
};

function PipelinePanel() {
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [jobs, setJobs] = useState<JobRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [pipe, setPipe] = useState<PipelineView | null>(null);
  const [pipeError, setPipeError] = useState<string | null>(null);
  const selectedRef = useRef('');
  const refreshRef = useRef<() => void>(() => {});
  const [confirmJobId, setConfirmJobId] = useState<string | null>(null);
  const [confirmAllJobs, setConfirmAllJobs] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<PipelineViewMode>(() => {
    try { return pipelineViewMode(window.localStorage.getItem('fitme.pipelineView')); }
    catch { return 'list'; }
  });
  const [tlStage, setTlStage] = useState<number | null>(null);
  const changeView = (mode: PipelineViewMode) => {
    setViewMode(mode);
    try { window.localStorage.setItem('fitme.pipelineView', mode); } catch { /* private mode */ }
  };

  const selectJob = (jobId: string) => {
    selectedRef.current = jobId;
    setSelectedId(jobId);
    setPipe(null);
    setPipeError(null);
    setTlStage(null);
    if (jobId) {
      getPipeline(jobId)
        .then(v => { if (selectedRef.current === jobId) { setPipe(v); setPipeError(null); } })
        .catch((e: unknown) => {
          if (selectedRef.current === jobId) setPipeError(e instanceof Error ? e.message : String(e));
        });
    }
  };

  const removeJob = async (jobId: string) => {
    setConfirmJobId(null);
    try {
      await deleteJob(jobId);
      setDeleteError(null);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : String(e));
    }
    refreshRef.current();
  };

  const removeAllJobs = async () => {
    setConfirmAllJobs(false);
    try {
      const res = await deleteAllJobs();
      const skipped = res.skipped_active ?? [];
      const errs = res.errors ?? [];
      setDeleteError(skipped.length || errs.length
        ? `Deleted ${res.deleted?.length ?? 0} job(s); refused ${skipped.length} still running (cancel them first)${errs.length ? `, ${errs.length} error(s)` : ''}`
        : null);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : String(e));
    }
    refreshRef.current();
  };

  useEffect(() => {
    let off = false;
    getHealth().then(v => { if (!off) setHealth(v); })
      .catch((e: unknown) => { if (!off) setError(e instanceof Error ? e.message : String(e)); });
    // Live refresh: jobs list + the selected job's 1–12 stage projection,
    // polled together so avatar builds and outfit fits visibly advance
    // stage by stage (the /pipeline endpoint derives stage activity from
    // the job's events, artifacts and pipeline_events.jsonl each call).
    const refresh = () => {
      listJobs().then(rows => {
        if (off) return;
        setJobs(rows);
        setError(null);
        const preferred = rows.find(r => ['RUNNING', 'QUEUED'].includes(String(r.status ?? '').toUpperCase()))
          ?? rows[0];
        const current = rows.some(r => r.job_id === selectedRef.current) ? selectedRef.current : '';
        const id = current || preferred?.job_id || '';
        if (id) {
          if (id !== selectedRef.current) selectJob(id);
          else {
            getPipeline(id)
              .then(v => { if (!off && selectedRef.current === id) { setPipe(v); setPipeError(null); } })
              .catch((e: unknown) => {
                if (!off && selectedRef.current === id) setPipeError(e instanceof Error ? e.message : String(e));
              });
          }
        } else {
          selectedRef.current = '';
          setSelectedId('');
          setPipe(null);
        }
      }).catch((e: unknown) => { if (!off) setError(e instanceof Error ? e.message : String(e)); });
    };
    refreshRef.current = refresh;
    refresh();
    const iv = window.setInterval(refresh, 2000);
    return () => { off = true; window.clearInterval(iv); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const progress = pipelineProgress(pipe);
  const stages = [...(pipe?.stages ?? [])].sort((a, b) => a.stage_number - b.stage_number);
  const tlSel = stages.find(st => st.stage_number === tlStage) ?? progress.active ?? stages[0] ?? null;
  const queued = jobs?.filter(j => String(j.status ?? '').toUpperCase() === 'QUEUED').length;
  const running = jobs?.filter(j => String(j.status ?? '').toUpperCase() === 'RUNNING').length;
  return <section aria-label="Studio pipeline">
    <h2 className="studio-title">Pipeline</h2>
    {error && <p className="ws-error" role="alert">API unavailable: {error}</p>}
    {health && <p className="ws-dim">API {String(health.status ?? 'ok')}
      {typeof queued === 'number' && jobs?.length ? ` · queued ${queued}` : ''}
      {typeof running === 'number' && jobs?.length ? ` · running ${running}` : ''}</p>}
    {jobs && jobs.length === 0 && <p className="ws-dim">No jobs yet — run a fitting from FitMe Core first.</p>}
    {jobs && jobs.length > 0 && <>
      <div className="pipeline-jobs" role="group" aria-label="Jobs">
        {jobs.map(job => (
          <span className="pipeline-job-chip" key={job.job_id}>
            <button type="button" className="pipeline-job-btn"
              aria-pressed={selectedId === job.job_id}
              aria-label={`Show stages for job ${job.job_id}`}
              onClick={() => selectJob(job.job_id)}>
              <strong>{job.job_id}</strong>
              <span className="ws-dim">{job.template ?? 'job'} · {job.status ?? '?'}</span>
            </button>
            <button type="button" className="pipeline-job-del"
              aria-label={`Delete job ${job.job_id}`} title={`Delete job ${job.job_id}`}
              onClick={() => setConfirmJobId(job.job_id)}><FitIcon name="trash" /></button>
          </span>
        ))}
        <button type="button" className="pipeline-delete-all"
          aria-label="Delete all jobs" title="Delete all jobs"
          onClick={() => setConfirmAllJobs(true)}>
          <FitIcon name="trash" /><span>Delete all jobs</span>
        </button>
      </div>
      {deleteError && <p className="ws-error" role="alert">{deleteError}</p>}
      {pipeError && <p className="ws-error" role="alert">Stages unavailable: {pipeError}</p>}
      {!pipe && !pipeError && <p className="ws-dim">Loading stages 1–12…</p>}
      {pipe && <>
        <div className="pipeline-head">
          <strong>{pipe.job_id}</strong>
          <span className="ws-dim">
            {pipe.overall_status ?? pipe.source_status ?? ''}
            {pipe.workflow ? ` · workflow ${pipe.workflow}` : ''}
            {pipe.avatar_id ? ` · avatar ${pipe.avatar_id}` : ''}
            {pipe.outfit_name || pipe.outfit_id ? ` · outfit ${pipe.outfit_name ?? pipe.outfit_id}` : ''}
          </span>
          <span className="pipeline-head-actions">
            <span className="pipeline-views" role="group" aria-label="Stage view type">
              {PIPELINE_VIEW_MODES.map(mode => <button key={mode} type="button"
                aria-pressed={viewMode === mode} aria-label={`${mode} view`} title={`${mode} view`}
                onClick={() => changeView(mode)}><FitIcon name={VIEW_ICONS[mode]} /></button>)}
            </span>
            <LogButtons jobId={pipe.job_id} />
          </span>
        </div>
        <div className="job-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={progress.percent} aria-label="Pipeline stage progress">
          <div className="job-bar-fill" style={{ width: `${progress.percent}%` }} />
        </div>
        <p className="ws-dim">
          {progress.active
            ? `Stage ${progress.active.stage_number} of ${progress.total} — ${progress.active.name}${progress.active.activity_summary ? `: ${progress.active.activity_summary}` : ''}`
            : progress.terminal
              ? `Finished — ${progress.done} of ${progress.total} stages observed`
              : `Waiting for the first stage…`}
          {progress.percent > 0 && !progress.active ? ` · ${progress.percent}%` : ''}
        </p>
        {viewMode === 'list' && <ol className="pipeline-stages">
          {stages.map(stage => {
            const tone = pipelineStageTone(stage.status);
            const isActive = progress.active?.stage_number === stage.stage_number;
            return <li key={stage.stage_number} className={`pipeline-stage tone-${tone}`}
              aria-current={isActive ? 'step' : undefined}>
              <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
              <div className="pipeline-stage-body">
                <StageDetail stage={stage} />
              </div>
              <span className="pipeline-status">{stage.status}</span>
            </li>;
          })}
        </ol>}
        {viewMode === 'grid' && <ol className="pipeline-grid">
          {stages.map(stage => {
            const tone = pipelineStageTone(stage.status);
            const isActive = progress.active?.stage_number === stage.stage_number;
            return <li key={stage.stage_number} className={`pipeline-card tone-${tone}`}
              aria-current={isActive ? 'step' : undefined}>
              <span className="pipeline-card-top">
                <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
                <span className="pipeline-status">{stage.status}</span>
              </span>
              <strong>{stage.name}</strong>
              {stage.activity_summary && <p className="pipeline-card-act">{stage.activity_summary}</p>}
              {(stage.warnings ?? []).length > 0 && <p className="pipeline-warning">{stage.warnings![0]}</p>}
            </li>;
          })}
        </ol>}
        {viewMode === 'timeline' && <div className="pipeline-timeline">
          <div className="pipeline-rail" role="group" aria-label="Pipeline stages timeline">
            {stages.map(stage => {
              const tone = pipelineStageTone(stage.status);
              const isActive = progress.active?.stage_number === stage.stage_number;
              return <button key={stage.stage_number} type="button" className={`pipeline-node tone-${tone}`}
                aria-pressed={tlSel?.stage_number === stage.stage_number}
                aria-current={isActive ? 'step' : undefined}
                aria-label={`Stage ${stage.stage_number}: ${stage.name} — ${stage.status}`}
                title={`${stage.name} — ${stage.status}`}
                onClick={() => setTlStage(stage.stage_number)}>
                <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
                <span className="pipeline-node-name" aria-hidden="true">{stage.name}</span>
              </button>;
            })}
          </div>
          {tlSel && <div className={`pipeline-timeline-detail tone-${pipelineStageTone(tlSel.status)}`}>
            <div className="pipeline-stage-body">
              <StageDetail stage={tlSel} />
            </div>
            <span className="pipeline-status">{tlSel.status}</span>
          </div>}
        </div>}
        {viewMode === 'compact' && <ol className="pipeline-compact">
          {stages.map(stage => {
            const tone = pipelineStageTone(stage.status);
            const isActive = progress.active?.stage_number === stage.stage_number;
            return <li key={stage.stage_number} className={`tone-${tone}`}
              aria-current={isActive ? 'step' : undefined}
              title={stage.activity_summary || stage.name}>
              <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
              <span className="pipeline-compact-name">{stage.name}</span>
              <span className="pipeline-status">{stage.status}</span>
            </li>;
          })}
        </ol>}
        {(pipe.errors ?? []).slice(0, 4).map((e, i) => <p key={i} className="ws-error">{e}</p>)}
      </>}
    </>}
    {confirmJobId && <ConfirmDialog title="Delete job"
      body={`Delete job ${confirmJobId} and its files? This cannot be undone.`}
      confirmLabel="Delete job"
      onConfirm={() => { void removeJob(confirmJobId); }}
      onCancel={() => setConfirmJobId(null)} />}
    {confirmAllJobs && <ConfirmDialog title="Delete all jobs"
      body={`Delete all ${jobs?.length ?? 0} jobs and their files? Jobs still running are refused (cancel them first). This cannot be undone.`}
      confirmLabel="Delete all jobs"
      onConfirm={() => { void removeAllJobs(); }}
      onCancel={() => setConfirmAllJobs(false)} />}
  </section>;
}

export function StudioView({ s, tab }: { s: Session; tab: StudioTab }) {
  // Edna lives under Studio now: its Dock (and, on watch-sized screens
  // only, the Watch face) render full-bleed without the studio padding.
  if (tab === 'dock') return <Dock s={s} />;
  if (tab === 'watch') return <Watch s={s} />;
  return <main className="studio">
    {tab === 'pipeline' && <PipelinePanel />}
    {tab === 'upgrade' && <iframe className="studio-frame" src={UPGRADE_FRAME_URL}
      title="FitMe Upgrade studio" sandbox="allow-scripts allow-same-origin allow-forms allow-popups" />}
    {tab === 'page' && <iframe className="studio-frame" src={PAGE_EMBED_URL}
      title="FitMe gallery page" sandbox="allow-scripts allow-same-origin" />}
  </main>;
}

export default StudioView;
