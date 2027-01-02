import { useEffect, useRef, useState } from 'react';
import { FitIcon } from './icons';
import { buildAndCopyLogs, recordUi } from '../core/processLogs';

/** "Copy Logs" (unified trace): merges the client log ring (filtered by
 * job/trace/feature) with the job's backend trace.jsonl and copies one
 * paste-ready report. Clipboard falls back to a hidden textarea on LAN
 * http origins. Zero Three.js imports (chunk guard stays green). */
export function CopyLogsButton({ label = 'Copy logs', jobId, runId, traceId, feature, compact, className }: {
  label?: string;
  jobId?: string;
  runId?: string;
  traceId?: string;
  feature?: string;
  compact?: boolean;
  className?: string;
}) {
  const [warnOnly, setWarnOnly] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const onClick = async () => {
    if (busy) return;
    setBusy(true);
    recordUi(feature ?? 'logs', 'copy_logs_clicked', {
      jobId: jobId ?? '', warnErrorOnly: warnOnly,
    });
    try {
      const res = await buildAndCopyLogs({
        jobId, runId, traceId, feature, warnErrorOnly: warnOnly,
      });
      setFeedback(res.ok ? `Copied (${res.lines} lines)` : 'Copy failed');
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setFeedback(null), 3000);
    } catch {
      setFeedback('Copy failed');
    } finally {
      setBusy(false);
    }
  };

  if (compact) {
    return <button type="button"
      className={`copy-logs-btn compact${className ? ` ${className}` : ''}`}
      aria-label={label} title={feedback ?? label} disabled={busy}
      onClick={() => { void onClick(); }}>
      <FitIcon name="copy" />
      <span className="sr" role="status">{feedback ?? ''}</span>
    </button>;
  }
  return <span className="copy-logs-wrap">
    <select className="copy-logs-level" aria-label="Log level filter"
      value={warnOnly ? 'warn' : 'all'}
      onChange={e => setWarnOnly(e.target.value === 'warn')}>
      <option value="all">All logs</option>
      <option value="warn">WARN/ERROR only</option>
    </select>
    <button type="button" className={`copy-logs-btn${className ? ` ${className}` : ''}`}
      aria-label={label} disabled={busy}
      onClick={() => { void onClick(); }}>
      <FitIcon name="copy" />{label}
    </button>
    {feedback && <span className="copy-logs-feedback" role="status">{feedback}</span>}
  </span>;
}
