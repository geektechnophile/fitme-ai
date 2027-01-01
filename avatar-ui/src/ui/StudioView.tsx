import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import type { StudioTab } from '../core/viewRouting';
import {
  avatarGlbUrl, avatarMetaLine, avatarThumbUrl, avatarTitle,
  deleteAllJobs, deleteAllOutputs, deleteAvatar, deleteJob, deleteOutputFile,
  formatBytes, formatDuration, formatOutputDate, getHealth, getPipeline, jobStatusTone, listAvatars, listJobs, listOutputs, outputMetaLine,
  PAGE_EMBED_URL, pipelineJobsView, pipelineProgress, pipelineStageTone, stageViewKind,
  type StageViewKind,
  pipelineViewMode, PIPELINE_VIEW_MODES, UPGRADE_FRAME_URL,
  type AvatarRow, type JobRow, type OutputRow, type PipelineJobsView, type PipelineStage, type PipelineView, type PipelineViewMode,
} from './workspaceApi';
import { FitIcon } from './icons';
import { LogButtons } from './JobLogPanel';
import { ConfirmDialog } from './ConfirmDialog';
import { Dock } from './Dock';

const ModelViewer = lazy(() => import('../render/ModelViewer'));
import { Watch } from './Watch';

/** FitMe Studio (consolidation): the migrated client/ surfaces as lazy
 * routes of the one SPA — Pipeline (health/jobs over /v1, the live 1–12 stage
 * projection per job from /api/jobs/<id>/pipeline, with list/grid/timeline/
 * compact stage views and a terminal job-log popup), Upgrade (the prebuilt bundle from
 * avatar-ui/upgrade, embedded at /upgrade/ — its /v1 calls ride the same
 * gateway), and Page (the server-rendered gallery document at
 * /page?embed=1). This chunk never imports the 3D Dock stage. */

/** Viewer icon offered on stages 2 / 5 / 6 once they have produced
 * something: 2D pattern, fabric & colour, front/back + 3D drape. */
const STAGE_VIEW_META: Record<StageViewKind, { icon: string; label: string }> = {
  pattern: { icon: 'pattern2d', label: 'View 2D pattern' },
  fabric: { icon: 'fabric', label: 'View fabric & colour' },
  drape: { icon: 'view360', label: '2D / 3D' },
};

function StageViewButton({ stage, onView }: {
  stage: PipelineStage;
  onView?: (kind: StageViewKind, stage: PipelineStage) => void;
}) {
  const kind = stageViewKind(stage);
  if (!kind || !onView) return null;
  const meta = STAGE_VIEW_META[kind];
  return <button type="button" className="stage-view-btn"
    aria-label={`${meta.label} — stage ${stage.stage_number}: ${stage.name}`}
    title={meta.label}
    onClick={() => onView(kind, stage)}>
    <FitIcon name={meta.icon} /><span>{meta.label}</span>
  </button>;
}

/** The full body of one pipeline stage (used by the list view and the
 * timeline detail box): name, live activity, actual inputs, warnings. */
function StageDetail({ stage, onView }: {
  stage: PipelineStage;
  onView?: (kind: StageViewKind, stage: PipelineStage) => void;
}) {
  return <>
    <span className="pipeline-stage-title">
      <strong>{stage.name}</strong>
      <StageViewButton stage={stage} onView={onView} />
    </span>
    {stage.activity_summary && <p>{stage.activity_summary}</p>}
    {(stage.actual_inputs ?? []).length > 0 &&
      <p className="ws-dim">{(stage.actual_inputs ?? []).join(' · ')}</p>}
    {(stage.warnings ?? []).slice(0, 2).map((w, i) => <p key={i} className="pipeline-warning">{w}</p>)}
    {(stage.log ?? []).length > 0 && <div className="pipeline-log">
      {(stage.log ?? []).map((l, i) =>
        <p key={i} className={l.trimStart().startsWith('!') ? 'pipeline-log-err' : undefined}>{l}</p>)}
    </div>}
  </>;
}

const VIEW_ICONS: Record<PipelineViewMode, string> = {
  list: 'viewList', grid: 'viewGrid', timeline: 'viewTimeline', compact: 'viewCompact',
};

const JOB_TERMINAL = new Set(['DONE', 'BROKE', 'FAILED', 'COMPLETED', 'CANCELLED', 'REFUSED', 'NEEDS_REVIEW']);

/** Live elapsed/total timer for the selected job, shown beside the log
 * buttons: ticks every second while the job runs, freezes at its total
 * when it finishes. Start = started_at when known, else created_at. */
