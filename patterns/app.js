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
    zoom: 1,
    frame: 0,                /* which turntable view is the "front" */
    jobId: null,
    pending: null,           /* the report as it fills in, while the agents run */
    caps: null,              /* what the engine can actually produce */
    startedAt: 0,            /* when generate() was pressed — the clock's origin */
    finishedIn: null         /* the server's own duration, once the run ends */
  };

  var $ = function (id) { return document.getElementById(id); };
  var stage, lamp, pips, live, backBtn, goBtn, searchBtn, toastEl, toastTimer;
  var clockEl, lineEl, railEl, clockTimer;   /* the live readout while working */

  /* ------------------------------------------------------------ pictograms */
  var AUDIENCE_ICON = { men: "man", women: "woman", boy: "boy", girl: "girl" };
  var CATEGORY_ICON = { outerwear: "coat", innerwear: "bra" };

  /* ------------------------------------------------- garment name → plate
     One drawing per family, chosen here. The catalog carries 2 293 names —
     Korean court dress, Japanese formal wear, South Asian wraps, every bra
     cut — so the rules are ordered specific → general and deliberately broad:
     a name that matches nothing would fall back to an abstract glyph, and an
     uncovered family looks like a missing icon. */
  var GARMENT_RULES = [
    /* accessories and small goods come first: "sock" must not meet "dock" */
    [/sock|stocking|hose\b|anklet|tights|pantyhose/, "sock"],
    [/sash|\bobi\b|cumberbund|belt\b|noshi|band(?:eau)?\s*waist/, "sash"],
    [/\bhat\b|cap\b|beret|bonnet|headband|veil|turban|fez\b|topi\b|hijab/, "hat"],
    [/swim|bathing|maillot|board ?short|jammer|rash ?guard|bikini|monokini|tankini/, "swim"],
    [/apron|pinafore/, "apron"],

    /* innerwear, before anything that could swallow "brief" or "band" */
    [/balconette|bralette|bandeau|bustier|corset|\bbra\b|\bbras\b|brazil/, "bra"],
    [/brief|boxer|trunk|thong|panty|panties|pants?\b.*under|underwear|knicker|hipster|boyshort/, "brief"],
    [/\bslip\b|camisole|teddy|chemisette|chemise|negligee|nightdress/, "slip"],

    /* long, wrapped, ceremonial — everything robe-like */
    [/hanbok|kimono|yukata|furisode|haori|uchikake|uchigi|kosode|kappogi|robe|kaftan|caftan|sari|saree|dhoti|chiton|toga|\bpo\b|chima|jeogori|baeja|dangui|wonsam|hwarot|gasa|durumagi|cheollik|jikryeong|dopo|agbada|boubou|thobe|jellabiya|djellaba|burnous|bisht|jubba|kandura|dishdasha|happi|noragi|samue|jinbei|hakama|tabard|chapan|barong|abaya|kaftan|caftan|duster|monk|tunic|surcoat|dallyeong|gwanbok|aekjureum|changgwanbok|simui|hyeongyeong|gokryeong|hakchangui|sogeui|danryeong|seojangbok|jeonbok|gwaeja|jangot|hwalot|yebok|jobok|myeonbok|chiljangbok|jangsam|kasa|seungbok|nubiduru|seonbi|suryeongbok|gunsang|mubok|changu|jangui|montsuki|kamishimo|\bsuo\b|hitatare|kariginu|sokutai|achkan|angarkha|kameez/, "robe"],

    /* outerwear */
    [/trench|overcoat|greatcoat|parka|pea ?coat|duffle|raincoat|topcoat|\bcoat\b|anorak|puffer|puffa|cagoule|\bmac\b|mackintosh|chesterfield|inverness|ulster|tailcoat|softshell|hardshell|shell\b|windbreak|quilted/, "coat"],
    [/blazer|tuxedo|suit\b|sport ?coat|jacket|bomber|gilet|\bvest\b|waistcoat|cardigan|bolero|shacket|bandhgala|bundi|sadri|koti|jerkin|doublet|pourpoint|gambeson|bodywarmer|blouson|varsity|letterman|sukajan|cafe racer|baracuta|chore/, "blazer"],

    /* knitwear and sweats */
    [/hoodie|sweatshirt|pullover|sweater|jumper|knitwear|fleece|cardigan|sweat ?set|co-?ord|tracksuit|half-?zip|full-?zip/, "hoodie"],

    /* tops */
    [/t-?shirt|\btee\b|\btees\b|polo|henley|rugby|sweats|tank\b|stringer|racerback|training top|drill top|compression|base ?layer|smock/, "tee"],
    [/shirt|blouse|tunic|kurta|kurti|sherwani|dashiki|guayabera|overshirt|work ?shirt/, "shirt"],

    /* dresses and skirts */
    [/gown|dress|frock|qipao|cheongsam|ao dai|jumper ?dress|sundress|maxi|midi/, "dress"],
    [/skirt|kilt|petticoat|tutu|lehenga|tiered|sarong|pareo|lungi|mundu|veshti|wrap|\bpo\b/, "skirt"],

    /* legs */
    [/jeans|denim|jeggings/, "jeans"],
    [/short|culotte|skort/, "shorts"],
    [/trouser|\bpants?\b|\bpant(?!ies)|chino|cargo|slack|jogger|sweatpant|legging|breeches|pajama|pyjama|palazzo|jodhpur|churidar|salwar|harem|baji|dongdari|salopette|wader|chaps|culotte|hakama|track ?pant/, "trousers"],
    [/jumpsuit|overall|dungaree|romper|playsuit|bodysuit|unitard|boiler ?suit|jumper ?suit/, "jumpsuit"],

    /* the wrap-over and the bib */
    [/poncho|ruana|cape|cloak|shawl|stole|muff|serape|serape|pelerine/, "poncho"]
  ];

  /* The catalog keeps inventing names — "Bishop-Sleeve Top", "Half-Tight",
     "Chanchanko". Rather than grow the rule table forever, a second pass reads
     the noun off the end and files it under the nearest family we draw. */
  function familyHint(n) {
    if (/\btop\b|singlet|bodice|base ?layer|thermal top|shrug|cami\b/.test(n)) { return "tee"; }
    if (/bottom|liner|thermal bottom|half-?tight|tight\b/.test(n)) { return "trousers"; }
    if (/fundoshi|jockstrap|g-?string|tanga|whitey|mankini|loincloth|suspensor/.test(n)) { return "brief"; }
    if (/juban|shitagi|hadagi|jeoksam|hanten|dotera|chanchanko|michiyuki|katabira|hitoe|awase|kesagake|shozoku|tanzen|magoja|myeongju|mosi|\bho\b/.test(n)) { return "robe"; }
    if (/zukin|balaclava|gwandae|hood\b/.test(n)) { return "hat"; }
    if (/tekko|kyahan|sutateko|suteteko|sarashi|momohiki|koshimaki|hansam/.test(n)) { return "sock"; }
    if (/mompe|daenim|sokgot|baji|dickies|salopette/.test(n)) { return "trousers"; }

    /* the long tail: kimono ranks, court dress, regional wraps, lingerie cuts */
    if (/tomesode|homongi|tsukesage|komon|iromuji|tsumugi|shiromuku|hikizuri|susohiki|mofuku|karaginu|sode-kuchi|kake-shita|nen-neko|yutake|soeui|dapja|\bsang\b|\bgun\b|\bmo\b|\basu\b|geta/.test(n)) { return "robe"; }
    if (/dirndl|anarkali|choli|leotard|bodysuit|jumpsuit/.test(n)) { return "dress"; }
    if (/sharara|gharara|patiala|hareem|jegging|long john|thermal|bakama|sogeot|gojengi|mujigi|knee-?high/.test(n)) { return "trousers"; }
    if (/daisy dukes|mini micro|micro short/.test(n)) { return "shorts"; }
    if (/slicker|pashmina|blanket scarf/.test(n)) { return "coat"; }
    if (/turtleneck|cable-?knit|knit\b/.test(n)) { return "hoodie"; }
    if (/cincher|basque|torsolette|mune-ate|koshita/.test(n)) { return "bra"; }
    if (/\bset\b/.test(n)) { return "jumpsuit"; }

    if (/sport|impact|crop\b|jersey|button-?down|tee\b/.test(n)) { return "tee"; }
    if (/shaper|control|slimmer|belly|strapper|waist|datejime|koshihimo|v-?string/.test(n)) { return "brief"; }
    if (/pasties|covers?\b|tape|merry widow|babydoll|peignoir|bustier/.test(n)) { return "bra"; }
    if (/one-?piece/.test(n)) { return "swim"; }
    if (/two-?piece|twinset|uniform|\bkit\b|bib\b/.test(n)) { return "jumpsuit"; }
    if (/cover-?up|housecoat|peignoir|crinoline/.test(n)) { return "robe"; }
    if (/capri/.test(n)) { return "trousers"; }
    if (/hifu|ubugi|mujeung|hyeondaesok|gaseum|heori-malgi|susoyoke|gwangmok/.test(n)) { return "robe"; }
    if (/\bgi\b|dobok|martial/.test(n)) { return "robe"; }
    if (/rollneck|mockneck|three-quarter base/.test(n)) { return "hoodie"; }
    if (/footie|-sok\b|nubi|\bsom-|\bbae-/.test(n)) { return "sock"; }
    return null;
  }

  function garmentIcon(name) {
    var n = String(name || "").toLowerCase();
    for (var i = 0; i < GARMENT_RULES.length; i++) {
      if (GARMENT_RULES[i][0].test(n)) { return GARMENT_RULES[i][1]; }
    }
    return familyHint(n) || "generic";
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
      img.dataset.key = icon;
      img.src = src;
      /* a missing drawing is not a dead end: show the bit glyph and ask the
         icon agent to draw the plate. When it lands, the load handler brings
         the picture in and drops the glyph. */
      img.addEventListener("error", function () {
        img.hidden = true;
        if (!b.querySelector(".fallback")) {
          b.appendChild(node("span", "fallback", I.svg(icon, 54, null)));
        }
        requestPlate(icon);
      });
      img.addEventListener("load", function () {
        img.hidden = false;
        var fb = b.querySelector(".fallback");
        if (fb) { fb.remove(); }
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

  /* ------------------------------------------------------- the icon agent
     If a plate is not on disk yet, the tile falls back to its bit glyph and
     asks /api/icons/run once for that key. The agent draws it, gates it,
     writes a sub-5 KB WebP and records it in patterns/icons/_cache.json, so
     the next visit is a plain cached image. One request per key per sitting:
     no model configured means the glyph simply stays. */
  var asked = {};

  function requestPlate(key) {
    if (asked[key] || !key) { return; }
    asked[key] = true;
    fetch("/api/icons/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ keys: [key] })
    }).then(function (res) { return res.json(); })
      .then(function (report) {
        var drawn = (report && report.generated) || [];
        for (var i = 0; i < drawn.length; i++) {
          if (drawn[i].key === key) { refreshPlate(key); }
        }
      })
      .catch(function () { /* offline: the glyph stays */ });
  }

  function refreshPlate(key) {
    var src = I.plate(key);
    if (!src) { return; }
    var imgs = document.querySelectorAll('img.plate[data-key="' + key + '"]');
    var stamp = "?v=" + Date.now();
    for (var i = 0; i < imgs.length; i++) {
      imgs[i].src = src + stamp;      /* the load handler un-hides it */
    }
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

    var readout = node("div", "readout");
    clockEl = node("span", "elapsed");
    clockEl.textContent = fmtClock(elapsed());
    readout.appendChild(clockEl);
    lineEl = node("span", "line");
    lineEl.textContent = liveLine(S.pending);
    readout.appendChild(lineEl);
    box.appendChild(readout);

    railEl = node("div", "rail");
    railOf(S.pending).forEach(function (item) {
      var dot = node("i");
      dot.dataset.stage = item.name;
      dot.dataset.state = item.state;
      dot.title = item.name;
      railEl.appendChild(dot);
    });
    box.appendChild(railEl);

    stage.appendChild(box);
    paintClock();
  }

  /* --------------------------------------------------------------- result
     A run now delivers more than a sheet: a sewing pattern, a garment mesh,
     a geometry image and a turntable. The console shows the three 2D views it
     always did — pattern, front, back — and adds a strip to scrub the rest.
     Everything is still a pictogram; the labels live in the hover plaque. */
  function artifact(name) {
    var list = (S.result && S.result.artifacts) || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].name === name) { return list[i]; }
    }
    return null;
  }

  function artifactsOf(kind) {
    var list = (S.result && S.result.artifacts) || [];
    return list.filter(function (a) { return a.kind === kind; });
  }

  function paneShell(cls, has, icon, label, state, alt) {
    var pane = node("div", "pane " + cls + (has ? "" : " missing"));
    var frame = node("div", "frame");
    if (has) {
      var img = node("img");
      img.src = alt;
      img.alt = label;
      img.style.transform = "scale(" + S.zoom + ")";
      frame.appendChild(img);
    } else {
      frame.innerHTML = I.svg("cross", 44, null);
    }
    pane.appendChild(frame);
    var tag = node("div", "tag");
    tag.appendChild(lampEl(state, label));
    tag.appendChild(node("span", "", I.svg(icon, 18, null)));
    pane.appendChild(tag);
    return pane;
  }

  function resultStep() {
    var r = S.result;
    if (!r) { return; }

    var stopped = r.status === "failed" || r.verdict === "fail" || !r.artifacts;
    if (S.error || stopped) {
      var fail = node("div", "busy");
      fail.innerHTML = I.svg("cross", 72, null);
      stage.appendChild(fail);
      /* the log of a refused run is the whole point: it says which gate bit,
         which command ran, and what the model actually produced */
      var retry = node("div", "row");
      retry.appendChild(button("copyLog", "copy", "Copy the run log and its diagnostics", copyLog, ""));
      retry.appendChild(fileBtn("download", artifact("debug.txt"),
        "Save the diagnostics (debug.txt)"));
      retry.appendChild(fileBtn("download", artifact("pattern_specification.json") ||
        artifact("pattern.json"), "Save the specification it was refused for"));
      retry.appendChild(button("newRun", "again", "New garment, new parameters",
        reset, ""));
      stage.appendChild(retry);
      stage.appendChild(stamp(r));
      setLamp("fail", (r.error || "stopped by a gate") + " — see the log");
      return;
    }

    var sheet = artifact("pattern.svg");
    var spec = artifact("pattern.json");
    var glb = artifact("garment.glb");
    var zip = artifact("garment-studio.zip");
    var cutfile = artifact("pattern.dxf");
    var gim = artifact("garment.gim.png");
    var frames = artifactsOf("render");
    var total = Math.max(1, frames.length);
    var index = ((S.frame % total) + total) % total;
    var front = frames[index] || null;
    var back = frames[(index + Math.floor(total / 2)) % total] || null;

    var wrap = node("div", "result");

    /* the sewing pattern: panels, seam allowance, grainline, notches */
    wrap.appendChild(paneShell("sheet", !!sheet, "sheet",
      "STEP 2 · sewing pattern · " + panelCount(r) + " panels",
      r.verdict === "pass" ? "pass" : "run", sheet && sheet.url));

    /* front and back, projected from the mesh the sewer actually produced */
    var flats = node("div", "flats");
    flats.appendChild(paneShell("", !!front, "flat",
      "STEP 3 · front view", r.verdict === "pass" ? "pass" : "run", front && front.url));
    flats.appendChild(paneShell("", !!back, "flat",
      "STEP 3 · back view", r.verdict === "pass" ? "pass" : "run", back && back.url));
    wrap.appendChild(flats);

    /* the turntable: every view the critic rendered, plus the geometry image */
    wrap.appendChild(turntableStrip(frames, gim, index));
    stage.appendChild(wrap);

    var actions = node("div", "row");
    var copy = button("copyLog", "copy", "Copy the run log", copyLog, "");
    [copy,
      fileBtn("sheet", sheet, "Save the sewing pattern (SVG)"),
      fileBtn("flat", front, "Save the front view (SVG)"),
      fileBtn("play", glb, "Save the garment mesh (GLB)"),
      fileBtn("search", spec, "Save the pattern data (JSON)"),
      fileBtn("download", cutfile, "Save the cut file (DXF)"),
      node("span", "sep"),
      button("zoomOut", "minus", "Zoom out", function () {
        S.zoom = Math.max(0.5, S.zoom - 0.25); render();
      }, "small ghost"),
      button("zoomIn", "plus", "Zoom in", function () {
        S.zoom = Math.min(3, S.zoom + 0.25); render();
      }, "small ghost"),
      node("span", "sep"),
      fileBtn("download", artifact("debug.txt"), "Save the diagnostics (debug.txt)"),
      fileBtn("download", zip, "Save everything (ZIP)"),
      button("newRun", "again", "New garment, new parameters", reset, "")
    ].forEach(function (b) { actions.appendChild(b); });
    stage.appendChild(actions);
    stage.appendChild(stamp(r));

    setLamp(r.verdict === "pass" ? "pass" : "run", verdictLine(r));
  }

  function stamp(r) {
    var box = node("div", "stamp");
    var took = fmtClock(elapsed());
    var bits = [took];
    if (r.engine) { bits.push(r.engine); }
    if (panelCount(r)) { bits.push(panelCount(r) + " panels"); }
    if (r.attempts) { bits.push(r.attempts + " attempt" + (r.attempts > 1 ? "s" : "")); }
    bits.forEach(function (text, i) {
      if (i) { box.appendChild(node("span", "sep", "·")); }
      box.appendChild(node("span", i ? "" : "elapsed", text));
    });
    return box;
  }

  function panelCount(r) {
    var panels = r.spec && r.spec.pattern && r.spec.pattern.panels;
    return panels ? Object.keys(panels).length : 0;
  }

  function verdictLine(r) {
    var bits = [];
    if (typeof r.score === "number") { bits.push(Math.round(r.score) + "/100"); }
    if (r.verdict) { bits.push(r.verdict); }
    if (r.engine) { bits.push(r.engine); }
    if (r.notes && r.notes.length) { bits.push(r.notes[0]); }
    return bits.join(" · ");
  }

  function fileBtn(icon, artifactEntry, label) {
    var b = node("button", "btn", I.svg(icon, 24, null));
    b.type = "button";
    b.dataset.label = label;
    b.dataset.key = "file:" + (artifactEntry ? artifactEntry.name : label);
    b.setAttribute("aria-label", label);
    b.disabled = !artifactEntry;
    b.addEventListener("click", function () { save(artifactEntry.url); });
    return b;
  }

  /* twelve views in a row: tap one to make it the front; the back follows at
     half a turn. The geometry image sits at the end, dashed, because it is a
     texture rather than a view. */
  function turntableStrip(frames, gim, index) {
    var strip = node("div", "turn");
    strip.appendChild(button("ttPrev", "chevL", "Previous view", function () {
      S.frame = index - 1; render();
    }, "small ghost"));

    var track = node("div", "track");
    frames.forEach(function (frame, i) {
      var cell = node("button", "cell");
      cell.type = "button";
      cell.dataset.key = "frame:" + i;
      cell.dataset.label = frame.label || ("view " + (i + 1));
      cell.setAttribute("aria-label", cell.dataset.label);
      if (i === index) { cell.setAttribute("aria-current", "true"); }
      var img = node("img");
      img.src = frame.url;
      img.alt = "";
      cell.appendChild(img);
      cell.addEventListener("click", function () { S.frame = i; render(); });
      track.appendChild(cell);
    });
    if (gim) {
      var gcell = node("span", "cell gim");
      gcell.dataset.label = "geometry image · the UV map the sewer predicted";
      var gimg = node("img");
      gimg.src = gim.url;
      gimg.alt = "geometry image";
      gcell.appendChild(gimg);
      track.appendChild(gcell);
    }
    strip.appendChild(track);
    strip.appendChild(button("ttNext", "chevR", "Next view", function () {
      S.frame = index + 1; render();
    }, "small ghost"));
    return strip;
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

  /* ---------------------------------------------------------- the live run
     A real run is minutes, not seconds: the console has to say what is
     happening and for how long. The clock is client-side (immune to the
     server's timezone and clock), the rail is the five agents in order, and
     the line is the last event the report grew. */
  var RAIL = ["intake", "pattern", "sewer", "critic", "publish"];

  function fmtClock(ms) {
    var total = Math.max(0, ms) / 1000;
    var minutes = Math.floor(total / 60);
    var seconds = Math.floor(total % 60);
    var text = minutes + ":" + (seconds < 10 ? "0" : "") + seconds;
    /* under ten seconds the tenths make it feel alive rather than stuck */
    if (total < 10) { text += "." + Math.floor((total % 1) * 10); }
    return text;
  }

  function elapsed() {
    if (S.finishedIn !== null) { return S.finishedIn * 1000; }
    return S.startedAt ? Date.now() - S.startedAt : 0;
  }

  function startClock() {
    stopClock();
    S.startedAt = Date.now();
    S.finishedIn = null;
    clockTimer = setInterval(paintClock, 100);
  }

  function stopClock() {
    if (clockTimer) { clearInterval(clockTimer); clockTimer = null; }
  }

  function paintClock() {
    if (clockEl) { clockEl.textContent = fmtClock(elapsed()); }
  }

  function railOf(job) {
    var states = {};
    RAIL.forEach(function (name) { states[name] = "idle"; });
    var events = (job && job.stages) || [];
    for (var i = 0; i < events.length; i++) {
      var e = events[i];
      if (!(e.stage in states)) { continue; }
      if (e.status === "ok") { states[e.stage] = "done"; }
      else if (e.status === "fail") { states[e.stage] = "fail"; }
      else if (states[e.stage] !== "done") { states[e.stage] = "run"; }
    }
    return RAIL.map(function (name) { return { name: name, state: states[name] }; });
  }

  function liveLine(job) {
    var events = (job && job.stages) || [];
    var last = events[events.length - 1];
    if (!last) { return "queued"; }
    return last.stage + " · " + last.message;
  }

  function paintRail(job) {
    if (!railEl) { return; }
    var lamps = railEl.getElementsByTagName("i");
    var states = railOf(job);
    for (var i = 0; i < lamps.length && i < states.length; i++) {
      lamps[i].dataset.state = states[i].state;
    }
  }

  /* updates in place: a full render() would restart the spin every poll */
  function paintLive(job) {
    if (lineEl) { lineEl.textContent = liveLine(job); }
    paintRail(job);
    paintClock();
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
    S.frame = 0; S.jobId = null; S.pending = null;
    S.finishedIn = null;
    stopClock();
    asked = {};                       /* a new run may ask the agent again */
    setLamp("idle", "idle");
    announce("New run");
    render();
  }

  function generate() {
    if (S.busy || !S.size) { return; }
    S.busy = true;
    S.result = null;
    S.error = null;
    S.jobId = null;
    S.pending = null;
    S.frame = 0;
    S.step = 4;
    S.finishedIn = null;
    setLamp("run", "the agents are working");
    startClock();
    render();

    var body = {
      audience: S.audience, category: S.category,
      garment: S.garment, size: S.size
    };
    fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (res) {
      if (!res.ok) { throw new Error("the studio refused the request"); }
      return res.json();
    }).then(function (job) {
      S.jobId = job.id;
      /* a cached run comes back finished — no polling needed */
      if (job.status === "done" || job.status === "failed") { finish(job); return; }
      S.pending = job;
      paintLive(job);
      announce("queued");
      poll(job.id);
    }).catch(function (err) {
      S.busy = false;
      S.error = String((err && err.message) || err);
      render();
    });
  }

  /* The run is five agents deep; the report grows as they go, so poll it and
     read the last stage event out loud. Polling stops the moment `reset` clears
     the id, which is why the check comes first. */
  function poll(id) {
    setTimeout(function () {
      if (S.jobId !== id) { return; }
      fetch("/api/jobs/" + encodeURIComponent(id)).then(function (res) {
        return res.json();
      }).then(function (job) {
        if (S.jobId !== id) { return; }
        if (job.status === "done" || job.status === "failed") { finish(job); return; }
        S.pending = job;
        paintLive(job);
        announce(stageLine(job));
        poll(id);
      }).catch(function () {
        if (S.jobId === id) { poll(id); }        /* a blip is not a failure */
      });
    }, 800);
  }

  function stageLine(job) {
    var stages = job.stages || [];
    var last = stages[stages.length - 1];
    return last ? (last.stage + " · " + last.message) : "queued";
  }

  function finish(job) {
    S.busy = false;
    stopClock();
    S.pending = job;
    S.finishedIn = typeof job.seconds === "number" ? job.seconds : elapsed() / 1000;
    S.result = job;
    S.frame = 0;
    S.error = job.status === "failed" ? (job.error || "the run stopped") : null;
    if (S.error) { setLamp("fail", S.error); }
    else if (job.verdict === "pass") { setLamp("pass", "passed the critic"); }
    else if (job.verdict === "review") { setLamp("run", "flagged for review"); }
    else { setLamp("fail", "the critic rejected the run"); }
    render();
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
    var text = (r.logs || []).join("\n");
    /* run.log: the publisher's own story, with the diagnostics appended */
    var published = artifact("run.log") || artifact("debug.txt");
    var ready = published
      ? fetch(published.url).then(function (res) { return res.text(); })
      : Promise.resolve(joinStages(r) + debugText(r));
    ready.then(function (publishedText) {
      return publishedText || (joinStages(r) + debugText(r));
    })
      .then(copyText)
      .then(function () { toast("check"); announce("log copied"); })
      .catch(function () { toast("cross", "fail"); announce("log copy failed"); });
  }

  /* the API's copy of the diagnostics, for when the file is not there */
  function debugText(r) {
    if (!r || !r.debug) { return ""; }
    var text = "";
    try { text = JSON.stringify(r.debug, null, 1); } catch (e) { text = ""; }
    return text ? "\n\nDIAGNOSTICS (from the report)\n" + text + "\n" : "";
  }

  /* fallback: the report already carries every stage event, so the log can be
     reconstructed even if the file is gone */
  function joinStages(r) {
    var lines = [(r.engine || "engine") + " · " + (r.request && r.request.garment || "")];
    (r.stages || []).forEach(function (ev) {
      lines.push("[" + ev.stage + ":" + ev.status + "] " + ev.message);
    });
    (r.notes || []).forEach(function (note) { lines.push("note · " + note); });
    return lines.join("\n");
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
    clockEl = lineEl = railEl = null;
    document.getElementById("console").dataset.step = String(S.step);
    document.getElementById("console").dataset.state =
      S.busy ? "run"
        : (S.result ? (S.result.status === "failed" || S.result.verdict === "fail"
            ? "fail" : (S.result.verdict === "pass" ? "pass" : "run")) : "idle");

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
        /* the capability probe says whether this is the real model or the
           stand-in, and why — it goes in the hover plaque, not in the way */
        return fetch("/api/capabilities").then(function (r) { return r.json(); })
          .then(function (caps) { S.caps = caps; })
          .catch(function () { S.caps = null; });
      })
      .then(function () {
        if (S.caps) {
          announce(S.caps.engine + " · " + S.caps.engine_reason);
          /* the commit belongs in the plaque, not the page: hover the lamp to
             answer "am I looking at the build I just pulled?" */
          if (S.caps.commit) {
            setLamp("idle", S.caps.engine + " · build " + S.caps.commit +
              (S.caps.engine_ready ? " · ready" : " · stand-in"));
          }
        }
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
