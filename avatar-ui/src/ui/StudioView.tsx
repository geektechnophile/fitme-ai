import { useEffect, useState } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import type { StudioTab } from '../core/viewRouting';
import {
  getHealth, listJobs, PAGE_EMBED_URL, UPGRADE_FRAME_URL, type JobRow,
} from './workspaceApi';
import { Dock } from './Dock';
import { Watch } from './Watch';

/** FitMe Studio (consolidation): the migrated client/ surfaces as lazy
 * routes of the one SPA — Pipeline (health/jobs over /v1 + the shared live
 * stream), Upgrade (the prebuilt bundle from
 * avatar-ui/upgrade, embedded at /upgrade/ — its /v1 calls ride the same
 * gateway), and Page (the server-rendered gallery document at
 * /page?embed=1). This chunk never imports the 3D Dock stage. */

function PipelinePanel() {
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [jobs, setJobs] = useState<JobRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const events = useAppStore(state => state.events);
  useEffect(() => {
    let off = false;
    getHealth().then(v => { if (!off) setHealth(v); })
      .catch((e: unknown) => { if (!off) setError(e instanceof Error ? e.message : String(e)); });
    listJobs().then(v => { if (!off) setJobs(v); })
      .catch((e: unknown) => { if (!off) setError(e instanceof Error ? e.message : String(e)); });
    return () => { off = true; };
  }, []);
  const recent = events.slice(-4);
  return <section aria-label="Studio pipeline">
    <h2 className="studio-title">Pipeline</h2>
    {error && <p className="ws-error" role="alert">API unavailable: {error}</p>}
    {health && <p className="ws-dim">API {String(health.status ?? 'ok')}
      {typeof health.queued === 'number' ? ` · queued ${health.queued}` : ''}
      {typeof health.running === 'number' ? ` · running ${health.running}` : ''}</p>}
    <div className="ws-ticker" aria-label="Live pipeline events">
      <strong>Live</strong>
      {recent.length === 0 && <span className="ws-dim">waiting for events…</span>}
      {recent.map(ev => <span key={ev.id || `${ev.ts}-${ev.type}`} className="ws-tick">
        {ev.type}{ev.stage ? ` · ${ev.stage}` : ''}{ev.job_id ? ` · ${ev.job_id}` : ''}
      </span>)}
    </div>
    {jobs && jobs.length === 0 && <p className="ws-dim">No jobs yet — run a fitting from FitMe Core first.</p>}
    <ol className="ws-jobs">
      {(jobs ?? []).map(job => <li key={job.job_id}>
        <strong>{job.job_id}</strong> <span className="ws-dim">{job.template ?? 'job'} · {job.status ?? '?'}</span>
      </li>)}
    </ol>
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