function JobTimer({ row }: { row: JobRow | null }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  const jobId = row?.job_id ?? '';
  const live = !!row && !JOB_TERMINAL.has(String(row.status ?? '').toUpperCase());
  useEffect(() => {
    if (!live) return;
    const iv = window.setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => window.clearInterval(iv);
  }, [live, jobId]);
  if (!row) return null;
  const start = typeof row.started_at === 'number' ? row.started_at : row.created_at;
  if (typeof start !== 'number') return null;
  const end = typeof row.finished_at === 'number' ? row.finished_at : now;
  return <span className="job-timer" title={live ? 'Elapsed time' : 'Total time'}>
    <FitIcon name="clock" /><span>{formatDuration(end - start)}</span>
  </span>;
}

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
  const [stagePopup, setStagePopup] = useState<{ kind: StageViewKind; stage: PipelineStage } | null>(null);
  const changeView = (mode: PipelineViewMode) => {
    setViewMode(mode);
    try { window.localStorage.setItem('fitme.pipelineView', mode); } catch { /* private mode */ }
  };
  const [jobsView, setJobsView] = useState<PipelineJobsView>(() => {
    try { return pipelineJobsView(window.localStorage.getItem('fitme.pipelineJobsView')); }
    catch { return 'chips'; }
  });
  const changeJobsView = (mode: PipelineJobsView) => {
    setJobsView(mode);
    try { window.localStorage.setItem('fitme.pipelineJobsView', mode); } catch { /* private mode */ }
  };

  const selectJob = (jobId: string) => {
    selectedRef.current = jobId;
    setSelectedId(jobId);
    setPipe(null);
    setPipeError(null);
    setTlStage(null);
    setStagePopup(null);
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
  const selectedRow = jobs?.find(j => j.job_id === selectedId) ?? null;
  const jobAge = (job: JobRow) => typeof job.created_at === 'number'
    ? formatDuration(Math.max(0, Date.now() / 1000 - job.created_at)) : '';
  const jobDelBtn = (job: JobRow) => <button type="button" className="pipeline-job-del"
    aria-label={`Delete job ${job.job_id}`} title={`Delete job ${job.job_id}`}
    onClick={() => setConfirmJobId(job.job_id)}><FitIcon name="trash" /></button>;
  const deleteAllBtn = <button type="button" className="pipeline-delete-all"
    disabled={!jobs?.length} aria-label="Delete all jobs"
    title={jobs?.length ? 'Delete all jobs' : 'No jobs to delete'}
    onClick={() => setConfirmAllJobs(true)}>
    <FitIcon name="trash" /><span>Delete all jobs</span>
  </button>;
  /** Row progress for the Jobs list: the selected job's live pipeline
   * percent; other terminal jobs read complete, the rest not started. */
  const jobPercent = (job: JobRow) => selectedId === job.job_id && pipe ? progress.percent
    : JOB_TERMINAL.has(String(job.status ?? '').toUpperCase()) ? 100 : 0;
  const jobMainBtn = (job: JobRow, className: string, children: ReactNode) =>
    <button type="button" className={className}
      aria-pressed={selectedId === job.job_id}
      aria-label={`Show stages for job ${job.job_id}`}
      onClick={() => selectJob(job.job_id)}>{children}</button>;
  return <section aria-label="Studio jobs">
    <h2 className="studio-title">Jobs</h2>
    {error && <p className="ws-error" role="alert">API unavailable: {error}</p>}
    {health && <p className="ws-dim">API {String(health.status ?? 'ok')}
      {typeof queued === 'number' && jobs?.length ? ` · queued ${queued}` : ''}
      {typeof running === 'number' && jobs?.length ? ` · running ${running}` : ''}</p>}
    {jobs && <>
      <div className="jobs-toolbar">
        <span className="ws-dim">View</span>
        <span className="jobs-segmented" role="group" aria-label="Jobs list view type">
          {([['compact', 'Compact'], ['grid', 'Cards'], ['list', 'List']] as const).map(([mode, label]) => <button key={mode} type="button"
            aria-pressed={jobsView === mode} aria-label={`${label} view`} title={`${label} view`}
            onClick={() => changeJobsView(mode)}>{label}</button>)}
        </span>
        <span className="jobs-toolbar-spacer" />
        {deleteAllBtn}
      </div>
      <p className="ws-dim jobs-caption">Deleting jobs also deletes their job files. Running and queued jobs are kept.</p>
      {jobs.length === 0 && <p className="ws-dim">No jobs yet — run a fitting from FitMe Core first.</p>}
      {jobsView === 'chips' && jobs.length > 0 && <div className="pipeline-jobs" role="group" aria-label="Jobs">
        {jobs.map(job => (
          <span className="pipeline-job-chip" key={job.job_id}>
            {jobMainBtn(job, 'pipeline-job-btn', <>
              <strong>{job.job_id}</strong>
              <span className="ws-dim">{job.template ?? 'job'} · {job.status ?? '?'}</span>
            </>)}
            {jobDelBtn(job)}
          </span>
        ))}
      </div>}
      {jobsView === 'list' && jobs.length > 0 && <>
        <ol className="pipeline-jobs-list">
          {jobs.map(job => (
            <li key={job.job_id} className={`pipeline-job-row tone-${jobStatusTone(job.status)}${selectedId === job.job_id ? ' is-selected' : ''}`}>
              {jobMainBtn(job, 'pipeline-job-row-main', <>
                <span className="job-info">
                  <strong>{job.job_id}</strong>
                  <span className="ws-dim">{job.template ?? 'job'}{jobAge(job) ? ` · ${jobAge(job)}` : ''}</span>
                </span>
                <span className="job-progress-wrap">
                  <span className="job-status-line"><span className="pipeline-job-dot" aria-hidden="true" />{job.status ?? '?'}{selectedId === job.job_id && pipe ? ` · ${progress.percent}%` : ''}</span>
                  <span className="job-progress-bar" aria-hidden="true"><span className="job-progress-fill" style={{ width: `${jobPercent(job)}%` }} /></span>
                </span>
              </>)}
              {jobDelBtn(job)}
            </li>
          ))}
        </ol>
      </>}
      {jobsView === 'grid' && jobs.length > 0 && <>
        <ol className="pipeline-jobs-grid">
          {jobs.map(job => (
            <li key={job.job_id}
              className={`pipeline-job-card tone-${jobStatusTone(job.status)}${selectedId === job.job_id ? ' is-selected' : ''}`}>
              {jobMainBtn(job, 'pipeline-job-card-main', <>
                <span className="pipeline-card-top">
                  <span className="pipeline-job-dot" aria-hidden="true" />
                  <span className="pipeline-status">{job.status ?? '?'}</span>
                </span>
                <strong>{job.job_id}</strong>
                <span className="ws-dim">{job.template ?? 'job'}{jobAge(job) ? ` · ${jobAge(job)}` : ''}</span>
                <span className="job-progress-bar" aria-hidden="true"><span className="job-progress-fill" style={{ width: `${jobPercent(job)}%` }} /></span>
              </>)}
              {jobDelBtn(job)}
            </li>
          ))}
        </ol>
      </>}
      {jobsView === 'compact' && jobs.length > 0 && <>
        <ol className="pipeline-jobs-compact">
          {jobs.map(job => (
            <li key={job.job_id} className={`pipeline-job-compact-row tone-${jobStatusTone(job.status)}${selectedId === job.job_id ? ' is-selected' : ''}`}>
              {jobMainBtn(job, 'pipeline-job-compact-main', <>
                <span className="job-info">
                  <strong>{job.job_id}</strong>
                  <span className="ws-dim">{job.template ?? 'job'}{jobAge(job) ? ` · ${jobAge(job)}` : ''}</span>
                </span>
                <span className="job-progress-wrap">
                  <span className="job-status-line"><span className="pipeline-job-dot" aria-hidden="true" />{job.status ?? '?'}{selectedId === job.job_id && pipe ? ` · ${progress.percent}%` : ''}</span>
                  <span className="job-progress-bar" aria-hidden="true"><span className="job-progress-fill" style={{ width: `${jobPercent(job)}%` }} /></span>
                </span>
              </>)}
              {jobDelBtn(job)}
            </li>
          ))}
        </ol>
      </>}
      {deleteError && <p className="ws-error" role="alert">{deleteError}</p>}
      {pipeError && <p className="ws-error" role="alert">Stages unavailable: {pipeError}</p>}
      {!pipe && !pipeError && jobs.length > 0 && <p className="ws-dim">Loading stages 1–12…</p>}
      {pipe && <div className="pipeline-overview">
        <div className="pipeline-overview-head">
          <div className="pipeline-overview-title">
            <span className="pipeline-eyebrow">Job Pipeline</span>
            <span className="pipeline-title-row">
              <h3>Pipeline overview</h3>
              <span className="pipeline-job-id">{pipe.job_id}</span>
            </span>
            <span className="ws-dim">
              {pipe.outfit_name || pipe.outfit_id || 'Outfit not specified'}
              {pipe.workflow ? ` · workflow ${pipe.workflow}` : ''}
              {pipe.avatar_id ? ` · avatar ${pipe.avatar_id}` : ''}
            </span>
          </div>
          <div className="pipeline-meta">
            <span className="pipeline-status-pill">JOB STATUS <strong className="pipeline-status">{pipe.overall_status ?? pipe.source_status ?? ''}</strong></span>
            <span className="pipeline-time-pill">TOTAL TIME <JobTimer row={selectedRow} /> includes queue</span>
            <button type="button" className="pipeline-meta-btn" onClick={() => refreshRef.current()}>Refresh</button>
            <button type="button" className="pipeline-meta-btn" aria-pressed={viewMode === 'compact'}
              onClick={() => changeView(viewMode === 'compact' ? 'timeline' : 'compact')}>
              {viewMode === 'compact' ? 'Detailed view' : 'Compact view'}
            </button>
            <span className="pipeline-views" role="group" aria-label="Stage view type">
              {PIPELINE_VIEW_MODES.map(mode => <button key={mode} type="button"
                aria-pressed={viewMode === mode} aria-label={`${mode} view`} title={`${mode} view`}
                onClick={() => changeView(mode)}><FitIcon name={VIEW_ICONS[mode]} /></button>)}
            </span>
            <LogButtons jobId={pipe.job_id} />
          </div>
        </div>
        <div className="job-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={progress.percent} aria-label="Pipeline stage progress">
          <div className="job-bar-fill" style={{ width: `${progress.percent}%` }} />
        </div>
        <div className="pipeline-status-banner">
          <span className="status-orb" aria-hidden="true" />
          <div>
            <span className="pipeline-eyebrow">{`Pipeline Status · ${progress.active ? `Stage ${progress.active.stage_number} running` : 'No stage currently running'}`}</span>
            <span className="pipeline-banner-title">Job status <span className="pipeline-status">{pipe.overall_status ?? pipe.source_status ?? ''}</span></span>
            <p className="ws-dim">
              {progress.active
                ? `Stage ${progress.active.stage_number} of ${progress.total} — ${progress.active.name}${progress.active.activity_summary ? `: ${progress.active.activity_summary}` : ''}`
                : progress.terminal
                  ? `Finished — ${progress.done} of ${progress.total} stages observed`
                  : `Waiting for the first stage…`}
              {progress.percent > 0 && !progress.active ? ` · ${progress.percent}%` : ''}
            </p>
          </div>
        </div>
        {viewMode === 'list' && <ol className="pipeline-stages">
          {stages.map(stage => {
            const tone = pipelineStageTone(stage.status);
            const isActive = progress.active?.stage_number === stage.stage_number;
            return <li key={stage.stage_number} className={`pipeline-stage tone-${tone}`}
              aria-current={isActive ? 'step' : undefined}>
              <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
              <div className="pipeline-stage-body">
                <StageDetail stage={stage} onView={(kind, st) => setStagePopup({ kind, stage: st })} />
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
              <span className="pipeline-stage-title">
                <strong>{stage.name}</strong>
                <StageViewButton stage={stage} onView={(kind, st) => setStagePopup({ kind, stage: st })} />
              </span>
              {stage.activity_summary && <p className="pipeline-card-act">{stage.activity_summary}</p>}
              {(stage.warnings ?? []).length > 0 && <p className="pipeline-warning">{stage.warnings![0]}</p>}
            </li>;
          })}
        </ol>}
        {viewMode === 'timeline' && <div className="pipeline-timeline">
          <div className="pipeline-sidebar-head"><span>Pipeline Stages</span><span>{stages.length} Stages</span></div>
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
              <StageDetail stage={tlSel} onView={(kind, st) => setStagePopup({ kind, stage: st })} />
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
              <StageViewButton stage={stage} onView={(kind, st) => setStagePopup({ kind, stage: st })} />
              <span className="pipeline-status">{stage.status}</span>
            </li>;
          })}
        </ol>}
        {stagePopup && <StagePopup jobId={pipe.job_id} kind={stagePopup.kind}
          stage={stagePopup.stage} onClose={() => setStagePopup(null)} />}
      </div>}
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

