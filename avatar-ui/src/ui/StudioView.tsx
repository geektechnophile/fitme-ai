import { useEffect, useRef, useState } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import type { StudioTab } from '../core/viewRouting';
import {
  getHealth, getPipeline, listJobs, PAGE_EMBED_URL, pipelineProgress, pipelineStageTone,
  UPGRADE_FRAME_URL, type JobRow, type PipelineView,
} from './workspaceApi';
import { Dock } from './Dock';
import { Watch } from './Watch';

/** FitMe Studio (consolidation): the migrated client/ surfaces as lazy
 * routes of the one SPA — Pipeline (health/jobs over /v1, the live 1–12 stage
 * projection per job from /api/jobs/<id>/pipeline, + the shared stream), Upgrade (the prebuilt bundle from
 * avatar-ui/upgrade, embedded at /upgrade/ — its /v1 calls ride the same
 * gateway), and Page (the server-rendered gallery document at
 * /page?embed=1). This chunk never imports the 3D Dock stage. */

function PipelinePanel() {
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [jobs, setJobs] = useState<JobRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [pipe, setPipe] = useState<PipelineView | null>(null);
  const [pipeError, setPipeError] = useState<string | null>(null);
  const selectedRef = useRef('');
  const events = useAppStore(state => state.events);

  const selectJob = (jobId: string) => {
    selectedRef.current = jobId;
    setSelectedId(jobId);
    setPipe(null);
    setPipeError(null);
    if (jobId) {
      getPipeline(jobId)
        .then(v => { if (selectedRef.current === jobId) { setPipe(v); setPipeError(null); } })
        .catch((e: unknown) => {
          if (selectedRef.current === jobId) setPipeError(e instanceof Error ? e.message : String(e));
        });
    }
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
    refresh();
    const iv = window.setInterval(refresh, 2000);
    return () => { off = true; window.clearInterval(iv); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const recent = events.slice(-4);
  const progress = pipelineProgress(pipe);
  const stages = [...(pipe?.stages ?? [])].sort((a, b) => a.stage_number - b.stage_number);
  const queued = jobs?.filter(j => String(j.status ?? '').toUpperCase() === 'QUEUED').length;
  const running = jobs?.filter(j => String(j.status ?? '').toUpperCase() === 'RUNNING').length;
  return <section aria-label="Studio pipeline">
    <h2 className="studio-title">Pipeline</h2>
    {error && <p className="ws-error" role="alert">API unavailable: {error}</p>}
    {health && <p className="ws-dim">API {String(health.status ?? 'ok')}
      {typeof queued === 'number' && jobs?.length ? ` · queued ${queued}` : ''}
      {typeof running === 'number' && jobs?.length ? ` · running ${running}` : ''}</p>}
    <div className="ws-ticker" aria-label="Live pipeline events">
      <strong>Live</strong>
      {recent.length === 0 && <span className="ws-dim">waiting for events…</span>}
      {recent.map(ev => <span key={ev.id || `${ev.ts}-${ev.type}`} className="ws-tick">
        {ev.type}{ev.stage ? ` · ${ev.stage}` : ''}{ev.job_id ? ` · ${ev.job_id}` : ''}
      </span>)}
    </div>
    {jobs && jobs.length === 0 && <p className="ws-dim">No jobs yet — run a fitting from FitMe Core first.</p>}
    {jobs && jobs.length > 0 && <>
      <div className="pipeline-jobs" role="group" aria-label="Jobs">
        {jobs.map(job => (
          <button key={job.job_id} type="button" className="pipeline-job-btn"
            aria-pressed={selectedId === job.job_id}
            aria-label={`Show stages for job ${job.job_id}`}
            onClick={() => selectJob(job.job_id)}>
            <strong>{job.job_id}</strong>
            <span className="ws-dim">{job.template ?? 'job'} · {job.status ?? '?'}</span>
          </button>
        ))}
      </div>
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
        <ol className="pipeline-stages">
          {stages.map(stage => {
            const tone = pipelineStageTone(stage.status);
            const isActive = progress.active?.stage_number === stage.stage_number;
            return <li key={stage.stage_number} className={`pipeline-stage tone-${tone}`}
              aria-current={isActive ? 'step' : undefined}>
              <span className="pipeline-num" aria-hidden="true">{stage.stage_number}</span>
              <div className="pipeline-stage-body">
                <strong>{stage.name}</strong>
                {stage.activity_summary && <p>{stage.activity_summary}</p>}
                {(stage.actual_inputs ?? []).length > 0 &&
                  <p className="ws-dim">{(stage.actual_inputs ?? []).join(' · ')}</p>}
                {(stage.warnings ?? []).slice(0, 2).map((w, i) => <p key={i} className="pipeline-warning">{w}</p>)}
              </div>
              <span className="pipeline-status">{stage.status}</span>
            </li>;
          })}
        </ol>
        {(pipe.errors ?? []).slice(0, 4).map((e, i) => <p key={i} className="ws-error">{e}</p>)}
      </>}
    </>}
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
