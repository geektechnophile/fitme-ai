"""
Node R — Web-connected garment standards
========================================

Looks up what a *correct* sheet for this garment must contain before anything
is drafted: the piece list with cut quantities, the construction, stitching and
hardware conventions, and the baseline measurements for the size.

Providers, in order:

1. the live research endpoint (``FITME_RESEARCH_ENDPOINT``) — real web lookups;
2. the versioned cited corpus (``web_reference_corpus.json``) — URLs on every
   entry, so a report can always point at where a rule came from;
3. the local material profiles (``default_material_profiles.json``) for the
   garment, then for its family.

Whatever answers, the result carries ``sources`` with titles + URLs (or an
explicit ``local_profile`` tag), ``provider`` and the family it resolved to, so
the validator's report can show exactly which references were used.
"""
from __future__ import annotations

import os
import re
import time
import urllib.request

from . import research

SCHEMA = "fitme.standards/1"

# Sheet callouts every master sheet must print, whatever the garment.
BASE_CALLOUTS = ("SEAM ALLOWANCE", "STITCH", "GRAIN", "NOTCH",
                 "CUT LIST", "STITCH ORDER")

# Extra callouts a family's construction implies.  Structural ones only: a
# rivet callout belongs on a jean because the garment has rivets, not because
# it is a trouser — those come from the hardware/stitching data below.
FAMILY_CALLOUTS = {
    "pant": ("WAISTBAND",),
    "top": ("SLEEVE",),
    "dress": ("HEM",),
    "skirt": ("WAISTBAND", "HEM"),
    "jumpsuit": ("WAISTBAND",),
    "jacket": ("SLEEVE",),
    "coat": ("SLEEVE",),
    "vest": ("HEM",),
    "cardigan": ("SLEEVE", "HEM"),
    "nightwear": ("HEM",),
    "innerwear": ("ELASTIC",),
    "bra": ("ELASTIC", "STRETCH"),
    "inner_bottom": ("ELASTIC", "STRETCH"),
    "inner_top": ("ELASTIC", "STRETCH"),
    "slip": ("STRAP", "HEM"),
    "poncho": ("HEM",),
    "overalls": ("STRAP", "BUCKLE"),
    "sash": ("SASH",),
}


def _family_callouts(family, spec, stitching, hardware):
    """Structural callouts for a family, minus the ones this garment lacks."""
    fam = str(family or "").lower()
    o = _opts(spec)
    out = list(FAMILY_CALLOUTS.get(fam, ()))
    sleeve = str(o.get("sleeve") or "none").lower()
    collar = str(o.get("collar") or "none").lower()
    if sleeve == "none":
        out = [c for c in out if c not in ("SLEEVE", "CUFF")]
    if collar not in ("shirt", "polo", "mandarin", "lapel", "shawl"):
        out = [c for c in out if c != "COLLAR"]
    if fam not in ("pant", "skirt", "jumpsuit", "overalls", "dress"):
        out = [c for c in out if c != "WAISTBAND"]
    if fam in ("bra", "inner_bottom", "inner_top", "slip"):
        out = [c for c in out if c != "HEM"]
    return out


