import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Edna avatar: the browser only ever talks to relative URLs on its own
// origin and these proxies forward them to the local Python Edna server
// (avatar-ui/server/edna_avatar_server.py): "/avatar-ws" -> ws :8765,
// "/audio" -> generated reply audio on :8766. That keeps the same page
// working on localhost and behind a hosted preview domain, where a
// hard-coded ws://127.0.0.1 would reach the visitor's own machine.
const avatarProxy = {
  '/avatar-ws': { target: 'ws://127.0.0.1:8765', ws: true, rewrite: (p: string) => p.replace('/avatar-ws', '/avatar') },
  '/audio': { target: 'http://127.0.0.1:8766' },
  '/v1': { target: 'http://127.0.0.1:8080' },
  '/api': { target: 'http://127.0.0.1:8080' },
};
export default defineConfig({
  plugins: [react()], base: './',
  server: { allowedHosts: true, proxy: avatarProxy },
  preview: { allowedHosts: true, proxy: avatarProxy },
  build: { target: 'es2022', chunkSizeWarningLimit: 1200 },
});
