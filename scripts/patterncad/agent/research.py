"""
Node 0 — Web Reference & Construction Researcher
================================================

Runs *before* the parser / assembly mapper and answers one question: does the
draft in hand already carry the construction facts this garment type needs?

It is triggered when

* the garment type is not described in ``default_material_profiles.json``, or
* the parsed manifest is missing construction facts the garment's family
  expects (seam / topstitch conventions, hardware placement, piece breakdown),
  or
* the target size has no baseline measurement (``W32``/``L32``, ``M`` …).

Permitted research scope — structured apparel facts only:

    piece list + cut quantities · visible front/back construction (yokes,
    darts, pleats, pockets, fly, plackets, collars, cuffs) · topstitch paths,
    bar tacks, rivets, buttons, hem types · baseline measurements and grading
    increments for the target size.

Grounding rules enforced here:

* every fact is tagged ``"source": "web_research_baseline"`` and keeps the URL
  of the reference it came from;
* **no images and no drawings are ever stored or reused** — pages are reduced
  to text, image tags are stripped, and only numbers / vocabularies survive;
* facts never overwrite something the drafter measured from the sheet; they only
  fill what is missing, and they feed the parametric drafter and the SVG
  renderer (``assembly``) rather than replacing them with traced artwork;
* results are cached per garment type in ``reference-research.json`` so the
  same type is not researched twice.

Providers, in order: a live search/fetch provider (``FITME_RESEARCH_ENDPOINT``,
JSON or HTML), then the versioned corpus of cited references
(``web_reference_corpus.json``), then nothing — in which case the gaps are
reported instead of being invented.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import time
import urllib.parse
import urllib.request

SCHEMA = "fitme.reference-research/1"
SOURCE_TAG = "web_research_baseline"

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILES_PATH = os.path.join(HERE, "default_material_profiles.json")
CORPUS_PATH = os.path.join(HERE, "web_reference_corpus.json")
CACHE_NAME = "reference-research.json"

DEFAULT_TTL_DAYS = 30
HTTP_TIMEOUT = 6.0
MAX_PAGE_CHARS = 60000

# ---------------------------------------------------------------- scope ----
# Only these structured fact groups may enter a profile (permitted scope).
SCOPE = ("pieces", "construction", "stitching", "hardware", "measurements",
         "grading")

# feature keys that are additive (the local parse cannot express them at all)
ADDITIVE = {
    "front_yoke", "lapel", "lining", "canvas", "shoulder_pads", "vents",
    "side_slits", "overlap", "placket", "collar", "cuffs", "hood", "pleats",
    "darts", "flap_pockets", "chest_pocket", "two_piece_sleeve", "ties",
    "drawcord", "rib_cuffs", "rib_hem", "rectangular_panels", "side_panels",
}
# counts that may be filled only when the local draft shows no evidence at all
COUNTED = ("buttons", "buttonhole", "cuff_buttons", "rivets", "bar_tacks",
           "zipper_stops", "belt_loops", "back_pockets", "vents", "darts",
           "pleats", "side_slits", "lapel_buttonhole", "eyelets")

_NORM = re.compile(r"[^a-z0-9]+")


def _norm(text):
    return _NORM.sub(" ", str(text or "").lower()).strip()


def _today():
    return _dt.date.today().isoformat()


def _now():
    return int(time.time())


# --------------------------------------------------------------- inputs ----
def load_json(path, default=None):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default if default is not None else {}


def load_profiles(path=None):
    return load_json(path or PROFILES_PATH, {})


def load_corpus(path=None):
    return load_json(path or CORPUS_PATH, {"entries": []})


def cache_path(out_dir=None):
    env = os.environ.get("FITME_RESEARCH_CACHE")
    if env:
        return env
    if out_dir:
        return os.path.join(out_dir, CACHE_NAME)
    root = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    return os.path.join(root, "patterns", CACHE_NAME)


def load_cache(path=None):
    doc = load_json(path or cache_path(), {})
    if doc.get("schema") != SCHEMA:
        return {"schema": SCHEMA, "generated": _today(), "profiles": {},
                "runs": []}
    doc.setdefault("profiles", {})
    doc.setdefault("runs", [])
    return doc


def _ttl_days():
    try:
        return float(os.environ.get("FITME_RESEARCH_TTL_DAYS", DEFAULT_TTL_DAYS))
    except ValueError:
        return float(DEFAULT_TTL_DAYS)


# ---------------------------------------------------------------- lookup ---
def garment_key(meta=None, man=None):
    """Stable key for a garment type: 'Double-Breasted Blazer' -> 'double breasted blazer'."""
    man = man or {}
    for cand in (man.get("garment"), (meta or {}).get("garment"),
                 (meta or {}).get("garment_key"), (meta or {}).get("title"),
                 man.get("family")):
        key = _norm(cand)
        if key:
            return key
    return "garment"


def _profile_for(key, profiles):
    """Local profile whose alias list matches *key* (longest alias wins)."""
    best = None
    for name, prof in (profiles.get("garments") or {}).items():
        for alias in [name] + list(prof.get("aliases") or []):
            a = _norm(alias)
            if not a:
                continue
            if a == key or a in key.split() and len(a) > 3:
                score = len(a)
                if a == key:
                    score += 100
                if best is None or score > best[0]:
                    best = (score, name, prof, a)
            elif key.startswith(a + " ") or key.endswith(" " + a):
                score = len(a) + 20
                if best is None or score > best[0]:
                    best = (score, name, prof, a)
    return (best[1], best[2]) if best else (None, None)


def _family(profiles, family):
    return ((profiles.get("families") or {}).get(family) or {})


# --------------------------------------------------------------- trigger ---
def _size_tokens(man):
    """['W32', 'L32'] / ['M'] from the manifest size string."""
    return re.findall(r"[A-Z]{0,2}\d{2,3}|[A-Z]{1,3}\b", str(man.get("size") or "").upper())


def _blank(v):
    return v is None or v == "" or v == [] or v is False


def _evidence(man, key):
    """Does the sheet itself show evidence for *key* (cue or piece kind)?"""
    toks = [t for t in str(key).split("_") if len(t) > 2]
    names = " ".join((e.get("name") or "").upper() for e in man.get("pieces") or [])
    cues = " ".join((c.get("kind") or "") for c in man.get("cues") or [])
    if toks:
        phrase = " ".join(toks).upper()
        last = toks[-1].upper()
        if phrase in names or last in names or last.lower() in cues:
            return True
    wants = {
        "buttonhole": ("buttonhole", "waistband"),
        "buttons": ("buttonhole", "waistband"),
        "cuff_buttons": ("cuff",),
        "rivets": ("rivet", "coin_pocket"),
        "bar_tacks": ("bar_tack", "back_pocket"),
        "zipper_stops": ("zip_stop",),
        "belt_loops": ("belt_loop",),
        "back_pockets": ("back_pocket",),
        "vents": ("vent",),
    }.get(key, (key,))
    kinds = {e.get("kind") for e in man.get("pieces") or []}
    cues = {c.get("kind") for c in man.get("cues") or []}
    return any(w in kinds or w in cues for w in wants)


def needs_research(man, profiles=None):
    """-> (bool, reasons[]) — the automatic trigger condition.

    A type we already know is only re-researched when the sheet itself is thin:
    fewer than three pieces, no make-up cues at all, or a size the local chart
    cannot express. An unknown type always triggers.
    """
    profiles = profiles if profiles is not None else load_profiles()
    key = garment_key(None, man)
    family = man.get("family") or ""
    reasons = []

    name, prof = _profile_for(key, profiles)
    eff_family = (prof or {}).get("family") or family
    fam = _family(profiles, eff_family)
    feats = man.get("features") or {}
    pieces = man.get("pieces") or []
    cues = man.get("cues") or []

    if prof is None:
        reasons.append({
            "kind": "garment_type_unknown",
            "detail": f"{key!r} is not described in default_material_profiles.json",
        })
    else:
        if len(pieces) < 3:
            reasons.append({
                "kind": "piece_breakdown_missing",
                "detail": f"{len(pieces)} piece(s) parsed for {key!r}",
            })
        if not cues and not any(feats.get(k) for k in
                                ("waistband", "back_yoke", "fly_j_stitch",
                                 "coin_pocket", "pocket_opening", "rivets",
                                 "belt_loops", "cb_seam", "buttonhole")):
            reasons.append({
                "kind": "construction_under_specified",
                "detail": "no seam / topstitch / hardware cue on the sheet",
            })

    # size baseline for the target size
    toks = _size_tokens(man)
    meas = ((prof or {}).get("measurements") or fam.get("measurements") or {})
    tables = {k: v for k, v in meas.items() if isinstance(v, dict)}
    if toks and tables and not any(t in v for t in toks for v in tables.values()):
        reasons.append({"kind": "size_baseline_missing",
                        "detail": f"no baseline measurements for {', '.join(toks)}"})

    return bool(reasons), reasons


def plan_queries(man, reasons=None):
    """Structured research queries — one per permitted fact group."""
    key = garment_key(None, man)
    cat = _norm(man.get("category")) or "garment"
    aud = _norm(man.get("audience"))
    size = man.get("size") or ""
    base = " ".join(x for x in (aud, key) if x).strip() or key
    return [
        {"id": "pieces", "want": "pieces",
         "q": f"{base} pattern pieces list cut quantities {cat}"},
        {"id": "construction", "want": "construction",
         "q": f"{base} construction details yoke darts pleats pockets placket collar cuff"},
        {"id": "stitching", "want": "stitching",
         "q": f"{base} topstitch seam allowance bar tack hem stitch specification"},
        {"id": "hardware", "want": "hardware",
         "q": f"{base} button placement rivets zipper hardware spec"},
        {"id": "measurements", "want": "measurements",
         "q": f"{base} size {size} measurement chart rise inseam chest".strip()},
        {"id": "grading", "want": "grading",
         "q": f"{base} size grading increments chart"},
    ]


# ------------------------------------------------------------- providers ---
_IMG = re.compile(r"<(img|image|picture|figure|svg)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)\b.*?</\1>", re.I | re.S)


def strip_html(html):
    """Page -> plain text. Images are removed, never stored (grounding rule)."""
    text = _SCRIPT.sub(" ", html or "")
    text = _IMG.sub(" ", text)
    text = _TAG.sub(" ", text)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&#39;", "'"))
    return " ".join(text.split())[:MAX_PAGE_CHARS]


def http_search(query, timeout=HTTP_TIMEOUT):
    """Live provider. Endpoint template via FITME_RESEARCH_ENDPOINT ({q} = query).

    Set FITME_RESEARCH_OFFLINE=1 to skip the network entirely.
    """
    if os.environ.get("FITME_RESEARCH_OFFLINE") == "1":
        return {"ok": False, "error": "offline (FITME_RESEARCH_OFFLINE=1)",
                "results": []}
    tpl = os.environ.get("FITME_RESEARCH_ENDPOINT")
    if not tpl:
        return {"ok": False, "error": "no FITME_RESEARCH_ENDPOINT configured",
                "results": []}
    url = tpl.replace("{q}", urllib.parse.quote_plus(query))
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "fitme-ai-research/1 (+pattern agent)",
            "Accept": "application/json, text/html",
        })
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_PAGE_CHARS * 2).decode("utf-8", "replace")
        ctype = resp.headers.get("Content-Type", "")
    except Exception as err:                            # noqa: BLE001
        return {"ok": False, "error": f"{type(err).__name__}: {err}",
                "results": []}
    results = []
    if "json" in ctype or raw.lstrip().startswith(("{", "[")):
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for item in (data.get("results") or data.get("items") or []):
                if isinstance(item, dict) and item.get("url"):
                    results.append({"title": item.get("title") or "",
                                    "url": item["url"],
                                    "text": strip_html(item.get("text")
                                                       or item.get("snippet") or "")})
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("url"):
                    results.append({"title": item.get("title") or "",
                                    "url": item["url"],
                                    "text": strip_html(item.get("text") or "")})
    else:
        text = strip_html(raw)
        for m in re.finditer(r'href="(https?://[^"]+)"', raw):
            results.append({"title": "", "url": m.group(1), "text": text})
    return {"ok": bool(results), "results": results[:6],
            "error": None if results else "no results parsed"}


def fetch_text(url, timeout=HTTP_TIMEOUT):
    if os.environ.get("FITME_RESEARCH_OFFLINE") == "1":
        return ""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "fitme-ai-research/1 (+pattern agent)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return strip_html(resp.read(MAX_PAGE_CHARS * 2).decode("utf-8", "replace"))
    except Exception:                                   # noqa: BLE001
        return ""


def corpus_hits(key, man=None, corpus=None):
    """Cited corpus entries whose garment keys match the garment in hand."""
    corpus = corpus if corpus is not None else load_corpus()
    family = (man or {}).get("family") or ""
    hits = []
    for entry in corpus.get("entries") or []:
        keys = [_norm(k) for k in entry.get("garment_keys") or []]
        score = 0
        for k in keys:
            if not k:
                continue
            if k == key:
                score = max(score, 100 + len(k))
            elif key.startswith(k) or key.endswith(k) or f" {k} " in f" {key} ":
                score = max(score, 40 + len(k))
            elif k in key:
                score = max(score, 20 + len(k))
        if score:
            hits.append((score, entry))
    hits.sort(key=lambda h: -h[0])
    return [e for _s, e in hits]


# ------------------------------------------------------------- extraction --
_KW_CONSTRUCTION = {
    "back_yoke": r"back\s+yoke|yoke across the (?:shoulders|back)",
    "front_yoke": r"front\s+yoke",
    "lapel": r"lapel",
    "collar": r"collar",
    "placket": r"placket",
    "cuffs": r"cuff",
    "overlap": r"overlap",
    "lining": r"lin(?:ing|ed)",
    "canvas": r"canvas",
    "shoulder_pads": r"shoulder\s+pad",
    "two_piece_sleeve": r"two\s+pieces?,\s+a\s+wide\s+top\s+sleeve|top\s+sleeve.*under\s+sleeve",
    "side_slits": r"side\s+slit",
    "rectangular_panels": r"rectangular\s+panel",
    "vents": r"\bvents?\b",
    "pleats": r"pleat",
    "darts": r"\bdarts?\b",
}
_KW_STITCH = {
    "twin_needle": r"twin\s+needle",
    "two_row": r"two\s+rows?",
    "bar_tacks": r"bar\s*tack",
    "coverstitch": r"cover\s*stitch",
    "flat_fell": r"flat[- ]fell",
}
_MEASURE_KW = {
    "collar_width_cm": r"collar\s+(?:width|is)\s*(?:is\s*)?(\d+(?:\.\d+)?)\s*cm",
    "placket_width_cm": r"placket\s+(?:is\s*)?(?:about\s*)?(\d+(?:\.\d+)?)\s*(?:-|to)?\s*(\d+(?:\.\d+)?)?\s*cm\s+wide",
    "placket_length_cm": r"placket\s+.{0,24}?(\d+(?:\.\d+)?)\s*(?:-|to)?\s*(\d+(?:\.\d+)?)?\s*cm\s+long",
    "side_slit_length_cm": r"(?:side\s+slit|make\s+it).{0,40}?(\d+(?:\.\d+)?)\s*(?:-|to)?\s*(\d+(?:\.\d+)?)?\s*cm\s+long",
    "yoke_drop_cm": r"(\d+(?:\.\d+)?)\s*(?:-\s*(\d+(?:\.\d+)?)\s*)?cm\)?\s+below\s+the\s+back\s+neck",
    "panel_width_cm": r"about\s+(\d+(?:\.\d+)?)\s+centimetres?\s+wide",
}


def extract_facts(text):
    """Deterministic extraction of structured apparel facts from page text."""
    t = " ".join(str(text or "").split())
    low = t.lower()
    out = {"pieces": [], "construction": {}, "stitching": {}, "hardware": {},
           "measurements": {}, "grading": {}}
    if not t:
        return out

    piece_re = (r"\b((?:[A-Z][A-Z0-9/&'’().-]*)(?:[ -][A-Z0-9/&'’().-]+){0,3})"
                r"\s*(?:\([^)]*\))?\s*[-–—:]?\s*CUT\s*(?:QTY\s*)?(\d{1,2})\b")
    for m in re.finditer(piece_re, t):
        name = re.sub(r"[\s\-–—:]+$", "", " ".join(m.group(1).split()))
        if len(name) < 3 or name in ("CUT", "THE", "AND"):
            continue
        qty = int(m.group(2))
        if not any(p["name"] == name for p in out["pieces"]):
            out["pieces"].append({"name": name, "cut": qty,
                                  "confidence": 0.9})

    for key, pat in _KW_CONSTRUCTION.items():
        if re.search(pat, low):
            out["construction"][key] = True
    if re.search(r"double[- ]breasted", low):
        out["construction"]["closure"] = "double_breasted"
        out["hardware"]["button_columns"] = 2
    if re.search(r"single[- ]breasted", low):
        out["construction"]["closure"] = "single_breasted"
        out["hardware"]["button_columns"] = 1
    if re.search(r"chest\s+pocket|welt\s+chest", low):
        out["construction"]["chest_pocket"] = 1
    if re.search(r"flap\s+(?:double-)?welt|flap\s+pocket", low):
        out["construction"]["flap_pockets"] = 2
    if re.search(r"two\s+back\s+vents", low):
        out["construction"]["vents"] = 2

    for key, pat in _KW_STITCH.items():
        if re.search(pat, low):
            out["stitching"][key] = True
    m = re.search(r"(\d(?:\.\d)?)\s*mm\s+(?:topstitch|top-stitch|stitch)", low) or \
        re.search(r"(?:topstitch|stitch)\w*\s*(?:at\s*)?(\d(?:\.\d)?)\s*mm", low)
    if m:
        out["stitching"]["topstitch_mm"] = float(m.group(1))

    for key, pat in _MEASURE_KW.items():
        m = re.search(pat, low)
        if m:
            vals = [float(g) for g in m.groups() if g]
            if vals:
                out["measurements"][key] = round(sum(vals) / len(vals), 2)

    m = re.search(r"(\d+)\s*[- ]button", low)
    if m:
        out["hardware"]["buttons"] = int(m.group(1))
    m = re.search(r"(\d+)\s+buttons?\s+on\s+each\s+(?:sleeve\s+)?cuff", low)
    if m:
        out["hardware"]["cuff_buttons"] = int(m.group(1))
    if "rivet" in low:
        out["hardware"].setdefault("rivets", 6)
    m = re.search(r"(\d+)\s+buttonholes?", low)
    if m:
        out["hardware"]["buttonhole"] = int(m.group(1))
    elif "buttonhole" in low:
        out["hardware"].setdefault("buttonhole", 1)

    for m in re.finditer(r"\bW(\d{2})\b\s*(?:=|:)?\s*(?:is\s*)?(\d{2,3})\s*cm", t):
        out["measurements"].setdefault("waist_cm_for", {})[f"W{m.group(1)}"] = \
            float(m.group(2))
    for m in re.finditer(r"\bL(\d{2})\b\s*(?:=|:)?\s*(?:is\s*)?(\d{2,3})\s*cm", t):
        out["measurements"].setdefault("inseam_cm_for", {})[f"L{m.group(1)}"] = \
            float(m.group(2))
    for m in re.finditer(r"flat waist\s+(\d+(?:\.\d+)?)\s*cm", low):
        out["measurements"].setdefault("flat_waist_cm_for", {})["W32"] = \
            float(m.group(1))
    return out


def _dedupe(sources):
    seen, out = set(), []
    for s in sources:
        key = (s.get("url") or "") + "|" + str(s.get("id"))
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def _merge_facts(parts):
    """Merge extracted/curated fact dicts; first writer wins per field."""
    out = {k: {} for k in SCOPE}
    out["pieces"] = []
    for part in parts:
        for group in SCOPE:
            val = (part or {}).get(group)
            if not val:
                continue
            if group == "pieces":
                for piece in val:
                    if not any(p["name"] == piece["name"] for p in out["pieces"]):
                        out["pieces"].append(dict(piece))
            elif isinstance(val, dict):
                for k, v in val.items():
                    if k not in out[group] or _blank(out[group][k]):
                        out[group][k] = v
    return out


# ---------------------------------------------------------------- profile --
def _details(profile):
    """Renderer-ready primitives (millimetres) derived from researched facts."""
    c = profile.get("construction") or {}
    h = profile.get("hardware") or {}
    m = profile.get("measurements") or {}
    d = {}

    cols = h.get("button_columns")
    if not cols and c.get("closure") == "double_breasted":
        cols = 2
    if cols and h.get("buttons"):
        d["buttons"] = {"columns": int(cols), "count": int(h["buttons"]),
                        "button_mm": float(h.get("button_mm") or 20.0)}
    elif h.get("buttons") and c.get("placket"):
        d["buttons"] = {"columns": 1, "count": int(h["buttons"]),
                        "button_mm": float(h.get("button_mm") or 11.0)}

    pockets = []
    if c.get("chest_pocket"):
        pockets.append({"style": "welt", "count": 1, "note": "chest"})
    if c.get("flap_pockets"):
        pockets.append({"style": "flap", "count": int(c["flap_pockets"])})
    if h.get("cuff_buttons"):
        d["cuff_buttons"] = int(h["cuff_buttons"])
    if pockets:
        d["pockets"] = pockets

    for key in ("yoke_drop_cm", "placket_width_cm", "placket_length_cm",
                "side_slit_length_cm", "side_slit_start_cm", "overlap_width_cm",
                "collar_width_cm"):
        if c.get(key) is not None:
            d[key] = float(c[key])
    if c.get("vents"):
        d["vents"] = int(c["vents"])
    if c.get("darts"):
        d["darts"] = int(c["darts"])
    if c.get("pleats"):
        d["pleats"] = int(c["pleats"])
    if c.get("side_slits"):
        d["side_slits"] = int(c["side_slits"]) if isinstance(
            c["side_slits"], int) else 2
    if c.get("overlap"):
        d["overlap"] = True
    if c.get("lapel"):
        d["lapel"] = True
    if c.get("front_yoke"):
        d["front_yoke"] = True
    if c.get("back_yoke"):
        d["back_yoke"] = True
    if m.get("neck_drop_front_cm"):
        d["neck_drop_front_cm"] = float(m["neck_drop_front_cm"])
    return d


def _feature_map(profile):
    """Researched facts -> manifest feature keys (only unambiguous ones)."""
    c = profile.get("construction") or {}
    h = profile.get("hardware") or {}
    out = {}
    if c.get("back_yoke"):
        out["back_yoke"] = True
    if c.get("front_yoke"):
        out["front_yoke"] = True
    if c.get("fly"):
        out["fly_j_stitch"] = True
    if c.get("waistband"):
        out["waistband"] = True
    if c.get("coin_pocket"):
        out["coin_pocket"] = True
    if c.get("cb_seam"):
        out["cb_seam"] = True
    if c.get("pocket_opening"):
        out["pocket_opening"] = True
    if c.get("back_pockets"):
        out["back_pockets"] = int(c["back_pockets"])
    if c.get("belt_loops"):
        out["belt_loops"] = int(c["belt_loops"])
    if h.get("rivets"):
        out["rivets"] = True
    if h.get("buttons"):
        out["buttonhole"] = int(h.get("buttonhole") or h["buttons"])
    if (profile.get("stitching") or {}).get("two_row"):
        out["two_row_stitch"] = True
    if (profile.get("stitching") or {}).get("twin_needle"):
        out["hem_twin_needle"] = True
    if (profile.get("stitching") or {}).get("topstitch_mm"):
        out["stitch_mm"] = [float(profile["stitching"]["topstitch_mm"])]
    if (profile.get("stitching") or {}).get("bar_tacks"):
        out["bar_tacks"] = True
    return out


# ------------------------------------------------------------------ node ---
def _from_corpus(key, man, corpus):
    hits = corpus_hits(key, man, corpus)
    if not hits:
        return None
    used, parts, sources = [], [], []
    for entry in hits[:3]:
        extracted = entry.get("facts") or extract_facts(entry.get("text"))
        parts.append(extracted)
        sources.append({
            "id": entry.get("id"),
            "title": entry.get("title"),
            "url": entry.get("url"),
            "publisher": entry.get("publisher") or "",
            "source": SOURCE_TAG,
            "retrieved": entry.get("retrieved") or _today(),
            "groups": [g for g in SCOPE if (extracted or {}).get(g)],
        })
        used.append(entry.get("id"))
    profile = _merge_facts(parts)
    return {"profile": profile, "sources": _dedupe(sources),
            "provider": "corpus", "entry_ids": used}


def _from_local(name, prof):
    """Last resort: the garment's own local material profile.

    Used when the sheet is thin (no cues, no breakdown) but the garment type is
    one we already describe locally — the facts are ours, not a web claim, so
    they are tagged ``local_profile`` and never masquerade as research.
    """
    profile = {g: (dict(prof.get(g) or {}) if g != "pieces"
                   else [dict(p) for p in prof.get("pieces") or []])
               for g in SCOPE}
    src = {"id": f"local:{name}", "title": f"{name} — fitme material profile",
           "url": None, "source": "local_profile", "retrieved": _today(),
           "groups": [g for g in SCOPE if profile.get(g)]}
    return {"profile": profile, "sources": [src], "provider": "local_profile",
            "entry_ids": [src["id"]]}


def _from_web(key, man, queries):
    """Live provider: search, fetch, strip to text, extract structured facts."""
    parts, sources, errs = [], [], []
    for q in queries:
        res = http_search(q["q"])
        if not res.get("ok"):
            errs.append(res.get("error") or "no results")
            break
        for hit in res["results"][:2]:
            text = hit.get("text") or fetch_text(hit["url"])
            facts = extract_facts(text)
            if not any(facts[g] for g in SCOPE):
                continue
            parts.append(facts)
            sources.append({"id": hit["url"], "title": hit.get("title") or "",
                            "url": hit["url"], "source": SOURCE_TAG,
                            "retrieved": _today(),
                            "groups": [g for g in SCOPE if facts.get(g)]})
        if len(sources) >= 3:
            break
    if not parts:
        return {"error": "; ".join(errs) or "no structured facts found"}
    return {"profile": _merge_facts(parts), "sources": _dedupe(sources),
            "provider": "web", "entry_ids": [s["id"] for s in sources]}


def research(meta=None, man=None, stem=None, *, force=False, online=None,
             profiles=None, corpus=None, cache=None, out_dir=None,
             write=True, fetch=True):
    """Run node 0. -> reference-research document (dict).

    ``force``  research even when the local profile looks complete
    ``online`` False / None -> follow FITME_RESEARCH_OFFLINE; ``fetch`` False
    disables the live search provider without touching the environment
    ``cache``  a loaded cache document (else read from disk)
    """
    meta = meta or {}
    man = man or {}
    stem = stem or man.get("stem") or meta.get("stem") or "flat"
    profiles = profiles if profiles is not None else load_profiles()
    corpus = corpus if corpus is not None else load_corpus()
    cache = cache if cache is not None else load_cache(cache_path(out_dir))

    key = garment_key(meta, man)
    fam = man.get("family") or ""
    triggered, reasons = needs_research(man, profiles)
    local_name, local_prof = _profile_for(key, profiles)
    doc = {
        "schema": SCHEMA,
        "source": SOURCE_TAG,
        "stem": stem,
        "garment": man.get("garment") or meta.get("garment") or key,
        "garment_key": key,
        "family": fam or (local_prof or {}).get("family") or "",
        "generated": _today(),
        "triggered": bool(triggered or force),
        "forced": bool(force),
        "reasons": reasons,
        "local_profile": local_name,
        "queries": plan_queries(man) if (triggered or force) else [],
        "provider": "none",
        "cached": False,
        "stale": False,
        "error": None,
        "sources": [],
        "profile": {},
        "details": {},
        "filled": {},
    }
    if not triggered and not force:
        doc["provider"] = "local_profile"
        return doc

    # ---- cache: same garment type, researched recently
    hit = (cache.get("profiles") or {}).get(key)
    ttl = _ttl_days()
    if hit and not force:
        age_days = (_now() - float(hit.get("cached_at") or 0)) / 86400.0
        if age_days <= ttl and hit.get("profile"):
            doc.update({k: hit.get(k) for k in
                        ("profile", "sources", "provider", "details")})
            doc["cached"] = True
            doc["cached_at"] = hit.get("cached_at")
            doc["profile"]["source"] = SOURCE_TAG
            return _finish(doc, cache, out_dir, write)

    # ---- provider 1: live web (search + fetch + extract)
    online = (os.environ.get("FITME_RESEARCH_OFFLINE") != "1") if online is None \
        else bool(online)
    result = None
    if online and fetch:
        result = _from_web(key, man, doc["queries"])
        if result.get("error"):
            doc["error"] = f"web provider: {result['error']}"
            result = None

    # ---- provider 2: cited corpus
    if result is None:
        result = _from_corpus(key, man, corpus)
        if result is None:
            doc["error"] = (doc["error"] + "; " if doc["error"] else "") + \
                "no cited reference for this garment type"

    # ---- provider 3: our own local profile for a thin sheet
    if result is None and local_prof is not None:
        result = _from_local(local_name, local_prof)
        doc["error"] = (doc["error"] + "; " if doc["error"] else "") + \
            "filled from the local material profile"

    if result:
        doc["profile"] = result["profile"]
        doc["profile"]["source"] = (SOURCE_TAG
                                    if result["provider"] != "local_profile"
                                    else "local_profile")
        doc["sources"] = result["sources"]
        doc["provider"] = result["provider"]
        doc["details"] = _details(result["profile"])
    return _finish(doc, cache, out_dir, write)


def _finish(doc, cache, out_dir, write):
    if doc.get("profile") and not doc.get("cached"):
        (cache.setdefault("profiles", {}))[doc["garment_key"]] = {
            "schema": SCHEMA,
            "source": SOURCE_TAG,
            "garment_key": doc["garment_key"],
            "family": doc["family"],
            "provider": doc["provider"],
            "cached_at": _now(),
            "retrieved": doc["generated"],
            "sources": doc["sources"],
            "profile": doc["profile"],
            "details": doc.get("details") or _details(doc["profile"]),
        }
    run = {"stem": doc["stem"], "garment_key": doc["garment_key"],
           "triggered": doc["triggered"], "provider": doc["provider"],
           "cached": doc.get("cached", False),
           "sources": len(doc.get("sources") or []),
           "filled": sorted((doc.get("filled") or {}).keys()),
           "at": doc["generated"]}
    cache.setdefault("runs", []).append(run)
    cache["runs"] = cache["runs"][-200:]
    cache["schema"] = SCHEMA
    cache["updated"] = _today()
    cache.setdefault("generated", _today())
    if write:
        path = cache_path(out_dir)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump(cache, fh, indent=2)
        except OSError:
            pass
    return doc


# ------------------------------------------------------------------ apply --
def apply(man, doc):
    """Fill the manifest from researched facts. -> new manifest (and doc.filled).

    Only *missing* facts are filled: anything the sheet itself shows, or that
    the drafter measured, always wins over a researched baseline.
    """
    man = dict(man or {})
    man["features"] = dict(man.get("features") or {})
    man["research"] = {
        "schema": doc.get("schema"),
        "triggered": bool(doc.get("triggered")),
        "provider": doc.get("provider"),
        "garment_key": doc.get("garment_key"),
        "source": ("local_profile" if doc.get("provider") == "local_profile"
                   else SOURCE_TAG) if doc.get("profile") else None,
        "cached": bool(doc.get("cached")),
        "reasons": doc.get("reasons") or [],
        "sources": doc.get("sources") or [],
        "filled": {},
        "error": doc.get("error"),
    }
    profile = doc.get("profile") or {}
    if not profile:
        return man
    srcs = doc.get("sources") or []
    urls = [s.get("url") for s in srcs if s.get("url")]
    ref = urls[0] if urls else None
    origin = ("local_profile" if doc.get("provider") == "local_profile"
              else SOURCE_TAG)
    filled = {}
    for key, val in _feature_map(profile).items():
        cur = man["features"].get(key)
        if key in ADDITIVE:
            ok = _blank(cur) or cur is False
        elif key in COUNTED:
            ok = _blank(cur) and not _evidence(man, key)
        else:
            ok = _blank(cur)
        if ok:
            man["features"][key] = val
            filled[key] = {"value": val, "source": origin, "url": ref}
    man["research"]["filled"] = filled
    man["research"]["origin"] = origin
    man["researched_details"] = doc.get("details") or _details(profile)
    man["researched_pieces"] = [
        dict(p, source=origin, url=ref) for p in profile.get("pieces") or []
    ]
    doc["filled"] = filled
    return man


def summary(doc, man=None):
    """Compact block for the QA report / API payload."""
    man = man or {}
    filled = (man.get("research") or {}).get("filled") or doc.get("filled") or {}
    return {
        "schema": doc.get("schema"),
        "triggered": bool(doc.get("triggered")),
        "provider": doc.get("provider"),
        "garment_key": doc.get("garment_key"),
        "cached": bool(doc.get("cached")),
        "reasons": [r.get("kind") for r in doc.get("reasons") or []],
        "sources": [{"title": s.get("title"), "url": s.get("url"),
                     "source": s.get("source")} for s in doc.get("sources") or []],
        "filled": sorted(filled.keys()),
        "details": sorted((doc.get("details") or {}).keys()),
        "grounded": bool(not doc.get("profile") or all(
            v.get("url") for v in filled.values()
            if v.get("source") == SOURCE_TAG)),
        "error": doc.get("error"),
    }


def dumps(doc):
    return json.dumps(doc, indent=2)


if __name__ == "__main__":                              # pragma: no cover
    import sys
    meta = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else {}
    doc = research(meta, force=True, fetch=True)
    print(dumps(doc))
