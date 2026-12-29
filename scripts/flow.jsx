/**
 * Interaction test in jsdom: mounts the real App and clicks the whole flow
 * (body → layer → garment → source → studio → production sheet → copy), asserting what the
 * user actually sees, including the rule that no screen shows a word outside the sheet.
 */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import App from "../src/App.jsx";
import { createMockPlanner } from "../src/agents/llm.js";
import { garmentsFor } from "../src/data/catalog.js";

// The harness must never depend on ambient .env: it drives the deterministic planner even
// when a developer has VITE_PLANNER_URL set for the dev server.
const harnessPlanner = createMockPlanner({ reason: "harness" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const wait = async (fn, timeout = 8000) => {
  const started = Date.now();
  while (Date.now() - started < timeout) {
    const value = fn();
    if (value) return value;
    await act(async () => {
      await sleep(40);
    });
  }
  return null;
};

const results = [];
const t0 = Date.now();
const check = (label, ok, detail = "") => {
  const line = `${ok ? "PASS" : "FAIL"}  ${label}${ok ? "" : ` — ${detail}`}  [${Date.now() - t0}ms]`;
  results.push(line);
  console.log(line);
  if (!ok) process.exitCode = 1;
};

const click = async (el) => {
  if (el) await act(async () => el.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
};

/**
 * Visible words. SVG is stripped before reading: the drafting sheet carries the
 * measurements, which are data, and it is the only place a word may appear.
 */
const words = (root) => {
  const clone = root.cloneNode(true);
  clone.querySelectorAll('[role="dialog"], .drawer, .atmos, svg').forEach((node) => node.remove());
  return (clone.textContent || "").replace(/\s+/g, " ").trim();
};

const sheetText = (node) => (node?.textContent || "").replace(/\s+/g, " ");

export async function run() {
  // jsdom has no layout engine: give every element a board-sized box so the
  // measure-then-size grid has something to measure, the way a real browser would
  const box = { width: 1200, height: 640, top: 0, left: 0, right: 1200, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
  window.Element.prototype.getBoundingClientRect = () => box;

  const setNativeValue = (el, value) => {
    // React keeps its own value tracker on the node: bypass it the way a real drag would
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new window.Event("input", { bubbles: true }));
    el.dispatchEvent(new window.Event("change", { bubbles: true }));
  };

  const root = createRoot(document.getElementById("root"));
  await act(async () => root.render(<App planner={harnessPlanner} />));

  /* ------------------------------------------------------------------ step 1 */
  const figures = () => [...document.querySelectorAll(".figure-thumb")];
  check("ten body thumbnails", figures().length === 10, `${figures().length}`);
  check("every body is a sketch image", figures().every((b) => b.querySelector("img")));
  check(
    "body thumbnails are thumbnails, not posters",
    figures().every((b) => Number.isFinite(parseFloat(b.closest(".grid").style.getPropertyValue("--tile-w") || "0"))),
    "tiles are sized from the board"
  );
  check("step 1 is wordless", words(document.body) === "", words(document.body).slice(0, 60));
  check("no back control on step 1", !document.querySelector(".hud-back"));
  check("size bar is on screen", !!document.querySelector(".size-bar input[type=range]"));

  const bar = document.querySelector(".size-bar input[type=range]");
  await act(async () => setNativeValue(bar, "1.6"));
  const zoomed = document.querySelector(".atelier").style.getPropertyValue("--zoom");
  check("size bar drives the render scale", zoomed === "1.6", zoomed || "none");

  const tileW = () => parseFloat(document.querySelector(".grid").style.getPropertyValue("--tile-w"));
  const bigTiles = tileW();
  check("tiles are measured from the board", Number.isFinite(bigTiles) && bigTiles > 0, `${bigTiles}`);
  // the chooser is capped at 168 px a tile (`useFitTiles({ max })`), so 1.6× is 268.8 —
  // still a thumbnail drawer, scaled by the rule rather than inflated to fill the board
  check("the size bar really resizes the thumbnails", Math.abs(bigTiles - 240) < 2, `${bigTiles}`);
  await act(async () => setNativeValue(bar, "1"));
  const smallTiles = tileW();
  check("turning the rule down shrinks the tiles", smallTiles > 0 && smallTiles < bigTiles, `${smallTiles} vs ${bigTiles}`);

  /* ------------------------------------------------------------------ step 2 */
  // the woman, so every later check about a rack and a sheet has a fixed subject
  await click(figures().find((b) => b.dataset.kind === "woman") || figures()[0]);
  await wait(() => document.querySelector(".layer-thumb"));
  const layers = () => [...document.querySelectorAll(".layer-thumb")];
  check("step 2 offers innerwear and outerwear", layers().length === 2, `${layers().length}`);
  check(
    "both layers are named for screen readers",
    layers().map((b) => b.getAttribute("aria-label")).join("|") === "Choose the Innerwear Garment|Choose the Outerwear Garment",
    layers().map((b) => b.getAttribute("aria-label")).join("|")
  );
  check("both layer icons are sketch images", layers().every((b) => b.querySelector("img")));
  check("step 2 is wordless", words(document.body) === "", words(document.body).slice(0, 60));

  /* ------------------------------------------------------------------ step 3 · the drawer */
  await click(layers()[1]);
  const rack = await wait(() => (document.querySelectorAll(".garment-thumb").length === 25 ? [...document.querySelectorAll(".garment-thumb")] : null));
  check("step 3 shows twenty-five garments for a woman's outerwear", rack?.length === 25, `${rack?.length}`);
  check(
    "every garment is drawn from the one sprite",
    rack?.every((b) => b.querySelector("use")),
    rack?.filter((b) => !b.querySelector("use")).length + " without a glyph"
  );
  const glyphs = () => [...document.querySelectorAll(".garment-thumb use")].map((use) => use.getAttribute("href"));
  check(
    "no row of five repeats a glyph",
    [...Array(5)].every((_, row) => {
      const row5 = glyphs().slice(row * 5, row * 5 + 5);
      return row5.length === 5 && new Set(row5).size === 5;
    }),
    `${new Set(glyphs()).size} unique of ${glyphs().length}`
  );
  check(
    "the sprite is in the document, once",
    document.querySelectorAll(".garment-sprite svg").length === 1 &&
      (document.querySelector(".garment-sprite").innerHTML.match(/<symbol /g) || []).length === 100,
    `${document.querySelectorAll(".garment-sprite svg").length} sprite(s)`
  );
  check(
    "a glyph resolves inside the document, not to an external file",
    glyphs().every((href) => href?.startsWith("#") && document.querySelector(`symbol${href}`) !== null),
    glyphs().slice(0, 3).join(", ")
  );
  check(
    "the tiles name the garments in the catalogue, in file order",
    rack?.map((b) => b.getAttribute("data-garment")).join(",") === garmentsFor("woman", "outer").map((g) => g.slug).join(","),
    rack?.map((b) => b.getAttribute("data-garment")).slice(0, 3).join(",")
  );
  check(
    "each tile is a thumbnail, not a poster",
    Number.parseFloat(document.querySelector(".garment-grid").style.getPropertyValue("--tile-w") || "0") <= 150,
    document.querySelector(".garment-grid")?.style.getPropertyValue("--tile-w")
  );
  check("step 3 is wordless", words(document.body) === "", words(document.body).slice(0, 60));

  /* ------------------------------------------------------------------ step 4 */
  const pressed = rack[16];
  const pressedName = pressed.getAttribute("title");
  const pressedSlug = pressed.getAttribute("data-garment");
  await click(pressed);
  const sources = await wait(() => (document.querySelectorAll(".engine-thumb").length === 2 ? [...document.querySelectorAll(".engine-thumb")] : null));
  check("step 4 offers two drafting sources", sources?.length === 2, `${sources?.length}`);
  check(
    "the sources are FreeSewing and Seamly Lite",
    sources?.map((b) => b.getAttribute("data-engine")).join(",") === "freesewing,seamly",
    sources?.map((b) => b.getAttribute("data-engine")).join(",")
  );
  check(
    "the sources are named only for assistive tech",
    sources?.every((b) => /Draft with (FreeSewing|Seamly Lite)/.test(b.getAttribute("aria-label") || "")),
    sources?.map((b) => b.getAttribute("aria-label")).join(" | ")
  );
  check("step 4 is wordless", words(document.body) === "", words(document.body).slice(0, 60));

  /* ------------------------------------------------------------------ step 5 */
  await click(sources[0]);
  const chain = await wait(() => (document.querySelectorAll(".chain-node").length === 4 ? document.querySelector(".chain") : null));
  check("the studio shows the four agents", !!chain);
  const ready = await wait(() => document.querySelector(".output-tile.is-ready"), 12000);
  check("the studio releases an output icon", !!ready);
  check(
    "every station finished",
    [...document.querySelectorAll(".chain-node")].every((n) => n.classList.contains("is-done")),
    [...document.querySelectorAll(".chain-node")].map((n) => n.className).join(" | ")
  );
  const sheet = ready?.querySelector(".pattern-sheet");
  const mini = sheetText(sheet);
  check("the output icon is the drafted sheet", !!sheet && /CUT LINE/.test(mini) && /CUT TICKET/.test(mini), mini.slice(0, 60));
  check("the sheet prints the source that drafted it", /FS-CORE/.test(mini), mini.slice(0, 80));
  check("the sheet carries the validator's stamp", /RELEASED/.test(mini), mini.slice(-80));
  check("step 5 is wordless outside the sheet", words(document.body) === "", words(document.body).slice(0, 60));
  check("the studio offers the debug seal", !!document.querySelector(".copy-seal"));

  /* --------------------------------------------------------- the popup */
  await click(ready);
  const modal = await wait(() => document.querySelector('[role="dialog"]'));
  check("the output icon opens the production sheet", !!modal);
  const full = sheetText(modal?.querySelector(".pattern-sheet"));
  for (const needle of ["CUT LINE", "GRAIN", "NOTCH", "MEASUREMENTS", "CUT TICKET", "PATTERN SERVICE", "RELEASED", "SCALE 1:", "TOLERANCE"]) {
    check(`the production sheet prints "${needle}"`, full.includes(needle));
  }
  check("the title block names the garment", /[A-Z]{3,} .+/.test(full) && full.includes("GSM"), full.slice(0, 80));
  check(
    "the studio drafted the garment that was pressed",
    full.includes(pressedName.toUpperCase()),
    `${pressedSlug} → ${pressedName}: ${full.slice(0, 90)}`
  );
  check("the popup is wordless outside the sheet", !!modal && words(modal) === "", words(modal).slice(0, 40));
  await click(modal?.querySelector(".seal"));
  await wait(() => !document.querySelector('[role="dialog"]'));
  check("the popup closes again", !document.querySelector('[role="dialog"]'));

  /* ------------------------------------------------------- the seamly run */
  await click(document.querySelector(".hud-back"));
  await wait(() => document.querySelectorAll(".engine-thumb").length === 2);
  check("back returns to the sources", document.querySelectorAll(".engine-thumb").length === 2);
  await click(document.querySelectorAll(".engine-thumb")[1]);
  const seamlyReady = await wait(() => document.querySelector(".output-tile.is-ready .pattern-sheet"), 12000);
  const seamlyText = sheetText(seamlyReady);
  check("pressing Seamly Lite drafts through its own agent", /SEAMLY/.test(seamlyText), seamlyText.slice(0, 80));
  const saveSeal = await wait(() => document.querySelector(".save-seal"));
  check("the Seamly draft offers its files", !!saveSeal);

  let saved = [];
  const realClick = window.HTMLAnchorElement.prototype.click;
  window.HTMLAnchorElement.prototype.click = function record() {
    if (this.download) saved.push(this.download);
  };
  await click(saveSeal);
  await wait(() => saved.length >= 2, 4000);
  window.HTMLAnchorElement.prototype.click = realClick;
  check(
    "saving writes the .val and the .smis",
    saved.some((n) => n.endsWith(".val")) && saved.some((n) => n.endsWith(".smis")),
    saved.join(", ")
  );

  /* --------------------------------------------------------------- bundle */
  let copied = "";
  Object.defineProperty(window.navigator, "clipboard", {
    configurable: true,
    value: {
      writeText: async (text) => {
        copied = text;
      },
    },
  });
  await click(document.querySelector(".copy-seal:not(.save-seal)"));
  await wait(() => copied.length > 0);
  check("clipboard received a bundle", copied.length > 500, `${copied.length} chars`);
  for (const needle of [
    "LOOMSPIRE DEBUG BUNDLE",
    "UI LOG",
    "BACKEND LOG",
    "MERGED TIMELINE",
    "AGENT LOG",
    "POST /api/agent/plan",
    "figure         : woman",
    "layer          : outer (Outerwear Garment)",
    "garment        :",
    "drafting source:",
    "planner        :",
    "planner route  :",
    "engines built  :",
    "2D PATTERN LOG",
    "DRAFTS IN THIS SESSION",
    "--- VERDICT ---",
    "draft engine   :",
    "draft hashes   :",
  ]) {
    check(`bundle contains "${needle}"`, copied.includes(needle));
  }

  /* the exact question: was the sheet generated each time, and does the bundle say how? */
  check("the pattern log counts the drafts of this session", /--- DRAFTS IN THIS SESSION \([2-9]\) ---/.test(copied));
  check(
    "the pattern log prints one line per engine phase",
    /step 1\/\d+ · \w[^·]*· \d+ ms · /.test(copied),
    (copied.match(/pattern step 1\/[^\n]*/) || ["none"])[0]
  );
  check("the pattern log prints each piece with its size", /pattern piece · [A-Z] .+ cm²/.test(copied));
  check(
    "the pattern log fingerprints the geometry",
    /pattern geometry · \d+ panels · \d+ points · \d+ notches · \d+ cm² · hash [0-9a-f]{8}/.test(copied),
    (copied.match(/pattern geometry[^\n]*/) || ["none"])[0]
  );
  check(
    "both sources narrated their own draft",
    /pattern draft #\d+ requested · FS-CORE/.test(copied) && /pattern draft #\d+ requested · SEAMLY/.test(copied)
  );
  check(
    "the verdict block answers whether it is generated every time",
    /verdict        : (first draft|DYNAMIC|DETERMINISTIC REPEAT|CLAMPED|NON-DETERMINISTIC)/.test(copied),
    (copied.match(/verdict        : [^\n]*/) || ["none"])[0]
  );
  check("the bundle records the validator's verdict", /RELEASED/.test(copied) || /QC /.test(copied));
  if (typeof process !== "undefined" && process.env.SHOW_BUNDLE) console.log(copied);

  /* ---------------------------------------------------------- back, chrome */
  check("no header, footer or nav in the DOM", !document.querySelector("header, footer, nav"));
  check("back control present after step 1", !!document.querySelector(".hud-back"));
  await click(document.querySelector(".hud-back"));
  const backToSources = await wait(() => document.querySelectorAll(".engine-thumb").length === 2);
  check("back returns to the sources", !!backToSources);
  await click(document.querySelector(".hud-back"));
  const backToDrawer = await wait(() => document.querySelectorAll(".garment-thumb").length === 25);
  check("back returns to the garment drawer", !!backToDrawer);
  await click(document.querySelector(".hud-back"));
  const backToLayers = await wait(() => document.querySelectorAll(".layer-thumb").length === 2);
  check("back returns to the layer chooser", !!backToLayers);
  await click(document.querySelector(".hud-back"));
  const backToBodies = await wait(() => document.querySelectorAll(".figure-thumb").length === 10);
  check("back walks all the way to the bodies", !!backToBodies);
  check("no back control on step 1 again", !document.querySelector(".hud-back"));

  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length} checks passed, ${results.filter((r) => r.startsWith("FAIL")).length} failed`);
  setTimeout(() => process.exit(process.exitCode || 0), 50);
}
