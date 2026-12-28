/* Rasterise one SVG to PNG with resvg (the repo already vendors @resvg).
   Used by scripts/icon_agent.py so the icon pipeline stays offline.

   node scripts/icon_raster.js <in.svg> <out.png> [pixels] [background]
   background: "white" (default) or "none"
*/
const fs = require("fs");
const path = require("path");

const { Resvg } = require("@resvg/resvg-js");

function main(argv) {
  const [input, output, sizeArg, bg] = argv;
  if (!input || !output) {
    console.error("usage: node scripts/icon_raster.js <in.svg> <out.png> [pixels] [white|none]");
    return 2;
  }
  const svg = fs.readFileSync(input, "utf8");
  const width = Number(sizeArg) || 512;
  const background = bg === "none" ? "rgba(0,0,0,0)" : "#ffffff";
  const renderer = new Resvg(svg, {
    fitTo: { mode: "width", value: width },
    background,
    font: { loadSystemFonts: false },
  });
  const png = renderer.render().asPng();
  fs.mkdirSync(path.dirname(output) || ".", { recursive: true });
  fs.writeFileSync(output, png);
  process.stdout.write(`${output} ${png.length}\n`);
  return 0;
}

process.exit(main(process.argv.slice(2)));
