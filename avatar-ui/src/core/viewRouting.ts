/** Top-level shell routing (consolidation): one React shell hosts two
 * areas — FitMe Core (Avatar & Fit, the merged build+fit workspace tab)
 * and FitMe Studio (Pipeline / Upgrade / Page / Edna Dock / Watch).
 * URLs stay query-shaped (`?view=…&tab=…`) so the same build works at
 * /avatar/, in dev, and inside the future PWA/Capacitor wrapper
 * (android/ shells over this exact bundle, never a second codebase).
 * Legacy deep links keep working: `?view=library|builder|fitting` →
 * Core/Avatar & Fit, `?view=pipeline|upgrade|page` → Studio,
 * `?view=dock|watch|edna` → Studio (Edna lives under Studio now),
 * `?view=brain` → Studio/Pipeline (the Brain surface was removed). */

export const WORKSPACE_VIEWS = ['avatarfit'] as const;
export type WorkspaceTab = (typeof WORKSPACE_VIEWS)[number];

export const CORE_TABS = ['avatarfit'] as const;
export type CoreTab = (typeof CORE_TABS)[number];
/** Studio tabs in nav order. `watch` is listed last and only rendered on
 * watch-sized viewports (see isWatchViewport) — the wrist face exists
 * only where a wrist actually is. */
export const STUDIO_TABS = ['pipeline', 'outputs', 'upgrade', 'page', 'dock', 'watch'] as const;
export type StudioTab = (typeof STUDIO_TABS)[number];
export type ShellArea = 'core' | 'studio';

export interface ShellRoute { area: ShellArea; tab: string }

export function isCoreTab(v: string | null): v is CoreTab {
  return v !== null && (CORE_TABS as readonly string[]).includes(v);
}

export function isStudioTab(v: string | null): v is StudioTab {
  return v !== null && (STUDIO_TABS as readonly string[]).includes(v);
}

/** Minimal structural type so this module typechecks under the no-DOM
 * core tsconfig (the browser's real URLSearchParams satisfies it). */
export interface SearchParamsLike { get(name: string): string | null }

/** Resolve the shell area/tab from the query. Explicit `?view=`/`?tab=`
 * always win; watch-sized screens default to the Watch face only when
 * nothing was requested. */
export function resolveShell(q: SearchParamsLike, smallScreen: boolean): ShellRoute {
  const v = q.get('view');
  const t = q.get('tab');
  if (v === 'watch') return { area: 'studio', tab: 'watch' };
  if (v === 'dock') return { area: 'studio', tab: 'dock' };
  if (v === 'edna') return { area: 'studio', tab: t === 'watch' ? 'watch' : 'dock' };
  if (v === 'studio') return { area: 'studio', tab: isStudioTab(t) ? t : 'pipeline' };
  if (v === 'stitch' || v === 'jobs') return { area: 'studio', tab: 'pipeline' }; // Stitch tab ('jobs' alias kept)
  if (v === 'core') return { area: 'core', tab: isCoreTab(t) ? t : 'avatarfit' };
  if (v === 'brain') return { area: 'studio', tab: 'pipeline' }; // removed surface
  if (v === 'upgrade') return { area: 'studio', tab: 'upgrade' };
  if (v === 'page') return { area: 'studio', tab: 'page' };
  if (v === 'pipeline') return { area: 'studio', tab: 'pipeline' };
  if (v === 'outputs') return { area: 'studio', tab: 'outputs' };
  if (v === 'avatarfit' || v === 'library' || v === 'builder' || v === 'fitting' || v === 'workspace') {
    return { area: 'core', tab: 'avatarfit' };
  }
  if (v === null && (t === 'stitch' || t === 'jobs')) return { area: 'studio', tab: 'pipeline' };
  if (v === null && isStudioTab(t)) return { area: 'studio', tab: t };
  if (v === null && isCoreTab(t)) return { area: 'core', tab: t };
  return smallScreen ? { area: 'studio', tab: 'watch' } : { area: 'studio', tab: 'dock' };
}

/** Watch-sized viewport (smartwatch CSS space is roughly 360-480px wide
 * and under ~620px tall; phones are taller, tablets wider). On watches the
 * Edna Dock (3D stage + chat) cannot fit, so the wrist-sized Watch face
 * is the only Edna surface shown there. */
export function isWatchViewport(width: number, height: number): boolean {
  return width <= 520 && height <= 620;
}

/** Canonical query string for a shell route (history.replaceState targets). */
export function shellUrl(route: ShellRoute): string {
  return route.area === 'core'
    ? `?view=core&tab=${route.tab}`
    : `?view=studio&tab=${route.tab}`;
}

/** Bottom-navigation items in display order: Core first, then the Studio
 * tabs. The Dock/Watch pair swaps by viewport size (watchSize shows Watch
 * instead of Dock), mirroring the shell's watch rules. Icons are keys into
 * the UI icon set (ui/icons.tsx). Switching is internal: the shell renders
 * every visited block in-place, so nav taps never load a separate page. */
export interface BottomNavItem {
  id: string;
  label: string;
  icon: string;
  route: ShellRoute;
  watchOnly?: boolean;
  dockOnly?: boolean;
}

export const BOTTOM_NAV_ITEMS: BottomNavItem[] = [
  { id: 'core', label: 'Avatar & Fit', icon: 'user', route: { area: 'core', tab: 'avatarfit' } },
  { id: 'pipeline', label: 'Stitch', icon: 'pipeline', route: { area: 'studio', tab: 'pipeline' } },
  { id: 'outputs', label: 'Outputs', icon: 'outputs', route: { area: 'studio', tab: 'outputs' } },
  { id: 'upgrade', label: 'Upgrade', icon: 'upgrade', route: { area: 'studio', tab: 'upgrade' } },
  { id: 'page', label: 'Page', icon: 'page', route: { area: 'studio', tab: 'page' } },
  { id: 'dock', label: 'Edna', icon: 'dock', route: { area: 'studio', tab: 'dock' }, dockOnly: true },
  { id: 'watch', label: 'Watch', icon: 'watch', route: { area: 'studio', tab: 'watch' }, watchOnly: true },
];

/** The nav items visible at this viewport size. */
export function bottomNavItems(watchSize: boolean): BottomNavItem[] {
  return BOTTOM_NAV_ITEMS.filter(item =>
    watchSize ? !item.dockOnly : !item.watchOnly);
}

/** Which bottom-nav item is active for a route (Core wins by area; unknown
 * Studio tabs fall back to Pipeline, matching the shell's tab fallback). */
export function bottomNavActiveId(area: ShellArea, tab: string): string {
  if (area === 'core') return 'core';
  return isStudioTab(tab) ? tab : 'pipeline';
}
