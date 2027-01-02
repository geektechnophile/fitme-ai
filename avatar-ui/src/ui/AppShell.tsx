import { lazy, Suspense, useEffect, useState } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import { STUDIO_TABS, bottomNavActiveId, bottomNavItems, isWatchViewport } from '../core/viewRouting';
import { FitIcon } from './icons';
import { CopyLogsButton } from './CopyLogsButton';
import { LiveLogsButton } from './LiveLogsPopup';
import { applyTheme, themeFromStorage, type AppTheme } from './theme';

// Core (Avatar & Fit) and Studio (migrated client/ surfaces) are lazy
// routes — neither chunk imports the 3D stage (Three.js stays lazy inside
// the Dock's Stage3D). Navigation is the fixed bottom bar below; blocks
// render INTERNALLY in this single page: once a block has loaded it stays
// mounted (hidden, state preserved), so switching blocks never reloads a
// page or flashes blank. The URL (?view=…) mirrors the route via
// replaceState, deep links keep working, and popstate keeps the store in
// sync with the address bar.
const Workspace = lazy(() => import('./Workspace'));
const StudioView = lazy(() => import('./StudioView'));

/** First-load placeholder for a block/chunk — the Baymax eyes, not a blank. */
function BlockLoading() {
  return <div className="block-loading" role="status">
    <span className="baymax-eyes" aria-hidden="true" />
    <span>Loading…</span>
  </div>;
}

/** Fixed bottom navigation: every block of the app one tap away, switched
 * internally (store.navigate + replaceState — no page reload, no separate
 * page loads). The Dock/Watch pair swaps by viewport size, mirroring the
 * shell's watch rules below. */
function BottomNav({ watchSize, theme, onToggleTheme }: {
  watchSize: boolean;
  theme: AppTheme;
  onToggleTheme: () => void;
}) {
  const area = useAppStore(state => state.area);
  const tab = useAppStore(state => state.tab);
  const navigate = useAppStore(state => state.navigate);
  const active = bottomNavActiveId(area, tab);
  return <nav className="bottom-nav" aria-label="Primary">
    {bottomNavItems(watchSize).map(item => (
      <button key={item.id} type="button" data-nav-id={item.id}
        className={`bottom-nav-btn${active === item.id ? ' is-active' : ''}`}
        aria-current={active === item.id ? 'page' : undefined}
        title={item.label} onClick={() => navigate(item.route)}>
        <FitIcon name={item.icon} /><span>{item.label}</span>
      </button>
    ))}
    <LiveLogsButton compact className="nav-trace-btn" feature="shell" />
    <CopyLogsButton compact className="nav-trace-btn" feature="shell" />
    <button type="button" data-nav-id="theme"
      className={`bottom-nav-btn${theme === 'light' ? ' is-active' : ''}`} 
      aria-pressed={theme === 'light'}
      aria-label={theme === 'light' ? 'Switch to night mode' : 'Switch to day mode'}
      title={theme === 'light' ? 'Night mode' : 'Day mode'}
      onClick={onToggleTheme}>
      <FitIcon name={theme === 'light' ? 'moon' : 'sun'} />
      <span>{theme === 'light' ? 'Night' : 'Day'}</span>
    </button>
  </nav>;
}

/** The single React shell (consolidation): Core / Studio routes over one
 * store, one stream. The future android/ app is a PWA/Capacitor wrapper
 * over this exact build — never a separate codebase. */
export function AppShell({ s }: { s: Session }) {
  const area = useAppStore(state => state.area);
  const tab = useAppStore(state => state.tab);
  const syncFromLocation = useAppStore(state => state.syncFromLocation);
  const [theme, setTheme] = useState<AppTheme>(() => themeFromStorage());
  useEffect(() => { applyTheme(theme); }, [theme]);
  const toggleTheme = () => setTheme(t => (t === 'light' ? 'dark' : 'light'));

  useEffect(() => {
    const onPop = () => { syncFromLocation(); };
    globalThis.addEventListener?.('popstate', onPop);
    return () => { globalThis.removeEventListener?.('popstate', onPop); };
  }, [syncFromLocation]);

  // Watch-size screens (smartwatches): the Edna Dock cannot fit, so the
  // wrist-sized Watch face takes over automatically whenever the viewport
  // is watch-sized and the user is in the Edna area. Leaving watch size
  // never forces a switch back — the user's current tab stands.
  const [watchSize, setWatchSize] = useState(() => isWatchViewport(
    globalThis.innerWidth ?? 9999, globalThis.innerHeight ?? 9999));
  useEffect(() => {
    const onResize = () => {
      const w = isWatchViewport(globalThis.innerWidth ?? 9999, globalThis.innerHeight ?? 9999);
      setWatchSize(w);
      if (!w) return;
      const st = useAppStore.getState();
      if (st.area === 'studio' && st.tab === 'dock') st.navigate({ area: 'studio', tab: 'watch' });
    };
    onResize();
    { // deep-linking ?view=watch on a non-watch screen lands on the Dock
      const st = useAppStore.getState();
      if (!isWatchViewport(globalThis.innerWidth ?? 9999, globalThis.innerHeight ?? 9999)
        && st.area === 'studio' && st.tab === 'watch') st.navigate({ area: 'studio', tab: 'dock' });
    }
    globalThis.addEventListener?.('resize', onResize);
    return () => { globalThis.removeEventListener?.('resize', onResize); };
  }, []);

  // Internal block rendering: each area mounts on first visit and then
  // stays mounted (hidden) — switching areas swaps visibility instantly,
  // preserving scroll/state instead of unmounting and reloading the block.
  const [seenCore, setSeenCore] = useState(area === 'core');
  const [seenStudio, setSeenStudio] = useState(area === 'studio');
  useEffect(() => {
    if (area === 'core') setSeenCore(true); else setSeenStudio(true);
  }, [area]);

  return <div className={`shell${watchSize ? ' watch-size' : ''}`}>
    <div className={`shell-main area-${area}`}>
      {seenCore && <div className="route-block" hidden={area !== 'core'}>
        <Suspense fallback={<BlockLoading />}>
          <Workspace s={s} />
        </Suspense>
      </div>}
      {seenStudio && <div className="route-block" hidden={area === 'core'}>
        <Suspense fallback={<BlockLoading />}>
          <StudioView s={s} tab={STUDIO_TABS.includes(tab as never) ? (tab as never) : 'pipeline'} />
        </Suspense>
      </div>}
    </div>
    <BottomNav watchSize={watchSize} theme={theme} onToggleTheme={toggleTheme} />
  </div>;
}

export default AppShell;
