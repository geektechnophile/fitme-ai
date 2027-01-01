/** The one app store (consolidation): a single Zustand store shared by
 * FitMe Core, FitMe Studio and the Edna Dock/Watch — shell route, gateway
 * token, and the tail of the unified `/v1/events` stream. There is exactly
 * one SSE connection (ensureUnifiedStream) and one auth token; views read
 * this store instead of opening their own subscriptions or keeping local
 * copies that drift apart. The transport ring buffer itself stays in
 * unifiedStream.ts (framework-free, shared with the Dock notices). */

import { create } from 'zustand';
import { ensureUnifiedStream, type CanonicalEvent } from './unifiedStream';
import { isWatchViewport, resolveShell, shellUrl, type SearchParamsLike, type ShellRoute } from './viewRouting';

/** Minimal structural DOM surface so this module typechecks under the
 * no-DOM core tsconfig (the browser's real objects satisfy these). */
interface LocationLike { search: string; innerWidth?: number; innerHeight?: number }
type GlobalLike = {
  location?: LocationLike;
  URLSearchParams?: new (init: string) => SearchParamsLike;
  history?: { replaceState(state: unknown, title: string, url: string): void };
};

function domGlobal(): GlobalLike {
  return globalThis as unknown as GlobalLike;
}

export interface AppState extends ShellRoute {
  gatewayToken: string;
  /** Latest canonical events (bounded tail for tickers/panels). */
  events: CanonicalEvent[];
  setGatewayToken(token: string): void;
  navigate(route: ShellRoute): void;
  syncFromLocation(): void;
  pushEvent(ev: CanonicalEvent): void;
}

const EVENT_TAIL = 50;

function initialRoute(): ShellRoute {
  try {
    const g = domGlobal();
    const loc = g.location;
    if (!loc || !g.URLSearchParams) return { area: 'studio', tab: 'dock' };
    const small = isWatchViewport(loc.innerWidth || 9999, loc.innerHeight || 9999);
    return resolveShell(new g.URLSearchParams(loc.search), small);
  } catch {
    return { area: 'studio', tab: 'dock' };
  }
}

export const useAppStore = create<AppState>()((set) => ({
  ...initialRoute(),
  gatewayToken: '',
  events: [],
  setGatewayToken(token) {
    set({ gatewayToken: token });
  },
  navigate(route) {
    set({ area: route.area, tab: route.tab });
    try {
      const g = domGlobal();
      if (g.location) g.history?.replaceState(null, '', shellUrl(route));
    } catch { /* non-DOM/test env */ }
  },
  syncFromLocation() {
    set({ ...initialRoute() });
  },
  pushEvent(ev) {
    set(state => ({ events: [...state.events.slice(-(EVENT_TAIL - 1)), ev] }));
  },
}));

let streamAttached = false;

/** Connect the single `/v1/events` SSE stream into the store (idempotent).
 * Dock notices keep subscribing to the same underlying store directly. */
export function attachUnifiedStream(opts: { url?: string } = {}): void {
  if (streamAttached) return;
  streamAttached = true;
  const store = ensureUnifiedStream(opts.url ? { url: opts.url } : undefined);
  store.subscribe(ev => { useAppStore.getState().pushEvent(ev); });
}
