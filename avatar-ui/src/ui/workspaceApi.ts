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

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`HTTP ${res.status} from ${url}`);
  return (await res.json()) as T;
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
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
  normalizeList<GalleryItem>(await getJson<unknown>(`/api/gallery${q ? `?q=${encodeURIComponent(q)}` : ''}`));

export const listJobs = async (): Promise<JobRow[]> =>
  normalizeList<JobRow>(await getJson<unknown>('/api/jobs'));

export const getHealth = (): Promise<Record<string, unknown>> => getJson('/api/health');

export const createAvatar = (payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
  postJson('/api/avatars', payload);

export const submitAgentRun = (payload: Record<string, unknown>): Promise<Record<string, unknown>> =>
  postJson('/api/agent/run', payload);

export const uploadFile = async (file: File): Promise<Record<string, unknown>> => {
  const res = await fetch(`/api/uploads?name=${encodeURIComponent(file.name)}`, {
    method: 'POST',
    body: file,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status} uploading ${file.name}`);
  return (await res.json()) as Record<string, unknown>;
};

export const galleryThumbUrl = (item: GalleryItem): string | null =>
  item.thumbnail ? `/api/gallery/${encodeURIComponent(item.outfit_id)}/artifacts/${item.thumbnail}` : null;