# Seam pairs that must agree on a pant (front piece, back piece, edge pairs).
PARITY = {
    "pant": (
        ("inseam", ("LEG", "front"), ("LEG", "back"), 0.015),
        ("outseam", ("LEG", "front"), ("LEG", "back"), 0.02),
        ("waist arc", ("LEG", "front"), ("BAND", None), 0.02),
        ("hem", ("LEG", "front"), ("LEG", "back"), 0.02),
    ),
    "top": (
        ("side seam", ("FRONT", None), ("BACK", None), 0.02),
        ("shoulder", ("FRONT", None), ("BACK", None), 0.02),
        ("sleeve cap vs armhole", ("SLEEVE", None), ("FRONT", None), 0.03),
    ),
    "dress": (
        ("side seam", ("BODICE FRONT", None), ("BODICE BACK", None), 0.02),
        ("side seam", ("SKIRT", "front"), ("SKIRT", "back"), 0.02),
        ("waist arc", ("SKIRT", "front"), ("BAND", None), 0.02),
        ("hem", ("SKIRT", "front"), ("SKIRT", "back"), 0.02),
    ),
    "skirt": (
        ("side seam", ("SKIRT", "front"), ("SKIRT", "back"), 0.02),
        ("waist arc", ("SKIRT", "front"), ("BAND", None), 0.02),
        ("hem", ("SKIRT", "front"), ("SKIRT", "back"), 0.02),
    ),
    "jacket": (
        ("side seam", ("FRONT", None), ("BACK", None), 0.02),
        ("shoulder", ("FRONT", None), ("BACK", None), 0.02),
        ("sleeve cap vs armhole", ("SLEEVE", None), ("FRONT", None), 0.03),
    ),
    "coat": (
        ("side seam", ("FRONT", None), ("BACK", None), 0.02),
        ("shoulder", ("FRONT", None), ("BACK", None), 0.02),
        ("sleeve cap vs armhole", ("SLEEVE", None), ("FRONT", None), 0.03),
    ),
    "jumpsuit": (
        ("side seam", ("FRONT", None), ("BACK", None), 0.02),
        ("waist arc", ("LEG", "front"), ("BAND", None), 0.02),
        ("inseam", ("LEG", "front"), ("LEG", "back"), 0.015),
    ),
    "vest": (
        ("side seam", ("FRONT", None), ("BACK", None), 0.02),
        ("shoulder", ("FRONT", None), ("BACK", None), 0.02),
    ),
}


# a knitted tee and a woven shirt are different standards — never mix them
_KNIT_TEE = re.compile(r"\bt-?shirt\b|\bt-?shirts\b|\btees?\b", re.I)


def _is_knit_tee(text):
    return bool(_KNIT_TEE.search(str(text or "")))


# garments that are cut without sleeves — the baseline must not ask for one
SLEEVELESS = re.compile(
    r"waistcoat|\bvest\b|tank|camisole|\bslip\b|corset|bustier|tube top|"
    r"bandeau|halter|pinafore apron|sleeveless|gilet|bolero shrug",
    re.I)


def _opts(spec):
    parts = (spec or {}).get("parts") or []
    return dict((parts[0] or {}).get("opts") or {}) if parts else {}


