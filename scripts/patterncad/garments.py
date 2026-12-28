#!/usr/bin/env python3
"""Catalog -> drafting recipe.

Every garment in ``catalog.json`` is resolved to one or more *blocks*
(``top``, ``pant``, ``skirt``, ``dress``, ``inner_bottom``, ``inner_top``,
``bra``, ``slip``, ``jumpsuit``, ``overalls``, ``poncho``) plus the option dict
that block needs.  Style keywords decide the options; anything unknown falls
back to a plain woven top, so the catalog never hits a dead end.
"""
import re

from . import catalog
from . import measure

# --------------------------------------------------------------------------
# families: ease (chest mm added), default fabric, construction notes
# --------------------------------------------------------------------------
FAMILY_META = {
    "top":         ("woven / knit top", 80,
                    "Set-in sleeve, 1.0 cm seam allowance, balanced hem."),
    "pant":        ("bottomweight woven", 40,
                    "Drafted hem-up, 1.0 cm SA, 0.7 cm topstitch on outseam."),
    "skirt":       ("bottomweight / drape", 20,
                    "Waistband interfaced, invisible zip at CB or side."),
    "dress":       ("drape woven / knit", 40,
                    "Bodice and skirt joined at waist seam, 1.0 cm SA."),
    "inner_bottom": ("cotton jersey / modal", 10,
                     "Elasticated waist, gusset lined, flatlock seams."),
    "inner_top":   ("rib knit / jersey", 20,
                    "Stretch seams, 0.6 cm turn-back hems, coverstitch."),
    "bra":         ("power mesh / jersey", 0,
                    "Underband elastic, cup seam stabilised, rings + sliders."),
    "slip":        ("satin / jersey", 20,
                    "Bias-cut shell, lace-trim hem, adjustable straps."),
    "jumpsuit":    ("drape woven / knit", 50,
                    "Bodice + trouser leg joined at waist seam."),
    "overalls":    ("denim / twill", 60,
                    "Bib + straps, side seam pockets, bar-tacked stress points."),
    "poncho":      ("wool / blanket knit", 120,
                    "Single-piece drape, neckline finished with facing."),
}

FABRIC_HINTS = [
    (r"bra\b|bralette|bikini|shapewear|shaping", "Power mesh + microfibre"),
    (r"brief|boxer|trunk|thong|g-string|jockstrap|supporter|pant(y|ies)|"
     r"boyshort|hipster|cheeky|undie|training underwear|period", 
     "Cotton-modal jersey 200 g/m²"),
    (r"thermal|base layer|long john|union suit|compression|cycling liner|"
     r"swim brief liner", "Stretch-knit 240 g/m²"),
    (r"slip|chemise", "Satin 19 mm"),
    (r"denim|jeans|trucker", "Denim 12 oz"),
    (r"flannel|shacket", "Brushed flannel 180 g/m²"),
    (r"linen", "Linen 190 g/m²"),
    (r"leather|suede", "Lambskin 0.8 mm"),
    (r"puffer|quilted|parka", "Quilted shell + 80 g/m² wadding"),
    (r"trench|raincoat|windbreaker", "Bonded technical shell 2.5L"),
    (r"wool|overcoat|peacoat|topcoat|duffle|blazer|suit jacket|sport coat",
     "Wool flannel 320 g/m²"),
    (r"hoodie|sweatshirt|joggers|sweatpants|tracksuit|coord set",
     "Brushed fleece 320 g/m²"),
    (r"sweater|cardigan|pullover|turtleneck|crewneck|v-neck sweater|knit",
     "Merino knit 12 gg"),
    (r"polo|henley", "Cotton piqué 220 g/m²"),
    (r"oxford|poplin|dress shirt|tuxedo shirt|button-down|checkered|striped|"
     r"mandarin", "Cotton poplin 120 g/m²"),
    (r"hawaiian", "Viscose print 110 g/m²"),
    (r"polo", "Cotton piqué 220 g/m²"),
    (r"shirt", "Cotton poplin 120 g/m²"),
    (r"t-shirt|tee|jersey|tank", "Cotton jersey 180 g/m²"),
    (r"silk|satin|slip|gown|evening|cocktail", "Silk satin 19 mm"),
    (r"chiffon|tulle|organza", "Nylon tulle / chiffon"),
    (r"bra|bikini|lacy|lace", "Power mesh + microfibre"),
    (r"brief|boxer|trunk|thong|pant|panty|boyshort|thermal|base layer|"
     r"compression|undie", "Cotton-modal jersey 200 g/m²"),
    (r"lehenga|sherwani|kurta|kurti|saree|salwar|patiala", "Silk / brocade"),
    (r"chino|trouser|trousers|pleated|cargo", "Cotton twill 260 g/m²"),
    (r"corduroy", "Cotton corduroy 8 wale"),
    (r"dress|frock|gown|maxi|midi", "Drape crepe 160 g/m²"),
    (r"tulle skirt", "Tulle 6 layers"),
    (r"shorts|board", "Cotton twill 200 g/m²"),
    (r"skirt", "Wool blend / crepe"),
]

