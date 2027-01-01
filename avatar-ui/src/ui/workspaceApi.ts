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

/** One stage of the 12-stage enterprise pipeline projection
 * (GET /api/jobs/<id>/pipeline): stage 1 is the avatar, 2–11 the outfit
 * production stages, 12 the avatar wrap walk. `activity_summary` carries
 * the live operation ("stage fit_outfit attempt 1 — …") while it runs. */
export interface PipelineStage {
  stage_number: number;
  name: string;
  status: string;
  activity_summary?: string;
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

/** The enterprise colour palette (GET /v1/palette): the server's standard
 * colourways, fetched so the Fit colour popup always shows the colours the
 * fitting pipeline itself accepts (look.palette_id). */
export interface PaletteColor {
  id: string;
  name: string;
  hex: string;
  family?: string;
  [key: string]: unknown;
}

export const listPalette = async (): Promise<PaletteColor[]> => {
  const data = await getJson<unknown>('/v1/palette');
  const rows: unknown[] = Array.isArray(data) ? data
    : (data && typeof data === 'object' && Array.isArray((data as Record<string, unknown>).palette)
      ? (data as Record<string, unknown>).palette as unknown[]
      : normalizeList(data));
  return rows.filter((r): r is PaletteColor =>
    !!r && typeof r === 'object'
    && typeof (r as PaletteColor).id === 'string'
    && typeof (r as PaletteColor).hex === 'string');
};

/** Garment palettes: the fashion-enterprise category taxonomy the catalogue
 * itself uses (top / bottom / dress / ethnic / outerwear / activewear /
 * lounge / accessory). Picking one filters the wardrobe picker; the run
 * request carries the palette id + categories as fit metadata. */
export interface GarmentPalette {
  id: string;
  name: string;
  description: string;
  categories: string[];
  terms: string[];
}

export const GARMENT_PALETTES: GarmentPalette[] = [
  { id: 'tops', name: 'Tops & Shirts', description: 'Shirts, tees, blouses, kurtis', categories: ['top'], terms: ['shirt', 'tee', 'top', 'blouse', 'kurti', 'kurta'] },
  { id: 'bottoms', name: 'Bottoms & Skirts', description: 'Trousers, denim, skirts, shorts', categories: ['bottom'], terms: ['trouser', 'pants', 'skirt', 'shorts', 'jeans', 'denim', 'palazzo', 'leggings'] },
  { id: 'dresses', name: 'Dresses & Gowns', description: 'Dresses, frocks, jumpsuits, gowns', categories: ['dress', 'full_body'], terms: ['dress', 'gown', 'frock', 'jumpsuit', 'romper'] },
  { id: 'ethnic', name: 'Ethnic & Fusion', description: 'Saree, salwar, lehenga, sherwani', categories: ['ethnic'], terms: ['saree', 'salwar', 'lehenga', 'sherwani', 'dhoti', 'veshti', 'pavadai', 'anarkali'] },
  { id: 'outerwear', name: 'Outerwear & Layering', description: 'Coats, jackets, blazers, trenches', categories: ['outerwear'], terms: ['coat', 'jacket', 'blazer', 'trench', 'overcoat', 'raincoat', 'windbreaker'] },
  { id: 'activewear', name: 'Active & Athleisure', description: 'Gym sets, tracksuits, joggers', categories: ['activewear'], terms: ['active', 'gym', 'yoga', 'track', 'jogger', 'athleisure'] },
  { id: 'loungewear', name: 'Lounge & Sleepwear', description: 'Pyjamas, nightwear, robes', categories: ['lounge'], terms: ['lounge', 'pyjama', 'night', 'robe', 'sleepsuit'] },
  { id: 'accessories', name: 'Accessories & Drapes', description: 'Scarves, shawls, dupattas, belts', categories: ['accessory'], terms: ['accessory', 'scarf', 'shawl', 'dupatta', 'stole', 'belt'] },
];

export function garmentPaletteById(id: string): GarmentPalette | undefined {
  return GARMENT_PALETTES.find(p => p.id === id);
}

const KNOWN_GARMENT_CATEGORIES = new Set(GARMENT_PALETTES.flatMap(p => p.categories));

export function garmentMatchesPalette(item: GalleryItem, palette: GarmentPalette): boolean {
  const category = String(item.category ?? '');
  // The catalogue's enterprise category is authoritative when present (so a
  // "Dress Shirt" never lands in Dresses); name terms are only a fallback
  // for uncategorised (e.g. photo-built) wardrobe rows.
  if (KNOWN_GARMENT_CATEGORIES.has(category)) return palette.categories.includes(category);
  const haystack = `${item.name ?? ''} ${category} ${item.outfit_id ?? ''}`.toLowerCase();
  return palette.terms.some(t => haystack.includes(t));
}

/** Wardrobe items visible under a garment palette ('' = no filter). */
export function filterGalleryByPalette(items: GalleryItem[], paletteId: string): GalleryItem[] {
  if (!paletteId) return items;
  const palette = garmentPaletteById(paletteId);
  return palette ? items.filter(item => garmentMatchesPalette(item, palette)) : items;
}

export type FitMode = 'wear' | 'walk';

/** The agent-run request for the Fit icon actions. No workflow field: the
 * server routes avatar+outfit to the fit workflow itself. Wear = fit only
 * (the 3D dressed avatar, Output 2); Walk = fit + a 15-second ramp-walk
 * video (Output 3), via `video` + `seconds` which the walk bake consumes. */
export function buildFitPayload(args: {
  avatar: string;
  outfit?: string;
  colorPaletteId?: string;
  garmentPaletteId?: string;
  mode: FitMode;
}): Record<string, unknown> {
  const palette = args.garmentPaletteId ? garmentPaletteById(args.garmentPaletteId) : undefined;
  return {
    avatar: args.avatar,
    ...(args.outfit ? { outfit: args.outfit } : {}),
    ...(args.colorPaletteId ? { look: { palette_id: args.colorPaletteId } } : {}),
    ...(palette ? { garment_palette: palette.id, garment_categories: [...palette.categories] } : {}),
    ...(args.mode === 'walk' ? { video: true, seconds: 15 } : { fit_only: true }),
  };
}

export const galleryThumbUrl = (item: GalleryItem): string | null =>
  item.thumbnail ? `/v1/gallery/${encodeURIComponent(item.outfit_id)}/artifacts/${item.thumbnail}` : null;
