/** FitMe workspace API client (Phase 4): the PLM screens' only data path.
 * Same-origin relative URLs (merged topology serves UI + API from one
 * origin); in dev/preview Vite proxies /api to the local backend. Every
 * fetcher normalises list shapes defensively and throws with the HTTP
 * status so panels can show honest error states instead of fake data. */

export interface GalleryItem {
  outfit_id: string;
  name?: string;
  category?: string;
  built?: number | boolean;
  thumbnail?: string | null;
  [key: string]: unknown;
}

export interface JobRow {
  job_id: string;
  template?: string;
  status?: string;
  created_at?: number;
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

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: authHeaders({ Accept: 'application/json' }) });
  if (!res.ok) throw new Error(`HTTP ${res.status} from ${url}`);
  return (await res.json()) as T;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json', Accept: 'application/json' }),
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = '';
    try { detail = String(((await res.json()) as Record<string, unknown>)?.error ?? ''); } catch { /* non-JSON error body */ }
    throw new Error(`HTTP ${res.status} from ${url}${detail ? `: ${detail}` : ''}`);
  }
  return (await res.json()) as T;
}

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
  measurements?: Record<string, unknown>;
  artifacts?: string[];
  [key: string]: unknown;
}

export const listAvatars = async (): Promise<AvatarRow[]> =>
  normalizeList<AvatarRow>(await getJson<unknown>('/v1/avatars'));

/** Preview image for an avatar row when the build left one on disk
 * (thumbnail/face previews), else null — the picker shows an initials
 * tile instead of faking a picture. */
export function avatarThumbUrl(row: AvatarRow): string | null {
  for (const name of ['thumbnail.jpg', 'thumbnail.png', 'face.png', 'preview.jpg']) {
    if ((row.artifacts ?? []).includes(name)) {
      return `/api/avatars/${encodeURIComponent(row.avatar_id)}/artifacts/${name}`;
    }
  }
  return null;
}

export const submitAgentRun = (payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
  postJson('/v1/agent/run', payload);

/** One step of the structured job log (GET /api/jobs/<id>/log): the same
 * five-step story the Jobs tab copies, polled by the live-progress panels. */
export interface JobLogStep {
  n: number;
  key?: string;
  title: string;
  status: string;
  detail?: string;
  seconds?: number | null;
  [key: string]: unknown;
}

export interface JobLog {
  job_id: string;
  status: string;
  steps?: JobLogStep[];
  errors?: string[];
  [key: string]: unknown;
}

export const getJobLog = (jobId: string): Promise<JobLog> =>
  getJson<JobLog>(`/api/jobs/${encodeURIComponent(jobId)}/log`);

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

/** Downscale gate (bandwidth discipline): uploads never exceed
 * MAX_UPLOAD_DIM_PX on the long edge. Pure geometry helper (unit-tested
 * without a DOM); the canvas pass below is best-effort — browsers/APIs
 * without createImageBitmap upload the original file unchanged. */
export const MAX_UPLOAD_DIM_PX = 2048;

export function fitWithin(width: number, height: number, maxDim = MAX_UPLOAD_DIM_PX): { width: number; height: number } {
  const longest = Math.max(width, height);
  if (!(longest > 0) || longest <= maxDim) return { width, height };
  const scale = maxDim / longest;
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export async function prepareUpload(file: File): Promise<File> {
  if (!file.type.startsWith('image/')) return file;
  const g = globalThis as unknown as {
    createImageBitmap?: (f: File) => Promise<{ width: number; height: number; close?: () => void }>;
    document?: Document;
  };
  if (!g.createImageBitmap || !g.document) return file;
  let bmp: { width: number; height: number; close?: () => void } | null = null;
  try {
    bmp = await g.createImageBitmap(file);
    const { width, height } = fitWithin(bmp.width, bmp.height);
    if (width === bmp.width && height === bmp.height) return file;
    const canvas = g.document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const cx = canvas.getContext('2d');
    if (!cx) return file;
    cx.drawImage(bmp as unknown as CanvasImageSource, 0, 0, width, height);
    const type = file.type === 'image/png' ? 'image/png' : 'image/jpeg';
    const blob = await new Promise<Blob | null>(resolve => { canvas.toBlob(resolve, type, 0.85); });
    return blob ? new File([blob], file.name, { type }) : file;
  } catch {
    return file; // downscale is an optimisation, never a hard failure
  } finally {
    bmp?.close?.();
  }
}

export const uploadFile = async (file: File): Promise<Record<string, unknown>> => {
  const prepared = await prepareUpload(file);
  const res = await fetch(`/v1/uploads?name=${encodeURIComponent(prepared.name)}`, {
    method: 'POST',
    headers: authHeaders(),
    body: prepared,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status} uploading ${file.name}`);
  return (await res.json()) as Record<string, unknown>;
};

export const galleryThumbUrl = (item: GalleryItem): string | null =>
  item.thumbnail ? `/v1/gallery/${encodeURIComponent(item.outfit_id)}/artifacts/${item.thumbnail}` : null;
