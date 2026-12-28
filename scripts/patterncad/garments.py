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
    "sash":        ("silk / cotton sash", 0,
                    "Sash pressed flat, ends back-stitched and edge-finished."),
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
    (r"wool|overcoat|peacoat|topcoat|duffle|blazer|suit jacket|sport coat|"
     r"\bsuit\b|bandhgala|achkan|tuxedo|pinstripe|herringbone|houndstooth|"
     r"tweed|morning coat|tailcoat|dinner jacket|chestefield|chesterfield",
     "Wool worsted 280 g/m²"),
    (r"seersucker", "Seersucker cotton"),
    (r"linen suit|linen blazer", "Linen 260 g/m²"),
    (r"kaftan|agbada|boubou|thobe|jubba|kandura|dishdasha|dashiki|kimono|"
     r"yukata|hakama|bakama|\bgi\b|dobok", "Cotton drill / linen 220 g/m²"),
    (r"wetsuit|drysuit|rash guard|swim", "Neoprene / swim knit"),
    (r"leotard|unitard|catsuit|swimsuit|gymnastics", "Elastane knit 220 g/m²"),
    (r"kilts?|sarong|pareo|dhoti|lungi|mundu|veshti", "Wool tartan / cotton wrap"),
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
    (r"hanbok|jeogori|chima|dangui|wonsam|hwarot|baji|dopo|durumagi|"
     r"cheollik|jungchimak|magoja|baeja|jeonbok|sok-|sogeot|sokgot|mompe|"
     r"magoja|saekdong|nubi|saenghwal", "Silk / ramie (mosi)"),
    (r"kimono|yukata|furisode|tomesode|homongi|tsukesage|komon|iromuji|"
     r"tsumugi|haori|hanten|happi|dotera|tanzen|michiyuki|juban|obi(?:\b|-)|"
     r"montsuki|kamishimo|hakama|bakama|jinbei|samue|kappogi|susohiki|hikizuri|"
     r"uchikake|shiromuku|junihitoe|fundoshi|sarashi|koshimaki|datejime",
     "Silk crepe (chirimen) / cotton"),
    (r"lehenga|sherwani|kurta|kurti|saree|sari|salwar|patiala|anarkali|"
     r"sharara|gharara|choli|kameez|achkan|bandhgala|jodhpuri|angarkha|"
     r"pathani|nehru", "Silk / brocade"),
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
    if _is_tee(g):
        return "Cotton jersey 180 g/m²"
    for pat, fab in FABRIC_HINTS:
        if re.search(pat, g):
            return fab
    return FAMILY_META[family][0]


def closure_for(garment):
    g = garment.lower()
    if _is_tee(g):
        return "none"
    for pat, cl in CLOSURE_HINTS:
        if re.search(pat, g):
            return cl
    return "none"


# --------------------------------------------------------------------------
# option helpers
# --------------------------------------------------------------------------
# a knit tee is not a shirt: no placket, no collar stand, no cuffs, no pocket
TEE = (r"t-shirt|t shirt|tshirt|\btees?\b|graphic tee|ringer tee|"
       r"baseball tee|oversized tee|pocket tee|muscle tee|yoke tee")


def _is_tee(g):
    return bool(re.search(TEE, g))


def _top_sleeve(g):
    if _is_tee(g):
        return "long" if re.search(r"long.sleeve|long sleeve", g) else "short"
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
    if _is_tee(g):
        return "band"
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
    if _is_tee(g):
        return "plain"
    if re.search(r"joggers|sweatpants|track pants|hoodie|sweatshirt|"
                 r"sweater|cardigan|pullover", g):
        return "band"
    if re.search(r"shirt|tail|tunic|kurta", g):
        return "tail"
    return "plain"


def _fit_ease(g):
    if _is_tee(g):
        return 60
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
    if re.search(r"kimono|yukata|furisode|tomesode|homongi|tsukesage|komon|"
                 r"iromuji|tsumugi|susohiki|hikizuri|uchikake|shiromuku|"
                 r"junihitoe|dallyeong|danryeong|jikryeong|wonsam|hwarot|"
                 r"durumagi|dopo|cheollik|jungchimak|changu|jangui|"
                 r"montsuki|kamishimo|hitatare|kariginu|sokutai|suo|bakama|"
                 r"gwanbok|myeonbok|jobok|yebok|seungbok|jangot|kesagake", g):
        return back + 330
    if re.search(r"hanbok|chima|jeogori", g):
        return back + 120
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
                   "patch" if (_is_tee(g) and re.search(r"pocket tee", g))
                   else "none" if _is_tee(g) else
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
    if cat == "innerwear":
        return _oriental_inner(gl, M) or _innerwear_parts(gl, M)
    return _oriental_outer(gl, M, aud) or _outerwear_parts(gl, M)


# --------------------------------------------------------------------------
# Korean (hanbok) / Japanese (wa) rule set
# --------------------------------------------------------------------------
_KO_ROBE = (r"seonbi|chungdan|boksam|namsam|noeui|gasa|dopo|durumagi|cheollik|jungchimak|jikryeong|dallyeong|danryeong|"
            r"changu|jangui|jangot|wonsam|hwarot|soeui|dangui|hwalot|yebok|"
            r"jobok|myeonbok|chiljangbok|jangsam|kasa|seungbok|nubiduru|"
            r"dongdari|suryeongbok|gunsang|mubok|simui|hyeongyeong|gokryeong|"
            r"hakchangui|sogeui|changgwanbok|aekjureum|yoseoncheollik|"
            r"gwanbok|seojangbok|po\b|changu|hanbok\b")
