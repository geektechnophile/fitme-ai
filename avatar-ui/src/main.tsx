import { createRoot } from 'react-dom/client';
import '@fontsource-variable/jost';
import '@fontsource-variable/familjen-grotesk';
import '@fontsource/playfair-display/500.css';
import '@fontsource/playfair-display/600.css';
import '@fontsource/playfair-display/700.css';
import '@fontsource/playfair-display/800.css';
import '@fontsource/playfair-display/500-italic.css';
import '@fontsource/playfair-display/600-italic.css';
import './ui/styles.css';
import { loadConfig } from './backend';
import { createSession } from './platform/session';
import { AppShell } from './ui/AppShell';
import { attachUnifiedStream, useAppStore } from './core/store';
import { setGatewayToken } from './ui/workspaceApi';
import { installProcessLogCapture } from './core/processLogs';

installProcessLogCapture();

// Single UI module (consolidation): one shell over FitMe Core + FitMe
// Studio + the Edna Dock/Watch, one Zustand store, one gateway token and
// one /v1/events stream. Route comes from the URL (?view=&tab=); the
// legacy client/ surfaces redirect here server-side.
void loadConfig().then(c => {
  const s = createSession(c);
  document.title = c.assistantName;
  const gatewayToken = c.gatewayToken || '';
  if (gatewayToken) {
    useAppStore.getState().setGatewayToken(gatewayToken);
    setGatewayToken(gatewayToken);
  }
  if (c.unifiedStream) {
    attachUnifiedStream(gatewayToken
      ? { url: `/v1/events?token=${encodeURIComponent(gatewayToken)}` }
      : undefined);
  }
  createRoot(document.getElementById('root')!).render(<AppShell s={s} />);
});
if ('serviceWorker' in navigator && import.meta.env.PROD) addEventListener('load', () => { navigator.serviceWorker.register('sw.js', { updateViaCache: 'none' }).catch(() => {}); });