CLOSURE_HINTS = [
    (r"zip", "zip"), (r"cardigan|wrap|robe", "wrap"),
    (r"button|shirt|blazer|coat|jacket|sherwani|kurta|henley|polo", "button"),
    (r"pullover|hoodie|sweatshirt|sweater|tee|t-shirt|tank|dress", "none"),
]


def fabric_for(garment, family):
    g = garment.lower()
    for pat, fab in FABRIC_HINTS:
        if re.search(pat, g):
            return fab
    return FAMILY_META[family][0]


def closure_for(garment):
    g = garment.lower()
    for pat, cl in CLOSURE_HINTS:
        if re.search(pat, g):
            return cl
    return "none"


# --------------------------------------------------------------------------
# option helpers
# --------------------------------------------------------------------------
def _top_sleeve(g):
    if re.search(r"tank|sleeveless|muscle|racerback|tube|halter|strapless|"
                 r"camisole|cami\b|vest\b|bandeau|poncho|cape", g):
        return "none"
    if re.search(r"cap sleeve|puff|flutter", g):
        return "cap"
    if re.search(r"long|sweatshirt|hoodie|sweater|cardigan|pullover|coat|"
                 r"jacket|parka|blazer|shirt(?!.*t-shirt)|flannel|kurta|"
                 r"sherwani|turtleneck|overcoat|trench|peacoat|topcoat|"
                 r"duffle|raincoat|windbreaker|field|fleece|varsity", g):
        return "long"
    if re.search(r"three.quarter|3/4|bracelet", g):
        return "three_quarter"
    return "short"


def _top_neck(g):
    if "turtleneck" in g or "mock" in g:
        return "turtle"
    if "v-neck" in g or "v neck" in g or "plunge" in g or "deep v" in g:
        return "v"
    if "scoop" in g:
        return "scoop"
    if "boat" in g or "bateau" in g:
        return "boat"
    if "halter" in g:
        return "halter"
    if "off-shoulder" in g or "off shoulder" in g or "cold-shoulder" in g:
        return "offshoulder"
    if "square" in g:
        return "square"
    if "sweetheart" in g:
        return "sweetheart"
    if "henley" in g:
        return "henley"
    if "crew" in g or "round" in g or "t-shirt" in g or "tee" in g:
        return "crew"
    return "crew"


def _top_collar(g, sleeve):
    if re.search(r"polo", g):
        return "polo"
    if re.search(r"mandarin|band collar", g):
        return "mandarin"
    if re.search(r"shirt|button-down|oxford|flannel|chambray|linen shirt|"
                 r"hawaiian|dress shirt|tuxedo shirt|checkered|striped|"
                 r"denim shirt", g):
        return "shirt"
    if re.search(r"blazer|suit jacket|tuxedo jacket|sport coat|coat|trench|"
                 r"overcoat|peacoat|topcoat|duffle|parka|field|sherwani|"
                 r"nehru|jacket|shacket", g):
        return "lapel"
    if re.search(r"hoodie", g):
        return "none"
    if re.search(r"cardigan|sweater|sweatshirt|knit|pullover", g) and sleeve == "long":
        return "band"
    return "none"


def _hem_for(g, family):
    if re.search(r"joggers|sweatpants|track pants|hoodie|sweatshirt|"
                 r"sweater|cardigan|pullover", g):
        return "band"
    if re.search(r"shirt|tail|tunic|kurta", g):
        return "tail"
    return "plain"


