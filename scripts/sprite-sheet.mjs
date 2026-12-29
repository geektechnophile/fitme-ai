/**
 * Renders the drawer's sprite into docs/garment-drawer.png — the QA contact sheet.
 *
 * The sprite is the artefact; this is how it actually draws. Four rows of twenty-five: adult
 * innerwear, adult outerwear, child innerwear, child outerwear — every one of the hundred symbols
 * the drawer references, at 112 px, on the atelier's paper.
 *
 *   node scripts/sprite-sheet.mjs
 */
import { Resvg } from "@resvg/resvg-js";
import fs from "node:fs";

const source = fs.readFileSync("src/assets/garment-sprite.svg", "utf8");
const ids = [...source.matchAll(/<symbol id="([^"]+)"/g)].map((m) => m[1]);
const rows = [
  ["adult", "inner"],
  ["adult", "outer"],
  ["child", "inner"],
  ["child", "outer"],
];
const tile = 112;
const gap = 8;
const cell = tile + gap;
const padLeft = 76;
const padTop = 26;
const cols = 20;
const width = padLeft + cols * cell + 12;
const height = padTop + rows.length * (cell + 16);

const symbols = source
  .replace(/^<svg[^>]*>\s*/, "")
  .replace(/<\/svg>\s*$/, "")
  .replace(/<\/?defs>/g, "");

let body = "";
rows.forEach(([cls, layer], r) => {
  body +=
    `<text x="10" y="${padTop + r * (cell + 16) + cell / 2}" font-family="monospace" ` +
    `font-size="11" fill="#261e18">${cls}\n${layer}</text>`;
  const picks = ids.filter((id) => id.startsWith(`g-${layer}-`) && id.endsWith(`-${cls}`));
  picks.forEach((id, c) => {
    const x = padLeft + c * cell;
    const y = padTop + r * (cell + 16);
    body += `<svg x="${x}" y="${y}" width="${tile}" height="${tile}" viewBox="0 0 384 384"><use href="#${id}"/></svg>`;
  });
});

const doc =
  `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">` +
  `<rect width="100%" height="100%" fill="#f4ece0"/><defs>${symbols}</defs>${body}</svg>`;

const png = new Resvg(doc, { fitTo: { mode: "width", value: width } }).render().asPng();
fs.writeFileSync("docs/garment-drawer.png", png);
console.log(`docs/garment-drawer.png · ${width}×${height} · ${ids.length} symbols · ${Math.round(png.length / 1024)} KB`);