def _baseline_pieces(family, spec=None):
    """What any garment of this family must carry, read off its construction.

    A family baseline is still a standards statement, but it reads the sheet's
    *declared* construction (sleeve, collar, closure, pockets, style) so a
    crew-neck tee is never asked for a collar, a brief is never asked for a
    fly, and a bralette is asked for the pieces a bralette is made of.  A cut
    quantity of 0 means "must be cut" without pinning the count.
    """
    o = _opts(spec)
    fam = str(family or "").lower()
    out = []

    def add(name, cut=0):
        out.append({"name": name, "cut": cut, "baseline": True})

    sleeve = str(o.get("sleeve") or "none").lower()
    collar = str(o.get("collar") or "none").lower()
    pocket = str(o.get("pocket") or "none").lower()
    hem = str(o.get("hem") or "plain").lower()
    waistband = str(o.get("waistband") or "band").lower()
    style = str(o.get("style") or "").lower()
    gname = str((spec or {}).get("garment") or "").lower()

    if fam in ("top", "nightwear", "cardigan"):
        add("FRONT", 2)
        add("BACK", 2)
        if sleeve != "none":
            add("SLEEVE", 2)
        if collar in ("shirt", "mandarin", "polo"):
            add("COLLAR", 2)
        elif collar == "band":
            add("NECK BAND", 2)
        elif collar in ("lapel", "shawl"):
            add("FACING", 2)
        if o.get("hood"):
            add("HOOD SIDE", 2)
            add("HOOD CENTRE", 2)
        if hem == "band":
            add("HEM BAND", 2)
        if sleeve != "none" and (hem == "band" or o.get("cuffs")):
            add("CUFF", 2)
        if pocket == "kangaroo":
            add("KANGAROO POCKET", 1)
        elif pocket not in ("", "none"):
            add("POCKET", 2)
        return out

    if fam == "vest":
        add("FRONT", 2)
        add("BACK", 2)
        if collar in ("lapel", "shawl"):
            add("FACING", 2)
        if pocket not in ("", "none"):
            add("POCKET", 2)
        return out

    if fam == "pant":
        add("FRONT LEG", 2)
        add("BACK LEG", 2)
        add("WAISTBAND", 2)
        if o.get("pockets"):
            add("POCKET BAG", 4)
            if style in ("jeans", "cargo", "chino", "trouser", "five pocket",
                         "5 pocket", "dress trouser", "work", "utility") \
                    or any(w in gname for w in ("jeans", "cargo", "chino",
                                                "trouser", "short", "denim")):
                add("BACK POCKET", 2)
            if waistband in ("band", "belt", "waistband"):
                add("BELT LOOP", 6)
                add("FLY PIECE", 1)
        if o.get("cuffs"):
            add("CUFF", 2)
        return out

    if fam == "skirt":
        add("FRONT", 2)
        add("BACK", 2)
        add("WAISTBAND", 2)
        if style in ("tiered", "tier"):
            add("TIER 2", 2)
        return out

    if fam == "dress":
        add("BODICE FRONT", 2)
        add("BODICE BACK", 2)
        if sleeve != "none":
            add("BODICE SLEEVE", 2)
        add("SKIRT FRONT", 2)
        add("SKIRT BACK", 2)
        add("SKIRT WAISTBAND", 2)
        if style in ("tiered", "tier"):
            add("SKIRT TIER 2", 2)
        if o.get("straps"):
            add("STRAP", 2)
        return out

    if fam == "jumpsuit":
        add("BODICE FRONT", 2)
        add("BODICE BACK", 2)
        if sleeve != "none":
            add("BODICE SLEEVE", 2)
        add("TROUSER FRONT LEG", 2)
        add("TROUSER BACK LEG", 2)
        add("TROUSER WAISTBAND", 2)
        return out

    if fam in ("jacket", "coat"):
        add("FRONT", 2)
        add("BACK", 2)
        if sleeve != "none":
            add("SLEEVE", 2)
        if collar in ("shirt", "mandarin", "polo", "lapel", "shawl"):
            add("COLLAR", 2)
        elif collar == "band":
            add("NECK BAND", 2)
        if collar in ("lapel", "shawl"):
            add("FACING", 2)
        if sleeve != "none" and (hem == "band" or o.get("cuffs")):
            add("CUFF", 2)
        if o.get("hood"):
            add("HOOD SIDE", 2)
            add("HOOD CENTRE", 2)
        if pocket not in ("", "none"):
            add("POCKET", 2)
        return out

    if fam == "overalls":
        add("FRONT LEG", 2)
        add("BACK LEG", 2)
        add("WAISTBAND", 2)
        add("BIB", 1)
        add("STRAP", 2)
        add("STRAP TAB", 2)
        return out

    if fam == "poncho":
        add("PONCHO", 1)
        return out

    if fam == "sash":
        add("OBI SASH", 1)
        return out

    if fam == "slip":
        add("BODICE FRONT", 2)
        add("BODICE BACK", 2)
        if style == "half":
            add("ELASTIC WAIST", 2)
            return out
        add("SKIRT FRONT", 2)
        add("SKIRT BACK", 2)
        add("SKIRT WAISTBAND", 2)
        add("STRAP", 2)
        return out

    if fam == "bra":
        if style == "sports":                     # a soft bra: a shaped top
            add("FRONT", 2)
            add("BACK", 2)
            return out
        add("CUP", 2)
        if style == "strapless":
            add("BAND", 2)
        else:
            add("UNDERBAND", 2)
            add("STRAP", 2)
        if style in ("bralette", "tshirt", "training", "crop", ""):
            add("WING", 2)
        return out

    if fam == "inner_top":
        add("FRONT", 2)
        add("BACK", 2)
        if sleeve != "none":
            add("SLEEVE", 2)
        if o.get("straps"):
            add("STRAP", 2)
        if style in ("compression", "thermal", "long john"):
            add("GUSSET", 2)
            add("WAIST ELASTIC", 2)
        return out

    if fam == "inner_bottom":
        add("FRONT", 2)
        add("BACK", 2)
        if style != "thong":
            add("GUSSET", 2)
        add("WAIST ELASTIC", 2)
        return out

    return []


def _cite_corpus(corpus, family, garment_key):
    """Corpus entries that speak to this garment or its family, with URLs."""
    out = []
    key = (garment_key or "").lower()
    fam = (family or "").lower()
    for e in (corpus or {}).get("entries") or []:
        groups = {str(g).lower() for g in e.get("groups") or []}
        names = " ".join(str(x).lower() for x in e.get("garments") or [])
        if key and (key in names or key in str(e.get("id") or "").lower()):
            out.append(e)
        elif fam and fam in groups:
            out.append(e)
    return out


