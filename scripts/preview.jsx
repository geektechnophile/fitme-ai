/** Rasterises the remaining SVG art (the technical drawings and the pattern sheet). */
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import GarmentSketch from "../src/components/art/GarmentSketch.jsx";
import PatternSheet from "../src/components/art/PatternSheet.jsx";
import { garmentsFor } from "../src/data/catalog.js";

const out = [];
const kinds = ["tee", "shirt", "robe", "dress", "vest", "trousers", "skirt", "jumpsuit", "shorts", "hoodie", "coat", "cape"];
kinds.forEach((kind) => {
  ["front", "back"].forEach((side) => {
    out.push({ name: `garment-${kind}-${side}`, markup: renderToStaticMarkup(<GarmentSketch kind={kind} side={side} animate={false} />) });
  });
});
const g = garmentsFor("woman", "outer")[0];
out.push({ name: "pattern-woman-outer-0", markup: renderToStaticMarkup(<PatternSheet garment={g} instant />) });

console.log(JSON.stringify(out.map((o) => ({ name: o.name, svg: o.markup }))));
