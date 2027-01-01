/// <reference types="vitest" />
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

// Single gateway (consolidation): the browser only ever talks to relative
// URLs on its own origin. In dev/preview Vite proxies everything to the
// one backend port (:8080) — /v1/* (incl. the /v1/ws/avatar WebSocket),
// /audio/*, /mcp, /page and the /upgrade bundle — so the same build works
// on localhost and behind a hosted preview domain, where a hard-coded
// ws://127.0.0.1 would reach the visitor's own machine. No more :8765/:8766.
const apiProxy = { target: 'http://127.0.0.1:8080' };
const avatarProxy = {
  '/v1/ws/avatar': { target: 'ws://127.0.0.1:8080', ws: true },
  '/v1': apiProxy,
  '/api': apiProxy,
  '/audio': apiProxy,
  '/mcp': apiProxy,
  '/page': apiProxy,
  '/upgrade': apiProxy,
};
export default defineConfig({
  plugins: [react()], base: './',
  server: { allowedHosts: true, proxy: avatarProxy },
  preview: { allowedHosts: true, proxy: avatarProxy },
  build: { target: 'es2022', chunkSizeWarningLimit: 1200 },
  // avatar-ui/upgrade/tests are node:test files with their own runner
  // (node --test), not vitest suites — keep vitest to the SPA's tests/.
  test: { exclude: ['**/node_modules/**', '**/dist/**', 'upgrade/**'] },
});