def _fit_ease(g):
    if re.search(r"oversized|loose|baggy|boyfriend", g):
        return 200
    if re.search(r"slim|fitted|bodycon|skinny|tailored|bespoke", g):
        return 30
    if re.search(r"coat|parka|overcoat|puffer|trench|duffle", g):
        return 160
    if re.search(r"jacket|blazer|cardigan|hoodie|sweatshirt|sweater|shacket", g):
        return 120
    return 80


def _length_mm(g, M, family="top"):
    """Garment length from the nape (top families) — style driven."""
    back = M["back"]
    if re.search(r"crop", g):
        return back * 0.62
    if re.search(r"bolero|shrug", g):
        return back * 0.42
    if re.search(r"peplum", g):
        return back * 0.95
    if re.search(r"tunic|kurta|kurti|pathani|dhoti", g):
        return back + 330
    if re.search(r"sherwani", g):
        return back + 380
    if re.search(r"trench|overcoat|topcoat|duffle|parka|raincoat|long coat", g):
        return back + 520
    if re.search(r"peacoat|field jacket|topcoat", g):
        return back + 400
    if re.search(r"coat|puffer", g):
        return back + 430
    if re.search(r"blazer|suit jacket|tuxedo jacket|sport coat|jacket|shacket|"
                 r"bomber|varsity|leather|trucker", g):
        return back + 150
    if re.search(r"hoodie", g):
        return back + 220
    if re.search(r"sweatshirt|sweater|pullover|cardigan", g):
        return back + 190
    if re.search(r"dress shirt|oxford|flannel|linen shirt|chambray|denim shirt|"
                 r"hawaiian|tuxedo shirt|shirt", g):
        return back + 105
    if re.search(r"t-shirt|tee|polo|henley|jersey|blouse|top", g):
        return back + 25
    if family in ("dress", "jumpsuit"):
        return back + 430
    return back + 40


def _pant_opts(g, M):
    inseam = M["inseam"]
    leg = 0.20
    waistband = "band"
    if re.search(r"shorts|bermuda|board|three.quarter|capris|skort", g):
        if "bermuda" in g or "board" in g:
            inseam = inseam * 0.42
        elif "three.quarter" in g or "capris" in g:
            inseam = inseam * 0.68
        else:
            inseam = inseam * 0.30
    if re.search(r"joggers|sweatpants|track pants|leggings|jeggings|"
                 r"compression|base layer|thermal", g):
        waistband = "elastic"
    if re.search(r"palazzo|wide.leg|culottes|flare", g):
        leg = 0.30
    elif re.search(r"skinny|slim|cigarette|leggings|jeggings|tights", g):
        leg = 0.145
    elif re.search(r"joggers|cargo|track", g):
        leg = 0.17
    return {
        "inseam": inseam,
        "leg_open": max(M["hip"] * leg, 105),
        "waistband": waistband,
        "pockets": bool(re.search(r"jeans|chino|trouser|cargo|dress trousers|"
                                  r"pleated", g)),
        "pleats": 2 if "pleated" in g else 0,
        "cuffs": bool(re.search(r"joggers|sweatpants|track", g)),
        "leg_style": ("wide" if leg >= 0.28 else
                      "taper" if leg <= 0.15 else "straight"),
    }


def _skirt_opts(g, M):
    length = M["back"] * 1.15
    style, sweep, panels = "aline", 1.35, 2
    if "pencil" in g:
        style, sweep = "pencil", 0.98
    elif "circle" in g:
        style, sweep, panels = "circle", 1.85, 4
    elif "pleated" in g:
        style, sweep, panels = "pleated", 1.65, 4
    elif "tiered" in g:
        style, sweep, panels = "tiered", 1.75, 2
    elif "tulle" in g:
        style, sweep, panels = "tulle", 1.95, 4
    elif "maxi" in g:
        style, sweep, length = "aline", 1.45, M["back"] * 1.95
    elif "midi" in g:
        length = M["back"] * 1.5
    elif "mini" in g or "skater" in g or "skort" in g:
        length = M["back"] * 0.72
    return {"length": length, "sweep": sweep, "panels": panels,
            "style": style, "waistband": "band"}


