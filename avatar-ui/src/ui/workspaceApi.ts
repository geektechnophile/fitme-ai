import { recordApi } from '../core/processLogs';

/** FitMe workspace API client (Phase 4): the PLM screens' only data path.
 * Same-origin relative URLs (merged topology serves UI + API from one
 * origin); in dev/preview Vite proxies /api to the local backend. Every
 * fetcher normalises list shapes defensively and throws with the HTTP
 * status so panels can show honest error states instead of fake data. */

export interface GalleryItem {
  outfit_id: string;
  name?: string;
  category?: string;
  sex?: string;
  gender?: string;
  age_group?: string;
  min_age?: number;
  max_age?: number;
  default_fabric?: string;
  fabric?: string;
  built?: number | boolean;
  thumbnail?: string | null;
  [key: string]: unknown;
}

export interface JobRow {
  job_id: string;
  template?: string;
  status?: string;
  created_at?: number;
  started_at?: number | null;
  finished_at?: number | null;
  [key: string]: unknown;
}

export function normalizeList<T>(data: unknown): T[] {
  if (Array.isArray(data)) return data as T[];
  if (typeof data === 'object' && data !== null) {
    const obj = data as Record<string, unknown>;
    for (const key of ['items', 'results', 'rows', 'data']) {
      if (Array.isArray(obj[key])) return obj[key] as T[];
    }
  }
  return [];
}

let gatewayToken = '';

/** The one gateway token (consolidation): seeded once from the dynamic
 * /avatar/config.json (`gatewayToken`, from FITME_GATEWAY_TOKEN) and sent
 * as a Bearer header on every /v1/* call; empty when the deployment runs
 * the trusted-network posture (no token configured). */
export function setGatewayToken(token: string): void {
  gatewayToken = token;
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  return gatewayToken ? { ...extra, Authorization: `Bearer ${gatewayToken}` } : extra;
}

/** Studio iframe targets (same origin, the single gateway): the prebuilt
 * upgrade bundle and the server-rendered gallery page in embed mode. */
export const UPGRADE_FRAME_URL = '/upgrade/';
export const PAGE_EMBED_URL = '/page?embed=1';

/** Trace-capturing fetch: every workspace API call lands in the unified
 * process-log ring (method/path/status/duration/X-Request-ID) so the
 * Copy Logs / Live logs surfaces can rebuild exactly what the UI saw.
 * Network errors are recorded then rethrown unchanged. */
async function tracedFetch(url: string, init: RequestInit, method: string): Promise<Response> {
  const started = Date.now();
  try {
    const res = await fetch(url, init);
    recordApi({
      method, path: url, status: res.status,
      durationMs: Date.now() - started,
      traceId: res.headers.get('x-request-id'),
    });
    return res;
  } catch (err) {
    recordApi({
      method, path: url, durationMs: Date.now() - started,
      error: err instanceof Error ? err.message : String(err),
    });
    throw err;
  }
}

async function getJson<T>(url: string): Promise<T> {
  // no-store: pipeline/job JSON changes constantly while a job runs; a
  // heuristically cached response made Stitch show stale/empty stages
  // for a clicked job until a hard refresh (Ctrl+Shift+R).
  const res = await tracedFetch(url, { cache: 'no-store', headers: authHeaders({ Accept: 'application/json' }) }, 'GET');
  if (!res.ok) throw new Error(`HTTP ${res.status} from ${url}`);
  return (await res.json()) as T;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await tracedFetch(url, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json', Accept: 'application/json' }),
    body: JSON.stringify(body),
  }, 'POST');
  if (!res.ok) {
    let detail = '';
    try { detail = String(((await res.json()) as Record<string, unknown>)?.error ?? ''); } catch { /* non-JSON error body */ }
    throw new Error(`HTTP ${res.status} from ${url}${detail ? `: ${detail}` : ''}`);
  }
  return (await res.json()) as T;
}

async function deleteJson<T>(url: string): Promise<T> {
  const res = await tracedFetch(url, { method: 'DELETE', headers: authHeaders({ Accept: 'application/json' }) }, 'DELETE');
  if (!res.ok) {
    let detail = '';
    try { detail = String(((await res.json()) as Record<string, unknown>)?.error ?? ''); } catch { /* non-JSON error body */ }
    throw new Error(`HTTP ${res.status} from ${url}${detail ? `: ${detail}` : ''}`);
  }
  return (await res.json()) as T;
}

/** Delete one job (server refuses QUEUED/RUNNING: cancel it first). */
export const deleteJob = (jobId: string): Promise<unknown> =>
  deleteJson(`/api/jobs/${encodeURIComponent(jobId)}`);

/** Result of DELETE /api/jobs: what was deleted, what was refused as live. */
export interface DeleteJobsResult {
  deleted?: string[];
  skipped_active?: string[];
  errors?: { job_id?: string; error?: string }[];
  [key: string]: unknown;
}

/** Delete every job in one call; live jobs come back in skipped_active. */
export const deleteAllJobs = (): Promise<DeleteJobsResult> => deleteJson('/api/jobs');

/** One row of GET /api/outputs (every output ever made, newest first). */
export interface OutputRow {
  job_id: string;
  job_status?: string;
  created_at?: number | string;
  kind: string;
  label: string;
  file: string;
  size?: number;
  url: string;
  thumbnail_url?: string;
  outfit_id?: string;
  /** Provenance recorded with the output: which garment, colour and
   * fabric were used, and on which avatar (best-effort, server-enriched). */
  outfit_name?: string;
  color_hex?: string;
  color_name?: string;
  fabric?: string;
  fabric_name?: string;
  avatar_id?: string;
  [key: string]: unknown;
}

