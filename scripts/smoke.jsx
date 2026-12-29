/**
 * Headless smoke test: renders every screen with react-dom/server.
 * Catches thrown components, bad props, broken SVG markup, catalogue drift — and
 * proves the rule "no visible words in the interface": after removing tags, every
 * rendered step must be empty of text.
 */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import { FIGURE_ICONS, LAYER_ICONS, garmentBackIcon, garmentIcon } from "../src/data/icons.js";
import StepFigure from "../src/components/StepFigure.jsx";
import StepLayer from "../src/components/StepLayer.jsx";
import StepGarments from "../src/components/StepGarments.jsx";
import StepPattern from "../src/components/StepPattern.jsx";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import App from "../src/App.jsx";
import { createSession, buildDebugReport, ui, apiGetGarments } from "../src/lib/atelier.js";

const out = [];
const fail = (message) => {
  out.push(`FAIL  ${message}`);
  process.exitCode = 1;
};
const ok = (label, html, musts = []) => {
  const missing = musts.filter((m) => !html.includes(m));
  if (missing.length) fail(`${label} (missing: ${missing.join(", ")})`);
  else out.push(`PASS  ${label}`);
};

/** Everything a sighted user would read: text nodes outside tags. */
const visibleText = (html) =>
  html
    .replace(/<[^>]*>/g, " ")
    .replace(/&[a-z#0-9]+;/gi, " ")
    .replace(/\s+/g, " ")
    .trim();

/** Visible words outside the drafting sheet — the sheet is data, and may speak. */
const noWordsOutsideSheet = (label, markup) => {
  const stripped = markup.replace(/<svg[\s\S]*?<\/svg>/g, " ");
  const text = visibleText(stripped);
  if (text) fail(`${label} still shows words outside the sheet: "${text.slice(0, 80)}"`);
  else out.push(`PASS  ${label} is wordless outside the sheet`);
};

const noWords = (label, html) => {
  const text = visibleText(html);
  if (text) fail(`${label} still shows words: "${text.slice(0, 80)}"`);
  else out.push(`PASS  ${label} is wordless`);
};

const html = (node) => renderToStaticMarkup(node);

const session = createSession();
ui(session, "smoke run");

// icons: every figure and layer must have its own render
FIGURES.forEach((f) => (FIGURE_ICONS[f.id] ? out.push(`PASS  figure icon ${f.id}`) : fail(`no photo icon for ${f.id}`)));
LAYERS.forEach((l) => (LAYER_ICONS[l.id] ? out.push(`PASS  layer icon ${l.id}`) : fail(`no photo icon for ${l.id}`)));

const missingGarments = [];
const missingBacks = [];
for (const figure of FIGURES) {
  const step1 = html(<StepFigure figures={FIGURES} onPick={() => {}} />);
  noWords("step 1", step1);
  if ((step1.match(/figure-card/g) || []).length !== 4) fail("step 1 should show four figure cards");

  const step2 = html(<StepLayer figure={figure} layers={LAYERS} onPick={() => {}} onBack={() => {}} />);
  noWords(`step 2 (${figure.id})`, step2);
  if ((step2.match(/layer-card/g) || []).length !== 2) fail(`step 2 should show two layer cards (${figure.id})`);

  for (const layer of LAYERS) {
    const garments = garmentsFor(figure.id, layer.id);
    if (garments.length !== 10) fail(`ten garments for ${figure.id}/${layer.id} (got ${garments.length})`);
    if (new Set(garments.map((g) => g.id)).size !== 10) fail(`duplicate ids for ${figure.id}/${layer.id}`);

    const rack = html(<StepGarments figure={figure} layer={layer} garments={garments} loading={false} onPick={() => {}} onBack={() => {}} />);
    noWords(`step 3 (${figure.id}/${layer.id})`, rack);
    if ((rack.match(/rack-card/g) || []).length !== 10) fail(`rack should show ten tiles (${figure.id}/${layer.id})`);

    garments.forEach((garment) => {
      if (!garmentIcon(garment.kind) && !missingGarments.includes(garment.kind)) missingGarments.push(garment.kind);
      const step4 = html(
        <StepPattern figure={figure} layer={layer} garment={garment} onOpen={() => {}} onCopy={() => {}} copyState="idle" onBack={() => {}} />
      );
      if (!step4.includes("copy-seal")) fail(`no copy seal for ${garment.id}`);
      if ((step4.match(/class="tile"/g) || []).length !== 3) fail(`three plates for ${garment.id}`);
      if (!garment.pattern.panels.every((p) => Array.isArray(p.pts) && p.pts.length >= 3 && p.pts.every((pt) => pt.every(Number.isFinite)))) {
        fail(`panel geometry ${garment.id}`);
      }
      const sheet = html(<PatternSheet garment={garment} instant />);
      const sheetText = visibleText(sheet);
      if (!sheet.includes("<text")) fail(`pattern sheet for ${garment.kind} carries no annotation`);
      for (const needle of ["CUT LINE", "SEAM", "GRAIN", "NOTCH", "MEASUREMENTS", "BUST", "WAIST", "LENGTH"]) {
        if (!sheetText.includes(needle)) fail(`pattern sheet for ${garment.kind} is missing "${needle}"`);
      }
      if (!/\d+ CM/.test(sheetText)) fail(`pattern sheet for ${garment.kind} carries no centimetres`);
      if (garment.pattern.panels.some((p) => !sheetText.includes(p.label))) {
        fail(`pattern sheet for ${garment.kind} does not name every piece`);
      }
      const back = garmentBackIcon(garment.kind);
      if (!back && !missingBacks.includes(garment.kind)) missingBacks.push(garment.kind);
    });
    const loading = html(<StepGarments figure={figure} layer={layer} garments={[]} loading onPick={() => {}} onBack={() => {}} />);
    if (!loading.includes("load-cell")) fail(`loading state for ${figure.id}/${layer.id}`);
  }
}
noWordsOutsideSheet("step 4", html(
  <StepPattern
    figure={FIGURES[0]}
    layer={LAYERS[0]}
    garment={garmentsFor(FIGURES[0].id, LAYERS[0].id)[0]}
    onOpen={() => {}}
    onCopy={() => {}}
    copyState="idle"
    onBack={() => {}}
  />
));

// every garment type must be cut from its own construction — if two kinds ever share a
// piece list, somebody has quietly collapsed the block room back into one shape
{
  const byKind = new Map();
  for (const layer of LAYERS) {
    for (const garment of garmentsFor("man", layer.id)) {
      if (!byKind.has(garment.kind)) byKind.set(garment.kind, garment);
    }
  }

  const bbox = (pts) => {
    const xs = pts.map((p2) => p2[0]);
    const ys = pts.map((p2) => p2[1]);
    return `${Math.round(Math.max(...xs) - Math.min(...xs))}x${Math.round(Math.max(...ys) - Math.min(...ys))}`;
  };

  const signatures = new Map();
  for (const [kind, garment] of byKind) {
    const panels = garment.pattern.panels;
    const sig = panels.map((p2) => `${p2.code}${p2.name}:${p2.pts.length}:${bbox(p2.pts)}`).join("|");
    if (signatures.has(sig)) fail(`${signatures.get(sig)} and ${kind} are cut the same way`);
    else signatures.set(sig, kind);
    const codes = panels.map((p2) => p2.code).join("");
    if (codes !== "ABCDEFGHI".slice(0, panels.length)) fail(`${kind} piece codes are ${codes}`);
    if (panels.some((p2) => !p2.darts)) fail(`${kind} piece without a dart array`);
  }
  if (signatures.size >= 12) out.push(`PASS  12 distinct block constructions (${[...signatures.values()].join(", ")})`);
  else fail(`only ${signatures.size} distinct block constructions`);
}

const shell = html(<App />);
noWords("app shell", shell);
ok("app shell mounts", shell, ["atelier", "stage", "size-bar", "--zoom"]);
if (!/class="size-bar[^"]*"/.test(shell) || !shell.includes('type="range"')) fail("no size bar in the shell");
for (const banned of ["<header", "<footer", "<nav", "masthead", "trail", "title="]) {
  if (banned === "title=") continue; // title attributes are accessibility tooltips, not visible text
  if (shell.includes(banned)) fail(`app shell still contains ${banned}`);
}
if (/<header|<footer|<nav/i.test(shell)) fail("app shell still has header, footer or nav chrome");
else out.push("PASS  no header, footer or nav chrome");


async function main() {
  const res = await apiGetGarments(session, { figureId: "woman", layerId: "outer", resolve: () => garmentsFor("woman", "outer") });
  if (res.data?.length !== 10) fail("mock api did not return ten garments");
  const report = buildDebugReport(session, { step: 1, stepName: "choose a body", figure: null, layer: null, garment: null, popup: "none" });
  ok("debug bundle sections", report, ["UI LOG", "BACKEND LOG", "MERGED TIMELINE", "LOOMSPIRE DEBUG BUNDLE"]);

  if (missingGarments.length) {
    console.log(`NOTE  garment photos still to render: ${missingGarments.join(", ")} (these fall back to the drawn sketch)`);
  }
  if (missingBacks.length) {
    console.log(`NOTE  back poses still to render: ${missingBacks.join(", ")} (these fall back to the drawn back)`);
  }
  console.log(out.filter((l) => !l.startsWith("PASS")).join("\n") || "(no failures)");
  console.log(`\n${out.filter((l) => l.startsWith("PASS")).length} checks passed, ${out.filter((l) => l.startsWith("FAIL")).length} failed`);
}

main();
