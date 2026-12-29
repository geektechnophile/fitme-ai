/** Rasterises the vector art (technical drawings, the sheet, the studio's production sheet). */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import GarmentSketch from "../src/components/art/GarmentSketch.jsx";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import { FIGURES, LAYERS, garmentsFor } from "../src/data/catalog.js";
import { runStudio } from "../src/agents/orchestra.js";
import { OFFERED_ENGINES } from "../src/engines/index.js";

const out = [];
const kinds = ["tee", "shirt", "robe", "dress", "vest", "trousers", "skirt", "jumpsuit", "shorts", "hoodie", "coat", "cape"];
kinds.forEach((kind) => {
  ["front", "back"].forEach((side) => {
    out.push({ name: `garment-${kind}-${side}`, markup: renderToStaticMarkup(<GarmentSketch kind={kind} side={side} animate={false} />) });
  });
});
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

productionSheets().then(() => {
  console.log(JSON.stringify(out.map((o) => ({ name: o.name, svg: o.markup }))));
});
