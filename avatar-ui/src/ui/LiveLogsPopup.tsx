import { useEffect, useRef, useState } from 'react';
import { FitIcon } from './icons';
import { processLogs, recordUi, type ProcessLogEntry } from '../core/processLogs';

/** Live trace popup: streams the client log ring (filtered by job /
 * feature) as it grows, with pause + autoscroll. Opened from the
 * "Live logs" button (Stitch tab top-right, stage popups, shell nav,
 * Edna Dock). Zero Three.js imports. */

function entryLine(e: ProcessLogEntry): string {
  const ids = [
    e.job_id ? `job=${e.job_id}` : '',
    e.trace_id ? `trace=${e.trace_id}` : '',
    e.feature ? `feature=${e.feature}` : '',
  ].filter(Boolean).join(' ');
  const dur = e.duration_ms !== undefined ? ` (${e.duration_ms}ms)` : '';
  return `#${e.seq} ${e.level} [${e.component}] ${e.operation}${ids ? ` ${ids}` : ''} — ${e.message}${dur}`;
}

export function LiveLogsPopup({ jobId, traceId, feature, onClose }: {
  jobId?: string;
  traceId?: string;
  feature?: string;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const [entries, setEntries] = useState<ProcessLogEntry[]>(() =>
    processLogs.query({ jobId, traceId, feature }));

  useEffect(() => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
  }, []);

  useEffect(() => {
    if (paused) return undefined;
    const refresh = () => setEntries(processLogs.query({ jobId, traceId, feature }));
    refresh();
    return processLogs.subscribe(refresh);
  }, [paused, jobId, traceId, feature]);

  useEffect(() => {
    const el = listRef.current;
    if (el && !paused) el.scrollTop = el.scrollHeight;
  }, [entries, paused]);

  const close = () => {
    const dlg = dialogRef.current;
    if (dlg?.open) dlg.close();
    else onClose();
  };

  return <dialog ref={dialogRef} className="live-logs-dialog"
    aria-label={feature ? `Live logs — ${feature}` : 'Live logs'}
    onClose={onClose}
    onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
    <div className="live-logs-head">
      <h3>Live logs{feature ? ` — ${feature}` : ''}{jobId ? ` · job ${jobId}` : ''}</h3>
      <span className="live-logs-count" role="status">{entries.length} entries</span>
      <span className="live-logs-head-actions">
        <button type="button" className="live-logs-btn" aria-pressed={paused}
          onClick={() => { setPaused(p => !p); }}>
          {paused ? 'Resume' : 'Pause'}
        </button>
        <button type="button" className="live-logs-btn" aria-label="Close live logs" title="Close"
          onClick={close}><FitIcon name="close" /></button>
      </span>
    </div>
    <div ref={listRef} className="live-logs-list" role="log" aria-label="Live process logs" tabIndex={0}>
      {entries.length
        ? entries.map(e => <div key={e.seq} className={`live-log-line lvl-${e.level.toLowerCase()}`}>
            <span className="live-log-time">{e.ts.slice(11, 23)}</span>
            <span>{entryLine(e)}</span>
          </div>)
        : <p className="live-logs-empty">No log entries yet — API calls, stream events and UI actions will appear here live.</p>}
    </div>
    <p className="live-logs-foot">
      {paused ? 'Paused — the view is frozen; the ring keeps recording.' : 'Streaming from the session log ring.'}
      {' '}Use Copy logs to merge these with the backend trace.jsonl.
    </p>
  </dialog>;
}

export function LiveLogsButton({ label = 'Live logs', jobId, traceId, feature, compact, className }: {
  label?: string;
  jobId?: string;
  traceId?: string;
  feature?: string;
  compact?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button"
      className={`live-logs-btn${compact ? ' compact' : ''}${className ? ` ${className}` : ''}`}
      aria-haspopup="dialog" aria-label={label} title={label}
      onClick={() => { recordUi(feature ?? 'logs', 'live_logs_opened', { jobId: jobId ?? '' }); setOpen(true); }}>
      <FitIcon name="terminal" />{compact ? null : label}
    </button>
    {open && <LiveLogsPopup jobId={jobId} traceId={traceId} feature={feature} onClose={() => setOpen(false)} />}
  </>;
}
