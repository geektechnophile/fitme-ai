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

# Extra callouts a family's construction implies.
FAMILY_CALLOUTS = {
    "pant": ("TWIN NEEDLE", "BAR TACK", "RIVET", "ZIP", "BH", "WAISTBAND"),
    "top": ("TOPSTITCH", "BUTTON", "BH", "COLLAR", "SLEEVE"),
    "dress": ("TOPSTITCH", "WAIST", "ZIP", "HEM"),
    "skirt": ("ZIP", "WAISTBAND", "HEM"),
    "jumpsuit": ("ZIP", "BUTTON", "HEM", "SLEEVE"),
    "jacket": ("ZIP", "BUTTON", "BH", "LINING", "SLEEVE"),
    "coat": ("BUTTON", "BH", "LINING"),
    "vest": ("BUTTON", "BH", "HEM"),
    "cardigan": ("BUTTON", "BH", "HEM"),
    "nightwear": ("BUTTON", "HEM", "SLEEVE"),
    "innerwear": ("ELASTIC", "HEM", "STRETCH"),
}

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


# A family baseline is still a standards statement: what any pant / top / skirt
# must carry even when the garment itself has no authored profile.
FAMILY_PIECES = {
    "pant": [("FRONT LEG", 2), ("BACK LEG", 2), ("WAISTBAND", 2),
             ("POCKET BAG", 2), ("BACK POCKET", 2), ("BELT LOOP", 6),
             ("FLY PIECE", 1)],
    "top": [("FRONT", 2), ("BACK", 2), ("SLEEVE", 2), ("COLLAR", 2),
            ("CUFF", 2)],
    "dress": [("BODICE FRONT", 2), ("BODICE BACK", 2), ("BODICE SLEEVE", 2),
              ("SKIRT FRONT", 2), ("SKIRT BACK", 2), ("WAISTBAND", 2)],
    "skirt": [("SKIRT FRONT", 2), ("SKIRT BACK", 2), ("WAISTBAND", 2)],
    "jacket": [("FRONT", 2), ("BACK", 2), ("SLEEVE", 2), ("COLLAR", 2),
               ("FACING", 2)],
    "coat": [("FRONT", 2), ("BACK", 2), ("SLEEVE", 2), ("COLLAR", 2),
             ("FACING", 2)],
    "jumpsuit": [("FRONT", 2), ("BACK", 2), ("SLEEVE", 2), ("WAISTBAND", 2)],
    "vest": [("FRONT", 2), ("BACK", 2), ("FACING", 2)],
}


# garments that are cut without sleeves — the baseline must not ask for one
SLEEVELESS = re.compile(
    r"waistcoat|\bvest\b|tank|camisole|\bslip\b|corset|bustier|tube top|"
    r"bandeau|halter|pinafore apron|sleeveless|gilet|bolero shrug",
    re.I)


def _family_pieces(family):
    return [{"name": n, "cut": c, "baseline": True}
            for n, c in FAMILY_PIECES.get(str(family or "").lower(), ())]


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
    for gname, gprof in (profiles.get("garments") or {}).items():
        aliases = [str(a).lower() for a in gprof.get("aliases") or []]
        if key and (key == gname.lower() or key in aliases or
                    any(a in key or key in a for a in aliases)):
            prof, name = gprof, gname
            break
    fam_prof = (profiles.get("families") or {}).get(family) or {}
    if prof is None:
        prof = fam_prof
        doc["provider"] = "family_baseline"

    doc["pieces"] = [dict(p) for p in reorder_pieces(prof.get("pieces") or [])]
    if not doc["pieces"]:
        # no authored list: the family baseline still says what must be there
        doc["pieces"] = _family_pieces(family)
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

    # callouts the stitching/hardware conventions imply
    st, hw = doc["stitching"], doc["hardware"]
    extra = list(FAMILY_CALLOUTS.get(doc["family"], ()))
    if str(st.get("hem_style") or "").replace("_", " ").upper().startswith("TWIN"):
        extra.append("TWIN NEEDLE")
    if st.get("bar_tacks"):
        extra.append("BAR TACK")
    if hw.get("rivets"):
        extra.append("RIVET")
    if hw.get("shank_button") or hw.get("buttons"):
        extra.append("BUTTON")
    if hw.get("buttonhole"):
        extra.append("BH")
    if "zip" in str(hw.get("fly") or hw.get("closure") or "").lower():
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