def _dress_opts(g, M):
    length = M["back"] * 1.55
    style, sweep = "aline", 1.5
    if "maxi" in g or "gown" in g:
        length, sweep = M["back"] * 2.05, 1.7
    elif "midi" in g:
        length = M["back"] * 1.55
    elif "mini" in g:
        length, sweep = M["back"] * 0.9, 1.35
    if "sheath" in g or "pencil" in g:
        style, sweep = "sheath", 1.02
    elif "bodycon" in g:
        style, sweep = "bodycon", 0.95
    elif "wrap" in g:
        style, sweep = "wrap", 1.4
    elif "empire" in g:
        style, sweep = "empire", 1.55
    elif "fit-and-flare" in g or "skater" in g:
        style, sweep = "fitflare", 1.8
    elif "shift" in g:
        style, sweep = "shift", 1.12
    elif "tiered" in g or "tutu" in g or "ruffle" in g:
        style, sweep = "tiered", 1.75
    elif "pinafore" in g:
        style, sweep = "aline", 1.4
    return {"length": length, "sweep": sweep, "style": style,
            "sleeve": _top_sleeve(g), "neck": _top_neck(g),
            "straps": bool(re.search(r"slip|cami|sundress|pinafore|party|"
                                     r"off-shoulder|halter|tube", g))}


def _inner_bottom_style(g):
    if "thong" in g or "g-string" in g or "g string" in g:
        return "thong"
    if "boxer" in g:
        return "boxer"
    if "trunk" in g:
        return "trunk"
    if "boyshort" in g:
        return "boyshort"
    if "panty" in g or "panties" in g:
        return "panty"
    if re.search(r"shaping|cinch|slimming", g):
        return "shaping"
    if re.search(r"compression|sport|athletic|cycl|swim", g):
        return "compression"
    return "brief"


# --------------------------------------------------------------------------
# the rule table: (regex, builder)
# --------------------------------------------------------------------------
def _parts_top(g, M, ease=80, **over):
    sleeve = _top_sleeve(g)
    opts = {
        "length": _length_mm(g, M),
        "sleeve": sleeve,
        "neck": _top_neck(g),
        "collar": _top_collar(g, sleeve),
        "closure": closure_for(g),
        "hem": _hem_for(g, "top"),
        "hood": "hoodie" in g,
        "pocket": ("kangaroo" if "hoodie" in g else
                   "patch" if re.search(r"shirt|jacket|shacket|flannel|coat", g)
                   else "none"),
        "ease": _fit_ease(g),
        "hem_scale": 1.05 if re.search(r"oversized|tunic|poncho", g) else 1.0,
        "slit": bool(re.search(r"kurta|kurti|pathani|tunic|sherwani", g)),
    }
    opts.update(over)
    return [{"family": "top", "opts": opts, "prefix": ""}]


def resolve(garment, audience, category, size=None):
    """-> dict(spec) with body measurements, parts, fabric, notes, title."""
    g = str(garment or "T-Shirt").strip()
    gl = g.lower()
    aud = str(audience or "men").lower()
    cat = str(category or "outerwear").lower()
    if aud not in catalog.DATA:
        raise ValueError(f"unknown audience {audience!r}")
    if cat not in catalog.DATA[aud]:
        raise ValueError(f"unknown category {category!r} for {aud}")
    names = catalog.garments(aud, cat)
    # tolerate case/spacing drift from a URL
    if g not in names:
        for n in names:
            if n.lower() == gl:
                g = n
                break
        else:
            raise ValueError(f"{garment!r} is not in {aud}/{cat}")

    M = measure.chart(aud, size)
    size_label = measure.nearest_size(aud, size)

    parts = _resolve_parts(g, gl, M, aud, cat)
    family = parts[0]["family"]
    fabric = fabric_for(g, family)
    notes = _notes(g, family, parts)
    return {
        "garment": g,
        "audience": aud,
        "category": cat,
        "size": size_label,
        "body": M,
        "parts": parts,
        "family": family,
        "fabric": fabric,
        "closure": closure_for(g),
        "notes": notes,
    }