/** One-line provenance for an output row: garment, colour, fabric, avatar —
 * whichever the server recorded for this output. */
export function outputMetaLine(o: OutputRow): string {
  const bits: string[] = [];
  const garment = o.outfit_name || o.outfit_id;
  if (garment) bits.push(`Garment: ${garment}`);
  const colour = [o.color_name, o.color_hex].filter(Boolean).join(' ');
  if (colour) bits.push(`Colour: ${colour}`);
  const fabric = o.fabric_name || o.fabric;
  if (fabric) bits.push(`Fabric: ${fabric}`);
  if (o.avatar_id) bits.push(`Avatar: ${o.avatar_id}`);
  return bits.join(' · ');
}

export const listOutputs = async (): Promise<OutputRow[]> =>
  normalizeList<OutputRow>(await getJson<unknown>('/api/outputs'));

/** Result of DELETE /api/outputs. */
export interface DeleteOutputsResult {
  deleted?: { job_id?: string; file?: string }[];
  skipped_active?: { job_id?: string; file?: string }[];
  errors?: { job_id?: string; file?: string; error?: string }[];
  [key: string]: unknown;
}

/** Delete every output file (job records, avatars and logs are preserved). */
export const deleteAllOutputs = (): Promise<DeleteOutputsResult> =>
  deleteJson('/api/outputs');

/** Delete one output file inside its job folder (file may contain '/'). */
export const deleteOutputFile = (jobId: string, file: string): Promise<unknown> =>
  deleteJson(`/api/jobs/${encodeURIComponent(jobId)}/artifacts/${file.split('/').map(encodeURIComponent).join('/')}`);

/** Delete one saved avatar and its folder. */
export const deleteAvatar = (avatarId: string): Promise<unknown> =>
  deleteJson(`/api/avatars/${encodeURIComponent(avatarId)}`);

export const listGallery = async (q = ''): Promise<GalleryItem[]> =>
  normalizeList<GalleryItem>(await getJson<unknown>(`/v1/gallery${q ? `?q=${encodeURIComponent(q)}` : ''}`));

export const listJobs = async (): Promise<JobRow[]> =>
  normalizeList<JobRow>(await getJson<unknown>('/v1/jobs'));

export const getHealth = (): Promise<Record<string, unknown>> => getJson('/v1/health');

