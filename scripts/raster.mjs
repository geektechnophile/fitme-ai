/**
 * Rasterises artwork SVGs (exported by scripts/preview.jsx) to PNG contact sheets,
 * so the drawing can be reviewed in this environment, where there is no browser.
 *   npx vite build --ssr scripts/preview.jsx --outDir .smoke/ssr && node .smoke/ssr/preview.js > .smoke/art.json && node scripts/raster.mjs
 */
import { Resvg } from "@resvg/resvg-js";
import fs from "node:fs";

const root = ".smoke";
const svgDir = `${root}/svg`;
fs.rmSync(svgDir, { recursive: true, force: true });
fs.mkdirSync(svgDir, { recursive: true });

const art = JSON.parse(fs.readFileSync(`${root}/art.json`, "utf8"));
for (const item of art) {
  const svg = item.svg.includes("xmlns") ? item.svg : item.svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1);
  fs.writeFileSync(`${svgDir}/${item.name}.svg`, svg);
  const png = new Resvg(svg, { fitTo: { mode: "width", value: 460 }, background: "#f2e6cd" }).render().asPng();
  fs.writeFileSync(`${svgDir}/${item.name}.png`, png);
}
console.log(`rasterised ${art.length} drawings into ${svgDir}`);