def _resolve_parts(g, gl, M, aud, cat):
    # ---------------------------------------------------------- innerwear --
    if cat == "innerwear":
        if "bra" in gl or "bralette" in gl:
            style = ("sports" if "sports" in gl else
                     "training" if "training" in gl or "teen" in gl else
                     "crop" if "crop" in gl else
                     "strapless" if "strapless" in gl or "adhesive" in gl else
                     "tshirt" if "t-shirt bra" in gl or "minimizer" in gl else
                     "bralette")
            return [{"family": "bra", "opts": {"style": style}, "prefix": ""}]
        if re.search(r"slip|chemise", gl) and "shoe" not in gl:
            style = ("half" if "half" in gl else
                     "chemise" if "chemise" in gl else "full")
            return [{"family": "slip", "opts": {
                "style": style,
                "length": M["back"] * (1.1 if style == "half" else 1.45)},
                "prefix": ""}]
        if re.search(r"bodysuit|bodyshaper|shapewear|shaping|cinch", gl):
            return [
                {"family": "inner_bottom", "prefix": "SHAPER",
                 "opts": {"style": "shaping", "rise": M["rise"] * 1.15,
                          "leg_open": M["hip"] * 0.170}},
                {"family": "inner_top", "prefix": "SHAPER",
                 "opts": {"style": "compression", "sleeve": "none",
                          "straps": True, "crop": True}},
            ]
        if re.search(r"thermal|base layer|long john|union suit", gl):
            if re.search(r"top|shirt", gl) and not re.search(r"bottom|set|john|union", gl):
                return [{"family": "inner_top", "prefix": "",
                         "opts": {"style": "compression", "sleeve": "long",
                                  "straps": False, "crop": False}}]
            if re.search(r"bottom|legging|tight", gl) and "set" not in gl:
                return [{"family": "inner_bottom", "prefix": "",
                         "opts": {"style": "compression",
                                  "rise": M["rise"] * 1.1,
                                  "leg_open": M["hip"] * 0.150,
                                  "leg_length": M["inseam"] * 0.94}}]
            return [{"family": "inner_top", "prefix": "THERMAL",
                     "opts": {"style": "compression", "sleeve": "long",
                              "straps": False, "crop": False}},
                    {"family": "inner_bottom", "prefix": "THERMAL",
                     "opts": {"style": "compression", "rise": M["rise"] * 1.1,
                              "leg_open": M["hip"] * 0.150,
                              "leg_length": M["inseam"] * 0.94}}]
        if re.search(r"compression|cycl|swim brief liner", gl):
            if re.search(r"shirt|top", gl):
                return [{"family": "inner_top", "prefix": "",
                         "opts": {"style": "compression", "sleeve": "long",
                                  "straps": False, "crop": False}}]
            return [{"family": "inner_bottom", "prefix": "",
                     "opts": {"style": "compression",
                              "rise": M["rise"] * 1.08,
                              "leg_open": M["hip"] * 0.155,
                              "leg_length": M["inseam"] * (0.35 if "short" in gl else 0.9)}}]
        if re.search(r"undershirt|vest \(banyan\)|singlet|tank undershirt|"
                     r"muscle tee|mesh undershirt|moisture|ribbed tank|"
                     r"camisole|crew neck under|v-neck under|half-sleeve under|"
                     r"full-sleeve under|sleeveless vest|racerback tank", gl):
            sleeve = ("none" if re.search(r"vest|tank|singlet|muscle|camisole|"
                                          r"sleeveless|racerback", gl)
                      else "half" if "half" in gl else
                      "long" if "full" in gl or "long" in gl else "short")
            return [{"family": "inner_top", "prefix": "",
                     "opts": {"style": "vest" if sleeve == "none" else "tee",
                              "sleeve": sleeve,
                              "straps": sleeve == "none", "crop": False}}]
        # everything else: underwear bottoms
        style = _inner_bottom_style(gl)
        leg_length = 0
        if style == "boxer":
            leg_length = M["inseam"] * 0.30
        elif style in ("trunk", "compression"):
            leg_length = M["inseam"] * 0.16
        elif style == "boyshort":
            leg_length = M["inseam"] * 0.12
        leg_open = M["hip"] * (0.20 if style in ("boxer", "compression") else 0.17)
        return [{"family": "inner_bottom", "prefix": "",
                 "opts": {"style": style, "rise": M["rise"] * 1.02,
                          "leg_open": leg_open, "leg_length": leg_length}}]

    # ------------------------------------------------------------ saree etc --
    if "saree" in gl:
        return [{"family": "top", "prefix": "BLOUSE",
                 "opts": {"length": M["back"] * 0.52, "sleeve": "cap",
                          "neck": "scoop", "collar": "none", "closure": "none",
                          "hem": "plain", "ease": 40, "hem_scale": 1.0,
                          "hood": False, "pocket": "none", "slit": False}},
                {"family": "skirt", "prefix": "PETTICOAT",
                 "opts": {"length": M["back"] * 1.75, "sweep": 1.35,
                          "panels": 2, "style": "aline", "waistband": "drawcord"}}]
    if "lehenga" in gl:
        return [{"family": "top", "prefix": "CHOLI",
                 "opts": {"length": M["back"] * 0.48, "sleeve": "short",
                          "neck": "sweetheart", "collar": "none",
                          "closure": "none", "hem": "plain", "ease": 30,
                          "hem_scale": 1.0, "hood": False, "pocket": "none",
                          "slit": False}},
                {"family": "skirt", "prefix": "LEHENGA",
                 "opts": {"length": M["back"] * 1.85, "sweep": 2.1,
                          "panels": 6, "style": "circle", "waistband": "band"}}]
    if re.search(r"salwar|patiala", gl):
        return [{"family": "top", "prefix": "KURTA",
                 "opts": {"length": M["back"] + 320, "sleeve": "long",
                          "neck": "crew", "collar": "mandarin", "closure": "button",
                          "hem": "tail", "ease": 120, "hem_scale": 1.12,
                          "hood": False, "pocket": "none", "slit": True}},
                {"family": "pant", "prefix": "SALWAR",
                 "opts": {"inseam": M["inseam"] * 0.94,
                          "leg_open": M["hip"] * 0.30, "waistband": "drawcord",
                          "pockets": False, "pleats": 3, "cuffs": True,
                          "leg_style": "wide"}}]
    if re.search(r"kurta|kurti|pathani|dhoti", gl):
        if "dhoti" in gl:
            return [{"family": "top", "prefix": "KURTA",
                     "opts": {"length": M["back"] + 300, "sleeve": "long",
                              "neck": "crew", "collar": "mandarin",
                              "closure": "button", "hem": "tail", "ease": 110,
                              "hem_scale": 1.1, "hood": False, "pocket": "none",
                              "slit": True}},
                    {"family": "pant", "prefix": "DHOTI",
                     "opts": {"inseam": M["inseam"] * 0.78,
                              "leg_open": M["hip"] * 0.34,
                              "waistband": "drawcord", "pockets": False,
                              "pleats": 4, "cuffs": False,
                              "leg_style": "wide"}}]
        return [{"family": "top", "prefix": "KURTA",
                 "opts": {"length": M["back"] + (300 if "kurti" in gl else 340),
                          "sleeve": "long" if "sleeveless" not in gl else "none",
                          "neck": "scoop", "collar": "mandarin",
                          "closure": "button", "hem": "tail", "ease": 100,
                          "hem_scale": 1.1, "hood": False, "pocket": "none",
                          "slit": True}}]
    if "sherwani" in gl:
        return [{"family": "top", "prefix": "",
                 "opts": {"length": M["back"] + 380, "sleeve": "long",
                          "neck": "crew", "collar": "mandarin",
                          "closure": "button", "hem": "plain", "ease": 90,
                          "hem_scale": 1.06, "hood": False, "pocket": "welt",
                          "slit": True}}]

    if re.search(r"tracksuit|coord set", gl):
        return [{"family": "top", "prefix": "JACKET",
                 "opts": {"length": _length_mm("hoodie", M), "sleeve": "long",
                          "neck": "crew", "collar": "band", "closure": "zip",
                          "hem": "band", "hood": False, "pocket": "welt",
                          "ease": 140, "hem_scale": 1.0, "slit": False}},
                {"family": "pant", "prefix": "TROUSER",
                 "opts": dict(_pant_opts("track pants", M))}]
    if re.search(r"overalls|dungarees", gl):
        return [{"family": "overalls", "prefix": "",
                 "opts": dict(_pant_opts("jeans", M))}]
    if re.search(r"jumpsuit|romper|playsuit", gl):
        shorts = bool(re.search(r"romper|playsuit", gl))
        return [{"family": "jumpsuit", "prefix": "", "opts": {
            "length": M["back"] * (0.95 if shorts else 1.35),
            "inseam": M["inseam"] * (0.28 if shorts else 0.92),
            "sleeve": _top_sleeve(gl), "neck": _top_neck(gl),
            "leg_style": "wide" if "wide" in gl else "straight",
            "ease": _fit_ease(gl)}}]

    # ---------------------------------------------------------------- skirts --
    if re.search(r"skirt|skort", gl):
        return [{"family": "skirt", "prefix": "",
                 "opts": dict(_skirt_opts(gl, M))}]

    # ---------------------------------------------------------------- dresses --
    if re.search(r"dress|frock|gown", gl):
        opts = _dress_opts(gl, M)
        if "sweater dress" in gl:
            opts.update({"sleeve": "long", "ease": 60})
        return [{"family": "dress", "prefix": "", "opts": opts}]

    # ----------------------------------------------------------------- pants --
    if re.search(r"jeans|jean\b|chinos|trouser|cargo|joggers|sweatpants|"
                 r"track pants|leggings|jeggings|palazzo|culottes|cigarette|"
                 r"capris|shorts|bermuda|corduroy|linen pants|pleated|"
                 r"slim-fit|wide-leg", gl):
        return [{"family": "pant", "prefix": "",
                 "opts": dict(_pant_opts(gl, M))}]

    # ------------------------------------------------------------------ vests --
    if re.search(r"waistcoat|quilted vest|sweater vest|gilet", gl):
        return [{"family": "top", "prefix": "",
                 "opts": {"length": M["back"] + 60, "sleeve": "none",
                          "neck": "v" if "vest" in gl else "crew",
                          "collar": "lapel" if "waistcoat" in gl else "band",
                          "closure": "button", "hem": "band",
                          "hood": False, "pocket": "welt", "ease": 40,
                          "hem_scale": 1.0, "slit": False}}]

    # ---------------------------------------------------------- poncho / cape --
    if re.search(r"poncho|cape|shrug|bolero", gl):
        return [{"family": "poncho", "prefix": "",
                 "opts": {"length": M["back"] + (60 if "bolero" in gl else 320),
                          "sweep": 1.55, "sleeve": "none",
                          "neck": "crew", "collar": "none",
                          "closure": "none", "hem": "plain", "hood": False,
                          "pocket": "none", "ease": 140, "hem_scale": 1.4,
                          "slit": False}}]

    # -------------------------------------------------------------- knit tops --
    if re.search(r"hoodie", gl):
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": "long", "neck": "crew",
            "collar": "none", "closure": "zip" if "zip" in gl else "none",
            "hem": "band", "hood": True, "pocket": "kangaroo", "ease": 120,
            "hem_scale": 1.0, "slit": False}}]
    if re.search(r"sweatshirt|sweater|pullover|cardigan|crewneck|turtleneck|"
                 r"v-neck sweater", gl):
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": "long",
            "neck": "turtle" if "turtleneck" in gl else
                    ("v" if "v-neck" in gl else "crew"),
            "collar": "band", "closure": "wrap" if "cardigan" in gl else "none",
            "hem": "band", "hood": False, "pocket": "none",
            "ease": 100, "hem_scale": 1.0, "slit": False}}]

    # ------------------------------------------------------------------ shirts --
    if re.search(r"polo|henley", gl):
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": _top_sleeve(gl),
            "neck": "henley" if "henley" in gl else "crew",
            "collar": "polo" if "polo" in gl else "none",
            "closure": "button", "hem": "plain", "hood": False,
            "pocket": "none", "ease": 70, "hem_scale": 1.0, "slit": False}}]

    if re.search(r"shirt|button-down|oxford|flannel|linen|chambray|hawaiian|"
                 r"tuxedo shirt|checkered|striped", gl):
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": _top_sleeve(gl),
            "neck": "crew", "collar": _top_collar(gl, "long"),
            "closure": "button", "hem": "tail", "hood": False,
            "pocket": "patch", "ease": _fit_ease(gl), "hem_scale": 1.0,
            "slit": False}}]

    # --------------------------------------------------------------- jackets --
    if re.search(r"blazer|suit jacket|tuxedo jacket|sport coat|nehru jacket|"
                 r"jacket|shacket|coat|parka|trench|overcoat|peacoat|topcoat|"
                 r"duffle|puffer|bomber|varsity|windbreaker|raincoat|field|"
                 r"trucker|fleece", gl):
        sleeve = "long"
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": sleeve, "neck": "v",
            "collar": _top_collar(gl, sleeve),
            "closure": "zip" if re.search(r"zip|bomber|parka|puffer|windbreaker|"
                                          r"raincoat|field", gl) else "button",
            "hem": "plain", "hood": bool(re.search(r"parka|field jacket", gl)),
            "pocket": "welt", "ease": _fit_ease(gl), "hem_scale": 1.02,
            "slit": bool(re.search(r"coat|trench", gl))}}]

    # ------------------------------------------------------------ tanks / tees --
    if re.search(r"tank|sleeveless|muscle|racerback|tube", gl):
        return [_parts_top(gl, M, sleeve="none")[0]]

    # ------------------------------------------------------------- blouses ----
    if re.search(r"blouse|peplum|wrap top|off-shoulder|cold-shoulder|halter|"
                 r"tunic|ruffle|smocked|crop top|camisole|top\b", gl):
        sleeve = _top_sleeve(gl)
        opts = {
            "length": M["back"] * (0.62 if "crop" in gl else
                                   1.25 if "tunic" in gl else 0.92),
            "sleeve": sleeve if sleeve != "none" else "cap",
            "neck": _top_neck(gl),
            "collar": "none", "closure": "none",
            "hem": "peplum" if "peplum" in gl else "plain",
            "hood": False, "pocket": "none", "ease": 50,
            "hem_scale": 1.25 if re.search(r"peplum|tunic|ruffle", gl) else 1.05,
            "slit": False,
        }
        return [{"family": "top", "prefix": "", "opts": opts}]

    # ---------------------------------------------------------------- default --
    return _parts_top(gl, M)