export const createAvatar = (payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
  postJson('/v1/avatars', payload);

/** One created avatar as the picker needs it (GET /v1/avatars rows carry
 * the typed values, the fitted measurements and the artifact filenames). */
export interface AvatarRow {
  avatar_id: string;
  sex?: string;
  age?: number;
  measurements?: Record<string, unknown>;
  artifacts?: string[];
  [key: string]: unknown;
}

export const listAvatars = async (): Promise<AvatarRow[]> =>
  normalizeList<AvatarRow>(await getJson<unknown>('/v1/avatars'));

/** Preview image for an avatar row when the build left one on disk
 * (thumbnail/face previews), else null — the picker shows an initials
 * tile instead of faking a picture. */
function avatarField(row: AvatarRow, key: string): unknown {
  const m = row.measurements ?? {};
  return row[key] ?? m[key];
}

function metaNum(v: unknown): number | null {
  const n = typeof v === 'string' ? Number(v) : v;
  return typeof n === 'number' && Number.isFinite(n) ? n : null;
}

function metaFmt(v: number): string {
  return Number.isInteger(v) ? String(v) : String(Math.round(v * 10) / 10);
}

/** "Male avatar" / "Female avatar" / "Avatar" from the row's sex field. */
export function avatarTitle(row: AvatarRow): string {
  const sex = String(avatarField(row, 'sex') ?? '').toLowerCase();
  return sex === 'male' ? 'Male avatar' : sex === 'female' ? 'Female avatar' : 'Avatar';
}

/** One-line avatar summary for the Outputs list, e.g.
 * "male · 25 years · 165 cm · 53 kg · chest 86.4 · waist 71.8 · hip 87.4".
 * Parts appear only when the row carries them. */
export function avatarMetaLine(row: AvatarRow): string {
  const parts: string[] = [];
  const sex = String(avatarField(row, 'sex') ?? '').toLowerCase();
  if (sex) parts.push(sex);
  const age = metaNum(avatarField(row, 'age'));
  if (age !== null) parts.push(`${metaFmt(age)} years`);
  const height = metaNum(avatarField(row, 'height'));
  if (height !== null) parts.push(`${metaFmt(height)} cm`);
  const weight = metaNum(avatarField(row, 'weight'));
  if (weight !== null) parts.push(`${metaFmt(weight)} kg`);
  for (const key of ['chest', 'waist', 'hip']) {
    const v = metaNum(avatarField(row, key));
    if (v !== null) parts.push(`${key} ${metaFmt(v)}`);
  }
  return parts.join(' · ');
}

/** Output 1 artifact URL (the avatar body GLB). */
export const avatarGlbUrl = (row: AvatarRow): string =>
  `/api/avatars/${encodeURIComponent(row.avatar_id)}/artifacts/avatar.glb`;

/** "22/01/1970, 01:09:38" (UTC) for an epoch-seconds timestamp; '—' when unset. */
export function formatOutputDate(ts: number | string | null | undefined): string {
  const n = typeof ts === 'string' ? Number(ts) : ts;
  if (typeof n !== 'number' || !Number.isFinite(n) || n <= 0) return '—';
  const d = new Date(n * 1000);
  const p = (v: number) => String(v).padStart(2, '0');
  return `${p(d.getUTCDate())}/${p(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}, ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`;
}

/** "7.0 MB" style file sizes; '' when unknown. */
export function formatBytes(bytes: number | null | undefined): string {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let v = bytes / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(1)} ${units[i]}`;
}

export function avatarThumbUrl(row: AvatarRow): string | null {
  for (const name of ['thumbnail.jpg', 'thumbnail.png', 'face.png', 'preview.jpg']) {
    if ((row.artifacts ?? []).includes(name)) {
      return `/api/avatars/${encodeURIComponent(row.avatar_id)}/artifacts/${name}`;
    }
  }
  return null;
}

/** The backend Person ranges (server/fitme/avatar.py): sex male/female,
 * age 0–80, height 45–230 cm, weight field 2–300 kg further limited by the
 * BMI 9–75 validator — so the weight the server accepts depends on height. */
export const PERSON_RANGES = {
  age: [0, 80], height: [45, 230], weight: [2, 300], bmi: [9, 75],
} as const;

/** The weight band the backend accepts at a given height: the field range
 * intersected with BMI 9–75, rounded to whole kilograms inside the band. */
export function backendWeightBand(heightCm: number): { min: number; max: number } {
  const h2 = (heightCm / 100) ** 2;
  return {
    min: Math.ceil(Math.max(PERSON_RANGES.weight[0], PERSON_RANGES.bmi[0] * h2)),
    max: Math.floor(Math.min(PERSON_RANGES.weight[1], PERSON_RANGES.bmi[1] * h2)),
  };
}

export const submitAgentRun = (payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
  postJson('/v1/agent/run', payload);

/** One step of the structured job log (GET /api/jobs/<id>/log): the same
 * five-step story the Jobs tab copies, polled by the live-progress panels. */
/** One created/cached artifact line inside a job-log step. */
export interface JobLogItem {
  label: string;
  source?: string;
  seconds?: number | null;
  [key: string]: unknown;
}

/** One recorded attempt of a step (retained retry history). */
export interface JobLogAttempt {
  attempt?: number;
  outcome?: string;
  seconds?: number | null;
  faults?: string[];
  [key: string]: unknown;
}

export interface JobLogStep {
  n: number;
  key?: string;
  title: string;
  status: string;
  detail?: string;
  seconds?: number | null;
  items?: JobLogItem[];
  errors?: string[];
  attempt_history?: JobLogAttempt[];
  [key: string]: unknown;
}

/** One line of the backend's own chronological record (job status events +
 * pipeline operations), merged into the live log beside the UI steps. */
export interface BackendLogEntry {
  at?: number | null;
  kind?: string;
  status?: string;
  text: string;
}

export interface JobLog {
  job_id: string;
  status: string;
  workflow?: string | null;
  template?: string;
  seconds?: number | null;
  steps?: JobLogStep[];
  backend_log?: BackendLogEntry[];
  errors?: string[];
  recommendations?: string[];
  [key: string]: unknown;
}

export const getJobLog = (jobId: string): Promise<JobLog> =>
  getJson<JobLog>(`/api/jobs/${encodeURIComponent(jobId)}/log`);

/** One terminal line of the live job-log popup, with a colour tone. */
export interface JobLogLine {
  text: string;
  tone: 'head' | 'ok' | 'run' | 'err' | 'warn' | 'cache' | 'dim' | 'faint' | 'plain';
}

const fmtSecs = (s: number | null | undefined): string =>
  typeof s === 'number' && Number.isFinite(s) ? ` (${s.toFixed(1)}s)` : '';

const backendTone = (status: string | undefined): JobLogLine['tone'] => {
  const s = String(status ?? '').toUpperCase();
  if (s === 'FAILED') return 'err';
  if (s === 'RUNNING') return 'run';
  if (s === 'DONE' || s === 'COMPLETED') return 'ok';
  return 'dim';
};

const stepTone = (status: string): JobLogLine['tone'] => {
  switch (status.toLowerCase()) {
    case 'done': return 'ok';
    case 'cached': return 'cache';
    case 'running': return 'run';
    case 'failed': return 'err';
    case 'review': return 'warn';
    case 'skipped': return 'faint';
    case 'pending': return 'dim';
    default: return 'plain';
  }
};

/** Pure rendering of a job log as terminal lines: header, one block per
 * step (status, detail, created/cached items, attempt history), then the
 * aggregated errors and recommendations. Step errors are NOT repeated
 * inline — the backend already aggregates them into `errors` prefixed
 * with their step. */
export function jobLogLines(log: JobLog | null): JobLogLine[] {
  if (!log) return [{ text: '(waiting for the job log…)', tone: 'dim' }];
  const lines: JobLogLine[] = [{
    text: `job ${log.job_id} · ${log.status}`
      + (log.workflow ? ` · workflow ${log.workflow}` : '')
      + fmtSecs(log.seconds),
    tone: 'head',
  }];
  const steps = log.steps ?? [];
  if (steps.length === 0) lines.push({ text: '  (no steps recorded yet)', tone: 'dim' });
  for (const st of steps) {
    lines.push({
      text: `[${st.n}] ${st.title} — ${st.status}${fmtSecs(st.seconds)}`,
      tone: stepTone(st.status),
    });
    if (st.detail) lines.push({ text: `    ${st.detail}`, tone: 'dim' });
    for (const item of st.items ?? []) {
      lines.push({
        text: `    + ${item.label}${item.source ? ` [${item.source}]` : ''}${fmtSecs(item.seconds)}`,
        tone: item.source === 'cached' ? 'cache' : 'plain',
      });
    }
    for (const a of st.attempt_history ?? []) {
      const faults = (a.faults ?? []).join('; ');
      lines.push({
        text: `    attempt ${a.attempt ?? '?'}: ${a.outcome ?? '?'}${fmtSecs(a.seconds)}${faults ? ` — ${faults}` : ''}`,
        tone: a.outcome === 'broke' || a.outcome === 'rejected' || a.outcome === 'failed' ? 'err'
          : a.outcome === 'needs_review' ? 'warn' : 'dim',
      });
    }
  }
  const backend = log.backend_log ?? [];
  if (backend.length > 0) {
    lines.push({ text: '', tone: 'plain' });
    lines.push({ text: 'backend log:', tone: 'head' });
    for (const e of backend) {
      const clock = typeof e.at === 'number' ? `${new Date(e.at * 1000).toISOString().slice(11, 19)} ` : '';
      lines.push({
        text: `  ${clock}[${e.kind ?? 'event'}] ${e.text}`,
        tone: backendTone(e.status),
      });
    }
  }
  const errors = log.errors ?? [];
  if (errors.length > 0) {
    lines.push({ text: '', tone: 'plain' });
    lines.push({ text: 'errors:', tone: 'err' });
    for (const e of errors) lines.push({ text: `  ! ${e}`, tone: 'err' });
  }
  for (const r of log.recommendations ?? []) lines.push({ text: `> ${r}`, tone: 'warn' });
  return lines;
}

/** The plain-text form of the job log (what Copy log puts on the clipboard). */
export function formatJobLogText(log: JobLog | null): string {
  return jobLogLines(log).map(l => l.text).join('\n') + '\n';
}

/** The 12-stage breakdown as terminal lines (appended to the job-log popup):
 * one header per stage toned by its status, then its detailed log lines
 * (backend '! ' error lines render in the error tone). */
export function pipelineLogLines(view: PipelineView | null): JobLogLine[] {
  if (!view) return [];
  const stages = [...(view.stages ?? [])].sort((a, b) => a.stage_number - b.stage_number);
  const lines: JobLogLine[] = [{ text: `stages 1-${stages.length}`, tone: 'head' }];
  for (const st of stages) {
    const tone = pipelineStageTone(st.status);
    lines.push({
      text: `[${st.stage_number}] ${st.name} — ${st.status}`,
      tone: tone === 'done' ? 'ok' : tone === 'running' ? 'run'
        : tone === 'failed' ? 'err' : tone === 'review' ? 'warn' : 'dim',
    });
    for (const l of st.log ?? []) {
      lines.push({ text: l, tone: l.trimStart().startsWith('!') ? 'err' : 'dim' });
    }
  }
  return lines;
}

/** One stage of the 12-stage enterprise pipeline projection
 * (GET /api/jobs/<id>/pipeline): stage 1 is the avatar, 2–11 the outfit
 * production stages, 12 the avatar wrap walk. `activity_summary` carries
 * the live operation ("stage fit_outfit attempt 1 — …") while it runs. */
export interface PipelineStage {
  stage_number: number;
  name: string;
  status: string;
  activity_summary?: string;
  /** Detailed per-stage log lines (operations, attempts, warnings, Edna). */
  log?: string[];
  input?: string;
  intended_output?: string;
  actual_inputs?: string[];
  warnings?: string[];
  [key: string]: unknown;
}

export interface PipelineView {
  job_id: string;
  workflow?: string | null;
  outfit_id?: string | null;
  outfit_name?: string | null;
  avatar_id?: string | null;
  overall_status?: string;
  source_status?: string;
  active_stage?: number | null;
  stages?: PipelineStage[];
  errors?: string[];
  [key: string]: unknown;
}

/** Which artifact viewer a Stitch stage row offers: stage 2 (2D Pattern
 * Drafting) shows the generated 2D pattern, stage 5 (Fabric & Physics
 * Assignment) the fabric + colour actually used, and stage 6 (Simulation
 * & Draping) the stitched garment front/back + 3D. Only once the stage
 * has produced something (done-ish status); the popup itself reports
 * honestly when a specific job has no such artifact. */
export type StageViewKind = 'pattern' | 'fabric' | 'drape';

export function stageViewKind(stage: { stage_number?: number; status?: string } | null | undefined): StageViewKind | null {
  if (!stage) return null;
  const s = String(stage.status ?? '').toUpperCase();
  if (!['DONE', 'CACHED', 'OBSERVED', 'READY', 'COMPLETED', 'NEEDS REVIEW'].includes(s)) return null;
  if (stage.stage_number === 2) return 'pattern';
  if (stage.stage_number === 5) return 'fabric';
  if (stage.stage_number === 6) return 'drape';
  return null;
}

export const getPipeline = async (jobId: string): Promise<PipelineView> => {
  const view = await getJson<PipelineView>(`/api/jobs/${encodeURIComponent(jobId)}/pipeline`);
  return { ...view, stages: Array.isArray(view.stages) ? view.stages : [] };
};

const PIPELINE_DONE = new Set(['DONE', 'CACHED', 'OBSERVED', 'READY', 'COMPLETED']);

/** Visual tone for a pipeline stage status (chip + row highlight). */
export function pipelineStageTone(status: string | undefined): string {
  const s = String(status ?? '').toUpperCase();
  if (s === 'RUNNING') return 'running';
  if (PIPELINE_DONE.has(s)) return 'done';
  if (s === 'FAILED') return 'failed';
  if (s === 'NEEDS REVIEW') return 'review';
  return 'pending';
}

/** How the 12 agent stages are drawn in the Pipeline tab: detailed
 * list, card grid, horizontal timeline rail, or one-line compact rows. */
export type PipelineViewMode = 'list' | 'grid' | 'timeline' | 'compact';

/** How the job list itself is drawn in the Pipeline tab. */
export type PipelineJobsView = 'chips' | 'list' | 'grid' | 'compact';

export const PIPELINE_JOBS_VIEWS: PipelineJobsView[] = ['chips', 'list', 'grid', 'compact'];

/** Clamp any stored/raw value to a known PipelineJobsView. The Jobs tab
 * offers Compact/Cards/List; the legacy 'chips' stored value migrates to
 * 'compact', and unknown values default to 'compact'. */
export function pipelineJobsView(value: string | null | undefined): PipelineJobsView {
  if (value === 'list' || value === 'grid' || value === 'compact') return value;
  return 'compact';
}

/** Duration as m:ss (or h:mm:ss past an hour), floored at zero. */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(sec).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
}

/** Visual tone for a job-list status (dot on rows/cards). */
export function jobStatusTone(status: string | undefined): string {
  const s = String(status ?? '').toUpperCase();
  if (s === 'RUNNING') return 'running';
  if (['DONE', 'COMPLETED', 'SUCCESS'].includes(s)) return 'done';
  if (['BROKE', 'FAILED', 'ERROR'].includes(s)) return 'failed';
  if (s === 'NEEDS_REVIEW' || s === 'NEEDS REVIEW') return 'review';
  return 'pending';
}

export const PIPELINE_VIEW_MODES: PipelineViewMode[] = ['list', 'grid', 'timeline', 'compact'];

/** Clamp any stored/raw value to a known PipelineViewMode. Default is the
 * Jobs-tab sidebar timeline + stage detail layout. */
export function pipelineViewMode(value: string | null | undefined): PipelineViewMode {
  return (PIPELINE_VIEW_MODES as string[]).includes(value ?? '') ? value as PipelineViewMode : 'timeline';
}

export interface PipelineProgressView {
  percent: number;
  done: number;
  total: number;
  active: PipelineStage | null;
  terminal: boolean;
}

/** Pure derivation for the live 1–12 stage view: done-ish stages count
 * toward the bar, the active stage adds half a step, and a COMPLETED job
 * always reads 100%. Stages are returned sorted by stage_number. */
export function pipelineProgress(view: PipelineView | null): PipelineProgressView {
  if (!view) return { percent: 0, done: 0, total: 0, active: null, terminal: false };
  const stages = [...(view.stages ?? [])].sort((a, b) => (a.stage_number ?? 0) - (b.stage_number ?? 0));
  const done = stages.filter(st => PIPELINE_DONE.has(String(st.status ?? '').toUpperCase())).length;
  const active = stages.find(st => st.stage_number === view.active_stage)
    ?? stages.find(st => pipelineStageTone(st.status) === 'running') ?? null;
  const overall = String(view.overall_status ?? view.source_status ?? '').toUpperCase();
  const terminal = overall !== '' && !['RUNNING', 'QUEUED', 'PENDING'].includes(overall);
  const percent = overall === 'COMPLETED' ? 100
    : stages.length ? Math.min(100, Math.round(((done + (active ? 0.5 : 0)) / stages.length) * 100)) : 0;
  return { percent, done, total: stages.length, active, terminal };
}

const JOB_TERMINAL = new Set(['DONE', 'BROKE', 'REFUSED', 'NEEDS_REVIEW', 'CANCELLED', 'FAILED']);

export interface JobProgressView {
  percent: number;
  current: JobLogStep | null;
  included: number;
  done: number;
  terminal: boolean;
}

/** Pure progress derivation from a job log (unit-tested without DOM):
 * skipped steps do not count; done+cached count toward completion; a
 * terminal job always reads 100%. */
export function jobProgress(log: JobLog | null): JobProgressView {
  if (!log) return { percent: 0, current: null, included: 0, done: 0, terminal: false };
  const steps = (log.steps ?? []).filter(st => st.status !== 'skipped');
  const done = steps.filter(st => st.status === 'done' || st.status === 'cached').length;
  const current = steps.find(st =>
    st.status === 'running' || st.status === 'pending' || st.status === 'review') ?? null;
  const terminal = JOB_TERMINAL.has(String(log.status ?? '').toUpperCase());
  const percent = terminal ? 100 : steps.length > 0 ? Math.round((done / steps.length) * 100) : 0;
  return { percent, current: current ?? steps[steps.length - 1] ?? null, included: steps.length, done, terminal };
}

/** The enterprise palette catalogue (GET /v1/palette): the server's standard
 * colourways AND its fabric/material chart, fetched so the Fit popups always
 * show exactly what the fitting pipeline accepts (look.palette_id / fabric). */
export interface PaletteColor {
  id: string;
  name: string;
  hex: string;
  family?: string;
  [key: string]: unknown;
}

/** One garment material type from the backend fabric chart. */
export interface GarmentMaterial {
  id: string;
  name: string;
  fibre?: string;
  weight_gsm?: string;
  drape?: string;
  stretch?: string;
  care?: string;
  use?: string;
  [key: string]: unknown;
}

export interface PaletteCatalogue {
  colors: PaletteColor[];
  fabrics: GarmentMaterial[];
}

/** Fallback material list mirroring the backend fabric chart, used only if
 * /v1/palette is unreachable so the garment palette popup still opens. */
export const DEFAULT_GARMENT_MATERIALS: GarmentMaterial[] = [
  { id: 'cotton', name: 'Cotton', fibre: '100% cotton', weight_gsm: '120–200', drape: 'crisp to soft', use: 'shirts, tees, casual trousers' },
  { id: 'denim', name: 'Denim', fibre: 'cotton twill', weight_gsm: '310–420', drape: 'stiff, softens with wear', use: 'jeans, jackets' },
  { id: 'wool', name: 'Wool', fibre: 'wool or wool blend', weight_gsm: '180–320', drape: 'soft, structured', use: 'suits, coats, knitwear' },
  { id: 'silk', name: 'Silk', fibre: '100% silk or silk blend', weight_gsm: '45–110', drape: 'fluid, light', use: 'dresses, blouses, scarves' },
  { id: 'linen', name: 'Linen', fibre: '100% linen', weight_gsm: '150–250', drape: 'crisp, relaxed', use: 'summer shirts, trousers' },
  { id: 'jersey', name: 'Jersey', fibre: 'cotton or viscose knit', weight_gsm: '150–220', drape: 'soft, close to the body', use: 'tees, leggings, dresses' },
  { id: 'fleece', name: 'Fleece', fibre: 'polyester fleece', weight_gsm: '200–400', drape: 'soft, full', use: 'sweatshirts, jackets' },
  { id: 'polyester', name: 'Polyester', fibre: '100% polyester', weight_gsm: '70–150', drape: 'smooth, light', use: 'sportswear, light jackets' },
  { id: 'leather', name: 'Leather', fibre: 'full-grain or nappa leather', weight_gsm: '0.9–1.4 mm thick', drape: 'structured', use: 'jackets, skirts, belts' },
  { id: 'satin', name: 'Satin', fibre: 'polyester satin weave', weight_gsm: '110–180', drape: 'fluid, glossy', use: 'evening dresses, blouses, linings' },
  { id: 'velvet', name: 'Velvet', fibre: 'cotton or polyester pile', weight_gsm: '280–380', drape: 'soft, heavy pile', use: 'evening wear, jackets' },
  { id: 'chiffon', name: 'Chiffon', fibre: 'polyester sheer plain weave', weight_gsm: '30–60', drape: 'very fluid, sheer', use: 'scarves, overlays, summer blouses' },
  { id: 'crepe', name: 'Crepe', fibre: 'wool or polyester crepe', weight_gsm: '140–220', drape: 'textured, fluid', use: 'dresses, suits, scarves' },
  { id: 'tweed', name: 'Tweed', fibre: 'wool blend bouclé weave', weight_gsm: '300–450', drape: 'structured, textured', use: 'jackets, skirts, coats' },
  { id: 'corduroy', name: 'Corduroy', fibre: 'cotton wale pile', weight_gsm: '250–350', drape: 'soft, ridged pile', use: 'trousers, shirts, jackets' },
  { id: 'canvas', name: 'Canvas', fibre: 'cotton plain weave, heavy', weight_gsm: '280–420', drape: 'stiff, holds shape', use: 'workwear, bags, structured jackets' },
  { id: 'organza', name: 'Organza', fibre: 'silk or polyester sheer weave', weight_gsm: '30–70', drape: 'crisp, sheer', use: 'evening overlays, bridal, trims' },
];

export const DEFAULT_PALETTE_COLORS: PaletteColor[] = [
  { id: 'ink-navy', name: 'Ink navy', hex: '#1f2a44', family: 'blue' },
  { id: 'sky', name: 'Sky blue', hex: '#8fb8de', family: 'blue' },
  { id: 'charcoal', name: 'Charcoal', hex: '#36454f', family: 'neutral' },
  { id: 'slate-grey', name: 'Slate grey', hex: '#6b7685', family: 'neutral' },
  { id: 'jet-black', name: 'Jet black', hex: '#15151a', family: 'neutral' },
  { id: 'ivory', name: 'Ivory', hex: '#f5f1e6', family: 'neutral' },
  { id: 'stone', name: 'Stone', hex: '#c9bfae', family: 'neutral' },
  { id: 'camel', name: 'Camel', hex: '#c19a6b', family: 'warm' },
  { id: 'mustard', name: 'Mustard', hex: '#d9a521', family: 'warm' },
  { id: 'terracotta', name: 'Terracotta', hex: '#b5573b', family: 'warm' },
  { id: 'blush', name: 'Blush', hex: '#e8b4b8', family: 'warm' },
  { id: 'burgundy', name: 'Burgundy', hex: '#6d1f2f', family: 'red' },
  { id: 'forest', name: 'Forest green', hex: '#2e4a3a', family: 'green' },
  { id: 'sage', name: 'Sage', hex: '#9caf88', family: 'green' },
];

export const listPaletteCatalogue = async (): Promise<PaletteCatalogue> => {
  const data = await getJson<unknown>('/v1/palette');
  const obj = (data && typeof data === 'object' && !Array.isArray(data))
    ? data as Record<string, unknown> : {};
  const colorRows: unknown[] = Array.isArray(data) ? data
    : Array.isArray(obj.palette) ? obj.palette : normalizeList(data);
  const colors = colorRows.filter((r): r is PaletteColor =>
    !!r && typeof r === 'object'
    && typeof (r as PaletteColor).id === 'string'
    && typeof (r as PaletteColor).hex === 'string');
  const fabricRows: unknown[] = Array.isArray(obj.fabrics) ? obj.fabrics : [];
  const fabrics = fabricRows
    .filter((r): r is Record<string, unknown> => !!r && typeof r === 'object')
    .map(r => ({
      ...(r as GarmentMaterial),
      id: String((r as GarmentMaterial).id ?? (r as Record<string, unknown>).fabric ?? ''),
      name: String((r as GarmentMaterial).name ?? (r as Record<string, unknown>).fabric ?? ''),
    }))
    .filter(f => f.id !== '');
  return { colors, fabrics };
};

export const listPalette = async (): Promise<PaletteColor[]> =>
  (await listPaletteCatalogue()).colors;

export interface WardrobeMatch {
  outfit_id: string;
  name: string;
  category?: string;
  sex?: string;
  min_age?: number;
  max_age?: number;
  default_fabric?: string;
  reason?: string;
  [key: string]: unknown;
}

/** Wardrobe matches for one avatar from GET /v1/wardrobe/matches: the
 * server ranks catalogue garments valid for the avatar's age and
 * sex/gender (Edna RAG sources ride along when her corpus has them). */
export const listWardrobeMatches = async (args: {
  age?: number | string | null;
  sex?: string | null;
}): Promise<{ matches: WardrobeMatch[]; ednaSources: { slug: string; heading: string }[] }> => {
  const q = new URLSearchParams();
  if (args.age != null && String(args.age).trim() !== '') q.set('age', String(args.age));
  if (args.sex) q.set('sex', String(args.sex));
  const qs = q.toString();
  const data = await getJson<unknown>(`/v1/wardrobe/matches${qs ? `?${qs}` : ''}`);
  const obj = (data && typeof data === 'object' && !Array.isArray(data))
    ? data as Record<string, unknown> : {};
  const rows: unknown[] = Array.isArray(obj.matches) ? obj.matches : [];
  const matches = rows.filter((r): r is WardrobeMatch =>
    !!r && typeof r === 'object' && typeof (r as WardrobeMatch).outfit_id === 'string');
  const srcRows: unknown[] = Array.isArray(obj.edna_sources) ? obj.edna_sources : [];
  const ednaSources = srcRows
    .filter((r): r is Record<string, unknown> => !!r && typeof r === 'object')
    .map(r => ({ slug: String(r.slug ?? ''), heading: String(r.heading ?? '') }))
    .filter(r => r.slug);
  return { matches, ednaSources };
};

/** Wardrobe validity for one avatar, mirroring the backend catalogue rules
 * (Entry.gender male|female|unisex and Entry.min_age/max_age, which the
 * gallery rows carry as sex/min_age/max_age): a garment is offered only
 * when its gender matches the avatar (or is unisex/unspecified) and the
 * avatar's age falls inside its age range. */
export function garmentValidForAvatar(
  item: GalleryItem,
  avatar: { sex?: string | null; age?: number | string | null } | null | undefined,
): boolean {
  if (!avatar) return true;
  const wantedSex = String(avatar.sex ?? '').trim().toLowerCase();
  const itemSex = String(item.sex ?? item.gender ?? '').trim().toLowerCase();
  if (wantedSex && itemSex && itemSex !== 'unisex' && itemSex !== wantedSex) return false;
  const age = typeof avatar.age === 'number' ? avatar.age
    : avatar.age != null && String(avatar.age).trim() !== '' ? Number(avatar.age) : NaN;
  if (Number.isFinite(age)) {
    const min = typeof item.min_age === 'number' ? item.min_age : NaN;
    const max = typeof item.max_age === 'number' ? item.max_age : NaN;
    if (Number.isFinite(min) && age < min) return false;
    if (Number.isFinite(max) && age > max) return false;
  }
  return true;
}

export function filterGalleryForAvatar(
  items: GalleryItem[],
  avatar: { sex?: string | null; age?: number | string | null } | null | undefined,
): GalleryItem[] {
  return items.filter(item => garmentValidForAvatar(item, avatar));
}

/** Does a wardrobe row use a given garment material (its default fabric, or
 * any piece fabric in its spec)? '' matches everything. */
export function garmentMatchesMaterial(item: GalleryItem, materialId: string): boolean {
  if (!materialId) return true;
  const wanted = materialId.toLowerCase();
  const direct = String(item.default_fabric ?? item.fabric ?? '').toLowerCase();
  if (direct === wanted) return true;
  const spec = item.spec as { pieces?: unknown } | undefined;
  if (spec && Array.isArray(spec.pieces)) {
    return spec.pieces.some(piece =>
      !!piece && typeof piece === 'object'
      && String((piece as Record<string, unknown>).fabric ?? '').toLowerCase() === wanted);
  }
  return false;
}

export function filterGalleryByMaterial(items: GalleryItem[], materialId: string): GalleryItem[] {
  return items.filter(item => garmentMatchesMaterial(item, materialId));
}

export type FitMode = 'wear' | 'walk';

/** The agent-run request for the Fit icon actions. No workflow field: the
 * server routes avatar+outfit to the fit workflow itself. Wear = fit only
 * (the 3D dressed avatar, Output 2); Walk = fit + a 15-second ramp-walk
 * video (Output 3), via `video` + `seconds` which the walk bake consumes.
 * The colour palette and garment material ride as `look` — the exact
 * shape the backend's clean_look/apply_look validates and applies. */
export function buildFitPayload(args: {
  avatar: string;
  outfit?: string;
  colorPaletteId?: string;
  materialId?: string;
  mode: FitMode;
}): Record<string, unknown> {
  const look: Record<string, string> = {};
  if (args.colorPaletteId) look.palette_id = args.colorPaletteId;
  if (args.materialId) look.fabric = args.materialId;
  return {
    avatar: args.avatar,
    ...(args.outfit ? { outfit: args.outfit } : {}),
    ...(Object.keys(look).length ? { look } : {}),
    ...(args.mode === 'walk' ? { video: true, seconds: 15 } : { fit_only: true }),
  };
}

export const galleryThumbUrl = (item: GalleryItem): string | null =>
  item.thumbnail ? `/v1/gallery/${encodeURIComponent(item.outfit_id)}/artifacts/${item.thumbnail}` : null;

/** 3D outfit GLB for the gallery item, when the backend recorded one
 * (preview === 'outfit.glb') — used by the Fit studio center stage. */
export const galleryGlbUrl = (item: GalleryItem): string | null =>
  item.preview === 'outfit.glb'
    ? `/v1/gallery/${encodeURIComponent(item.outfit_id)}/artifacts/outfit.glb` : null;

/** Reference-style garment categories for the Fit garment browser screen,
 * in display order. Keyword-matched from the garment's recorded
 * category/name — never invented beyond the recorded labels. */
export const GARMENT_CATEGORIES = [
  'Tops', 'Bottoms', 'Dresses & Jumpsuits', 'Outerwear',
  'Activewear & Swim', 'Ethnic & Traditional', 'Intimates & Accessories', 'Other',
] as const;
export type GarmentCategory = (typeof GARMENT_CATEGORIES)[number];

const GARMENT_CATEGORY_RULES: Array<[GarmentCategory, RegExp]> = [
  ['Dresses & Jumpsuits', /dress|gown|jumpsuit|romper|frock/],
  ['Outerwear', /jacket|blazer|coat|trench|overcoat|parka|puffer|vest|outerwear|cardigan/],
  ['Ethnic & Traditional', /saree|sari|kurta|lehenga|sherwani|ethnic|traditional|anarkali|salwar/],
  ['Intimates & Accessories', /bra|bralette|lingerie|intimate|scarf|\btie\b|bag|accessor|\bbelt\b/],
  ['Activewear & Swim', /sport|active|gym|yoga|legging|swim|bikini|tracksuit|athletic/],
  ['Bottoms', /trouser|jean|pant|skirt|short|bottom|chino|culotte/],
  ['Tops', /t[-\s]?shirt|tee\b|shirt|\btop\b|blouse|sweater|jumper|hoodie|sweatshirt|tank|polo|tunic|kurti|bodice/],
];

export function garmentCategoryFor(item: { name?: string; category?: string }): GarmentCategory {
  const hay = `${item.category ?? ''} ${item.name ?? ''}`.toLowerCase();
  for (const [cat, re] of GARMENT_CATEGORY_RULES) {
    if (re.test(hay)) return cat;
  }
  return 'Other';
}

/** Display specs for a hex colour (the reference COLOR SPECS panel):
 * HEX / RGB / CMYK / CIE Lab, computed from the recorded hex. */
export interface ColorSpecs {
  hex: string;
  rgb: string;
  cmyk: string;
  lab: string;
}

export function colorSpecs(hex: string): ColorSpecs | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const n = parseInt(m[1]!, 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const k = 1 - Math.max(rn, gn, bn);
  const conv = (v: number) => (k >= 1 ? 0 : (1 - v - k) / (1 - k));
  const lin = (v: number) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  const lr = lin(r);
  const lg = lin(g);
  const lb = lin(b);
  const fx = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const fX = fx((lr * 0.4124 + lg * 0.3576 + lb * 0.1805) / 0.95047);
  const fY = fx(lr * 0.2126 + lg * 0.7152 + lb * 0.0722);
  const fZ = fx((lr * 0.0193 + lg * 0.1192 + lb * 0.9505) / 1.08883);
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  return {
    hex: `#${m[1]!.toLowerCase()}`,
    rgb: `${r}, ${g}, ${b}`,
    cmyk: `${pct(conv(rn))}, ${pct(conv(gn))}, ${pct(conv(bn))}, ${pct(k)}`,
    lab: `${(116 * fY - 16).toFixed(1)}, ${(500 * (fX - fY)).toFixed(1)}, ${(200 * (fY - fZ)).toFixed(1)}`,
  };
}

