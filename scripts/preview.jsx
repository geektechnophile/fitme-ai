/** Rasterises the vector art (the sewn views, the sheet, the studio's production sheet). */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import { runStudio } from "../src/agents/orchestra.js";
import { OFFERED_ENGINES, draftWith } from "../src/engines/index.js";
import { stitchViews } from "../src/lib/stitch.js";

const out = [];
const kinds = ["tee", "shirt", "robe", "dress", "vest", "trousers", "skirt", "jumpsuit", "shorts", "hoodie", "coat", "cape"];

/* The sewn views, with their styling written into the markup: this rasteriser has no stylesheet,
 * so what the app gets from theme.css is spelled out here instead. */
const viewMarkup = (view, box) =>
  view
    ? `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}" width="360" height="360">` +
      `<rect x="-999" y="-999" width="9999" height="9999" fill="#f2e6cd"/>` +
      view.paths.map((p) => `<path d="${p.d}" fill="#1c1b17" fill-opacity="0.05" stroke="#1c1b17" stroke-width="1.1" stroke-linejoin="round"/>`).join("") +
      view.seams.map((d) => `<path d="${d}" fill="none" stroke="#a33427" stroke-opacity="0.65" stroke-width="0.9" stroke-dasharray="4 3"/>`).join("") +
      (view.folds || []).map((d) => `<path d="${d}" fill="none" stroke="#1c1b17" stroke-opacity="0.38" stroke-width="0.8"/>`).join("") +
      `<path d="${view.ticks.join("")}" fill="none" stroke="#1c1b17" stroke-opacity="0.4" stroke-width="0.8" stroke-linecap="round"/>` +
      `</svg>`
    : "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 1 1\"></svg>";

async function sewnViews() {
  for (const kind of kinds) {
    const garment =
      garmentsFor("woman", "outer").find((g) => g.kind === kind) ||
      garmentsFor("woman", "inner").find((g) => g.kind === kind);
    if (!garment) continue;
    for (const engineId of OFFERED_ENGINES) {
      const draft = await draftWith(engineId, garment);
      const views = stitchViews(draft.panels, { kind: garment.kind });
      for (const side of ["front", "back"]) {
        out.push({ name: `garment-${kind}-${engineId}-${side}`, markup: viewMarkup(views[side], views.viewBox) });
      }
    }
  }
}

const g = garmentsFor("woman", "outer")[0];
out.push({ name: "pattern-woman-outer-0", markup: renderToStaticMarkup(<PatternSheet garment={g} instant />) });

// the studio's production sheet: the same garment drafted by each agent, stamped by the validator
async function productionSheets() {
  for (const [i, engineId] of OFFERED_ENGINES.entries()) {
  const figure = FIGURES[i % FIGURES.length];
  const layer = LAYERS[1];
  const report = await runStudio({ figure, layer, engineId });
  out.push({
    name: `production-${engineId}`,
    markup: renderToStaticMarkup(
      <PatternSheet
        garment={report.garment}
        panels={report.panels}
        measurements={report.garment.measurements}
        source={report.engine.code}
        draftNote={report.meta?.stamp}
        agent={{
          passes: report.attempts,
          checks: `${report.audit.checks.filter((c) => c.pass).length}/${report.audit.checks.length}`,
        }}
        stamp={report.verdict.stamp}
        released={report.released}
        checks={report.verdict.checks}
        figure={figure}
        layer={layer}
        instant
        production
      />
    ),
  });
  }
}

sewnViews()
  .then(productionSheets)
  .then(() => {
    console.log(JSON.stringify(out.map((o) => ({ name: o.name, svg: o.markup }))));
  });
