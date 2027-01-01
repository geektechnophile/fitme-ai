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
