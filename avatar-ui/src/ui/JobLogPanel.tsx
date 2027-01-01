import { useEffect, useRef, useState } from 'react';
import { FitIcon } from './icons';
import {
  formatJobLogText, getJobLog, getPipeline, jobLogLines, jobProgress, pipelineLogLines,
  type JobLog, type JobLogLine, type PipelineView,
} from './workspaceApi';

/** Live job log, terminal-style: the "Live log" button opens a popup with a
 * terminal skin (traffic-light bar, monospace lines coloured by tone) that
 * polls GET /api/jobs/<id>/log while open — followed by the detailed
 * stages 1–12 log from GET /api/jobs/<id>/pipeline — and tails to the
 * newest line; "Copy log" puts the same plain text on the clipboard.
 * Shared by the Pipeline tab (selected job) and Avatar & Fit progress. */

async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* fall through to the textarea path */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

function JobLogDialog({ jobId, onClose }: { jobId: string; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const pinnedRef = useRef(true);
  const [log, setLog] = useState<JobLog | null>(null);
  const [pipe, setPipe] = useState<PipelineView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const copyTimer = useRef<number | undefined>(undefined);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (dlg && !dlg.open) dlg.showModal();
    return () => window.clearTimeout(copyTimer.current);
  }, []);

  useEffect(() => {
    let off = false;
    let finished = false;
    const load = () => {
      getJobLog(jobId).then(v => {
        if (off) return;
        setLog(v);
        setErr(null);
        if (!finished && jobProgress(v).terminal) {
          finished = true;
          window.clearInterval(iv);
        }
      }).catch((e: unknown) => {
        if (!off) setErr(e instanceof Error ? e.message : String(e));
      });
    };
    const loadPipe = () => {
      getPipeline(jobId).then(v => { if (!off) setPipe(v); })
        .catch(() => { /* stages section appears once available */ });
    };
    load();
    loadPipe();
    const iv = window.setInterval(() => { load(); loadPipe(); }, 1500);
    return () => { off = true; window.clearInterval(iv); };
  }, [jobId]);

  const lines: JobLogLine[] = [
    ...jobLogLines(log),
    ...(pipe ? [{ text: '', tone: 'plain' as const }, ...pipelineLogLines(pipe)] : []),
  ];
  const live = log !== null && !jobProgress(log).terminal;

  useEffect(() => {
    const body = bodyRef.current;
    if (body && pinnedRef.current) body.scrollTop = body.scrollHeight;
  }, [lines.length]);

  const copy = async () => {
    let text = log ? formatJobLogText(log) : '';
    if (pipe) text += '\n' + pipelineLogLines(pipe).map(l => l.text).join('\n') + '\n';
    if (!text) {
      try { text = formatJobLogText(await getJobLog(jobId)); } catch { return; }
    }
    if (await copyText(text)) {
      setCopied(true);
      window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopied(false), 1600);
    }
  };

  return <dialog ref={dialogRef} className="joblog-dialog"
    aria-label={`Live log terminal for job ${jobId}`} onClose={onClose}>
    <div className="joblog-term">
      <div className="joblog-bar">
        <span className="joblog-dots" aria-hidden="true"><i /><i /><i /></span>
        <span className="joblog-title">fitme — job {jobId} — live log{live ? ' · running' : ''}</span>
        <span className="joblog-bar-actions">
          <button type="button" className="log-btn" onClick={copy}
            aria-label={`Copy log for job ${jobId}`}>
            <FitIcon name="copy" /><span>{copied ? 'Copied' : 'Copy log'}</span>
          </button>
          <button type="button" className="log-btn" onClick={() => dialogRef.current?.close()}
            aria-label="Close live log">×</button>
        </span>
      </div>
      <div className="joblog-body" ref={bodyRef}
        onScroll={e => {
          const b = e.currentTarget;
          pinnedRef.current = b.scrollHeight - b.scrollTop - b.clientHeight < 48;
        }}>
        {err && <div className="jl-line jl-err">! log unavailable: {err}</div>}
        {lines.map((line, i) => (
          <div key={i} className={`jl-line jl-${line.tone}`}>{line.text || ' '}</div>
        ))}
        <div className="jl-line">
          <span className="jl-prompt">$</span>{' '}
          {live && <span className="joblog-cursor" aria-hidden="true" />}
        </div>
      </div>
    </div>
  </dialog>;
}

/** Inline "Live log" (terminal popup) + "Copy log" buttons for one job. */
export function LogButtons({ jobId }: { jobId: string }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async () => {
    try {
      const [log, pipe] = await Promise.all([
        getJobLog(jobId),
        getPipeline(jobId).catch(() => null),
      ]);
      const text = formatJobLogText(log)
        + (pipe ? '\n' + pipelineLogLines(pipe).map(l => l.text).join('\n') + '\n' : '');
      if (await copyText(text)) {
        setCopied(true);
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => setCopied(false), 1600);
      }
    } catch { /* clipboard/API failure: leave the label as-is */ }
  };

  return <>
    <span className="log-actions">
      <button type="button" className="log-btn" onClick={() => setOpen(true)}
        aria-haspopup="dialog" aria-label={`Open live log terminal for job ${jobId}`}>
        <FitIcon name="terminal" /><span>Live log</span>
      </button>
      <button type="button" className="log-btn" onClick={() => { void copy(); }}
        aria-label={`Copy log for job ${jobId}`}>
        <FitIcon name="copy" /><span>{copied ? 'Copied' : 'Copy log'}</span>
      </button>
    </span>
    {open && <JobLogDialog jobId={jobId} onClose={() => setOpen(false)} />}
  </>;
}
