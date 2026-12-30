/**
 * Interaction test in jsdom: mounts the real App and drives the whole board
 * (avatar → wardrobe dropdown → generate → sheet → production popup → copy), asserting what
 * the user actually sees, including the rule that nothing but the dropdowns and the sheet
 * carries a word.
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

/** Visible words with the wardrobe's dropdowns taken out: they are the only words allowed. */
/* What a sighted user reads, minus the two places the interface is allowed to spell something
 * out: a dropdown lists garment names, and the rail names each body in two letters. Everything
 * else on the board is drawn, stamped or marked — never written. */
const wordsOutsideSelects = () => {
  const clone = document.body.cloneNode(true);
  clone.querySelectorAll("select").forEach((node) => node.remove());
  // The new main-page tab and its labelled studio are a separate, intentional text surface.
  // Keep asserting that the original drafting board itself remains wordless.
  clone.querySelectorAll(".workspace-tabs, .sewformer-workspace").forEach((node) => node.remove());
  clone.querySelectorAll(".avatar-code").forEach((node) => {
    node.textContent = "";
  });
  return words(clone);
};

export async function run() {
  // jsdom has no layout engine: give every element a board-sized box so the
  // measure-then-size grid has something to measure, the way a real browser would
  const box = { width: 1200, height: 640, top: 0, left: 0, right: 1200, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
  window.Element.prototype.getBoundingClientRect = () => box;

  const setNativeSelect = (el, value) => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new window.Event("change", { bubbles: true }));
  };

  const setNativeValue = (el, value) => {
    // React keeps its own value tracker on the node: bypass it the way a real drag would
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new window.Event("input", { bubbles: true }));
    el.dispatchEvent(new window.Event("change", { bubbles: true }));
  };

  const root = createRoot(document.getElementById("root"));
  await act(async () => root.render(<App planner={harnessPlanner} />));

  /* ------------------------------------------------------------- the board */
  const rail = () => [...document.querySelectorAll(".avatar")];
  check("ten avatars in the rail", rail().length === 10, `${rail().length}`);
  check(
    "every avatar is two letters, not a picture",
    rail().every((b) => /^[A-Z]{2}$/.test(b.textContent.trim()) && b.textContent.trim() === b.dataset.code && !b.querySelector("img")),
    rail().map((b) => b.textContent.trim()).join(" ")
  );
  check("the rail reads IB IG BO GI TB TG MA WO SM SW", rail().map((b) => b.textContent.trim()).join(" ") === "IB IG BO GI TB TG MA WO SM SW");
  check("no body is chosen at boot", rail().every((b) => b.getAttribute("aria-pressed") === "false"));
  check("the board starts empty", !!document.querySelector(".board .pane-empty"));
  check("size bar is on screen", !!document.querySelector(".size-bar input[type=range]"));
  check("the board is wordless apart from its dropdowns", wordsOutsideSelects() === "", wordsOutsideSelects().slice(0, 60));

  /* ------------------------------------------------ the labelled SewFormer tab */
  const sewformerTab = document.querySelector("#workspace-tab-sewformer");
  check("the main page has a fully labelled SewFormer tab", !!sewformerTab && sewformerTab.textContent === "SewFormer studio");
  await click(sewformerTab);
  check("the SewFormer tab opens its own workspace", !!document.querySelector(".sewformer-workspace") && !document.querySelector(".board"));
  check("the workspace names RGB input and 2D pattern recovery", /RGB input/.test(document.querySelector(".sewformer-workspace").textContent) && /2D sewing pattern/.test(document.querySelector(".sewformer-workspace").textContent));
  check("the workspace shows front and back previews", document.querySelectorAll(".sf-flats figure").length === 2 && !!document.querySelector(".sf-pattern-sheet .pattern-sheet"));
  check("the workspace separates direct outputs from external 3D applications", /Direct SewFormer outputs/.test(document.querySelector(".sewformer-workspace").textContent) && /Downstream \/ external applications/.test(document.querySelector(".sewformer-workspace").textContent));
  check("the local 3D and editing controls are explicitly approximations", document.querySelectorAll(".sf-controls fieldset").length === 3 && !!document.querySelector('[data-approximation="true"]') && /Local approximation/.test(document.querySelector(".sewformer-workspace").textContent));

  // Drive the actual file input and recovery button with a valid PNG and a fake upstream reply.
  // This checks the browser contract without requiring a model or a running external service.
  const originalFetch = globalThis.fetch;
  let reconstructionRequest = null;
  let debugRequest = null;
  let failReconstruction = false;
  const rectangle = () => ({
    vertices: [[0, 0], [10, 0], [10, 10], [0, 10]],
    edges: [{ endpoints: [0, 1] }, { endpoints: [1, 2] }, { endpoints: [2, 3] }, { endpoints: [3, 0] }],
  });
  const flowSpec = { pattern: { panels: { front: rectangle(), back: rectangle() }, stitches: [[{ panel: "front", edge: 1 }, { panel: "back", edge: 3 }]] } };
  try {
    globalThis.fetch = async (url, init) => {
      const target = String(url);
      if (target.startsWith("/planner/sewformer/debug?")) {
        debugRequest = { url: target, init };
        const requestId = new URL(target, "http://flow.test").searchParams.get("requestId");
        return new Response(JSON.stringify({
          requestId,
          found: true,
          entries: [{
            ts: "2026-01-01T00:00:00.000Z",
            level: "error",
            source: "cli",
            message: "fake CLI failure",
            stdout: "fake CLI stdout",
            stderr: "fake CLI stderr",
          }],
          adapter: { configured: true, available: true },
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      reconstructionRequest = { url: target, body: JSON.parse(init.body), headers: init.headers };
      if (failReconstruction) {
        return new Response(JSON.stringify({
          code: "sewformer_upstream",
          detail: "fake reconstruction failure",
          hint: "check upstream service logs",
          requestId: init.headers["X-Request-Id"],
        }), { status: 502, headers: { "Content-Type": "application/problem+json" } });
      }
      return new Response(JSON.stringify({ spec: flowSpec, model: "flow-sf", source: "sewformer-upstream" }), { status: 200, headers: { "Content-Type": "application/json" } });
    };
    const png = Uint8Array.from(window.atob("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="), (character) => character.charCodeAt(0));
    const fileInput = document.querySelector(".sf-file-label input[type=file]");
    Object.defineProperty(fileInput, "files", { configurable: true, value: [new window.File([png], "person.png", { type: "image/png" })] });
    await act(async () => fileInput.dispatchEvent(new window.Event("change", { bubbles: true })));
    const uploaded = await wait(() => document.querySelector(".sf-photo-slot img"));
    check("a chosen RGB photo gets a local preview before inference", !!uploaded);
    await click(document.querySelector(".sf-primary"));
    const recovered = await wait(() => document.querySelector('.sf-status[data-tone="success"]'));
    check("recovery renders the upstream pattern response", !!recovered && /2 panel/.test(recovered.textContent));
    const upstreamSheet = document.querySelector(".sf-pattern-sheet .recovered-pattern");
    check("the upstream preview does not invent measurements or textile properties", !!upstreamSheet && !/BUST|GSM|MEASUREMENTS/.test(upstreamSheet.textContent));
    check("the photo is sent to the same-origin SewFormer route", reconstructionRequest?.url === "/planner/sewformer/reconstruct" && reconstructionRequest.body.image.startsWith("data:image/png;base64,"));
    check("the reconstruction carries a correlation id", typeof reconstructionRequest.headers["X-Request-Id"] === "string" && reconstructionRequest.headers["X-Request-Id"].length >= 8);

    failReconstruction = true;
    await click(document.querySelector(".sf-primary"));
    const failed = await wait(() => document.querySelector('.sf-status[data-tone="error"]'));
    const debugButton = document.querySelector(".sf-debug-button");
    check("a failed recovery offers the Debug log action", !!failed && /Debug log/.test(failed.textContent) && !!debugButton && !debugButton.disabled);
    await click(debugButton);
    const debugOutput = await wait(() => document.querySelector(".sf-debug-output"));
    check("Debug log displays detailed stdout and stderr", !!debugOutput && /fake CLI stdout/.test(debugOutput.textContent) && /fake CLI stderr/.test(debugOutput.textContent));
    const debugId = debugRequest ? new URL(debugRequest.url, "http://flow.test").searchParams.get("requestId") : null;
    check("Debug log uses the failed request id and never the photo", !!debugRequest && debugId === reconstructionRequest.headers["X-Request-Id"] && !debugRequest.url.includes("base64") && !debugRequest.url.includes("person.png"));
  } finally {
    globalThis.fetch = originalFetch;
  }
  await click(document.querySelector("#workspace-tab-draft"));
  check("returning to the drafting tab preserves the board", !!document.querySelector(".board") && !document.querySelector(".sewformer-workspace"));

  const bar = document.querySelector(".size-bar input[type=range]");
  await act(async () => setNativeValue(bar, "1.6"));
  const zoomed = document.querySelector(".atelier").style.getPropertyValue("--zoom");
  check("size bar drives the render scale", zoomed === "1.6", zoomed || "none");
  await act(async () => setNativeValue(bar, "1"));

  const selects = () => [...document.querySelectorAll(".garment-select")];
  const namesIn = (select) => [...select.options].slice(1).map((o) => o.textContent);
  check("two dropdowns and no icons in the bar", selects().length === 2 && !document.querySelector(".bar-bottom img"));
  check("the wardrobe is empty until a body is picked", selects().every((s) => s.options.length === 1), `${selects().map((s) => s.options.length).join(",")}`);
  check("generate is inert at boot", document.querySelector(".generate").disabled);

  /* -------------------------------------------------------------- a body */
  const woman = rail().find((b) => b.dataset.kind === "woman");
  await act(async () => woman.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  check("the chosen body is marked", woman.getAttribute("aria-pressed") === "true");
  check("the wardrobe fills for that body", selects().every((s) => s.options.length === 26), `${selects().map((s) => s.options.length).join(",")}`);
  check(
    "the innerwear dropdown lists the catalogue verbatim, in file order",
    namesIn(selects()[0]).join("|") === garmentsFor("woman", "inner").map((g) => g.name).join("|"),
    namesIn(selects()[0]).slice(0, 2).join(" / ")
  );
  check(
    "the outerwear dropdown lists the catalogue verbatim, in file order",
    namesIn(selects()[1]).join("|") === garmentsFor("woman", "outer").map((g) => g.name).join("|"),
    namesIn(selects()[1]).slice(0, 2).join(" / ")
  );
  check("both layers are one press away — 50 garments for the body", namesIn(selects()[0]).length + namesIn(selects()[1]).length === 50);
  check("still no sheet before generate", !document.querySelector(".sheet-tile"));

  /* ----------------------------------------------------------- a garment */
  const pressOuter = garmentsFor("woman", "outer")[16];
  const pressedName = pressOuter.name;
  const pressedSlug = pressOuter.slug;
  await act(async () => setNativeSelect(selects()[1], pressOuter.id));
  check(
    "no garment is sewn before a pattern is drafted",
    document.querySelectorAll("[data-flat]").length === 0,
    `${document.querySelectorAll("[data-flat]").length} flats`
  );
  check("a garment arms generate", !document.querySelector(".generate").disabled);
  check("the pressed garment is still no sheet", !document.querySelector(".sheet-tile"));

  // one garment at a time: choosing an innerwear garment releases the outerwear one
  const innerPick = garmentsFor("woman", "inner")[4];
  await act(async () => setNativeSelect(selects()[0], innerPick.id));
  check("choosing innerwear releases the outerwear dropdown", selects()[1].value === "", selects()[1].value);
  check("choosing innerwear arms generate for it", selects()[0].value === innerPick.id);
  // and back to the outer garment, which is the subject of the rest of the run
  await act(async () => setNativeSelect(selects()[1], pressOuter.id));
  check("choosing outerwear releases the innerwear dropdown", selects()[0].value === "", selects()[0].value);

  /* ---------------------------------------------------------- generate */
  await act(async () => document.querySelector(".generate").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  check("the chain lights up while the agents work", document.querySelectorAll(".chain-node").length === 4);
  const sheet = await wait(() => document.querySelector(".sheet-tile.is-ready .pattern-sheet"), 12000);
  check("the board fills with the drafted sheet", !!sheet);
  const mini = sheetText(sheet);
  check("the sheet is the drafted pattern", /CUT LINE/.test(mini) && /CUT TICKET/.test(mini), mini.slice(0, 60));
  check("the sheet prints the source that drafted it", /FS-CORE/.test(mini), mini.slice(0, 80));
  check("the sheet carries the validator's stamp", /RELEASED/.test(mini), mini.slice(-80));
  check("every station finished", [...document.querySelectorAll(".chain-node")].every((n) => n.classList.contains("is-done")));
  const flats = () => document.querySelectorAll("[data-flat]");
  check("the board sews the garment's two views beside the sheet", flats().length === 2, `${flats().length} views`);
  const frontSvg = document.querySelector('[data-flat="front"] svg');
  const backSvg = document.querySelector('[data-flat="back"] svg');
  check("front and back are different views", !!frontSvg && !!backSvg && frontSvg.outerHTML !== backSvg.outerHTML);
  check(
    "both views are sewn from drafted panels",
    Number(frontSvg?.dataset.panels) > 1 && Number(backSvg?.dataset.panels) > 1,
    `${frontSvg?.dataset.panels} / ${backSvg?.dataset.panels}`
  );
  check(
    "the two views share one frame",
    frontSvg?.getAttribute("viewBox") === backSvg?.getAttribute("viewBox"),
    `${frontSvg?.getAttribute("viewBox")} vs ${backSvg?.getAttribute("viewBox")}`
  );
  check(
    "every piece on the board is a drafted outline",
    [...flats()].every((f) => f.querySelectorAll("svg .flat-piece").length > 0 && f.querySelectorAll("svg .flat-seam, svg .flat-fold").length > 0)
  );
  check("the board is wordless outside the sheet and the dropdowns", wordsOutsideSelects() === "", wordsOutsideSelects().slice(0, 60));
  check("the studio offers the debug seal", !!document.querySelector(".copy-seal"));

  /* ------------------------------------------------------------ the popup */
  await act(async () => document.querySelector(".sheet-tile").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  const modal = await wait(() => document.querySelector('[role="dialog"]'));
  check("the sheet opens the production sheet", !!modal);
  const full = sheetText(modal?.querySelector(".pattern-sheet"));
  for (const needle of ["CUT LINE", "GRAIN", "NOTCH", "MEASUREMENTS", "CUT TICKET", "PATTERN SERVICE", "RELEASED", "SCALE 1:", "TOLERANCE"]) {
    check(`the production sheet prints "${needle}"`, full.includes(needle));
  }
  check("the title block names the garment", full.includes(pressedName.toUpperCase()) || /[A-Z]{3,} .+/.test(full), full.slice(0, 80));
  check("the studio drafted the garment that was pressed", full.includes(pressedName.toUpperCase()), `${pressedSlug} → ${pressedName}`);
  check("the popup is wordless outside the sheet", !!modal && words(modal) === "", words(modal).slice(0, 40));
  await act(async () => modal.querySelector(".seal").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  await wait(() => !document.querySelector('[role="dialog"]'));
  check("the popup closes again", !document.querySelector('[role="dialog"]'));

  /* ------------------------------------------------------- the seamly run */
  const seamlySource = [...document.querySelectorAll(".source")].find((b) => b.dataset.engine === "seamly");
  await act(async () => seamlySource.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  check("the top bar arms the other source", seamlySource.getAttribute("aria-checked") === "true");
  await act(async () => document.querySelector(".generate").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  const seamlyReady = await wait(() => document.querySelector(".sheet-tile.is-ready .pattern-sheet"), 12000);
  const seamlyText = sheetText(seamlyReady);
  check("pressing generate with Seamly drafts through its own agent", /SEAMLY/.test(seamlyText), seamlyText.slice(0, 80));
  const saveSeal = await wait(() => document.querySelector(".save-seal"));
  check("the Seamly draft offers its files", !!saveSeal);

  let saved = [];
  const realClick = window.HTMLAnchorElement.prototype.click;
  window.HTMLAnchorElement.prototype.click = function record() {
    if (this.download) saved.push(this.download);
  };
  await act(async () => saveSeal.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  await wait(() => saved.length >= 2, 4000);
  window.HTMLAnchorElement.prototype.click = realClick;
  check(
    "saving writes the .val and the .smis",
    saved.some((n) => n.endsWith(".val")) && saved.some((n) => n.endsWith(".smis")),
    saved.join(", ")
  );

  /* --------------------------------------------------- the GarmentCode run */
  /* The third source is not a file hand-off and not a published design: it is GarmentCode's own
   * garment programs, ported. It has to arm, draft, print its own stamp, and sew two views. */
  const gcSource = [...document.querySelectorAll(".source")].find((b) => b.dataset.engine === "garmentcode");
  check("the top bar offers a third source", !!gcSource);
  await act(async () => gcSource.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  check("the third source arms", gcSource.getAttribute("aria-checked") === "true");
  await act(async () => document.querySelector(".generate").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  const gcReady = await wait(() => document.querySelector(".sheet-tile.is-ready .pattern-sheet"), 12000);
  const gcText = sheetText(gcReady);
  check("pressing generate with GarmentCode drafts through its own agent", /GC-JS/.test(gcText), gcText.slice(0, 90));
  check("the GarmentCode sheet names the programs that drafted it", /GARMENTCODE/i.test(gcText), gcText.slice(0, 140));
  check("the GarmentCode draft is released", !/NOT RELEASED/.test(gcText), gcText.slice(-90));
  const gcFlats = await wait(() => (document.querySelectorAll("[data-flat]").length === 2 ? document.querySelectorAll("[data-flat]") : null));
  check("the board sews both views of the GarmentCode cut", gcFlats.length === 2, `${gcFlats.length} views`);
  check("the GarmentCode draft offers no .val — it has no files", !document.querySelector(".save-seal"));

  /* ------------------------------------------------------ the SewFormer run */
  /* The fourth source is a pattern *spec*: a template, its parameters and a decoder. It has to arm,
   * draft, print its own stamp, and sew two views like the rest. */
  const sfSource = [...document.querySelectorAll(".source")].find((b) => b.dataset.engine === "sewformer");
  check("the top bar offers a fourth source", !!sfSource);
  await act(async () => sfSource.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  check("the fourth source arms", sfSource.getAttribute("aria-checked") === "true");
  await act(async () => document.querySelector(".generate").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  const sfReady = await wait(() => document.querySelector(".sheet-tile.is-ready .pattern-sheet"), 12000);
  const sfText = sheetText(sfReady);
  check("pressing generate with SewFormer drafts through its own agent", /SF-2D/.test(sfText), sfText.slice(0, 90));
  check("the SewFormer sheet names the template that drafted it", /TEMPLATE/i.test(sfText), sfText.slice(0, 160));
  check("the SewFormer draft is released", !/NOT RELEASED/.test(sfText), sfText.slice(-90));
  const sfFlatCount = document.querySelectorAll("[data-flat]").length;
  check("the board sews both views of the SewFormer cut", sfFlatCount === 2, `${sfFlatCount} views`);
  check("the SewFormer draft offers no .val — it has no files", !document.querySelector(".save-seal"));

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
  await act(async () => document.querySelector(".copy-seal:not(.save-seal)").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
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
    "all four sources narrated their own draft",
    /pattern draft #\d+ requested · FS-CORE/.test(copied) &&
      /pattern draft #\d+ requested · SEAMLY/.test(copied) &&
      /pattern draft #\d+ requested · GC-JS/.test(copied) &&
      /pattern draft #\d+ requested · SF-2D/.test(copied)
  );
  check(
    "the verdict block answers whether it is generated every time",
    /verdict        : (first draft|DYNAMIC|DETERMINISTIC REPEAT|CLAMPED|NON-DETERMINISTIC)/.test(copied),
    (copied.match(/verdict        : [^\n]*/) || ["none"])[0]
  );
  check("the bundle records the validator's verdict", /RELEASED/.test(copied) || /QC /.test(copied));
  if (typeof process !== "undefined" && process.env.SHOW_BUNDLE) console.log(copied);

  /* ---------------------------------------------------------------- chrome */
  {
    const bars = document.querySelectorAll("header, footer, aside");
    check("three framing elements only: rail, top bar, bottom bar", bars.length === 3, `${bars.length}`);
    check("no nav menu", !document.querySelector("nav"));
    // changing the body clears the sheet: a draft belongs to the garment it was made for
    const girl = rail().find((b) => b.dataset.kind === "girl");
    await act(async () => girl.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
    check("a new body clears the sheet", !document.querySelector(".sheet-tile"));
    check("a new body empties the wardrobe", selects().every((s) => s.value === ""));
    check("a new body fills the wardrobe again", selects().every((s) => s.options.length === 26));
    check("and generate goes inert again", document.querySelector(".generate").disabled);
  }

  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length} checks passed, ${results.filter((r) => r.startsWith("FAIL")).length} failed`);
  setTimeout(() => process.exit(process.exitCode || 0), 50);
}