_JP_ROBE = (r"\bho\b|hoeki|ketteki|montsuki|kamishimo|suo\b|hitatare|kariginu|sokutai|shozoku|"
            r"uchikake|shiromuku|junihitoe|uchigi|karaginu|hikizuri|susohiki|"
            r"mofuku|kake-shita|kesagake|noshibukuro|hifu|uchikake")
_JP_KIMONO = (r"kimono|yukata|furisode|tomesode|homongi|tsukesage|komon|"
              r"iromuji|tsumugi|kosode|katabira|hitoe|awase|kappogi|"
              r"kurotomesode|irotomesode|oiran|maiko|geiko|ro-kimono|"
              r"sha-kimono|yukata-rob")
_JP_JACKET = (r"nen-neko|nenneko|chiyo|haori|hanten|happi|dotera|tanzen|michiyuki|chanchanko|"
              r"happi-coat|haori-jacket|katabira-kodomo|hitoe-kodomo|"
              r"awase-kodomo|hifu|sode-kuchi")
_KO_JACKET = (r"magoja|dapja|gwaeja|sang\b|baeja|jeonbok|jangsam|nubi-baeja|"
              r"saekdong-baeja|som-baeja|mune-ate|gyahan|tekko")
_SASH = (r"obi|datejime|koshihimo|koshimaki|sarashi|korin-belt|heori-malgi|"
         r"gaseum-garigae|mune-sarashi|samo|gwandae|bokgeon|zukin|kasa|kyahan|"
         r"tekko-set|nose|noshi|hyungbae|dae\b|gakdae|sash")


def _oriental_outer(gl, M, aud):
    female = str(aud).lower().startswith(("w", "g"))

    # --- hanbok sets -------------------------------------------------------
    if re.search(r"hanbok|chima-jeogori|saekdong-chima", gl):
        return [_part("top", "JEOGORI", length=M["back"] * 0.78, sleeve="long",
                      neck="v", collar="band", closure="wrap", hem="band",
                      ease=60, hem_scale=1.05, pocket="none", slit=False),
                _part("skirt", "CHIMA", length=M["back"] * 1.35, sweep=1.95,
                      panels=2, style="circle", waistband="band")]
    # --- korean bottoms / skirt -------------------------------------------
    if re.search(r"chima\b|chimah|sseugae-chima|geodeul-chima|heori-chima|"
                 r"kkeori-chima|majeok-chima|dodeul-chima|suran-chima|"
                 r"seuran-chima|yebok-chima|jikryeong-chima|sok-chima|sang\b|"
                 r"gun\b", gl):
        if "sok-chima" in gl:
            return [_part("skirt", "SOK CHIMA", length=M["back"] * 1.1, sweep=1.25,
                          panels=2, style="aline", waistband="elastic")]
        return [_part("skirt", "CHIMA", length=M["back"] * 1.35, sweep=1.9,
                      panels=2, style="circle", waistband="band")]
    if re.search(r"baji\b|neoreun-baji|dari-baji|baebaji", gl):
        return [_part("pant", "BAJI", inseam=M["inseam"] * 0.95,
                      leg_open=M["hip"] * 0.30, waistband="drawcord",
                      pockets=False, pleats=0, cuffs=True, leg_style="wide")]
    if re.search(r"mompe", gl):
        return [_part("pant", "MOMPE", inseam=M["inseam"] * 0.55,
                      leg_open=M["hip"] * 0.34, waistband="elastic",
                      pockets=False, pleats=0, cuffs=True, leg_style="wide")]
    if re.search(r"momohiki", gl):
        return [_part("inner_bottom", "MOMOHIKI", style="compression",
                      rise=M["rise"] * 1.05, leg_open=M["hip"] * 0.16,
                      leg_length=M["inseam"] * 0.92)]
    # --- jeogori (short jacket) -------------------------------------------
    if re.search(r"jeogori|jogori|aengdu|hoegok|min-jeogori|samhoejang|"
                 r"banhoejang|kkeutdong|modak|som-jeogori", gl):
        return [_part("top", "JEOGORI", length=M["back"] * 0.78, sleeve="long",
                      neck="v", collar="band", closure="wrap", hem="band",
                      ease=55, hem_scale=1.05, pocket="none", slit=False)]
    # --- jinbei / samue: two-piece everyday set ----------------------------
    if re.search(r"jinbei|samue", gl):
        return [_part("top", "JINBEI", length=M["back"] + 90, sleeve="short",
                      neck="v", collar="band", closure="wrap", hem="plain",
                      ease=110, hem_scale=1.04, pocket="none", slit=False),
                _part("pant", "MONPE", inseam=M["inseam"] * 0.85,
                      leg_open=M["hip"] * 0.26, waistband="drawcord",
                      pockets=False, pleats=0, cuffs=True, leg_style="wide")]
    # --- wa kimono ---------------------------------------------------------
    if re.search(_JP_KIMONO, gl):
        return [_part("top", "KIMONO", length=M["back"] + 330, sleeve="long",
                      neck="v", collar="band", closure="wrap", hem="plain",
                      ease=120, hem_scale=1.02, pocket="none", slit=False),
                _part("sash", "", width=M["waist"] * 1.3, height=360)]
    # --- wa jackets / vests ------------------------------------------------
    if re.search(_JP_JACKET, gl) or re.search(_KO_JACKET, gl):
        if re.search(r"baeja|jeonbok|mune-ate|nubi-baeja|saekdong-baeja", gl):
            return [_part("top", "BAEJA", length=M["back"] + 40, sleeve="none",
                          neck="v", collar="band", closure="wrap", hem="band",
                          ease=40, hem_scale=1.0, pocket="none", slit=False)]
        return [_part("top", "MAGOJA", length=M["back"] + 90, sleeve="long",
                      neck="v", collar="band", closure="wrap", hem="plain",
                      ease=90, hem_scale=1.0, pocket="none", slit=False)]
    # --- ceremonial robes --------------------------------------------------
    if re.search(_KO_ROBE, gl) or re.search(_JP_ROBE, gl):
        return [_part("top", "ROBE", length=M["back"] + 330, sleeve="long",
                      neck="v", collar="band", closure="wrap", hem="plain",
                      ease=150, hem_scale=1.12, pocket="none", slit=True),
                _part("sash", "WAIST", width=M["waist"] * 1.2, height=300)]
    # --- hats / belts / accessories ---------------------------------------
    if re.search(_SASH, gl):
        return [_part("sash", "", width=M["waist"] * 1.0, height=300)]
    return None


