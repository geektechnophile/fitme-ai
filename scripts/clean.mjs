/**
 * Removes the caches that can hide a change: Vite's dependency/transform cache, the last
 * production build, the harness output and the sprite tool's working renders.
 *
 * Nothing here is source. `npm run clean` then `npm run dev:clean` is the reliable way to
 * see the current tree in a browser that has been open across a few rounds of work.
 */
import fs from "node:fs";

const targets = ["node_modules/.vite", "dist", ".smoke", ".garment-key"];
for (const target of targets) {
  fs.rmSync(target, { recursive: true, force: true });
  console.log(fs.existsSync(target) ? `kept   ${target}` : `removed ${target}`);
}
