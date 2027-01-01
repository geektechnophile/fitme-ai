/** Top-level view selection (Phase 4 unified UI): the avatar Dock/Watch and
 * the PLM workspace (Library / Builder / Fitting / Pipeline) are routes of
 * one SPA, picked by the `?view=` query parameter so the shipped bundle
 * stays one artifact whether it is served at /avatar/ or embedded later.
 * Workspace chunks are lazy and never import the 3D stage. */

export const WORKSPACE_VIEWS = ['library', 'builder', 'fitting', 'pipeline'] as const;
export type WorkspaceTab = (typeof WORKSPACE_VIEWS)[number];
export type ViewKind = 'dock' | 'watch' | WorkspaceTab;

export function isWorkspaceView(v: string | null): v is WorkspaceTab {
  return v !== null && (WORKSPACE_VIEWS as readonly string[]).includes(v);
}

/** Explicit `?view=` always wins; tiny screens fall back to Watch only when
 * no explicit view was requested (preserves the pre-workspace behaviour). */
/** Minimal structural type so this module typechecks under the no-DOM
 * core tsconfig (the browser's real URLSearchParams satisfies it). */
export interface SearchParamsLike { get(name: string): string | null }

export function resolveView(q: SearchParamsLike, smallScreen: boolean): ViewKind {
  const v = q.get('view');
  if (v === 'watch') return 'watch';
  if (isWorkspaceView(v)) return v;
  if (v === 'workspace') return 'library';
  if (v === 'dock') return 'dock';
  return smallScreen ? 'watch' : 'dock';
}

/** Single-shell routing (consolidation): one React shell hosts three areas —
 * FitMe Core (the PLM workspace tabs), FitMe Studio (Pipeline / Brain /
 * Upgrade / Page, migrated from the retired client/ surfaces), and the Edna
 * area (Dock / Watch). URLs stay query-shaped (`?view=…&tab=…`) so the same
 * build works at /avatar/, in dev, and inside the future PWA/Capacitor
 * wrapper (android/ shells over this exact bundle, never a second codebase).
 * Legacy deep links keep working: `?view=library|builder|fitting` → Core,
 * `?view=pipeline` → Studio/Pipeline, `?view=brain|upgrade|page` → Studio. */

export const CORE_TABS = ['library', 'builder', 'fitting'] as const;
export const STUDIO_TABS = ['pipeline', 'brain', 'upgrade', 'page'] as const;
export type CoreTab = (typeof CORE_TABS)[number];
export type StudioTab = (typeof STUDIO_TABS)[number];
export type ShellArea = 'core' | 'studio' | 'edna';

export interface ShellRoute { area: ShellArea; tab: string }

export function isCoreTab(v: string | null): v is CoreTab {
  return v !== null && (CORE_TABS as readonly string[]).includes(v);
}

export function isStudioTab(v: string | null): v is StudioTab {
  return v !== null && (STUDIO_TABS as readonly string[]).includes(v);
}

/** Resolve the shell area/tab from the query. Explicit `?view=`/`?tab=`
 * always win; tiny screens default to the Watch face only when nothing was
 * requested (pre-workspace behaviour preserved). */
export function resolveShell(q: SearchParamsLike, smallScreen: boolean): ShellRoute {
  const v = q.get('view');
  const t = q.get('tab');
  if (v === 'watch') return { area: 'edna', tab: 'watch' };
  if (v === 'dock') return { area: 'edna', tab: 'dock' };
  if (v === 'edna') return { area: 'edna', tab: t === 'watch' ? 'watch' : 'dock' };
  if (v === 'studio') return { area: 'studio', tab: isStudioTab(t) ? t : 'pipeline' };
  if (v === 'core') return { area: 'core', tab: isCoreTab(t) ? t : 'library' };
  if (v === 'brain') return { area: 'studio', tab: 'brain' };
  if (v === 'upgrade') return { area: 'studio', tab: 'upgrade' };
  if (v === 'page') return { area: 'studio', tab: 'page' };
  if (isWorkspaceView(v)) {
    return v === 'pipeline'
      ? { area: 'studio', tab: 'pipeline' }
      : { area: 'core', tab: v };
  }
  if (v === 'workspace') return { area: 'core', tab: 'library' };
  if (isStudioTab(t) && v === null) return { area: 'studio', tab: t };
  return smallScreen ? { area: 'edna', tab: 'watch' } : { area: 'edna', tab: 'dock' };
}

/** Canonical query string for a shell route (history.replaceState targets). */
export function shellUrl(route: ShellRoute): string {
  if (route.area === 'edna') return `?view=${route.tab === 'watch' ? 'watch' : 'dock'}`;
  return `?view=${route.area}&tab=${route.tab}`;
}