def _oriental_inner(gl, M):
    if re.search(r"fundoshi", gl):
        return [_part("inner_bottom", "FUNDOSHI", style="thong",
                      rise=M["rise"] * 0.95, leg_open=M["hip"] * 0.13)]
    if re.search(r"juban|hadajuban|nagajuban|hanjuban|susoyoke|koshita|"
                 r"shitagi|hadagi|yutake|naka-juban|sode-nashi|wata-iri", gl):
        return [_part("slip", "JUBAN", style="full", length=M["back"] * 1.3)]
    if re.search(r"sok-chima|sokchima|mujeung-sok|myeongju-sok|sok-sokchima",
                 gl):
        return [_part("slip", "SOK CHIMA", style="half", length=M["back"] * 1.15)]
    if re.search(r"baeja-sok", gl):
        return [_part("inner_top", "BAEJA LINER", style="vest", sleeve="none",
                      straps=False, crop=True)]
    if re.search(r"hansam|dangnae|sok-jeogori-sleeve|naeui-sok", gl):
        return [_part("inner_top", "HANSAM", style="cami", sleeve="long",
                      straps=False, crop=True)]
    if re.search(r"suteteko|sutateko|momohiki|heori-malgi", gl):
        return [_part("inner_bottom", "SUTETEKO", style="compression",
                      rise=M["rise"] * 1.08, leg_open=M["hip"] * 0.15,
                      leg_length=M["inseam"] * 0.92)]
    if re.search(r"jeoksam|sok-jeogori|sok-sokgot|sogeot|sokgot|sok-jeoksam|"
                 r"mosi-sokjeogori|myeongju-sokchima|nubi-sokchima|hyeondaesok",
                 gl):
        return [_part("inner_top", "SOK JEOGORI", style="cami", sleeve="long",
                      straps=False, crop=True)]
    if re.search(r"sok-baji|baji-sokgot|dari-sokgot|neoreun-baji|dan-sokgot|"
                 r"gaji-sokgot|danjang-sok|mujigi-sok|daenim-sok|gae-sang|"
                 r"ssal-sokgot|chima-sokgot|bae-sok|baebaji|gwangmok|nubi-sok|"
                 r"som-sok|mosi-sok|naeui", gl):
        return [_part("inner_bottom", "SOK BAJI", style="boxer",
                      rise=M["rise"] * 1.0, leg_open=M["hip"] * 0.18,
                      leg_length=M["inseam"] * 0.32)]
    if re.search(r"waso-bra|kimono-bra|mune-sarashi|gaseum", gl):
        return [_part("bra", "KIMONO BRA", style="bralette")]
    if re.search(_SASH, gl):
        return [_part("sash", "", width=M["waist"] * 1.0, height=280)]
    return None


# --------------------------------------------------------------------------
# helpers shared by the rule sets
# --------------------------------------------------------------------------
def _top(**kw):
    opts = {"length": kw.pop("length"), "sleeve": "long", "neck": "crew",
            "collar": "none", "closure": "none", "hem": "plain", "hood": False,
            "pocket": "none", "ease": 80, "hem_scale": 1.0, "slit": False}
    opts.update(kw)
    return {"family": "top", "prefix": opts.pop("prefix", "") if "prefix" in opts else "",
            "opts": opts}


def _part(family, prefix="", **opts):
    return {"family": family, "prefix": prefix, "opts": opts}


def _is(gl, words):
    return bool(re.search(words, gl))


