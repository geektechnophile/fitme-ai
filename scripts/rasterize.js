#!/usr/bin/env node
/* SVG -> PNG for the vision channel of the Technical Designer Brain.
   Uses @resvg/resvg-js when it is installed; exits non-zero otherwise so the
   Python side can fall back to its own rasteriser. */
const fs = require("fs");
const path = require("path");

const [,, inp, out, width] = process.argv;
if (!inp || !out) {
  console.error("usage: rasterize.js <in.svg> <out.png> [width]");
  process.exit(2);
}

function loadResvg() {
  const roots = [
    process.env.FITME_RESVG,
    path.join(__dirname, "..", "node_modules", "@resvg", "resvg-js"),
    path.join(__dirname, "..", "..", "node_modules", "@resvg", "resvg-js"),
    "/tmp/preview/node_modules/@resvg/resvg-js",
  ].filter(Boolean);
  for (const r of roots) {
    try { return require(r); } catch (e) { /* keep looking */ }
  }
  return null;
}

const mod = loadResvg();
if (!mod || !mod.Resvg) {
  console.error("resvg-unavailable");
  process.exit(3);
}

const svg = fs.readFileSync(inp, "utf8");
const w = parseInt(width || "1400", 10);
try {
  const r = new mod.Resvg(svg, {
    fitTo: { mode: "width", value: w },
    font: { loadSystemFonts: true, defaultFontFamily: "Helvetica" },
    background: "white"
  });
  const png = r.render().asPng();
  fs.writeFileSync(out, png);
  console.log(JSON.stringify({ engine: "resvg", width: w, bytes: png.length }));
} catch (err) {
  console.error("render-failed: " + (err && err.message));
  process.exit(4);
}
