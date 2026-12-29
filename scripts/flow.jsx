/**
 * Interaction test in jsdom: mounts the real App and clicks through the whole flow
 * (figure → layer → garment → three popups → copy), asserting what the user sees.
 */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
import App from "../src/App.jsx";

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
  console.log(line); // stream, so a hang still shows how far we got
  if (!ok) process.exitCode = 1;
};

export async function run() {
  const root = createRoot(document.getElementById("root"));
  await act(async () => root.render(<App />));

  check("step 1 heading", !!document.body.textContent.match(/Whose garment shall we cut/i));
  const figureButtons = document.querySelectorAll(".figure-card");
  check("four figure cards", figureButtons.length === 4, `got ${figureButtons.length}`);

  await act(async () => figureButtons[1].dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  await wait(() => document.querySelector(".layer-card"));
  check("step 2 shows both layers", document.querySelectorAll(".layer-card").length === 2);

  await act(async () => document.querySelectorAll(".layer-card")[1].dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  // The previous step animates out first (AnimatePresence mode="wait"), then the rack mounts.
  const stepThree = await wait(() => document.querySelector(".shroud") || document.querySelector(".rack-card"), 2500);
  check("step 3 mounts after the exit animation", !!stepThree);
  await wait(() => document.querySelectorAll(".rack-card").length === 10);
  check("ten rack cards", document.querySelectorAll(".rack-card").length === 10, `got ${document.querySelectorAll(".rack-card").length}`);

  const firstName = document.querySelector(".rack-name")?.textContent || "";
  await act(async () => document.querySelectorAll(".rack-card")[0].dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  await wait(() => document.querySelector(".draft-layout"));
  check("step 4 drafting sheet", !!document.querySelector(".sheet-card .pattern-sheet"));
  check("copied garment name is on screen", document.body.textContent.includes(firstName), firstName);
  check("three view tiles", document.querySelectorAll(".tile").length === 3, `got ${document.querySelectorAll(".tile").length}`);

  for (const [index, expected] of [[0, /pattern block/i], [1, /front view/i], [2, /back view/i]]) {
    await act(async () => document.querySelectorAll(".tile")[index].dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
    const modal = await wait(() => document.querySelector('[role="dialog"]'));
    check(`popup ${index} opens`, !!modal, "no dialog");
    if (modal) check(`popup ${index} title`, expected.test(modal.textContent || ""), modal.textContent?.slice(0, 60));
    const seal = modal?.querySelector(".seal");
    if (seal) await act(async () => seal.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
    await wait(() => !document.querySelector('[role="dialog"]'));
  }
  check("popups closed again", !document.querySelector('[role="dialog"]'));

  let copied = "";
  Object.defineProperty(window.navigator, "clipboard", {
    configurable: true,
    value: { writeText: async (text) => { copied = text; } },
  });

  const copyBtn = document.querySelector(".copy-block .copy-btn");
  check("copy button present", !!copyBtn);
  await act(async () => copyBtn.dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  await wait(() => copied.length > 0);
  check("clipboard received a bundle", copied.length > 500, `${copied.length} chars`);
  for (const needle of ["LOOMSPIRE DEBUG BUNDLE", "UI LOG", "BACKEND LOG", "MERGED TIMELINE", "GET /api/garments", "GET /api/patterns/", "figure         : woman", "layer          : outer"]) {
    check(`bundle contains "${needle}"`, copied.includes(needle));
  }

  if (typeof process !== "undefined" && process.env.SHOW_BUNDLE) console.log(copied);

  await act(async () => document.querySelector(".ledger-toggle").dispatchEvent(new window.MouseEvent("click", { bubbles: true })));
  const drawer = await wait(() => document.querySelector(".drawer"));
  check("ledger drawer opens", !!drawer);
  check("ledger lists events", (document.querySelectorAll(".log-line").length || 0) > 6, `${document.querySelectorAll(".log-line").length} lines`);

  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length} checks passed, ${results.filter((r) => r.startsWith("FAIL")).length} failed`);
  // The app keeps an interval and rAF loops alive; end the run deliberately.
  setTimeout(() => process.exit(process.exitCode || 0), 50);
}
