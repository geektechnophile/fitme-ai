/* fitme-ai · retro console, icon only --------------------------------------
   gender → category → garment → size → GENERATE → sheet + front/back flats

   Nothing is stored — no localStorage, no sessionStorage, no cookies. The
   run lives in memory until you press "new", and then it is gone.
   Every visible control is a pictogram; names live in tooltips and aria
   labels only.
   ------------------------------------------------------------------------- */
(function () {
  "use strict";

  var I = window.FITME_ICONS;
  var PAGE = 24;

  var S = {
    catalog: null,
    loadError: null,
    step: 0,                 // 0 gender · 1 category · 2 garment · 3 size · 4 result
    audience: null,
    category: null,
    garment: null,
    size: null,
    page: 0,
    query: "",
    finding: false,
    busy: false,
    result: null,
    error: null,
    zoom: 1
  };

  var $ = function (id) { return document.getElementById(id); };
  var stage, lamp, pips, live, backBtn, goBtn, searchBtn, toastEl, toastTimer;

  /* ------------------------------------------------------------ pictograms */
  var AUDIENCE_ICON = { men: "man", women: "woman", boy: "boy", girl: "girl" };
  var CATEGORY_ICON = { outerwear: "coat", innerwear: "bra" };

  /* garment name → silhouette. First match wins, so specific comes first. */
  var GARMENT_RULES = [
    [/hanbok|kimono|yukata|furisode|haori|uchikake|uchigi|kosode|kappogi|robe|kaftan|caftan|sari|saree|dhoti|chiton|toga|po\b|chima|jeogori|baeja|dangui|wonsam|hwarot|gasa|durumagi|cheollik|jikryeong|dopo/, "robe"],
    [/trench|overcoat|greatcoat|parka|pea ?coat|duffle|raincoat|topcoat|\bcoat\b|anorak/, "coat"],
    [/blazer|tuxedo|suit|sport ?coat|jacket|bomber|windbreaker|gilet|\bvest\b|waistcoat|cardigan|bolero/, "blazer"],
    [/hoodie|sweatshirt|pullover|sweater|jumper|knitwear/, "hoodie"],
    [/t-?shirt|tee\b|\btees\b|polo|henley|rugby|sweats/, "tee"],
    [/shirt|blouse|chemise|tunic|kurta|kurti|sherwani|dashiki|guayabera/, "shirt"],
    [/gown|dress|frock|qipao|cheongsam|ao dai/, "dress"],
    [/skirt|kilt|petticoat|tutu|lehenga|tiered/, "skirt"],
    [/jeans|denim/, "jeans"],
    [/short/, "shorts"],
    [/trouser|pant|chino|cargo|slack|jogger|sweatpant|legging|tights|breeches/, "trousers"],
    [/jumpsuit|overall|dungaree|romper|playsuit|bodysuit|unitard/, "jumpsuit"],
    [/balconette|bralette|bandeau|bustier|corset|\bbra\b|\bbras\b/, "bra"],
    [/brief|bikini|boxer|trunk|thong|panty|panties|underwear|knicker|hipster/, "brief"],
    [/\bslip\b|camisole|teddy|chemisette/, "slip"],
    [/poncho|ruana|cape|cloak|shawl/, "poncho"],
    [/apron/, "apron"],
    [/sash|\bobi\b|belt|cummerbund/, "sash"],
    [/sock|stocking|hose|anklet/, "sock"],
    [/swim|bathing|one-?piece|maillot|board/, "swim"],
    [/hat|cap\b|beret|bonnet|headband|veil/, "hat"]
  ];

  function garmentIcon(name) {
    var n = String(name || "").toLowerCase();
    for (var i = 0; i < GARMENT_RULES.length; i++) {
      if (GARMENT_RULES[i][0].test(n)) { return GARMENT_RULES[i][1]; }
    }
    return "generic";
  }

  /* ----------------------------------------------------------- dom helpers */
  function node(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) { n.className = cls; }
    if (html != null) { n.innerHTML = html; }
    return n;
  }

  /* Every tile is a pictogram: an ink plate of the actual person or garment
     when we have one, the bit glyph otherwise. The plate is multiplied into
     the paper, so only the line work shows — no white card behind it. */
  function tile(icon, label, pressed, onPick, opts) {
    opts = opts || {};
    var b = node("button", "tile" + (opts.wide ? " wide" : ""));
    b.type = "button";
    b.dataset.label = label;
    b.setAttribute("aria-label", label);
    b.setAttribute("aria-pressed", pressed ? "true" : "false");
    if (opts.key) { b.dataset.key = opts.key; }

    var src = icon === null ? null : I.plate(icon);
    if (src) {
      var img = node("img", "plate");
      img.alt = "";
      img.draggable = false;
      img.src = src;
      img.addEventListener("error", function () {
        img.replaceWith(node("span", "fallback", I.svg(icon, 54, null)));
      });
      b.appendChild(img);
    } else if (icon === null) {
      b.innerHTML = I.pipsSvg(opts.pips || 1, opts.total || 6, 40, null);
    } else {
      b.innerHTML = I.svg(icon, 54, null);
    }

    b.addEventListener("click", onPick);
    return b;
  }

  function button(id, icon, label, onPress, cls) {
    var b = node("button", "btn " + (cls || ""));
    b.id = id; b.type = "button";
    b.dataset.label = label;
    b.setAttribute("aria-label", label);
    b.innerHTML = I.svg(icon, 24, null);
    if (onPress) { b.addEventListener("click", onPress); }
    return b;
  }

  function lampEl(state, title) {
    var s = node("span", "lamp mini");
    s.dataset.on = state;
    s.dataset.label = title;
    return s;
  }

  /* ---------------------------------------------------------------- chrome */
  function announce(text) {
    if (live) { live.textContent = text; }
  }

  function setLamp(state, title) {
    lamp.dataset.on = state;
    lamp.dataset.label = title;
    lamp.setAttribute("aria-label", title);
  }

  function toast(icon, kind) {
    toastEl.innerHTML = I.svg(icon, 20, null);
    toastEl.dataset.kind = kind || "ok";
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove("show"); }, 1400);
  }

  /* ------------------------------------------------------- the name plaque
     Hover or focus any pictogram and its name drops out underneath it, in a
     little letterpress plate. Below the icon by default; it flips above when
     the icon sits low on the screen. Nothing is printed until you ask. */
  var tipEl = null;

  function labelled(el) {
    while (el && el !== document.body) {
      if (el.dataset && el.dataset.label) { return el; }
      el = el.parentNode;
    }
    return null;
  }

  function showTip(el) {
    if (!tipEl || !el) { return; }
    var label = el.dataset.label;
    if (!label) { return; }
    tipEl.textContent = label;
    tipEl.classList.add("show");

    var r = el.getBoundingClientRect();
    var w = tipEl.offsetWidth || 120;
    var h = tipEl.offsetHeight || 26;
    var vw = window.innerWidth || 1024;
    var vh = window.innerHeight || 768;

    var left = r.left + r.width / 2 - w / 2;
    left = Math.max(8, Math.min(left, vw - w - 8));

    var top = r.bottom + 10;              /* the plate hangs below the icon */
    var side = "below";
    if (top + h > vh - 8) {               /* no room: sit above instead */
      top = r.top - h - 10;
      side = "above";
    }
    tipEl.dataset.side = side;
    tipEl.style.left = Math.round(left) + "px";
    tipEl.style.top = Math.round(top) + "px";
  }

  function hideTip() {
    if (tipEl) { tipEl.classList.remove("show"); }
  }

  function wireTips() {
    tipEl = $("tip");
    if (!tipEl) { return; }

    document.addEventListener("mouseover", function (ev) {
      var t = labelled(ev.target);
      if (t) { showTip(t); }
    });
    document.addEventListener("mouseout", function (ev) {
      var t = labelled(ev.target);
      if (!t) { return; }
      if (ev.relatedTarget && t.contains(ev.relatedTarget)) { return; }
      hideTip();
    });
    document.addEventListener("focusin", function (ev) {
      var t = labelled(ev.target);
      if (t) { showTip(t); }
    });
    document.addEventListener("focusout", hideTip);
    document.addEventListener("click", function (ev) {
      if (!labelled(ev.target)) { return; }
      hideTip();                          /* a tap means "I know what it is" */
    });
    window.addEventListener("scroll", hideTip, true);
    window.addEventListener("resize", hideTip);
  }

  function renderPips() {
    pips.innerHTML = "";
    for (var i = 0; i < 4; i++) {
      var b = node("b");
      if (S.step === 4 || i < S.step) { b.className = "on"; }
      if (i === S.step) { b.className = "now"; }
      pips.appendChild(b);
    }
  }

  function canGo() {
    if (S.busy) { return false; }
    if (S.step === 0) { return !!S.audience; }
    if (S.step === 1) { return !!S.category; }
    if (S.step === 2) { return !!S.garment; }
    if (S.step === 3) { return !!S.size; }
    return false;
  }

  function syncFoot() {
    backBtn.disabled = S.busy || S.step === 0;
    goBtn.disabled = !canGo();
    goBtn.dataset.label = S.step === 3 ? "Generate" : "Next";
    goBtn.setAttribute("aria-label", goBtn.dataset.label);
    goBtn.innerHTML = I.svg("play", 26, null);
    goBtn.classList.toggle("armed", S.step === 3 && !!S.size);
    searchBtn.hidden = S.step !== 2 || S.busy;
  }

  /* ----------------------------------------------------------------- steps */
  function audienceStep() {
    var wrap = node("div", "row");
    var auds = audsOf();
    auds.forEach(function (a) {
      var icon = AUDIENCE_ICON[a.id] || "generic";
      wrap.appendChild(tile(icon, a.label, S.audience === a.id, function () {
        S.audience = a.id;
        S.category = null; S.garment = null; S.size = null; S.page = 0;
        render();
      }, { key: "aud:" + a.id }));
    });
    stage.appendChild(wrap);
  }

  function categoryStep() {
    var wrap = node("div", "row");
    var aud = audience();
    (aud.categories || []).forEach(function (c) {
      var icon = CATEGORY_ICON[c.id] || "generic";
      wrap.appendChild(tile(icon, c.label, S.category === c.id, function () {
        S.category = c.id;
        S.garment = null; S.size = null; S.page = 0; S.query = "";
        render();
      }, { key: "cat:" + c.id }));
    });
    stage.appendChild(wrap);
  }

  function garmentStep() {
    var list = garments();
    var q = S.query.trim().toLowerCase();
    if (q) {
      list = list.filter(function (g) { return g.toLowerCase().indexOf(q) >= 0; });
    }
    if (S.finding) { stage.appendChild(findRow()); }

    var pages = Math.max(1, Math.ceil(list.length / PAGE));
    if (S.page >= pages) { S.page = 0; }
    var slice = list.slice(S.page * PAGE, S.page * PAGE + PAGE);

    var grid = node("div", "grid");
    slice.forEach(function (g) {
      grid.appendChild(tile(garmentIcon(g), g, S.garment === g, function () {
        S.garment = g;
        render();
      }, { key: "g:" + g }));
    });
    if (!slice.length) {
      grid.appendChild(node("div", "hint", I.svg("search", 28, null)));
    }

    var pager = node("div", "pager");
    var prev = button("pagePrev", "chevL", "Previous page", function () {
      S.page = (S.page - 1 + pages) % pages; render();
    }, "small ghost");
    prev.disabled = pages < 2;
    var meter = node("span", "");
    meter.innerHTML = I.pipsSvg(Math.min(S.page + 1, pages), Math.min(pages, 8), 22, null);
    var next = button("pageNext", "chevR", "Next page", function () {
      S.page = (S.page + 1) % pages; render();
    }, "small ghost");
    next.disabled = pages < 2;
    pager.appendChild(prev); pager.appendChild(meter); pager.appendChild(next);

    stage.appendChild(grid);
    stage.appendChild(pager);
  }

  function findRow() {
    var row = node("div", "find");
    var input = node("input");
    input.type = "search";
    input.value = S.query;
    input.autocomplete = "off";
    input.setAttribute("aria-label", "Search garments");
    input.addEventListener("input", function () {
      S.query = input.value; S.page = 0; render();
      var n = stage.querySelector(".find input");
      if (n) { n.focus(); n.setSelectionRange(n.value.length, n.value.length); }
    });
    var close = button("findClose", "close", "Close search", function () {
      S.finding = false; S.query = ""; render();
    }, "small ghost");
    row.appendChild(input);
    row.appendChild(close);
    return row;
  }

  function sizeStep() {
    var sizes = sizesOf();
    var wrap = node("div", "row");
    sizes.forEach(function (s, i) {
      wrap.appendChild(tile(null, "Size " + s, S.size === s, function () {
        S.size = s;
        render();
      }, { pips: i + 1, total: sizes.length, key: "s:" + s }));
    });
    stage.appendChild(wrap);
  }

  function busyStep() {
    var box = node("div", "busy");
    box.innerHTML = '<div class="reel">' + I.svg("spinner", 64, null) + "</div>" +
      '<div class="scan"><i></i></div>';
    stage.appendChild(box);
  }

  function resultStep() {
    var r = S.result;
    if (!r) { return; }

    if (S.error || (!r.sheet && !r.ok)) {
      var fail = node("div", "busy");
      fail.innerHTML = I.svg("cross", 72, null);
      stage.appendChild(fail);
      /* the log of a refused run is the whole point: it says which check bit */
      var retry = node("div", "row");
      retry.appendChild(button("copyLog", "copy", "Copy the validation log",
        copyLog, ""));
      retry.appendChild(button("newRun", "again", "New garment, new parameters",
        reset, ""));
      stage.appendChild(retry);
      setLamp("fail", (r.blocked || "stopped by a gate") + " — see the log");
      return;
    }

    /* the endpoint answers with an envelope: `ok` is the verdict of both
       gates, `sheet` is the master sheet's filename, `log` is the whole
       validation log. A run that stopped at Step 2 has neither stem nor sheet. */
    var passed = !!r.ok && String(r.state || "").indexOf("PASSED") === 0;
    var s2ok = !!r.sheet;
    var s3ok = passed;
    var stem = r.stem || String(r.sheet || "").replace(/\.svg$/, "");

    var wrap = node("div", "result");

    /* the master pattern sheet */
    var sheetPane = node("div", "pane sheet" + (s2ok ? "" : " missing"));
    var sframe = node("div", "frame");
    if (s2ok) {
      var img = node("img");
      img.src = r.sheet || (stem + ".svg");
      img.alt = "2D pattern sheet";
      img.style.transform = "scale(" + S.zoom + ")";
      sframe.appendChild(img);
    } else {
      sframe.innerHTML = I.svg("cross", 48, null);
    }
    sheetPane.appendChild(sframe);
    var stag = node("div", "tag");
    stag.appendChild(lampEl(s2ok ? "pass" : "fail", "STEP 2 · pattern sheet gate"));
    stag.appendChild(node("span", "", I.svg("sheet", 18, null)));
    sheetPane.appendChild(stag);
    wrap.appendChild(sheetPane);

    /* front + back flats */
    var flats = node("div", "flats");
    [["front", "flat front"], ["back", "flat back"]].forEach(function (v) {
      var pane = node("div", "pane" + (s3ok ? "" : " missing"));
      var frame = node("div", "frame");
      if (s3ok) {
        var im = node("img");
        im.src = "/api/flat/" + encodeURIComponent(stem) + "?view=" + v[0];
        im.alt = v[1];
        im.style.transform = "scale(" + S.zoom + ")";
        frame.appendChild(im);
      } else {
        frame.innerHTML = I.svg("cross", 38, null);
      }
      pane.appendChild(frame);
      var tag = node("div", "tag");
      tag.appendChild(lampEl(s3ok ? "pass" : "fail", "STEP 3 · stitched flats gate"));
      tag.appendChild(node("span", "", I.svg("flat", 18, null)));
      pane.appendChild(tag);
      flats.appendChild(pane);
    });
    wrap.appendChild(flats);
    stage.appendChild(wrap);

    /* icon bar: copy log · save sheet · save flat · zoom · new run */
    var actions = node("div", "row");
    var copy = button("copyLog", "copy", "Copy the validation log", copyLog, "");
    var saveSheet = node("button", "btn", I.svg("sheet", 24, null));
    saveSheet.type = "button";
    saveSheet.dataset.label = "Save the pattern sheet (SVG)";
    saveSheet.setAttribute("aria-label", saveSheet.dataset.label);
    saveSheet.disabled = !s2ok;
    saveSheet.addEventListener("click", function () { save(r.sheet || (stem + ".svg")); });

    var saveFlat = node("button", "btn", I.svg("flat", 24, null));
    saveFlat.type = "button";
    saveFlat.dataset.label = "Save the front + back flats (SVG)";
    saveFlat.setAttribute("aria-label", saveFlat.dataset.label);
    saveFlat.disabled = !s3ok;
    saveFlat.addEventListener("click", function () {
      save("/api/export/" + encodeURIComponent(stem));
    });

    var saveDxf = node("button", "btn", I.svg("download", 24, null));
    saveDxf.type = "button";
    saveDxf.dataset.label = "Save the cut file (DXF)";
    saveDxf.setAttribute("aria-label", saveDxf.dataset.label);
    saveDxf.disabled = !s2ok;
    saveDxf.addEventListener("click", function () { save(stem + ".dxf"); });

    var zoomOut = button("zoomOut", "minus", "Zoom out", function () {
      S.zoom = Math.max(0.5, S.zoom - 0.25); render();
    }, "small ghost");
    var zoomIn = button("zoomIn", "plus", "Zoom in", function () {
      S.zoom = Math.min(3, S.zoom + 0.25); render();
    }, "small ghost");
    var again = button("newRun", "again", "New garment, new parameters", reset, "");

    var sep = node("span", "sep");
    [copy, saveSheet, saveFlat, saveDxf, sep, zoomOut, zoomIn, again]
      .forEach(function (b) { actions.appendChild(b); });
    stage.appendChild(actions);

    setLamp(passed ? "pass" : "fail",
      passed ? "passed both gates" : "stopped by a gate — see the log");
  }

  /* ------------------------------------------------------------------ data */
  function audience() {
    var auds = audsOf();
    for (var i = 0; i < auds.length; i++) {
      if (auds[i].id === S.audience) { return auds[i]; }
    }
    return { id: null, label: "", categories: [] };
  }

  function audsOf() { return (S.catalog && S.catalog.audiences) || []; }

  function garments() {
    var cats = audience().categories || [];
    for (var i = 0; i < cats.length; i++) {
      if (cats[i].id === S.category) { return (cats[i].garments || []).slice(); }
    }
    return [];
  }

  function sizesOf() {
    var all = (S.catalog && S.catalog.sizes) || {};
    var list = all[S.audience] || [];
    return list.length ? list : ["M"];
  }

  /* --------------------------------------------------------------- actions */
  function next() {
    if (!canGo()) { return; }
    if (S.step === 3) { generate(); return; }
    S.step += 1;
    if (S.step === 2) { S.page = 0; }
    render();
  }

  function back() {
    if (S.busy) { return; }
    if (S.step === 0) { return; }
    S.step -= 1;
    if (S.step === 2) { S.finding = false; }
    render();
  }

  function reset() {
    S.step = 0;
    S.audience = null; S.category = null; S.garment = null; S.size = null;
    S.page = 0; S.query = ""; S.finding = false;
    S.result = null; S.error = null; S.busy = false; S.zoom = 1;
    setLamp("idle", "idle");
    announce("New run");
    render();
  }

  function generate() {
    if (S.busy || !S.size) { return; }
    S.busy = true;
    S.result = null;
    S.error = null;
    S.step = 4;
    setLamp("run", "generating");
    render();

    var body = {
      audience: S.audience, category: S.category,
      garment: S.garment, size: S.size
    };
    fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (res) { return res.json(); })
      .then(function (data) {
        S.busy = false;
        S.result = data;
        S.error = null;
        render();
      })
      .catch(function (err) {
        S.busy = false;
        S.error = String(err && err.message || err);
        render();
      });
  }

  function save(href) {
    var a = document.createElement("a");
    a.href = href;
    a.download = "";
    document.body.appendChild(a);
    a.click();
    a.remove();
    toast("download");
  }

  function copyLog() {
    var r = S.result;
    if (!r) { toast("cross", "fail"); return; }
    /* the generate response already carries the finished log — read it from
       there, and only ask the server when it is missing */
    var ready = Promise.resolve(r.detail_log || r.log || "");
    var need = function (text) {
      if (text) { return Promise.resolve(text); }
      if (!r.stem) { return Promise.resolve(""); }
      return fetch("/api/log/" + encodeURIComponent(r.stem))
        .then(function (res) { return res.json(); })
        .then(function (d) { return (d && (d.text || d.log)) || ""; });
    };
    ready.then(need)
      .then(copyText)
      .then(function () { toast("check"); announce("log copied"); })
      .catch(function () { toast("cross", "fail"); announce("log copy failed"); });
  }

  /* clipboard first, then the textarea trick — the same fallback the old
     drawer used, because file:// and http:// both turn up in practice */
  function copyText(text) {
    if (!text) { return Promise.reject(new Error("empty log")); }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () {
        return legacyCopy(text);
      });
    }
    return legacyCopy(text);
  }

  function legacyCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
    return ok ? Promise.resolve() : Promise.reject(new Error("copy blocked"));
  }

  /* ------------------------------------------------------------- rendering */
  function render() {
    if (!stage) { return; }
    hideTip();
    var focused = document.activeElement && document.activeElement.dataset
      && document.activeElement.dataset.key;
    stage.innerHTML = "";
    document.getElementById("console").dataset.step = String(S.step);
    document.getElementById("console").dataset.state =
      S.busy ? "run" : (S.result ? (String(S.result.state || "").indexOf("PASSED") === 0 ? "pass" : "fail") : "idle");

    if (S.loadError) {
      var err = node("div", "busy");
      err.innerHTML = I.svg("cross", 64, null);
      stage.appendChild(err);
      stage.appendChild(button("retryCatalog", "again", "Retry", boot, ""));
    } else if (S.step === 0) { audienceStep(); }
    else if (S.step === 1) { categoryStep(); }
    else if (S.step === 2) { garmentStep(); }
    else if (S.step === 3) { sizeStep(); }
    else if (S.busy) { busyStep(); }
    else { resultStep(); }

    renderPips();
    syncFoot();

    if (focused) {
      var again = stage.querySelector('[data-key="' + focused.replace(/"/g, '\\"') + '"]');
      if (again) { again.focus(); }
    }
  }

  /* ------------------------------------------------------------------ boot */
  function boot() {
    S.loadError = null;
    stage.innerHTML = "";
    stage.appendChild(node("div", "busy", I.svg("spinner", 48, null)));
    fetch("/api/catalog").then(function (r) { return r.json(); })
      .then(function (d) {
        S.catalog = d;
        S.loadError = null;
        render();
      })
      .catch(function (e) {
        S.loadError = String(e && e.message || e);
        render();
      });
  }

  function wire() {
    stage = $("stage");
    lamp = $("lamp");
    pips = $("stepPips");
    live = $("live");
    backBtn = $("backBtn");
    goBtn = $("goBtn");
    searchBtn = $("searchBtn");
    toastEl = $("toast");

    backBtn.innerHTML = I.svg("chevL", 26, null);
    backBtn.dataset.label = "Back";
    backBtn.setAttribute("aria-label", "Back");
    backBtn.addEventListener("click", back);

    searchBtn.innerHTML = I.svg("search", 22, null);
    searchBtn.dataset.label = "Filter the garment list";
    searchBtn.setAttribute("aria-label", "Filter the garment list");
    searchBtn.addEventListener("click", function () {
      S.finding = !S.finding;
      render();
      var inp = stage.querySelector(".find input");
      if (inp) { inp.focus(); }
    });

    goBtn.addEventListener("click", next);

    document.addEventListener("keydown", function (ev) {
      var tag = (ev.target && ev.target.tagName) || "";
      var typing = tag === "INPUT" || tag === "TEXTAREA";
      if (ev.key === "Escape") {
        if (S.finding) { S.finding = false; S.query = ""; render(); return; }
        if (S.step === 4 && !S.busy) { reset(); }
        return;
      }
      if (typing) { return; }
      if (ev.key === "Enter") { ev.preventDefault(); next(); return; }
      if (ev.key === "ArrowLeft") { back(); return; }
      if (ev.key === "ArrowRight") { next(); return; }
      if (S.step === 2 && (ev.key === "ArrowUp" || ev.key === "ArrowDown")) {
        ev.preventDefault();
        var pages = Math.max(1, Math.ceil(garments().length / PAGE));
        S.page = (S.page + (ev.key === "ArrowDown" ? 1 : pages - 1)) % pages;
        render();
      }
    });

    setLamp("idle", "idle");
    wireTips();
    boot();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }
})();