# --------------------------------------------------------------------------
# INNERWEAR
# --------------------------------------------------------------------------
def _innerwear_parts(gl, M):
    # --- liners / shaping shorts first (names often contain "slip"/"short") -
    if _is(gl, r"liner|slip short|anti-chafe|biker liner|skort liner|cartwheel|"
               r"under-skirt|scooter|modesty|thigh slimmer|thigh|slimmer|"
               r"tummy|cincher|control|shaping|shapewear|waist trainer|sauna|"
               r"belly band|postpartum belt|garter|suspender"):
        if _is(gl, r"bodysuit|shaper|high-waist shaper|strapless shaper|"
                   r"open-bust|mid-thigh shaper|torsolette|basque|merry widow"):
            return [_part("inner_bottom", "SHAPER", style="shaping",
                          rise=M["rise"] * 1.18, leg_open=M["hip"] * 0.165),
                    _part("inner_top", "SHAPER", style="compression",
                          sleeve="none", straps=True, crop=True)]
        return [_part("inner_bottom",
                      style="shaping" if _is(gl, r"shaping|shaper|control|"
                                                  r"tummy|cincher|slimmer") else "compression",
                      rise=M["rise"] * 1.1, leg_open=M["hip"] * 0.165,
                      leg_length=M["inseam"] * (0.12 if "brief" in gl else 0.22))]
    # --- camisoles ---------------------------------------------------------
    if _is(gl, r"cami\b|camisole"):
        return [_part("inner_top", style="cami", sleeve="none", straps=True,
                      crop=False)]
    # --- slips / robes -----------------------------------------------------
    if _is(gl, r"chemise|babydoll|negligee|peignoir|teddy|bodystocking|"
               r"full slip|half slip|\bslip\b|petticoat|crinoline|tutu liner|"
               r"under-gown|waist slip|\brobe\b"):
        if _is(gl, r"petticoat|crinoline|half slip|waist slip|tutu liner|"
                   r"under-gown|half-petticoat|\bwool slip\b"):
            return [_part("skirt", **_skirt_opts("half slip", M))]
        if _is(gl, r"robe|peignoir"):
            return [_part("top", length=M["back"] + 420, sleeve="long", neck="v",
                          collar="none", closure="wrap", hem="plain", ease=160,
                          hem_scale=1.15, pocket="patch", slit=True)]
        return [_part("slip", style=("half" if "half" in gl else "full"),
                      length=M["back"] * 1.35)]
    if _is(gl, r"\bbra\b|bralette|bustier|basque|torsolette|merry widow|"
               r"pasty|pasties|covers|nipple|breast tape|fashion tape|bra extender|"
               r"bustier bra|corset bra|bandeau bra|tube"):
        style = ("sports" if _is(gl, r"sports|impact|crossback|racerback|encapsulation|"
                                       r"high-neck|zip-front|longline sports") else
                 "strapless" if _is(gl, r"strapless|stick-on|adhesive|backless") else
                 "tshirt" if _is(gl, r"t-shirt bra|tshirt bra|molded|full-coverage|"
                                      r"minimizer|demi") else
                 "crop" if _is(gl, r"crop|bandeau|tube") else "bralette")
        return [_part("bra", style=style)]
    if _is(gl, r"sports|impact|encapsulation|racerback|crossback|zip-front sports"):
        return [_part("bra", style="sports")]
    if _is(gl, r"shaping|shapewear|slimmer|tummy|cincher|control|waist trainer|"
               r"sauna|belly band|postpartum belt|high-waist control|thigh|"
               r"biker liner|slip short|anti-chafe|skort liner|scooter|"
               r"cartwheel|under-skirt|modesty"):
        if _is(gl, r"bodysuit|shaper|high-waist shaper|strapless shaper|"
                   r"backless shaper|open-bust|mid-thigh shaper|torsolette"):
            return [_part("inner_bottom", "SHAPER", style="shaping",
                          rise=M["rise"] * 1.18, leg_open=M["hip"] * 0.165),
                    _part("inner_top", "SHAPER", style="compression",
                          sleeve="none", straps=True, crop=True)]
        return [_part("inner_bottom", style="shaping", rise=M["rise"] * 1.1,
                      leg_open=M["hip"] * 0.165,
                      leg_length=M["inseam"] * (0.12 if "brief" in gl else 0.2))]
    if _is(gl, r"thermal|base layer|base-layer|long john|union suit|onesie|"
               r"heat-tech|grid-fleece|merino base|silk base|waffle|"
               r"fleece-lined|footed"):
        if _is(gl, r"bottom|legging|tight|trunk|boxer|pant") and "set" not in gl:
            return [_part("inner_bottom", style="compression",
                          rise=M["rise"] * 1.1, leg_open=M["hip"] * 0.15,
                          leg_length=M["inseam"] * (0.92 if "tight" in gl or
                                                    "legging" in gl else 0.3))]
        if _is(gl, r"top|shirt|crew|v-neck|mockneck|turtleneck|thermal crew|"
                   r"waffle top|base top|undershirt"):
            return [_part("inner_top", style="compression",
                          sleeve=("long" if _is(gl, r"long|heavyweight|"
                                                        r"turtleneck|footed") else
                                  "short" if "short" in gl else "long"),
                          straps=False, crop=False)]
        return [_part("inner_top", "THERMAL", style="compression", sleeve="long",
                      straps=False, crop=False),
                _part("inner_bottom", "THERMAL", style="compression",
                      rise=M["rise"] * 1.1, leg_open=M["hip"] * 0.15,
                      leg_length=M["inseam"] * 0.92)]
    if _is(gl, r"tight|legging|recovery|half-tight|liner|compression"):
        return [_part("inner_bottom", style="compression",
                      rise=M["rise"] * 1.06, leg_open=M["hip"] * 0.15,
                      leg_length=M["inseam"] * (0.15 if "short" in gl or
                                                "liner" in gl else 0.92))]
    if _is(gl, r"undershirt|vest|banyan|singlet|muscle tee|stringer|"
               r"airism|a-shirt|tank|scoop|boatneck|mockneck|turtleneck|"
               r"deep-v|silk undershirt|linen undershirt|posture|back-support"):
        sleeve = ("none" if _is(gl, r"vest|tank|singlet|stringer|a-shirt|"
                                     r"sleeveless|airism tank") else
                  "long" if _is(gl, r"long-sleeve|long sleeve|turtleneck base|"
                                     r"mockneck|compression long") else "half")
        return [_part("inner_top", style=("compression" if "compression" in gl
                                          else "vest" if sleeve == "none" else "tee"),
                      sleeve=sleeve, straps=sleeve == "none", crop=False)]
    # ------------------------------------------------------- underwear -----
    style = _inner_bottom_style(gl)
    leg_length = 0
    if style == "boxer":
        leg_length = M["inseam"] * (0.34 if "long" in gl else 0.28)
    elif style in ("trunk", "compression"):
        leg_length = M["inseam"] * 0.16
    elif style == "boyshort":
        leg_length = M["inseam"] * 0.12
    leg_open = M["hip"] * (0.20 if style in ("boxer", "compression") else 0.17)
    return [_part("inner_bottom", style=style, rise=M["rise"] * 1.02,
                  leg_open=leg_open, leg_length=leg_length)]


