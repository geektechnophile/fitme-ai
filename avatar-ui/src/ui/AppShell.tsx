import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import type { Session } from '../platform/session';
import { useAppStore } from '../core/store';
import { STUDIO_TABS, isWatchViewport } from '../core/viewRouting';

// Core (Avatar & Fit) and Studio (migrated client/ surfaces) are lazy
// routes — neither chunk imports the 3D stage (Three.js stays lazy inside
// the Dock's Stage3D). There is no navigation chrome: the area/tab come
// from the URL (?view=…) and in-app jumps (Fit generate lands on the
// Pipeline tab); popstate keeps the store in sync with the address bar.
const Workspace = lazy(() => import('./Workspace'));
const StudioView = lazy(() => import('./StudioView'));

/** The single React shell (consolidation): Core / Studio routes over one
 * store, one stream. The future android/ app is a PWA/Capacitor wrapper
 * over this exact build — never a separate codebase. */
export function AppShell({ s }: { s: Session }) {
  const area = useAppStore(state => state.area);
  const tab = useAppStore(state => state.tab);
  const syncFromLocation = useAppStore(state => state.syncFromLocation);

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
      <Workspace s={s} />
    </Suspense>;
  } else {
    body = <Suspense fallback={null}>
      <StudioView s={s} tab={STUDIO_TABS.includes(tab as never) ? (tab as never) : 'pipeline'} />
    </Suspense>;
  }

  return <div className={`shell${watchSize ? ' watch-size' : ''}`}>
    <div className={`shell-main area-${area}`}>{body}</div>
  </div>;
}

export default AppShell;
