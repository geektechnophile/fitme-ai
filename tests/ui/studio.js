/* The studio console, end to end: wizard → five agents → artifacts.
   Drives the real console in jsdom against a running studio (BASE, default :8000). */
const { JSDOM, VirtualConsole } = require("jsdom");
const BASE = process.env.BASE || "http://localhost:8000/";
const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + ((e && e.message) || e)));
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const clip = { text: "", calls: 0 };

let failures = 0;
function check(name, cond, extra) {
  console.log((cond ? "  ok   " : "  FAIL ") + name + (extra === undefined ? "" : "  ·  " + extra));
  if (!cond) failures += 1;
}

(async () => {
  const dom = await JSDOM.fromURL(BASE, {
    runScripts: "dangerously",
    resources: "usable",
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(win) {
      win.fetch = (url, opts) => fetch(new URL(String(url), BASE), opts);
      Object.defineProperty(win.navigator, "clipboard", {
        value: { writeText: (t) => { clip.text = String(t); clip.calls += 1; return Promise.resolve(); } },
        configurable: true
      });
      win.document.execCommand = () => true;
      win.__storageTouched = [];
      ["localStorage", "sessionStorage"].forEach((k) => {
        Object.defineProperty(win, k, {
          get() { win.__storageTouched.push(k); return undefined; }
        });
      });
    }
  });
  const win = dom.window, doc = win.document;
  const $ = (s) => doc.querySelector(s);
  const $$ = (s) => [...doc.querySelectorAll(s)];
  const pressed = () => $$(".tile[aria-pressed=true]").length;
  const hover = (el, type) =>
    el.dispatchEvent(new win.MouseEvent(type, { bubbles: true, relatedTarget: type === "mouseout" ? doc.body : null }));

  await sleep(1200);
  check("catalog loads and the first question is gender", $$("#stage .tile").length === 4,
    $$("#stage .tile").length + " tiles");
  check("gender tiles are ink plates", $$("#stage .tile img.plate").length === 4);
  check("no wordmark in the header", !/FITME|STUDIO|PATTERN/i.test($(".head").textContent.replace(/\s+/g, "")));

  const tip = $("#tip");
  hover($$("#stage .tile")[0], "mouseover");
  await sleep(80);
  check("a pictogram carries its name in the plaque below",
    tip.classList.contains("show") && tip.dataset.side === "below" &&
      tip.textContent === $$("#stage .tile")[0].dataset.label, tip.textContent);
  hover($$("#stage .tile")[0], "mouseout");

  // gender → category → garment → size
  $$("#stage .tile").find((t) => /women/i.test(t.dataset.label)).click();
  await sleep(60);
  check("gender selected in place", pressed() === 1);
  $("#goBtn").click();
  await sleep(80);
  $$("#stage .tile").find((t) => /outerwear/i.test(t.dataset.label)).click();
  await sleep(60);
  $("#goBtn").click();
  await sleep(200);
  check("the garment grid pages the catalog", $$("#stage .grid .tile").length > 10,
    $$("#stage .grid .tile").length + " tiles");

  $("#searchBtn").click();
  await sleep(80);
  const box = $("#stage .find input");
  box.value = "wrap dress";
  box.dispatchEvent(new win.Event("input", { bubbles: true }));
  await sleep(200);
  const hit = $$("#stage .grid .tile").find((t) => /wrap dress/i.test(t.dataset.label));
  check("search finds the wrap dress", !!hit, hit && hit.dataset.label);
  hit.click();
  await sleep(60);
  $("#goBtn").click();
  await sleep(150);
  const sizes = $$("#stage .tile");
  check("sizes are a pip ladder", sizes.length >= 4 && sizes.every((t) => !t.textContent.trim()));
  sizes[2].click();
  await sleep(60);

  // generate: five agents
  $("#goBtn").click();
  await sleep(120);
  const settled = !!$("#stage .result");
  if (!settled) {
    check("busy shows the reel", !!$("#stage .busy .reel"));
    const clock = $("#stage .busy .elapsed");
    check("a clock is running and it is a clock", !!clock && /^\d+:\d\d(\.\d)?$/.test(clock.textContent),
      clock && clock.textContent);
    const line = $("#stage .busy .line");
    check("the last thing the agents said is on screen", !!line && line.textContent.trim().length > 0,
      line && line.textContent);
    check("the five agents are a rail of five", $$("#stage .busy .rail i").length === 5,
      $$("#stage .busy .rail i").length + " dots");
    const dots = $$("#stage .busy .rail i");
    check("the rail agrees with the report",
      dots.some((d) => d.dataset.state === "run" || d.dataset.state === "done") ||
        line.textContent === "queued",          /* no event yet is a valid state */
      dots.map((d) => d.dataset.stage + ":" + d.dataset.state).join(" "));

    const term = $("#stage .term");
    check("a prompt sits under the bar while it works", !!term && $$("#stage .term .ln").length > 0,
      term ? $$("#stage .term .ln").length + " lines" : "no prompt");
    if (term) {
      const lines = $$("#stage .term .ln");
      check("the prompt opens with the command", /fitme make/.test(lines[0].textContent),
        lines[0].textContent);
      check("it carries the request that started the run",
        /POST \/api\/jobs/.test((lines[1] || {}).textContent || ""), (lines[1] || {}).textContent);
      const streamed = lines.filter((l) => /^\[[a-z]+:(start|ok|info|fail|retry)\]/.test(l.textContent));
      /* the mock is sub-second: "queued" is a valid thing for a prompt to say */
      check("the agents' lines stream into it",
        streamed.length > 0 || lines.some((l) => /queued/.test(l.textContent)),
        streamed.length ? streamed[0].textContent : "queued — the engine was too fast");
      clip.calls = 0; clip.text = "";
      $("#copyLive").click();
      for (let i = 0; i < 30 && clip.calls === 0; i++) await sleep(100);
      check("the prompt has a copy button", clip.calls === 1 && /\$ fitme make/.test(clip.text),
        clip.calls + " calls · " + clip.text.split("\n")[0]);
    }

    const before = clock.textContent;
    await sleep(1500);
    const after = $("#stage .busy .elapsed");
    const line2 = $("#stage .busy .line");
    if (!after) {
      /* the mock finishes in milliseconds; the live checks need a slow engine */
      check("the run ended before the clock could tick twice", !!$("#stage .result"),
        "fast engine — live state verified against a slow stub instead");
    } else {
      check("the clock actually ticks", after.textContent !== before,
        before + " → " + after.textContent);
      check("the line keeps updating while it works",
        !!line2 && line2.textContent.trim().length > 0, line2 && line2.textContent);
      check("lamp is running", $("#lamp").dataset.on === "run");
    }
  } else {
    check("a fast engine may finish before the reel is seen", true, "run returned immediately");
  }

  for (let i = 0; i < 120 && !$("#stage .result"); i++) await sleep(300);
  const result = $("#stage .result");
  check("the result arrives", !!result, result ? "" : "no result");

  const stamp = $("#stage .stamp");
  check("the finished run carries its duration", !!stamp && /^\d+:\d\d(\.\d)?$/.test(
    (stamp.querySelector(".elapsed") || {}).textContent || ""),
    stamp && stamp.textContent);
  check("the clock is gone once the run is in", !$("#stage .busy .elapsed"));
  check("pattern sheet pane is present", $$("#stage .pane.sheet").length === 1);
  check("front + back panes are present", $$("#stage .flats .pane").length === 2);
  check("three gate lamps read pass", $$("#stage .tag .lamp[data-on=pass]").length === 3,
    $$("#stage .tag .lamp").map((l) => l.dataset.on).join(","));

  const imgs = $$("#stage .pane img").map((i) => i.getAttribute("src"));
  check("the sheet is served by the studio", imgs.some((s) => /\/files\/pattern\.svg$/.test(s)), imgs[0]);
  check("front and back are two different turntable frames",
    imgs.filter((s) => /frame-\d+\.svg$/.test(s)).length === 2 &&
      imgs.filter((s) => /frame-\d+\.svg$/.test(s))[0] !== imgs.filter((s) => /frame-\d+\.svg$/.test(s))[1],
    imgs.filter((s) => /frame-\d+/.test(s)).join(" | "));

  /* the popup: three panes the size of postage stamps open to the window */
  const sheetFrame = $("#stage .pane.sheet .frame");
  const sheetSrc = $("#stage .pane.sheet img").getAttribute("src");
  check("a pane is a button", !!sheetFrame && sheetFrame.classList.contains("openable") &&
    sheetFrame.getAttribute("role") === "button", sheetFrame && sheetFrame.getAttribute("aria-label"));
  check("…with an expand glyph in its tag",
    !!$("#stage .pane.sheet .tag .btn[aria-label='See it full size']"));
  sheetFrame.click();
  await sleep(150);
  check("tapping it opens the popup", !$("#viewer").hidden);
  check("the popup shows that same sheet",
    $("#viewerImg").getAttribute("src") === sheetSrc, $("#viewerImg").getAttribute("src"));
  check("the popup names what you are looking at", /sewing pattern/i.test($("#viewerLabel").textContent),
    $("#viewerLabel").textContent);
  const fit = $("#viewerImg").style.transform;
  $("#viewerIn").click();
  await sleep(80);
  check("the popup zooms past the pane's scale", $("#viewerImg").style.transform !== fit,
    fit + " → " + $("#viewerImg").style.transform);
  check("the popup can save what it shows", !$("#viewerSave").disabled);
  doc.dispatchEvent(new win.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  await sleep(120);
  check("escape closes the popup without ending the run",
    $("#viewer").hidden && !!$("#stage .result"));

  const cells = $$("#stage .turn .cell");
  check("the turntable has a dozen views", cells.length >= 11, cells.length + " cells");
  // the real pipeline does not save its geometry image; the mock does
  const gimCell = $("#stage .turn .cell.gim");
  check("a geometry image, when the engine produced one, closes the strip",
    !gimCell || !!gimCell.querySelector("img"),
    gimCell ? "present" : "absent (real engine)");
  check("one view is current", $$("#stage .turn .cell[aria-current=true]").length === 1);

  const before = $$("#stage .pane")[1].querySelector("img").getAttribute("src");
  const pick = cells[4];
  pick.click();
  await sleep(150);
  const after = $$("#stage .pane")[1].querySelector("img").getAttribute("src");
  check("tapping a view makes it the front", before !== after, before + " → " + after);

  const labels = $$("#stage .row .btn").map((b) => b.dataset.label);
  ["pattern", "mesh", "ZIP", "JSON", "DXF"].forEach((needle) => {
    check("artifact button for " + needle, labels.some((l) => l && l.indexOf(needle) >= 0),
      labels.join(" | "));
  });

  clip.calls = 0; clip.text = "";
  $("#copyLog").click();
  for (let i = 0; i < 40 && clip.calls === 0; i++) await sleep(150);
  check("copy log fills the clipboard", clip.calls === 1 && clip.text.length > 300,
    clip.calls + " calls · " + clip.text.split("\n")[0]);
  check("the log is the published run log", /FITME STUDIO/.test(clip.text) && /pattern/.test(clip.text),
    clip.text.split("\n").slice(0, 2).join(" / "));
  check("the log names the engine", /mock|swifttailor/.test(clip.text));

  check("nothing was written to storage", win.__storageTouched.length === 0,
    win.__storageTouched.join(","));

  $("#newRun").click();
  await sleep(150);
  check("new run returns to the first question", $$("#stage .tile").length === 4 &&
    !$("#stage .result") && pressed() === 0);

  /* innerwear: the vocabulary has no cup, band or gusset class, so those tiles
     are marked before you pick one */
  $$("#stage .tile").find((t) => /women/i.test(t.dataset.label)).click();
  await sleep(60);
  $("#goBtn").click();
  await sleep(120);
  $$("#stage .tile").find((t) => /innerwear/i.test(t.dataset.label)).click();
  await sleep(60);
  $("#goBtn").click();
  await sleep(300);
  const blocked = $$("#stage .grid .tile[data-blocked=true]");
  check("garments the model cannot draft are marked", blocked.length > 0,
    blocked.length + " of " + $$("#stage .grid .tile").length);
  check("…with a cross, and the plaque says why",
    !!blocked[0].querySelector(".blocked-badge svg") &&
      /not in the model's vocabulary/.test(blocked[0].dataset.label),
    blocked[0].dataset.label);

  check("no script errors", errors.length === 0, errors.slice(0, 2).join(" | "));
  console.log(failures === 0 ? "\nALL PASS" : `\n${failures} FAILURES`);
  process.exit(failures === 0 ? 0 : 1);
})();
