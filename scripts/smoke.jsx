/**
 * Headless smoke test: renders every screen to a string with react-dom/server.
 * Catches thrown components, bad props and broken SVG markup without a browser.
 *   node --experimental-... no: run via  npx vite build --ssr scripts/smoke.jsx --outDir .smoke && node .smoke/smoke.js
 */
import React from "react";
import { renderToString } from "react-dom/server";
import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import StepFigure from "../src/components/StepFigure.jsx";
import StepLayer from "../src/components/StepLayer.jsx";
import StepGarments from "../src/components/StepGarments.jsx";
import StepPattern from "../src/components/StepPattern.jsx";
import Ledger from "../src/components/Ledger.jsx";
import App from "../src/App.jsx";
import { createSession, buildDebugReport, ui, apiGetGarments } from "../src/lib/atelier.js";

const out = [];
const ok = (label, html, musts = []) => {
  const missing = musts.filter((m) => !html.includes(m));
  out.push(`${missing.length ? "FAIL" : "PASS"}  ${label}${missing.length ? ` (missing: ${missing.join(", ")})` : ""}`);
  if (missing.length) process.exitCode = 1;
};

const session = createSession();
ui(session, "smoke run");

// Step 1-2 for every figure, step 3-4 for every figure x layer x garment.
for (const figure of FIGURES) {
  ok(`step1 card ${figure.id}`, renderToString(<StepFigure figures={[figure]} onPick={() => {}} />), [figure.label]);
  ok(`step2 layers ${figure.id}`, renderToString(<StepLayer figure={figure} layers={LAYERS} onPick={() => {}} onBack={() => {}} />), ["Inner Layer", "Outer Layer"]);
  for (const layer of LAYERS) {
    const garments = garmentsFor(figure.id, layer.id);
    if (garments.length !== 10) {
      out.push(`FAIL  ten garments for ${figure.id}/${layer.id} (got ${garments.length})`);
      process.exitCode = 1;
    }
    const ids = new Set(garments.map((g) => g.id));
    if (ids.size !== 10) {
      out.push(`FAIL  duplicate ids for ${figure.id}/${layer.id}`);
      process.exitCode = 1;
    }
    garments.forEach((garment) => {
      const html = renderToString(
        <StepPattern figure={figure} layer={layer} garment={garment} onOpen={() => {}} onCopy={() => {}} copyState="idle" ledgerCount={12} onBack={() => {}} />
      );
      const pieces = garment.pattern.panels.reduce((n, p) => n + p.count, 0);
      ok(
        `step4 ${figure.id}/${layer.id}/${garment.kind}`,
        html,
        ["Copy debug log", garment.name.replace(/'/g, "&#x27;"), `${garment.pattern.panels.length}`]
      );
      if (!garment.pattern.panels.every((p) => Array.isArray(p.pts) && p.pts.length >= 3 && p.pts.every((pt) => pt.every(Number.isFinite)))) {
        out.push(`FAIL  panel geometry ${garment.id}`);
        process.exitCode = 1;
      }
      if (!Number.isFinite(pieces) || pieces < 2) {
        out.push(`FAIL  cut parts ${garment.id}`);
        process.exitCode = 1;
      }
    });
    const rack = renderToString(<StepGarments figure={figure} layer={layer} garments={garments} loading={false} onPick={() => {}} onBack={() => {}} />);
    ok(`step3 rack ${figure.id}/${layer.id}`, rack, ["Ten garments", garments[0].name.replace(/'/g, "&#x27;"), garments[9].name.replace(/'/g, "&#x27;")]);
    const loading = renderToString(<StepGarments figure={figure} layer={layer} garments={[]} loading onPick={() => {}} onBack={() => {}} />);
    ok(`step3 loading ${figure.id}/${layer.id}`, loading, ["/api/garments"]);
  }
}

ok("app shell", renderToString(<App />), ["Loomspire", "Whose garment"]);
ok("ledger drawer", renderToString(<Ledger open entries={session.entries} onClose={() => {}} onCopy={() => {}} copyState="idle" />), ["smoke run"]);

// The fake backend has to answer and log, and the bundle has to contain both halves.
async function main() {
const res = await apiGetGarments(session, { figureId: "woman", layerId: "outer", resolve: () => garmentsFor("woman", "outer") });
ok("mock api garments", String(res.data?.length), ["10"]);
const report = buildDebugReport(session, { step: 1, stepName: "choose a body", figure: null, layer: null, garment: null, popup: "none" });
ok("debug bundle sections", report, ["UI LOG", "BACKEND LOG", "MERGED TIMELINE", "GET /api/garments", "LOOMSPIRE DEBUG BUNDLE"]);

console.log(out.filter((l) => !l.startsWith("PASS")).join("\n") || "(no failures)");
console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} checks passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
}

main();
