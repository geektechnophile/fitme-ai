import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import {
  CORE_TABS, STUDIO_TABS, isWatchViewport, type ShellArea, type ShellRoute,
} from '../core/viewRouting';
import { NavIcon } from './icons';

// Core (PLM workspace) and Studio (migrated client/ surfaces) are lazy
// routes — neither chunk imports the 3D stage (Three.js stays lazy inside
// the Dock's Stage3D). The nav rail is persistent across all three areas.
const Workspace = lazy(() => import('./Workspace'));
const StudioView = lazy(() => import('./StudioView'));

const NAV_LABELS: Record<string, string> = {
  avatarfit: 'Avatar & Fit',
  pipeline: 'Pipeline', upgrade: 'Upgrade', page: 'Page',
  dock: 'Edna', watch: 'Watch',
};

function NavSection({ area, label, tabs }: { area: ShellArea; label: string; tabs: readonly string[] }) {
  const currentArea = useAppStore(state => state.area);
  const currentTab = useAppStore(state => state.tab);
  const navigate = useAppStore(state => state.navigate);
  return <>
    <div className="nav-sec" aria-hidden="true">{label}</div>
    {tabs.map(tab => (
      <button key={tab} type="button" aria-pressed={currentArea === area && currentTab === tab}
        onClick={() => navigate({ area, tab } as ShellRoute)}>
        <span className="nav-ic" aria-hidden="true"><NavIcon name={tab} /></span>
        <span>{NAV_LABELS[tab] ?? tab}</span>
      </button>
    ))}
  </>;
}

function LiveRail() {
  const events = useAppStore(state => state.events);
  const last = events[events.length - 1];
  return <div className="nav-live" aria-label="Latest pipeline event">
    <span className="nav-live-dot" data-live={events.length > 0 ? 'on' : 'off'} />
    {last ? <span>{last.type}{last.stage ? ` · ${last.stage}` : ''}</span>
      : <span>stream idle</span>}
  </div>;
}

/** The single React shell (consolidation): persistent nav rail over
 * FitMe Core / FitMe Studio / Edna Dock-Watch, one store, one stream.
 * The future android/ app is a PWA/Capacitor wrapper over this exact build
 * — never a separate codebase. */
export function AppShell({ s }: { s: Session }) {
  const area = useAppStore(state => state.area);
  const tab = useAppStore(state => state.tab);
  const syncFromLocation = useAppStore(state => state.syncFromLocation);
  const navigate = useAppStore(state => state.navigate);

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

  let body: ReactNode;
  if (area === 'core') {
    body = <Suspense fallback={null}>
      <Workspace s={s} tab={CORE_TABS.includes(tab as never) ? (tab as never) : 'avatarfit'}
        onTabChange={t => navigate({ area: 'core', tab: t })} />
    </Suspense>;
  } else {
    body = <Suspense fallback={null}>
      <StudioView s={s} tab={STUDIO_TABS.includes(tab as never) ? (tab as never) : 'pipeline'} />
    </Suspense>;
  }

  return <div className={`shell${watchSize ? ' watch-size' : ''}`}>
    <nav className="navrail" aria-label="FitMe">
      <div className="nav-brand">FitMe</div>
      <NavSection area="core" label="Core" tabs={CORE_TABS} />
      <NavSection area="studio" label="Studio"
        tabs={STUDIO_TABS.filter(t => t !== 'watch' || watchSize)} />
      <LiveRail />
    </nav>
    <div className={`shell-main area-${area}`}>{body}</div>
  </div>;
}

export default AppShell;
