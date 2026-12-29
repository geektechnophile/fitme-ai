/**
 * Interaction test in jsdom: mounts the real App and clicks through the whole flow
 * (figure → layer → garment → three popups → copy), asserting what the user sees,
 * including the rule that no screen shows a word.
 */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import App from "../src/App.jsx";
import { createMockPlanner } from "../src/agents/llm.js";

// The harness must never depend on ambient .env: it drives the deterministic planner even
// when a developer has VITE_PLANNER_URL set for the dev server.
const harnessPlanner = createMockPlanner({ reason: "harness" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const wait = async (fn, timeout = 4000) => {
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

export async function run() {
  // jsdom has no layout engine: give every element a board-sized box so the
  // measure-then-size grid has something to measure, the way a real browser would
  const box = { width: 1200, height: 640, top: 0, left: 0, right: 1200, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
  window.Element.prototype.getBoundingClientRect = () => box;

  const root = createRoot(document.getElementById("root"));
  await act(async () => root.render(<App planner={harnessPlanner} />));

  check("four figure cards", document.querySelectorAll(".figure-card").length === 4, `${document.querySelectorAll(".figure-card").length}`);
  check("figure icons are images", document.querySelectorAll(".figure-card img").length === 4);
  check("step 1 is wordless", words(document.body) === "", words(document.body).slice(0, 60));
  check("no back control on step 1", !document.querySelector(".hud-back"));
  check("size bar is on screen", !!document.querySelector(".size-bar input[type=range]"));
  const bar = document.querySelector(".size-bar input[type=range]");
  const setNativeValue = (el, value) => {
    // React keeps its own value tracker on the node: bypass it the way a real drag would
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new window.Event("input", { bubbles: true }));
    el.dispatchEvent(new window.Event("change", { bubbles: true }));
  };
  await act(async () => setNativeValue(bar, "1.6"));
  const zoomed = document.querySelector(".atelier").style.getPropertyValue("--zoom");
  check("size bar drives the render scale", zoomed === "1.6", zoomed || "none");

  const tileW = () => parseFloat(document.querySelector(".grid").style.getPropertyValue("--tile-w"));
  const bigTiles = tileW();
  check("tiles are measured from the board", Number.isFinite(bigTiles) && bigTiles > 0, `${bigTiles}`);
  // 1200px board, 4 columns, 8px gaps → 294px per tile at 100 %, so 1.6 → ~470px
  check("size bar resizes the tiles themselves", Math.abs(bigTiles - 470.4) < 2, `${bigTiles}`);
  await act(async () => setNativeValue(bar, "1"));
  const smallTiles = tileW();
  check("turning the rule down shrinks the tiles", smallTiles > 0 && smallTiles < bigTiles, `${smallTiles} vs ${bigTiles}`);

  await click(document.querySelectorAll(".figure-card")[1]);
  await wait(() => document.querySelector(".layer-card"));
  check("step 2 shows both layers", document.querySelectorAll(".layer-card").length === 2);
  check("layer icons are images", document.querySelectorAll(".layer-card img").length === 2);
  check("step 2 is wordless", words(document.body) === "", words(document.body).slice(0, 60));

  await click(document.querySelectorAll(".layer-card")[1]);
  const stepThree = await wait(() => document.querySelector(".shroud") || document.querySelector(".rack-card"), 2500);
  check("step 3 mounts after the exit animation", !!stepThree);
  await wait(() => document.querySelectorAll(".rack-card").length === 10);
  check("ten rack cards", document.querySelectorAll(".rack-card").length === 10, `${document.querySelectorAll(".rack-card").length}`);
  check("step 3 is wordless", words(document.body) === "", words(document.body).slice(0, 60));

  await click(document.querySelectorAll(".rack-card")[0]);
  await wait(() => document.querySelector(".draft-layout"));
  check("step 4 drafting sheet", !!document.querySelector(".sheet-card .pattern-sheet"));
  check("three plates", document.querySelectorAll(".tile").length === 3, `${document.querySelectorAll(".tile").length}`);
  check("copy seal present", !!document.querySelector(".copy-seal"));
  check("step 4 is wordless outside the sheet", words(document.body) === "", words(document.body).slice(0, 60));
  const sheetText = document.querySelector(".sheet-card .pattern-sheet").textContent.replace(/\s+/g, " ");
  check("the sheet carries measurements", /BUST/.test(sheetText) && /CM/.test(sheetText), sheetText.slice(0, 60));

  /* ------------------------------------------------ drafting-source picker */
  const rail = document.querySelector(".engine-rail");
  const tiles = rail ? [...rail.querySelectorAll(".engine-tile")] : [];
  check("engine rail offers three sources", tiles.length === 3, `${tiles.length}`);
  check(
    "rail is icon-only with accessible names",
    tiles.length === 3 &&
      tiles.every((b) => b.querySelector("img") && (b.getAttribute("aria-label") || "").length > 4) &&
      (rail.textContent || "").trim() === "",
    (rail?.textContent || "").slice(0, 40)
  );
  check(
    "the rail sits inside the drafting layout with named engines",
    !!rail &&
      rail.parentElement?.classList.contains("draft-layout") &&
      [...rail.querySelectorAll("[data-engine]")].map((b) => b.getAttribute("data-engine")).join(",") === "atelier,freesewing,seamly",
    [...(rail?.querySelectorAll("[data-engine]") || [])].map((b) => b.getAttribute("data-engine")).join(",")
  );
  const pressed = rail ? [...rail.querySelectorAll('[aria-pressed="true"]')] : [];
  check(
    "one source is pressed, the atelier by default",
    pressed.length === 1 && /atelier/i.test(pressed[0].getAttribute("aria-label") || ""),
    pressed[0]?.getAttribute("aria-label") || "none"
  );

  const sheetSvg = () => document.querySelector(".sheet-card .pattern-sheet");
  const sheetText2 = () => (sheetSvg()?.textContent || "").replace(/\s+/g, " ");
  const outline = () => [...(sheetSvg()?.querySelectorAll("path") || [])].map((p2) => p2.getAttribute("d")).join("|");
  await wait(() => /AGENT/.test(sheetText2()), 5000);
  check("the planner reports a pass count on the sheet", /AGENT \d+P · \d+\/\d+/.test(sheetText2()), sheetText2().slice(-40));
  check("the atelier source is printed on the sheet", /ATELIER/.test(sheetText2()), sheetText2().slice(-40));
  const atelierCut = outline();
  const atelierText = sheetText2();

  await click(tiles[1]);
  await wait(() => /FS-CORE/.test(sheetText2()), 6000);
  check("picking FreeSewing redrafts on the sheet", /FS-CORE/.test(sheetText2()), sheetText2().slice(-40));
  check("the FreeSewing cut is not the atelier's cut", outline() !== atelierCut);
  check("the fit numbers move with the planner", sheetText2() !== atelierText);
  check("FreeSewing is now the pressed source", document.querySelector(".engine-tile.is-active")?.getAttribute("aria-label")?.includes("FreeSewing"));

  await click(tiles[2]);
  await wait(() => /SEAMLY/.test(sheetText2()), 6000);
  check("picking Seamly redrafts from the .val read-back", /SEAMLY/.test(sheetText2()), sheetText2().slice(-40));
  check("the Seamly source offers its files", !!document.querySelector(".save-seal"));
  check("step 4 is still wordless with the rail", words(document.body) === "", words(document.body).slice(0, 60));

  let saved = [];
  const realClick = window.HTMLAnchorElement.prototype.click;
  window.HTMLAnchorElement.prototype.click = function record() {
    if (this.download) saved.push(this.download);
  };
  await click(document.querySelector(".save-seal"));
  await wait(() => saved.length >= 2, 3000);
  window.HTMLAnchorElement.prototype.click = realClick;
  check("saving writes the .val and the .smis", saved.some((n) => n.endsWith(".val")) && saved.some((n) => n.endsWith(".smis")), saved.join(", "));

  // back to the house cut for the rest of the run
  await click(tiles[0]);
  await wait(() => /ATELIER/.test(sheetText2()), 6000);
  check("switching back restores the atelier cut", outline() === atelierCut, "cut differs");

  let frontSrc = "";
  let backSrc = "";
  for (const [index, label] of [[0, "pattern"], [1, "front"], [2, "back"]]) {
    await click(document.querySelectorAll(".tile")[index]);
    const modal = await wait(() => document.querySelector('[role="dialog"]'));
    check(`popup ${label} opens`, !!modal);
    if (label === "pattern") {
      const text = modal?.querySelector(".pattern-sheet")?.textContent.replace(/\s+/g, " ") || "";
      check("pattern popup prints the spec", /BUST/.test(text) && /GRAIN/.test(text), text.slice(0, 60));
      check("pattern popup is wordless outside the sheet", !!modal && words(modal) === "");
    }
    if (label === "front") frontSrc = modal?.querySelector(".popup-figure img")?.getAttribute("src") || "";
    if (label === "back") backSrc = modal?.querySelector(".popup-figure img")?.getAttribute("src") || "";
    if (label !== "pattern") {
      const plot = modal?.querySelector(".popup-plot svg");
      check(`${label} plate draws a technical view`, !!plot && !!plot.getAttribute("aria-label")?.includes(label), plot?.getAttribute("aria-label") || "none");
    }
    await click(modal?.querySelector(".seal"));
    await wait(() => !document.querySelector('[role="dialog"]'));
  }
  check("front and back poses are different renders", !!frontSrc && !!backSrc && frontSrc !== backSrc, `${frontSrc} / ${backSrc}`);
  check("popups closed again", !document.querySelector('[role="dialog"]'));

  let copied = "";
  Object.defineProperty(window.navigator, "clipboard", {
    configurable: true,
    value: { writeText: async (text) => { copied = text; } },
  });

  await click(document.querySelector(".copy-seal"));
  await wait(() => copied.length > 0);
  check("clipboard received a bundle", copied.length > 500, `${copied.length} chars`);
  for (const needle of [
    "LOOMSPIRE DEBUG BUNDLE",
    "UI LOG",
    "BACKEND LOG",
    "MERGED TIMELINE",
    "GET /api/garments",
    "GET /api/patterns/",
    "figure         : woman",
    "layer          : outer",
    "AGENT LOG",
    "drafting source:",
    "planner        :",
    "planner route  :",
    "engines built  :",
    "POST /api/agent/plan",
    "audit ",
  ]) {
    check(`bundle contains "${needle}"`, copied.includes(needle));
  }
  if (typeof process !== "undefined" && process.env.SHOW_BUNDLE) console.log(copied);

  check("no header, footer or nav in the DOM", !document.querySelector("header, footer, nav"));
  check("back control appears after step 1", !!document.querySelector(".hud-back"));
  await click(document.querySelector(".hud-back"));
  await wait(() => document.querySelector(".rack-card"));
  check("back returns to the rack", !!document.querySelector(".rack-card"));

  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length} checks passed, ${results.filter((r) => r.startsWith("FAIL")).length} failed`);
  setTimeout(() => process.exit(process.exitCode || 0), 50);
}
