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
    // Nothing on the page is 650 kB any more: the traced garment sprite is no longer shipped
    // (the board draws the drafted panels instead, see src/lib/stitch.js). The limit is a
    // tripwire for a drawing that needs another look, not a target.
    chunkSizeWarningLimit: 700,
  },
  server: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true, proxy: plannerProxy },
  preview: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true, proxy: plannerProxy },
});