/** Numeric colour helpers for the wheel snap-to-palette behaviour. */
export function parseHexRgb(hex: string): { r: number; g: number; b: number } | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const n = parseInt(m[1]!, 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
}

export function labFromRgb(r: number, g: number, b: number): [number, number, number] {
  const lin = (v: number) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  const lr = lin(r);
  const lg = lin(g);
  const lb = lin(b);
  const fx = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const fX = fx((lr * 0.4124 + lg * 0.3576 + lb * 0.1805) / 0.95047);
  const fY = fx(lr * 0.2126 + lg * 0.7152 + lb * 0.0722);
  const fZ = fx((lr * 0.0193 + lg * 0.1192 + lb * 0.9505) / 1.08883);
  return [116 * fY - 16, 500 * (fX - fY), 200 * (fY - fZ)];
}

/** Nearest palette colour to an arbitrary hex, by CIE-Lab distance
 * (the colour-wheel snap: custom shades land on the nearest standard
 * colourway the fitting pipeline accepts). */
export function nearestPaletteColorId(hex: string, colors: PaletteColor[]): string | null {
  const target = parseHexRgb(hex);
  if (!target) return null;
  const [tl, ta, tb] = labFromRgb(target.r, target.g, target.b);
  let best: string | null = null;
  let bestD = Infinity;
  for (const c of colors) {
    const p = parseHexRgb(c.hex);
    if (!p) continue;
    const [l, a, b] = labFromRgb(p.r, p.g, p.b);
    const d = (l - tl) ** 2 + (a - ta) ** 2 + (b - tb) ** 2;
    if (d < bestD) { bestD = d; best = c.id; }
  }
  return best;
}