# --------------------------------------------------------------------------
# live reachability of every cited reference (the "web-connected" half)
# --------------------------------------------------------------------------
_PROBE_CACHE = {}


def probe(urls, timeout=4.0, limit=3):
    """HEAD/GET the cited references so a report can say they answered today."""
    out = []
    todo = [u for u in dict.fromkeys(urls) if u][:limit]
    for url in todo:
        hit = _PROBE_CACHE.get(url)
        if hit and time.time() - hit["at"] < 3600:
            out.append(dict(hit, cached=True))
            continue
        started = time.time()
        status, live = None, False
        try:
            req = urllib.request.Request(url, method="HEAD", headers={
                "User-Agent": "fitme-ai/1.0 (+pattern standards)"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", None)
                live = bool(status and 200 <= status < 400)
        except Exception as err:                        # noqa: BLE001
            status = f"{type(err).__name__}"
        row = {"url": url, "status": status, "live": live,
               "ms": int((time.time() - started) * 1000), "at": time.time()}
        _PROBE_CACHE[url] = row
        out.append(dict(row, cached=False))
    return out


def lookup(spec, garment_key=None, online=None, corpus=None, profiles=None,
           probe_live=None):
    """-> the standards document for one garment + size request."""
    corpus = corpus if corpus is not None else research.load_corpus()
    profiles = profiles if profiles is not None else research.load_profiles()
    key = (garment_key or spec.get("garment") or "").lower()
    family = str(spec.get("family") or "").lower()
    doc = {
        "schema": SCHEMA,
        "garment": spec.get("garment"),
        "garment_key": key,
        "size": spec.get("size"),
        "fabric": spec.get("fabric"),
        "family": family,
        "provider": "local_profile",
        "pieces": [],
        "callouts": list(BASE_CALLOUTS),
        "construction": {},
        "stitching": {},
        "hardware": {},
        "measurements": {},
        "parity": [],
        "sources": [],
    }

    prof = None
    name = None
    best = 0
    for gname, gprof in (profiles.get("garments") or {}).items():
        names = [gname.lower()] + [str(a).lower() for a in gprof.get("aliases") or []]
        for cand in names:
            if not cand or not key:
                continue
            score = 0
            if cand == key:
                score = 1000
            elif re.search(r"\b%s\b" % re.escape(cand), key):
                score = len(cand)             # whole words, most specific wins
            elif cand in key and len(cand) >= 6 and " " in cand:
                score = len(cand) - 1
            if not score:
                continue
            # a knit tee is not a woven shirt: no placket, collar stand or cuff
            if _is_knit_tee(key) and _is_knit_tee(cand) is False and \
                    re.search(r"shirt|oxford|flannel|poplin|chambray", cand):
                continue
            if score > best:                  # specificity, not dict order
                prof, name, best = gprof, gname, score
    if prof is not None:
        doc["provider"] = "garment_profile"
    fam_prof = (profiles.get("families") or {}).get(family) or {}
    if prof is None:
        prof = fam_prof
        doc["provider"] = "family_baseline"

    doc["pieces"] = [dict(p) for p in reorder_pieces(prof.get("pieces") or [])]
    if not doc["pieces"]:
        # no authored list: the family baseline still says what must be there
        doc["pieces"] = _baseline_pieces(family, spec)
        doc["provider"] = "family_baseline"
        doc["baseline"] = True
    doc["construction"] = dict(prof.get("construction") or {})
    doc["stitching"] = dict(prof.get("stitching") or fam_prof.get("stitching") or {})
    doc["hardware"] = dict(prof.get("hardware") or fam_prof.get("hardware") or {})
    doc["measurements"] = dict(prof.get("measurements")
                               or fam_prof.get("measurements") or {})
    if SLEEVELESS.search(key or ""):
        doc["pieces"] = [p for p in doc["pieces"]
                         if not re.search(r"SLEEVE|CUFF", str(p.get("name")), re.I)]
        doc["callouts"] = [c for c in doc["callouts"] if c not in ("SLEEVE", "CUFF")]
    doc["family"] = prof.get("family") or family
    doc["profile"] = name or f"{family}:family"
    parity = [p for p in PARITY.get(doc["family"], ())
              if not (SLEEVELESS.search(key or "") and "sleeve" in p[0].lower())]
    doc["parity"] = parity

    # callouts the stitching/hardware conventions imply — and this garment
    # actually carries.  A rivet callout belongs on a jean, not on any trouser;
    # a zip callout only when the sheet says the closure is a zip.
    st, hw = doc["stitching"], doc["hardware"]
    extra = _family_callouts(doc["family"], spec, st, hw)
    o = _opts(spec)
    closure = str(o.get("closure") or spec.get("closure") or "").lower()
    gname = str(spec.get("garment") or "").lower()
    fabric = str(spec.get("fabric") or "").lower()
    denim = bool(re.search(r"denim|jean|trucker|dungaree", gname + " " + fabric))
    if str(st.get("hem_style") or "").replace("_", " ").upper().startswith("TWIN"):
        extra.append("TWIN NEEDLE")
    if st.get("bar_tacks"):
        extra.append("BAR TACK")
    if hw.get("rivets") and denim:
        extra.append("RIVET")
    if (hw.get("shank_button") or hw.get("buttons")) and closure in ("button", "wrap"):
        extra.append("BUTTON")
    if hw.get("buttonhole") and closure in ("button", "wrap"):
        extra.append("BH")
    if "zip" in closure:
        extra.append("ZIP")
    doc["callouts"] = sorted({*doc["callouts"], *extra})

    # ---- web-connected: live provider first, then the cited corpus --------
    srcs = []
    if online is None:
        online = research.os.environ.get("FITME_RESEARCH_OFFLINE") != "1"
    if online:
        try:
            man = {"garment": spec.get("garment"), "family": family}
            hit = research._from_web(key or family, man,
                                     research.plan_queries(man))
            if hit and hit.get("sources"):
                srcs += [dict(s, used_for="live garment standards")
                         for s in hit["sources"]]
                doc["provider"] = "web"
                prof_live = hit.get("profile") or {}
                if prof_live.get("pieces") and not doc["pieces"]:
                    doc["pieces"] = [dict(p) for p in prof_live["pieces"]]
        except Exception:                               # noqa: BLE001
            pass
    for e in _cite_corpus(corpus, doc["family"], key):
        srcs.append({"id": e.get("id"), "title": e.get("title"),
                     "url": e.get("url"),
                     "used_for": "piece list / construction conventions"})
    if not srcs:
        srcs.append({"id": doc.get("profile"), "title": doc.get("profile"),
                     "url": None, "source": "local_profile",
                     "used_for": "fitme block baseline"})
    # de-duplicate by url/id
    seen, uniq = set(), []
    for s in srcs:
        k = (s.get("url") or "") + "|" + str(s.get("id"))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(s)
    doc["sources"] = uniq

    # real lookups: the cited references are fetched now, not just quoted
    if probe_live is None:
        probe_live = os.environ.get("FITME_WEB_PROBE") != "0"
    probes = probe([s.get("url") for s in uniq]) if probe_live else []
    live = [p for p in probes if p.get("live")]
    mode = "live" if (live or doc["provider"] == "web") else (
        "cited" if any(s.get("url") for s in uniq) else "local")
    doc["web"] = {"mode": mode, "probes": probes,
                  "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    doc["web_validated"] = bool(live) or doc["provider"] == "web"
    return doc


def reorder_pieces(pieces):
    """Base pieces first — a sheet reads front/back/band before the trims."""
    def key(p):
        n = str(p.get("name") or "").upper()
        rank = 0
        if "FRONT" in n or "BODICE" in n:
            rank = 1
        elif "BACK" in n:
            rank = 2
        elif "BAND" in n or "WAIST" in n:
            rank = 3
        else:
            rank = 4
        return (rank, n)
    return sorted(pieces, key=key)


def summary(doc):
    return {
        "schema": doc.get("schema"),
        "provider": doc.get("provider"),
        "profile": doc.get("profile"),
        "family": doc.get("family"),
        "web_validated": doc.get("web_validated"),
        "pieces": [f"{p.get('name')} x{p.get('cut') or 1}"
                   for p in doc.get("pieces") or []],
        "callouts": doc.get("callouts"),
        "sources": [{"title": s.get("title"), "url": s.get("url")}
                    for s in doc.get("sources") or []],
    }