def _notes(g, family, parts):
    base = [
        "SEAM ALLOWANCE 1.0 CM ALL EDGES UNLESS NOTED.",
        "STITCH 301 LOCK, SPI 12 (2.1 MM), TKT 120/2.",
        "NOTCHES: MATCH SAME LETTER — A/B ARMHOLE, C SHOULDER, D SIDE.",
        "GRAIN: ALL PIECES ON WARP; KNITS ON GREATEST STRETCH.",
    ]
    extra = {
        "top": ["HEM TURN 2.5 CM, TOPSTITCH 0.2 FROM EDGE.",
                "NECKLINE FACING 4.0 CM, UNDERSTITCHED AND EDGE-STITCHED."],
        "pant": ["WAISTBAND 4.0 CM FINISHED, FUSED, 7 BELT LOOPS.",
                 "FLY: 3.5 CM J-STITCH, BAR-TACK AT FLY BASE."],
        "skirt": ["INVISIBLE ZIP 22 CM AT CB OR SIDE SEAM.",
                  "WAISTBAND 3.5 CM FUSED, HOOK + BAR."],
        "dress": ["WAIST SEAM PRESSED OPEN, BODICE EASED 1.5 CM.",
                  "LINING OPTIONAL — SAME BLOCK, 1.0 CM SHORTER."],
        "inner_bottom": ["UNDERBAND ELASTIC 2.5 CM, 4-NEEDLE FLATLOCK.",
                         "GUSSET LINED WITH COTTON JERSEY, 2 ROWS STITCH."],
        "inner_top": ["STRETCH STITCH 3-THREAD OVERLOCK, 6 MM.",
                      "HEMS 2.0 CM TURN-BACK WITH COVERSTITCH."],
        "bra": ["UNDERBAND ELASTIC 3.0 CM, CUP SEAM STABILISED.",
                "RINGS + SLIDERS 12 MM ON STRAPS."],
        "slip": ["BIAS TAPE STRAPS, 8 MM WIDTH, ADJUSTABLE.",
                 "LACE TRIM 4.0 CM AT HEM, FLAT APPLIED."],
        "jumpsuit": ["WAIST SEAM STABILISED WITH CLEAR ELASTIC 6 MM.",
                     "INSEAM 4-THREAD OVERLOCK, PRESSED TO BACK."],
        "overalls": ["BIB TOPSTITCH 0.2 / 0.6, BAR-TACK AT STRAP JOINTS.",
                     "SIDE SEAM POCKETS, 2 ROWS 0.6 TOPSTITCH."],
        "poncho": ["NECKLINE FACING 5.0 CM, BAGGED AND EDGE-STITCHED.",
                   "HEM 3.0 CM TURN-BACK, BLIND STITCH OR PICOT."],
    }[family]
    return base + extra
