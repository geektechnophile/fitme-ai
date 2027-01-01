#!/usr/bin/env node
// Bundle-isolation guard (UI engineering standards): the lazy workspace /
// studio chunks must carry ZERO Three.js/R3F — only the Dock's Stage3D
// chunk may load WebGL. Fails the production build if a stray three import
// leaks into Workspace-*.js or StudioView-*.js. Run automatically as the
// last build step; also runnable standalone (`npm run check:chunks`).
import { existsSync, readdirSync, readFileSync } from 'node:fs';

const dir = 'dist/assets';
if (!existsSync(dir)) {
  console.error(`check-chunks: ${dir} missing — run vite build first`);
  process.exit(1);
}
// Markers that only exist inside three.js / R3F payloads. Minifiers can
// mangle symbol names, so a size ceiling backs this up: the real three
// payload is ~600 KB+ minified; these panels are single-digit KB.
const MARKERS = ['WebGLRenderer', 'THREE.', '@react-three', 'three/examples/jsm'];
const MAX_CHUNK_BYTES = 100_000;
let bad = false;
let checked = 0;
for (const file of readdirSync(dir)) {
  if (!/^(Workspace|StudioView)-.*\.js$/.test(file)) continue;
  checked++;
  const src = readFileSync(`${dir}/${file}`, 'utf8');
  const hit = MARKERS.find(m => src.includes(m));
  if (src.length > MAX_CHUNK_BYTES) {
    console.error(`check-chunks: ISOLATION VIOLATION — ${file} is ${src.length} bytes (> ${MAX_CHUNK_BYTES}); a WebGL payload leaked into a PLM chunk`);
    bad = true;
  }
  if (hit) {
    console.error(`check-chunks: ISOLATION VIOLATION — ${file} contains "${hit}" (Three.js must stay in the Stage3D chunk)`);
    bad = true;
  } else {
    console.log(`check-chunks: ok — ${file} is three-free (${src.length} bytes)`);
  }
}
if (checked === 0) {
  console.error('check-chunks: no Workspace/StudioView chunks found (build layout changed?)');
  process.exit(1);
}
process.exit(bad ? 1 : 0);
