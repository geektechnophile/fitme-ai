/** Rasterises the artwork with @resvg/resvg-js so it can be eyeballed without a browser. */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import FigureSketch from "../src/components/art/FigureSketch.jsx";
import GarmentSketch from "../src/components/art/GarmentSketch.jsx";
import LayerSketch from "../src/components/art/LayerSketch.jsx";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import { FIGURES, garmentsFor } from "../src/data/catalog.js";

const out = [];
for (const figure of FIGURES) {
  out.push({ name: `figure-${figure.id}`, markup: renderToStaticMarkup(<FigureSketch kind={figure.kind} accent={figure.accent} ink={figure.ink} instant />) });
  out.push({ name: `layer-inner-${figure.id}`, markup: renderToStaticMarkup(<LayerSketch layer="inner" accent={figure.accent} ink={figure.ink} />) });
}
const kinds = ["tee", "shirt", "robe", "dress", "vest", "trousers", "skirt", "jumpsuit", "shorts", "hoodie", "coat", "cape"];
kinds.forEach((kind) => {
  ["front", "back"].forEach((side) => {
    out.push({ name: `garment-${kind}-${side}`, markup: renderToStaticMarkup(<GarmentSketch kind={kind} side={side} animate={false} />) });
  });
});
const g = garmentsFor("woman", "outer")[0];
out.push({ name: "pattern-woman-outer-0", markup: renderToStaticMarkup(<PatternSheet garment={g} instant />) });

console.log(JSON.stringify(out.map((o) => ({ name: o.name, svg: o.markup }))));