/** Small modal <dialog> wrapper (Baymax-styled): showModal on mount, close
 * on Escape/backdrop/button; the parent clears its state via onClose. */
function ModalDialog({ title, wide, onClose, children }: {
  title: string; wide?: boolean; onClose: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  return <dialog ref={ref} className={`modal-dialog${wide ? ' modal-wide' : ''}`}
    aria-label={title} onClose={onClose}
    onClick={e => { if (e.target === e.currentTarget) ref.current?.close(); }}>
    <div className="modal-head">
      <strong>{title}</strong>
      <button type="button" className="icon" aria-label="Close dialog"
        onClick={() => ref.current?.close()}><FitIcon name="close" /></button>
    </div>
    <div className="modal-body">{children}</div>
  </dialog>;
}

/** Stage viewers (Stitch icons on stages 2 / 5 / 6): each opens the
 * recorded artifact for the selected job in a popup — the generated 2D
 * pattern, the fabric + colour actually used, and the stitched garment
 * front/back stills plus its 3D drape mesh. */
function StagePopup({ jobId, kind, stage, onClose }: {
  jobId: string; kind: StageViewKind; stage: PipelineStage; onClose: () => void;
}) {
  const enc = encodeURIComponent(jobId);
  if (kind === 'pattern') {
    // View vs download are different files: the popup shows the enlarged
    // screen overview (bigger labels + markings, fitted cleanly), while the
    // download/print link is the untouched original-size 1:1 pattern sheet.
    const url = `/api/jobs/${enc}/pipeline/stage2/dimensioned.svg`;
    const viewUrl = `/api/jobs/${enc}/pipeline/stage2/overview.svg`;
    return <ModalDialog title={`2D pattern — ${stage.name}`} wide onClose={onClose}>
      <p className="ws-dim">Screen view — each piece enlarged with larger labels and markings so it reads cleanly. For download or printing use the original-size 1:1 pattern below (print at 100% and verify the 1 cm grid).</p>
      <PatternArt url={viewUrl} alt="Generated 2D pattern of the garment (enlarged screen view)" />
      <PatternDetails jobId={jobId} />
      <p><a className="out-link" href={url} target="_blank" rel="noreferrer">Open original-size (1:1) pattern — download / print at 100%</a></p>
    </ModalDialog>;
  }
  if (kind === 'fabric') {
    return <ModalDialog title={`Fabric & colour — ${stage.name}`} wide onClose={onClose}>
      <FabricArt jobId={jobId} />
    </ModalDialog>;
  }
  return <ModalDialog title={`Stitched garment — ${stage.name}`} wide onClose={onClose}>
    <DrapeArt jobId={jobId} />
  </ModalDialog>;
}

function PatternArt({ url, alt }: { url: string; alt: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <p className="ws-dim">No 2D pattern was recorded for this job yet — it is generated when a garment is fitted.</p>;
  return <img className="stage-art-img" src={url} alt={alt} onError={() => setFailed(true)} />;
}

interface PatternGeometryCheck {
  check?: string; piece?: string; message?: string;
}
interface PatternGeometryValidation {
  verdict?: string;
  faults?: PatternGeometryCheck[];
  warnings?: PatternGeometryCheck[];
  pair_adjustments?: Array<{ pair?: string[]; area_diff_before_pct?: number; action?: string }>;
}

interface PatternPanelRow {
  index?: number; component?: string; panel?: string;
  width_mm?: number; height_mm?: number; total_outline_length_mm?: number;
  cut_quantity?: number | null; grainline?: string | null;
  notches?: number | null; seam_allowance_mm?: number | null; source?: string | null; rag_chunks?: string[] | null;
}

function PatternDetails({ jobId }: { jobId: string }) {
  const [doc, setDoc] = useState<{ panels?: PatternPanelRow[]; source?: string; regularized?: boolean; geometry_validation?: PatternGeometryValidation } | null>(null);
  const [failed, setFailed] = useState(false);
  const enc = encodeURIComponent(jobId);
  useEffect(() => {
    let off = false;
    fetch(`/api/jobs/${enc}/pipeline/stage2/measurements.json`, { cache: 'no-store', headers: { Accept: 'application/json' } })
      .then(async r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then((v: { panels?: PatternPanelRow[]; source?: string; regularized?: boolean; geometry_validation?: PatternGeometryValidation }) => { if (!off) setDoc(v); })
      .catch(() => { if (!off) setFailed(true); });
    return () => { off = true; };
  }, [enc]);
  const pieces = doc?.panels ?? [];
  return <div className="pattern-details">
    <h3 className="out-h">Pattern details — pieces, scale, allowances</h3>
    {failed && <p className="ws-dim">Piece measurements were not recorded for this job; the drawing above still carries each piece’s labels and dimensions.</p>}
    {!failed && !doc && <p className="ws-dim">Loading piece measurements…</p>}
    {pieces.length > 0 && <table className="pattern-table">
      <thead><tr><th>Piece</th><th>Size (mm)</th><th>Outline</th><th>Seam allow.</th><th>Grain</th><th>Notches</th><th>Cut</th></tr></thead>
      <tbody>{pieces.map((row, i) => <tr key={row.index ?? i}>
        <td>{row.index}. {row.component} / {row.panel}{row.source ? ` · ${row.source}` : ''}{row.rag_chunks?.length ? ` · RAG: ${row.rag_chunks.join(', ')}` : ''}</td>
        <td>{row.width_mm} × {row.height_mm}</td>
        <td>{row.total_outline_length_mm} mm</td>
        <td>{row.seam_allowance_mm != null ? `${row.seam_allowance_mm} mm` : '—'}</td>
        <td>{row.grainline ?? '—'}</td>
        <td>{row.notches ?? '—'}</td>
        <td>{row.cut_quantity ?? '—'}×</td>
      </tr>)}</tbody>
    </table>}
    {doc?.geometry_validation && <div className="pattern-geometry">
      <h4 className="out-h">Geometric accuracy — {doc.geometry_validation.verdict}</h4>
      {doc.source && <p className="ws-dim">Source: {doc.source}{doc.regularized ? ' (outlines regularized: simplified, smoothed, paired pieces symmetrized)' : ''}</p>}
      {[...(doc.geometry_validation.faults ?? []), ...(doc.geometry_validation.warnings ?? [])].map((f, i) =>
        <p key={i} className="pattern-geometry-issue">{f.message}</p>)}
      {(doc.geometry_validation.pair_adjustments ?? []).map((adj, i) =>
        <p key={`adj-${i}`} className="ws-dim">Pair {adj.pair?.join(' / ')}: {adj.action} (area differed {adj.area_diff_before_pct}% before).</p>)}
    </div>}
    <ul className="pattern-checklist">
      <li>✓ Layout &amp; scale — the screen view enlarges each piece for reading; the download/print file lays the pieces out side by side on a 1 cm grid at 1:1 true size (cm ruler along the top) — verify the grid squares when printing.</li>
      <li>✓ Seam allowances — magenta border is the 0.8 cm cut/allowance line; dashed black is the stitch (seam) line (approximate offset; verify per fabric).</li>
      <li>✓ Notches &amp; balance — red triangles mark join points at piece extremes; arrows show the grain/balance line.</li>
      <li>✓ Fitting lines — perimeter edges between notches are the joining lines (armholes, side seams); match pieces by label.</li>
      <li>— Grading lines — not in this single-size recording; grade from the base size for other sizes.</li>
      <li>— Buttons, zippers, pockets, pleats, darts — not drawn in the panel outlines; place them from the garment spec and mark the paper pattern.</li>
    </ul>
  </div>;
}

interface FabricPiece {
  piece?: string; fabric_identifier?: string;
  color?: { hex?: string; pantone?: string };
  fiber_composition?: string; gsm?: number | null;
}

function FabricArt({ jobId }: { jobId: string }) {
  const [doc, setDoc] = useState<{ pieces?: FabricPiece[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const enc = encodeURIComponent(jobId);
  useEffect(() => {
    let off = false;
    fetch(`/api/jobs/${enc}/pipeline/materials/care.json`, { cache: 'no-store', headers: { Accept: 'application/json' } })
      .then(async r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then((v: { pieces?: FabricPiece[] }) => { if (!off) setDoc(v); })
      .catch(() => { if (!off) setFailed(true); });
    return () => { off = true; };
  }, [enc]);
  const pieces = doc?.pieces ?? [];
  return <>
    {failed && <p className="ws-dim">No fabric record was saved for this job yet — it is recorded when a garment is fitted.</p>}
    {!failed && !doc && <p className="ws-dim">Loading fabric…</p>}
    {pieces.length > 0 && <div className="fabric-pieces">
      {pieces.map((p, i) => <div className="fabric-piece" key={i}>
        <span className="fabric-chip" aria-hidden="true"
          style={{ background: p.color?.hex ?? 'transparent' }} />
        <span>
          <strong>{p.piece ?? 'Garment piece'}</strong>
          <span className="ws-dim">
            {` · ${p.fabric_identifier ?? 'fabric'}${p.color?.hex ? ` · ${p.color.hex}` : ''}${p.color?.pantone ? ` · ${p.color.pantone}` : ''}`}
          </span>
          <span className="ws-dim fabric-fiber">
            {[p.fiber_composition, p.gsm != null ? `${p.gsm} GSM` : ''].filter(Boolean).join(' · ')}
          </span>
        </span>
      </div>)}
    </div>}
    <img className="stage-art-img" src={`/api/jobs/${enc}/pipeline/materials/swatches.svg`}
      alt="Actual fabric swatches with the colours used for this garment"
      onError={e => { (e.target as HTMLImageElement).style.display = 'none'; }} />
  </>;
}

function DrapeArt({ jobId }: { jobId: string }) {
  const enc = encodeURIComponent(jobId);
  // Front/back stills are rendered from the fitted GLB on demand; the
  // Stitch poll starts that render, and this popup retries until READY.
  // The 2D stills and the 3D viewer are independent: the 3D model mounts
  // immediately (the server serves the fitted GLB itself when no rendered
  // preview exists yet) instead of waiting on the front still — a failed
  // or slow 2D render must never blank the 3D view, and vice versa.
  const [frontOk, setFrontOk] = useState(false);
  const [backOk, setBackOk] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (frontOk || attempt >= 24) return;
    const iv = window.setInterval(() => setAttempt(a => a + 1), 5000);
    return () => window.clearInterval(iv);
  }, [frontOk, attempt]);
  const bust = attempt > 0 ? `?retry=${attempt}` : '';
  const front = `/api/jobs/${enc}/artifacts/stage6/front.png${bust}`;
  const back = `/api/jobs/${enc}/artifacts/stage6/back.png${bust}`;
  return <>
    {!frontOk && <p className="ws-dim">
      {attempt >= 24
        ? 'The 2D front/back previews could not be rendered for this job yet — the 3D garment below still shows the fitted model. Reopen this view later, or check the stage 6 preview status on the stage card.'
        : 'Preparing the 2D front/back views from the fitted model — the 3D garment below loads independently…'}
    </p>}
    <div className="drape-grid">
      <figure>
        <img src={front} alt="Stitched garment — front pose (2D)"
          style={{ display: frontOk ? 'block' : 'none' }}
          onLoad={() => setFrontOk(true)} onError={() => setFrontOk(false)} />
        <figcaption>2D · Front pose</figcaption>
      </figure>
      <figure>
        <img src={back} alt="Stitched garment — back pose (2D)"
          style={{ display: backOk ? 'block' : 'none' }}
          onLoad={() => setBackOk(true)} onError={() => setBackOk(false)} />
        <figcaption>2D · Back pose</figcaption>
      </figure>
    </div>
    <h3 className="out-h">3D stitched garment</h3>
    <Suspense fallback={<div className="block-loading"><span>Loading 3D…</span></div>}>
      <ModelViewer url={`/api/jobs/${enc}/artifacts/stage6/drape.glb${bust}`} title="Stitched garment (3D)" />
    </Suspense>
    <p className="ws-dim">3D fitted garment — drag to spin, scroll to zoom. It loads from the fitted model even while the 2D previews are still rendering.</p>
  </>;
}

type CompareItem = { key: string; title: string; meta: string; url: string; kind: string };

const avatarKey = (id: string) => `avatar:${id}`;
const outputKey = (o: OutputRow) => `output:${o.job_id}:${o.file}`;
const outMeta = (o: OutputRow) => [formatOutputDate(o.created_at),
  formatBytes(o.size), o.job_status ?? '', outputMetaLine(o)].filter(Boolean).join(' · ');
const outBaseMeta = (o: OutputRow) => [formatOutputDate(o.created_at),
  formatBytes(o.size), o.job_status ?? ''].filter(Boolean).join(' · ');

/** Provenance line under an output: garment · colour (with swatch) · fabric · avatar. */
function OutMetaLine({ o }: { o: OutputRow }) {
  const line = outputMetaLine(o);
  if (!line) return null;
  return <span className="ws-dim out-row-meta out-meta-line">
    {o.color_hex && <span className="out-color-chip" aria-hidden="true"
      style={{ background: o.color_hex }} />}
    {line}
  </span>;
}

/** Outputs tab (after Stitch): every output ever made — Output 1 avatar
 * bodies + measurements, Output 2 fitted GLB, Output 3 walk video, Output 4
 * built outfits — from GET /api/outputs, with the avatar registry list,
 * 2–4 item 3D compare, per-item delete and Delete-all-outputs. Opening a
 * file never replaces this list. */
function OutputsPanel({ active }: { active: boolean }) {
  const navigate = useAppStore(state => state.navigate);
  const [avatars, setAvatars] = useState<AvatarRow[] | null>(null);
  const [outputs, setOutputs] = useState<OutputRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [viewMode, setViewMode] = useState<'list' | 'cards'>(() => {
    try { return window.localStorage.getItem('fitme.outputsView') === 'cards' ? 'cards' : 'list'; }
    catch { return 'list'; }
  });
  const [confirmAvatarId, setConfirmAvatarId] = useState<string | null>(null);
  const [confirmOutput, setConfirmOutput] = useState<OutputRow | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const [viewer, setViewer] = useState<CompareItem | null>(null);
  const [compareOpen, setCompareOpen] = useState(false);

  const reload = () => {
    Promise.allSettled([listAvatars(), listOutputs()]).then(([a, o]) => {
      if (a.status === 'fulfilled') setAvatars(a.value);
      else setError(`Avatars unavailable: ${a.reason instanceof Error ? a.reason.message : String(a.reason)}`);
      if (o.status === 'fulfilled') setOutputs(o.value);
      else setError(`Outputs unavailable: ${o.reason instanceof Error ? o.reason.message : String(o.reason)}`);
    });
  };
  const reloadRef = useRef(reload);
  reloadRef.current = reload;
  useEffect(() => { if (active) reloadRef.current(); }, [active]);

  const changeView = (mode: 'list' | 'cards') => {
    setViewMode(mode);
    try { window.localStorage.setItem('fitme.outputsView', mode); } catch { /* private mode */ }
  };
  const toggleCompare = (key: string) => setSelected(prev => {
    const next = new Set(prev);
    if (next.has(key)) { next.delete(key); setMsg(null); }
    else if (next.size < 4) { next.add(key); setMsg(null); }
    else setMsg('Compare holds up to 4 items — deselect one first.');
    return next;
  });
  const itemFor = (key: string): CompareItem | null => {
    if (key.startsWith('avatar:')) {
      const row = (avatars ?? []).find(a => a.avatar_id === key.slice('avatar:'.length));
      return row ? { key, title: avatarTitle(row), meta: avatarMetaLine(row) || row.avatar_id,
        url: avatarGlbUrl(row), kind: 'avatar' } : null;
    }
    const o = (outputs ?? []).find(x => outputKey(x) === key);
    return o ? { key, title: o.label, meta: outMeta(o), url: o.url, kind: o.kind } : null;
  };
  const selectedItems = [...selected].map(itemFor).filter((x): x is CompareItem => x !== null);
  const forgetKey = (key: string) => setSelected(prev => {
    if (!prev.has(key)) return prev;
    const next = new Set(prev); next.delete(key); return next;
  });

  const removeAvatar = async () => {
    if (!confirmAvatarId) return;
    const id = confirmAvatarId;
    setConfirmAvatarId(null);
    try { await deleteAvatar(id); forgetKey(avatarKey(id)); reload(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  const removeOutput = async () => {
    if (!confirmOutput) return;
    const row = confirmOutput;
    setConfirmOutput(null);
    try { await deleteOutputFile(row.job_id, row.file); forgetKey(outputKey(row)); reload(); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  const removeAll = async () => {
    setConfirmAll(false);
    try {
      const res = await deleteAllOutputs();
      const skipped = res.skipped_active ?? [];
      const errs = res.errors ?? [];
      setMsg(skipped.length || errs.length
        ? `Deleted ${res.deleted?.length ?? 0} output(s); refused ${skipped.length} from still-running jobs${errs.length ? `, ${errs.length} error(s)` : ''}`
        : `Deleted ${res.deleted?.length ?? 0} output file(s).`);
      reload();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const viewOutput = (o: OutputRow) =>
    setViewer({ key: outputKey(o), title: o.label, meta: outMeta(o), url: o.url, kind: o.kind });
  const viewerBody = (item: CompareItem) => item.kind === 'walk'
    ? <video className="out-compare-video" controls preload="metadata" src={item.url} aria-label={item.title} />
    : <Suspense fallback={<div className="block-loading"><span>Loading 3D…</span></div>}>
        <ModelViewer url={item.url} title={item.title} />
      </Suspense>;
  const compareCheck = (key: string) =>
    <label className="out-compare-check">
      <input type="checkbox" checked={selected.has(key)} onChange={() => toggleCompare(key)} /> Compare
    </label>;

  return <section aria-label="Outputs">
    <h2 className="studio-title">Outputs</h2>
    <p className="ws-dim">Output 1: avatar.glb + measurements · Output 2: fitted.glb · Output 3: 60s 1080p.mp4 · Output 4: outfit.glb</p>
    <div className="out-compare-card">
      <div>
        <strong>Compare 3D models</strong>
        <p className="ws-dim">Select 2–4 avatars, fitted models or outfits from the lists below.</p>
      </div>
      <button type="button" className="out-compare-btn" disabled={selected.size < 2}
        onClick={() => setCompareOpen(true)}>Compare selected</button>
      <span className="ws-dim">{selected.size} of 4 selected</span>
    </div>
    {error && <p className="ws-error" role="alert">{error}</p>}
    {msg && <p className="ws-dim" role="status">{msg}</p>}

    <h3 className="out-h">Your avatar</h3>
    {avatars === null && <p className="ws-dim">Loading avatars…</p>}
    {avatars !== null && avatars.length === 0 &&
      <p className="ws-dim">No avatars yet — build one in Avatar &amp; Fit.</p>}
    {(avatars ?? []).map((row, i) => {
      const thumb = avatarThumbUrl(row);
      const key = avatarKey(row.avatar_id);
      return <div className="out-avatar-card" key={row.avatar_id}>
        <div className="out-avatar-thumb">
          {thumb ? <img src={thumb} alt="" /> :
            <svg viewBox="0 0 24 64" className="out-silhouette" aria-hidden="true">
              <circle cx="12" cy="6" r="4" />
              <path d="M7 14h10l-1.2 12 1.7 30a2 2 0 0 1-4 .3L12 38l-1.5 18.3a2 2 0 0 1-4-.3L8.2 26 7 14z" />
            </svg>}
        </div>
        <div className="out-avatar-main">
          <strong>{avatarTitle(row)}{i === 0 && <span className="out-newest">newest</span>}</strong>
          <p className="ws-dim">{avatarMetaLine(row) || row.avatar_id}</p>
          <div className="out-actions">
            <button type="button" className="link"
              onClick={() => setViewer({ key, title: `${avatarTitle(row)} — Output 1`,
                meta: avatarMetaLine(row), url: avatarGlbUrl(row), kind: 'avatar' })}>
              View body (Output 1)</button>
            {compareCheck(key)}
            <button type="button" onClick={() => navigate({ area: 'core', tab: 'avatarfit' })}>
              Fit outfits on this avatar</button>
            <button type="button" className="danger" onClick={() => setConfirmAvatarId(row.avatar_id)}>Delete</button>
          </div>
        </div>
      </div>;
    })}

    <h3 className="out-h">All my outputs</h3>
    <div className="out-tools">
      <span className="ws-dim">View</span>
      <span className="pipeline-views" role="group" aria-label="Outputs view type">
        <button type="button" aria-pressed={viewMode === 'list'} onClick={() => changeView('list')}>List</button>
        <button type="button" aria-pressed={viewMode === 'cards'} onClick={() => changeView('cards')}>Cards</button>
      </span>
      <button type="button" className="danger" disabled={!outputs?.length}
        aria-label="Delete all outputs" title={outputs?.length ? 'Delete all outputs' : 'No outputs to delete'}
        onClick={() => setConfirmAll(true)}>Delete all outputs</button>
    </div>
    <p className="ws-dim">every output stays here until you delete it — opening one never replaces the list</p>
    {outputs === null && <p className="ws-dim">Loading outputs…</p>}
    {outputs !== null && outputs.length === 0 &&
      <p className="ws-dim">No outputs yet — fitted models and walk videos will appear here.</p>}
    {outputs !== null && outputs.length > 0 && viewMode === 'list' && outputs.map(o => (
      <div className="out-row" key={outputKey(o)}>
        {o.kind === 'measurements'
          ? <a className="out-link" href={o.url} target="_blank" rel="noreferrer">{o.label}</a>
          : <button type="button" className="out-link out-view-btn"
              aria-label={`View ${o.label}`}
              onClick={() => viewOutput(o)}>{o.label}</button>}
        <span className="ws-dim out-row-meta">{outBaseMeta(o)}</span>
        <OutMetaLine o={o} />
        {o.kind !== 'measurements' && compareCheck(outputKey(o))}
        <a className="out-link" href={o.url} download>Download</a>
        <button type="button" className="danger" aria-label={`Delete ${o.label}`}
          onClick={() => setConfirmOutput(o)}>Delete</button>
      </div>
    ))}
    {outputs !== null && outputs.length > 0 && viewMode === 'cards' &&
      <div className="out-cards">{outputs.map(o => (
        <div className="out-card" key={outputKey(o)}>
          {o.thumbnail_url && (o.kind === 'measurements'
            ? <img className="out-thumb" src={o.thumbnail_url} alt="" />
            : <button type="button" className="out-thumb-btn" aria-label={`View ${o.label}`}
                onClick={() => viewOutput(o)}>
                <img className="out-thumb" src={o.thumbnail_url} alt="" />
              </button>)}
          {o.kind === 'measurements'
            ? <a className="out-link" href={o.url} target="_blank" rel="noreferrer">{o.label}</a>
            : <button type="button" className="out-link out-view-btn"
                aria-label={`View ${o.label}`}
                onClick={() => viewOutput(o)}>{o.label}</button>}
          <span className="ws-dim out-row-meta">{outBaseMeta(o)}</span>
          <OutMetaLine o={o} />
          <div className="out-actions">
            {o.kind !== 'measurements' && compareCheck(outputKey(o))}
            <a className="out-link" href={o.url} download>Download</a>
            <button type="button" className="danger" aria-label={`Delete ${o.label}`}
              onClick={() => setConfirmOutput(o)}>Delete</button>
          </div>
        </div>
      ))}</div>}

    {viewer && <ModalDialog title={viewer.title} onClose={() => setViewer(null)}>
      <p className="ws-dim">{viewer.meta}</p>
      {viewerBody(viewer)}
      <p><a className="out-link" href={viewer.url} download>Download</a></p>
    </ModalDialog>}
    {compareOpen && <ModalDialog title="Compare 3D models" wide onClose={() => setCompareOpen(false)}>
      <div className="out-compare-grid">
        {selectedItems.map(item => (
          <div className="out-compare-item" key={item.key}>
            <strong>{item.title}</strong>
            <span className="ws-dim">{item.meta}</span>
            {viewerBody(item)}
            <a className="out-link" href={item.url} download>Download</a>
          </div>
        ))}
      </div>
    </ModalDialog>}
    {confirmAvatarId && <ConfirmDialog title="Delete avatar"
      body={`Delete avatar ${confirmAvatarId}? Its record and files are removed. This cannot be undone.`}
      confirmLabel="Delete avatar"
      onConfirm={() => { void removeAvatar(); }}
      onCancel={() => setConfirmAvatarId(null)} />}
    {confirmOutput && <ConfirmDialog title="Delete output"
      body={`Delete "${confirmOutput.label}" (${confirmOutput.file})? The file is removed; the job record stays. This cannot be undone.`}
      confirmLabel="Delete output"
      onConfirm={() => { void removeOutput(); }}
      onCancel={() => setConfirmOutput(null)} />}
    {confirmAll && <ConfirmDialog title="Delete all outputs"
      body={`Delete all ${outputs?.length ?? 0} output file(s)? Job records, avatars and logs stay; the files are removed. This cannot be undone.`}
      confirmLabel="Delete all outputs"
      onConfirm={() => { void removeAll(); }}
      onCancel={() => setConfirmAll(false)} />}
  </section>;
}

export function StudioView({ s, tab }: { s: Session; tab: StudioTab }) {
  // Internal block rendering: every Studio tab stays mounted once visited
  // (hidden when inactive), so switching blocks never reloads a page or
  // loses state — the iframe surfaces keep their page, the Pipeline keeps
  // its live polls. Edna lives under Studio: its Dock (and, on watch-sized
  // screens only, the Watch face) render full-bleed without studio padding.
  const [visited, setVisited] = useState<ReadonlySet<StudioTab>>(() => new Set([tab]));
  useEffect(() => {
    setVisited(prev => (prev.has(tab) ? prev : new Set(prev).add(tab)));
  }, [tab]);
  return <>
    {visited.has('pipeline') && <main className="studio" hidden={tab !== 'pipeline'}><PipelinePanel /></main>}
    {visited.has('outputs') && <main className="studio" hidden={tab !== 'outputs'}><OutputsPanel active={tab === 'outputs'} /></main>}
    {visited.has('upgrade') && <div className="studio" hidden={tab !== 'upgrade'}>
      <iframe className="studio-frame" src={UPGRADE_FRAME_URL}
        title="FitMe Upgrade studio" sandbox="allow-scripts allow-same-origin allow-forms allow-popups" />
    </div>}
    {visited.has('page') && <div className="studio" hidden={tab !== 'page'}>
      <iframe className="studio-frame" src={PAGE_EMBED_URL}
        title="FitMe gallery page" sandbox="allow-scripts allow-same-origin" />
    </div>}
    {visited.has('dock') && <div className="route-block" hidden={tab !== 'dock'}><Dock s={s} /></div>}
    {visited.has('watch') && <div className="route-block" hidden={tab !== 'watch'}><Watch s={s} /></div>}
  </>;
}

export default StudioView;