# --------------------------------------------------------------------------
# OUTERWEAR
# --------------------------------------------------------------------------
def _outerwear_parts(gl, M):
    # ------------------------------------------------------ swim / tech ----
    if _is(gl, r"wetsuit|drysuit|surf suit|dive"):
        return [_part("top", "SUIT", length=M["back"] + 120, sleeve="long",
                      neck="crew", collar="band", closure="zip", hem="plain",
                      ease=-10, hem_scale=1.0, pocket="none", slit=False),
                _part("pant", "SUIT", inseam=M["inseam"] * 0.95,
                      leg_open=M["hip"] * 0.14, waistband="band", pockets=False,
                      pleats=0, cuffs=False, leg_style="taper")]
    if _is(gl, r"rash guard|sun shirt|swim shirt"):
        return [_part("top", length=M["back"] + 30, sleeve="long", neck="crew",
                      collar="none", closure="none", hem="plain", ease=-10,
                      hem_scale=1.0, pocket="none", slit=False)]
    if _is(gl, r"swim vest|life vest|float suit|swim trunks|jammer|"
               r"board ?shorts|swim shorts|surf shorts|swim set"):
        if _is(gl, r"trunks|jammer|shorts"):
            return [_part("pant", **_pant_opts("swim shorts", M))]
        return [_part("top", length=M["back"] + 20, sleeve="none", neck="crew",
                      collar="none", closure="zip", hem="plain", ease=60,
                      hem_scale=1.0, pocket="none", slit=False)]

    # ------------------------------------------------- traditional wear ----
    if "saree" in gl or "sari" in gl:
        return [_part("top", "BLOUSE", length=M["back"] * 0.52, sleeve="cap",
                      neck="scoop", collar="none", closure="none", hem="plain",
                      ease=40, hem_scale=1.0, pocket="none", slit=False),
                _part("skirt", "PETTICOAT", length=M["back"] * 1.75, sweep=1.35,
                      panels=2, style="aline", waistband="drawcord")]
    if "lehenga" in gl:
        return [_part("top", "CHOLI", length=M["back"] * 0.48, sleeve="short",
                      neck="sweetheart", collar="none", closure="none",
                      hem="plain", ease=30, hem_scale=1.0, pocket="none",
                      slit=False),
                _part("skirt", "LEHENGA", length=M["back"] * 1.85, sweep=2.1,
                      panels=6, style="circle", waistband="band")]
    if "anarkali" in gl:
        return [_part("top", "KURTA", length=M["back"] + 380, sleeve="long",
                      neck="scoop", collar="mandarin", closure="none",
                      hem="tail", ease=110, hem_scale=1.35, pocket="none",
                      slit=False),
                _part("pant", "CHURIDAR", inseam=M["inseam"] * 0.9,
                      leg_open=M["hip"] * 0.145, waistband="elastic",
                      pockets=False, pleats=0, cuffs=True, leg_style="taper")]
    if _is(gl, r"sharara|gharara"):
        return [_part("top", "KURTA", length=M["back"] + 300, sleeve="long",
                      neck="scoop", collar="mandarin", closure="none",
                      hem="tail", ease=110, hem_scale=1.2, pocket="none",
                      slit=True),
                _part("pant", "SHARARA", inseam=M["inseam"] * 0.9,
                      leg_open=M["hip"] * 0.42, waistband="elastic",
                      pockets=False, pleats=0, cuffs=True, leg_style="wide")]
    if re.fullmatch(r"(salwar|patiala|churidar|pajama|pyjama|harem pants|"
                    r"aladdin pants|dhoti pants)\s*(pants?|pyjama)?", gl):
        return [_part("pant", **_pant_opts(gl, M))]
    if _is(gl, r"salwar|patiala"):
        return [_part("top", "KURTA", length=M["back"] + 320, sleeve="long",
                      neck="crew", collar="mandarin", closure="button",
                      hem="tail", ease=120, hem_scale=1.12, pocket="none",
                      slit=True),
                _part("pant", "SALWAR", inseam=M["inseam"] * 0.94,
                      leg_open=M["hip"] * 0.30, waistband="drawcord",
                      pockets=False, pleats=3, cuffs=True, leg_style="wide")]
    if _is(gl, r"churidar suit|kurta set|kameez"):
        return [_part("top", "KURTA", length=M["back"] + 320, sleeve="long",
                      neck="crew", collar="mandarin", closure="button",
                      hem="tail", ease=110, hem_scale=1.1, pocket="none",
                      slit=True),
                _part("pant", "CHURIDAR", inseam=M["inseam"] * 0.9,
                      leg_open=M["hip"] * 0.145, waistband="elastic",
                      pockets=False, pleats=0, cuffs=True, leg_style="taper")]
    if _is(gl, r"sherwani|bandhgala|jodhpuri|achkan|angarkha"):
        return [_part("top", length=M["back"] + (380 if "sherwani" in gl else 330),
                      sleeve="long", neck="crew", collar="mandarin",
                      closure="button", hem="plain", ease=90, hem_scale=1.06,
                      hood=False, pocket="welt", slit=True)]
    if _is(gl, r"dhoti|lungi|mundu|veshti|kilt|sarong|pareo|wrap skirt"):
        if _is(gl, r"pants"):
            return [_part("pant", **_pant_opts("wide leg pants", M))]
        return [_part("skirt", length=M["back"] * (1.15 if "skirt" in gl else 0.95),
                      sweep=1.15, panels=2, style="wrap", waistband="band")]
    if _is(gl, r"hakama|bakama"):
        return [_part("pant", "HAKAMA", inseam=M["inseam"] * 0.95,
                      leg_open=M["hip"] * 0.34,
                      waistband="band", pockets=False, pleats=6, cuffs=False,
                      leg_style="wide")]
    if _is(gl, r"agbada|boubou|kaftan|caftan|thobe|jellabiya|djellaba|burnous|"
               r"bisht|jubba|kandura|dishdasha|dashiki|chapan|chapan|"
               r"bathrobe|robe|dressing gown|housecoat|peignoir|kaftan cover"):
        return [_part("top", length=M["back"] + 420, sleeve="long", neck="v",
                      collar="none", closure="wrap", hem="plain", ease=160,
                      hem_scale=1.18, pocket="patch" if "kaftan" in gl else "none",
                      slit=True)]
    if _is(gl, r"kimono|yukata|haori|happi|noragi|samue|jinbei"):
        return [_part("top", length=M["back"] + 240, sleeve="long", neck="v",
                      collar="band", closure="wrap", hem="plain", ease=140,
                      hem_scale=1.05, pocket="none", slit=False)]
    if _is(gl, r"martial-arts gi|karate gi|judo gi|taekwondo|dobok|\bgi\b"):
        return [_part("top", length=M["back"] + 160, sleeve="three_quarter",
                      neck="v", collar="band", closure="wrap", hem="plain",
                      ease=120, hem_scale=1.05, pocket="none", slit=True)]

    # --------------------------------------------------------- suits/sets ---
    if _is(gl, r"\bsuit\b|two-piece|two piece|co-?ord|\bset\b|\bkit\b"):
        if _is(gl, r"swim|bathing"):
            return [_part("pant", **_pant_opts("swim shorts", M))]
        if _is(gl, r"ski|snow"):
            return [_part("top", "JACKET", length=M["back"] + 220, sleeve="long",
                          neck="crew", collar="band", closure="zip", hem="band",
                          ease=140, hem_scale=1.0, pocket="welt", slit=False),
                    _part("pant", "TROUSER", **_pant_opts("ski pants", M))]
        if _is(gl, r"pajama|pyjama|footie|onesie|union"):
            return [_part("top", length=M["back"] + 120, sleeve="long",
                          neck="crew", collar="band", closure="button",
                          hem="plain", ease=100, hem_scale=1.0, pocket="none",
                          slit=False),
                    _part("pant", "TROUSER", inseam=M["inseam"] * 0.98,
                          leg_open=M["hip"] * 0.21, waistband="elastic",
                          pockets=False, pleats=0, cuffs=True,
                          leg_style="straight")]
        if _is(gl, r"track|sweat|velour|lounge"):
            return [_part("top", "JACKET", length=_length_mm("hoodie", M),
                          sleeve="long", neck="crew", collar="band",
                          closure="zip", hem="band", ease=140, hem_scale=1.0,
                          pocket="welt", slit=False),
                    _part("pant", "TROUSER", **_pant_opts("track pants", M))]
        return [_part("top", "JACKET", length=M["back"] + 150, sleeve="long",
                      neck="v", collar="lapel", closure="button", hem="plain",
                      ease=90, hem_scale=1.0, pocket="welt", slit=False),
                _part("pant", "TROUSER", inseam=M["inseam"], leg_open=M["hip"] * 0.19,
                      waistband="band", pockets=True, pleats=1, cuffs=False,
                      leg_style="straight")]

    if _is(gl, r"leotard|unitard|catsuit|bodysuit"):
        return [_part("jumpsuit", length=M["back"] * 0.95,
                      inseam=M["inseam"] * 0.12, sleeve="long" if "long" in gl else "none",
                      neck="scoop", leg_style="taper", ease=-10)]

    if _is(gl, r"ski bib|\boverall\b|overalls\b"):
        return [_part("overalls", **_pant_opts("jeans", M))]
    if re.fullmatch(r"one-piece|one piece", gl):
        return [_part("jumpsuit", length=M["back"] * 0.95,
                      inseam=M["inseam"] * 0.12, sleeve="none",
                      neck="scoop", leg_style="taper", ease=-10)]
    if _is(gl, r"uniform|school uniform|scout uniform"):
        return [_part("top", length=M["back"] + 60, sleeve="long", neck="v",
                      collar="shirt", closure="button", hem="tail", ease=90,
                      hem_scale=1.0, pocket="patch", slit=False),
                _part("pant", "TROUSER", inseam=M["inseam"], leg_open=M["hip"] * 0.19,
                      waistband="band", pockets=True, pleats=0, cuffs=False,
                      leg_style="straight")]
    if _is(gl, r"ski bib|\boverall\b"):
        return [_part("overalls", **_pant_opts("jeans", M))]
    if re.fullmatch(r"one-piece|one piece", gl):
        return [_part("jumpsuit", length=M["back"] * 0.95,
                      inseam=M["inseam"] * 0.12, sleeve="none",
                      neck="scoop", leg_style="taper", ease=-10)]
    if _is(gl, r"uniform|school uniform|scout uniform"):
        return [_part("top", length=M["back"] + 60, sleeve="long", neck="v",
                      collar="shirt", closure="button", hem="tail", ease=90,
                      hem_scale=1.0, pocket="patch", slit=False),
                _part("pant", "TROUSER", inseam=M["inseam"],
                      leg_open=M["hip"] * 0.19, waistband="band", pockets=True,
                      pleats=0, cuffs=False, leg_style="straight")]
    if _is(gl, r"overalls|dungarees|coveralls|boilersuit|shortalls|skortall|"
               r"bib overalls|waders|chaps|salopettes|flight suit|jump suit|"
               r"jumpsuit|romper|playsuit|shortall"):
        if _is(gl, r"overalls|dungarees|coveralls|boilersuit|shortalls|"
                   r"skortall|waders|chaps|salopettes"):
            return [_part("overalls", **_pant_opts("jeans", M))]
        shorts = _is(gl, r"romper|playsuit|shortall|flight suit")
        return [_part("jumpsuit", length=M["back"] * (0.95 if shorts else 1.35),
                      inseam=M["inseam"] * (0.28 if shorts else 0.92),
                      sleeve=_top_sleeve(gl), neck=_top_neck(gl),
                      leg_style="wide" if "wide" in gl else "straight",
                      ease=_fit_ease(gl))]

    # --------------------------------------------------------- bottoms ------
    if _is(gl, r"skirt|skort|kilt|tutu|maxi tiered|midi pleated|mini micro"):
        return [_part("skirt", **_skirt_opts(gl, M))]
    if _is(gl, r"pinafore|apron dress|babydoll|cheongsam|qipao|hanbok|ao dai|"
               r"dirndl|cover-?up|\bslip\b|\bmaxi\b|\bmidi\b") and \
            not _is(gl, r"skirt|coat|cardigan|sweater\b.*cardigan"):
        opts = _dress_opts(gl, M)
        if _is(gl, r"\bmaxi\b|\bmidi\b") and "dress" not in gl:
            opts.update({"length": M["back"] * (2.0 if "maxi" in gl else 1.55),
                         "style": "tiered" if "tiered" in gl else "aline"})
        return [_part("dress", **opts)]
    if _is(gl, r"dress|gown") and "frock coat" not in gl:
        opts = _dress_opts(gl, M)
        if "sweater dress" in gl:
            opts.update({"sleeve": "long", "ease": 60})
        return [_part("dress", **opts)]
    if _is(gl, r"frock") and "coat" not in gl:
        return [_part("dress", **_dress_opts(gl, M))]
    if _is(gl, r"jeans|jean\b|chinos|trouser|cargo|joggers|sweatpants|"
               r"track pants|leggings|jeggings|jegging|palazzo|culottes|"
               r"cigarette|capris|shorts|bermuda|corduroy|linen pants|"
               r"pleated|slim-fit|wide-leg|breeches|jodhpurs|harem|hareem|"
               r"genie pants|dhoti pants|patiala pants|churidar|salwar\b|"
               r"pajama pants|pyjama pants|wind pants|tights|parachute|"
               r"balloon pants|paperbag|peg pants|hot pants|daisy dukes|"
               r"booty short|thigh boxer|legging|dickies|raw denim|"
               r"bell-bottoms|\bpants\b|\btrousers\b"):
        return [_part("pant", **_pant_opts(gl, M))]

    # ------------------------------------------------------ vests ----------
    if _is(gl, r"waistcoat|quilted vest|sweater vest|gilet|bodywarmer|"
               r"down vest|sherpa vest|puffer vest|faux-fur vest|utility vest|"
               r"knit vest|argyle vest|fishing vest|photo vest|safari vest|"
               r"tactical vest|\bvest\b|bundi|sadri|koti|nehru coat"):
        return [_part("top", length=M["back"] + 60, sleeve="none",
                      neck="v", collar="lapel" if _is(gl, r"waistcoat|blazer|nehru|bundi|sadri|koti") else "band",
                      closure="button", hem="band", ease=40, hem_scale=1.0,
                      pocket="welt", slit=False)]

    # --------------------------------------------- poncho / shawl / wrap ---
    if _is(gl, r"poncho|capelet|cape\b|cloak|shawl|stole|muff|pashmina|"
               r"blanket scarf|serape|ruana|shrug|bolero|^wrap$|wrap coat"):
        return [_part("poncho", length=M["back"] + (60 if _is(gl, r"bolero|shrug")
                                                    else 320),
                      sweep=1.55, sleeve="none", neck="crew", collar="none",
                      closure="none", hem="plain", hood=False, pocket="none",
                      ease=140, hem_scale=1.4, slit=False)]

    # ------------------------------------------------------------ knits ----
    if "hoodie" in gl:
        return [_part("top", length=_length_mm(gl, M), sleeve="long",
                      neck="crew", collar="none",
                      closure="zip" if "zip" in gl else "none", hem="band",
                      hood=True, pocket="kangaroo", ease=120, hem_scale=1.0,
                      slit=False)]
    if _is(gl, r"sweatshirt|sweater|pullover|cardigan|crewneck|turtleneck|"
               r"rollneck|mockneck|cable-knit|fisherman|fair isle|mohair|"
               r"cashmere|alpaca|argyle|twinset|half-zip|quarter-zip|"
               r"fleece pullover|zip fleece|pullover fleece|knit polo"):
        collar = "band"
        return [_part("top", length=_length_mm(gl, M), sleeve="long",
                      neck=("turtle" if "turtleneck" in gl else
                            "v" if "v-neck" in gl else "crew"),
                      collar=collar,
                      closure="wrap" if "cardigan" in gl else "none",
                      hem="band", hood=False, pocket="none", ease=100,
                      hem_scale=1.0, slit=False)]

    # ------------------------------------------------------------- tops ----
    if _is(gl, r"polo|henley"):
        return [_part("top", length=_length_mm(gl, M), sleeve=_top_sleeve(gl),
                      neck="henley" if "henley" in gl else "crew",
                      collar="polo" if "polo" in gl else "none",
                      closure="button", hem="plain", hood=False, pocket="none",
                      ease=70, hem_scale=1.0, slit=False)]
    if _is_tee(gl):
        # a knit tee: rib neck band, set-in short sleeve, straight hem, pullover
        return [_part("top", length=_length_mm(gl, M), sleeve=_top_sleeve(gl),
                      neck=_top_neck(gl), collar="band", closure="none",
                      hem="plain", hood=False,
                      pocket="patch" if "pocket tee" in gl else "none",
                      ease=_fit_ease(gl), hem_scale=1.0, slit=False)]
    if not _is_tee(gl) and _is(gl, r"shirt|button-down|oxford|flannel|linen|chambray|hawaiian|"
               r"guayabera|barong|aloha|camp shirt|bowling|grandad|"
               r"band collar|band-collar|western|pearl-snap|utility shirt|"
               r"safari shirt|fabric shirt|poet|ruffle shirt|pirate|peasant|"
               r"tunic shirt|crochet shirt|lắc|mesh shirt"):
        return [_part("top", length=_length_mm(gl, M), sleeve=_top_sleeve(gl),
                      neck="crew", collar=_top_collar(gl, "long"),
                      closure="button", hem="tail", hood=False, pocket="patch",
                      ease=_fit_ease(gl), hem_scale=1.0, slit=False)]
    if _is(gl, r"blazer|suit jacket|tuxedo jacket|sport coat|jacket|shacket|"
               r"coat|parka|trench|overcoat|peacoat|topcoat|duffle|puffer|"
               r"bomber|varsity|windbreaker|raincoat|field|trucker|fleece|"
               r"anorak|cagoule|smock|mac\b|mackintosh|slicker|shell|"
               r"softshell|hardshell|windshirt|puffa|liner|gilet|down|"
               r"chesterfield|inverness|ulster|greatcoat|tailcoat|blouson|"
               r"baracuta|harrington|sukajan|letterman|chore|work jacket|"
               r"engineer|shop coat|lab coat|chef coat|skajan|teddy|sherpa|"
               r"borg|quilted|insulated|stadium|bench|bench coat|coach|"
               r"biker|moto|cafe racer|racing|suede|shearling|wool|tweed|"
               r"boucle|sequin|plaid|houndstooth|pinstripe|herringbone|chore"):
        if _is(gl, r"dress|gown"):
            return [_part("dress", **_dress_opts(gl, M))]
        return [_part("top", length=_length_mm(gl, M), sleeve="long",
                      neck="v", collar=_top_collar(gl, "long"),
                      closure=("zip" if _is(gl, r"zip|bomber|parka|puffer|"
                                                    r"windbreaker|raincoat|field|"
                                                    r"shell|anorak|softshell|"
                                                    r"hardshell") else "button"),
                      hem="plain", hood=_is(gl, r"parka|field jacket|anorak"),
                      pocket="welt", ease=_fit_ease(gl), hem_scale=1.02,
                      slit=_is(gl, r"coat|trench"))]
    if _is(gl, r"tank|sleeveless|muscle|racerback|stringer|tube|bandeau|halter"):
        return [{"family": "top", "prefix": "", "opts": {
            "length": _length_mm(gl, M), "sleeve": "none", "neck": _top_neck(gl),
            "collar": "none", "closure": "none", "hem": "plain", "hood": False,
            "pocket": "none", "ease": _fit_ease(gl), "hem_scale": 1.0,
            "slit": False}}]
    if _is(gl, r"blouse|top\b|tunic|tabard|jerkin|doublet|pourpoint|surcoat|"
               r"gambeson|babydoll|corset|bustier|bandeau"):
        sleeve = _top_sleeve(gl)
        return [{"family": "top", "prefix": "", "opts": {
            "length": M["back"] * (0.62 if "crop" in gl else
                                   1.25 if "tunic" in gl else 0.92),
            "sleeve": sleeve if sleeve != "none" else "cap",
            "neck": _top_neck(gl), "collar": "none", "closure": "none",
            "hem": "peplum" if "peplum" in gl else "plain", "hood": False,
            "pocket": "none", "ease": 50,
            "hem_scale": 1.25 if _is(gl, r"peplum|tunic|ruffle") else 1.05,
            "slit": False}}]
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
        "sash": ["SASH INTERFACED AT CENTRE, ENDS TAPERED AND BAR-TACKED.",
                 "STITCH 301, 0.2 CM FROM ALL EDGES."],
    }[family]
    return base + extra
