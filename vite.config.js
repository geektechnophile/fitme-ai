import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The preview proxy forwards its own Host header, so the dev server has to accept it.
export default defineConfig({
  plugins: [react()],
  server: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true },
  preview: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true },
});
