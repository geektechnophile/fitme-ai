import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The preview proxy forwards its own Host header, so the dev server has to accept it.
const plannerProxy = {
  // the app asks for /planner/plan (relative, same origin) in dev and in Docker;
  // here it is forwarded to `npm run planner` on the host
  "/planner": {
    target: process.env.PLANNER_URL || "http://127.0.0.1:8787",
    changeOrigin: true,
    rewrite: (path) => path.replace(/^\/planner/, ""),
  },
};

export default defineConfig({
  plugins: [react()],
  build: {
    // the sprite chunk is 650 kB of traced paths on purpose (222 kB gzipped); anything that
    // grows past that is a drawing that needs another look, so the limit sits just above it
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        // the garment sprite is 650 kB of traced paths and never changes with the app: give it
        // its own chunk so the page code stays small and the browser caches the drawings apart
        manualChunks(id) {
          if (id.includes("garment-sprite.svg")) return "garment-sprite";
          return undefined;
        },
      },
    },
  },
  server: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true, proxy: plannerProxy },
  preview: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true, proxy: plannerProxy },
});
