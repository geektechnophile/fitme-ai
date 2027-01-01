import { lazy, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/familjen-grotesk';
import './ui/styles.css';
import { loadConfig } from './backend';
import { createSession } from './platform/session';
import { resolveView, isWorkspaceView } from './core/viewRouting';
import { Dock } from './ui/Dock';
import { Watch } from './ui/Watch';
// Phase 4: PLM workspace routes are lazy — the Library/Builder/Fitting/
// Pipeline screens never pay the Three.js cost of the 3D Dock route.
const Workspace = lazy(() => import('./ui/Workspace'));
const q = new URLSearchParams(location.search), view = resolveView(q, Math.min(innerWidth, innerHeight) <= 260);
void loadConfig().then(c => { const s = createSession(c); document.title = c.assistantName; createRoot(document.getElementById('root')!).render(
  view === 'watch' ? <Watch s={s} /> : isWorkspaceView(view)
    ? <Suspense fallback={null}><Workspace s={s} initial={view} /></Suspense>
    : <Dock s={s} />); });
if ('serviceWorker' in navigator && import.meta.env.PROD) addEventListener('load', () => { navigator.serviceWorker.register('sw.js', { updateViaCache: 'none' }).catch(() => {}); });
