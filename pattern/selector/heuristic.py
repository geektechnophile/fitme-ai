"""Deterministic brief -> spec parser.

This is not a toy fallback. It is the *contract test* for the model: whatever the VLM
returns has to survive the same validator, and it is also the answer when no model is
installed (offline desktop use, CI, the sandbox). It reads a brief the way a pattern
cutter would: silhouette first, then the details that block can actually deliver.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from ..contracts.spec import GarmentSpec

#: keyword -> (category, garment_type)
_CATEGORY: list[tuple[tuple[str, ...], str, str]] = [
    (("palazzo", "culotte"), "trousers", "trousers"),
    (("legging",), "trousers", "leggings"),
    (("jogger", "track pant", "sweatpant"), "joggers", "joggers"),
    (("short",), "shorts", "shorts"),
    (("jeans", "denim pant"), "jeans", "jeans"),
    (("trouser", "pant", "chino", "slacks"), "trousers", "trousers"),
    (("skirt",), "skirt", "skirt"),
    (("gown", "dress"), "dress", "dress"),
    (("kurta", "tunic top"), "kurta", "kurta"),
    (("polo",), "polo", "polo"),
    (("sweatshirt", "hoodie", "sweater", "jumper"), "sweatshirt", "sweatshirt"),
    (("shirt", "blouse", "oxford", "camp"), "shirt", "shirt"),
    (("tee", "t-shirt", "tshirt", "top", "henley", "tank"), "tee", "tee"),
]

_NECKLINE: list[tuple[tuple[str, ...], str]] = [
    (("v neck", "v-neck", "vneck"), "v"),
    (("scoop",), "scoop"),
    (("square",), "square"),
    (("band", "mandarin", "grandad"), "band"),
    (("collar", "button down", "button-down", "formal", "oxford"), "collar"),
    (("crew", "round neck", "crewneck", "round"), "crew"),
]

_SLEEVE: list[tuple[tuple[str, ...], str]] = [
    (("sleeveless", "tank", "vest", "strap"), "none"),
    (("cap sleeve", "cap-sleeve"), "cap"),
    (("long sleeve", "long-sleeve", "full sleeve"), "long"),
    (("3/4", "three quarter", "elbow"), "elbow"),
    (("short sleeve", "short-sleeve", "half sleeve"), "short"),
]

_LENGTH: list[tuple[tuple[str, ...], str]] = [
    (("crop", "cropped"), "crop"),
    (("ankle", "full length", "full-length"), "ankle"),
    (("maxi", "floor"), "maxi"),
    (("midi", "calf"), "midi"),
    (("knee", "above knee"), "knee"),
    (("tunic", "longline"), "tunic"),
    (("hip", "hip length"), "hip"),
]

#: fabric words -> (gsm, stretch %)
_FABRIC: list[tuple[tuple[str, ...], int, float]] = [
    (("chiffon", "georgette", "voile"), 90, 0.0),
    (("silk", "satin", "crepe"), 120, 0.0),
    (("linen",), 150, 0.0),
    (("jersey", "cotton jersey", "single jersey"), 165, 12.0),
    (("rib", "ribbed"), 200, 14.0),
    (("cotton", "poplin", "twill"), 180, 0.0),
    (("oxford",), 200, 0.0),
    (("flannel", "wool", "tweed"), 260, 0.0),
    (("fleece", "terry", "sweatshirt fleece"), 320, 8.0),
    (("denim",), 380, 3.0),
    (("canvas", "cordura"), 420, 0.0),
]

#: fit words -> ease cm
_EASE_WORDS: list[tuple[tuple[str, ...], float]] = [
    (("bodycon", "skin tight", "skin-tight"), 0.0),
    (("slim", "fitted", "tailored", "close fit"), 2.0),
    (("regular", "classic"), 6.0),
    (("relaxed", "comfort"), 10.0),
    (("oversized", "boxy", "baggy", "loose"), 16.0),
]

_FEMALE = ("woman", "women", "female", "ladies", "dress", "skirt", "blouse", "gown", "she", "her")
_MALE = ("man", "men", "male", "menswear", "him", "his")

_SIZES = {"xs": "s", "small": "s", "s": "s", "m": "m", "medium": "m", "l": "l", "large": "l", "xl": "l"}


@dataclass
class Drafted:
    """The fields the heuristic decided on, before validation."""

    fields: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    category_key: str = ""

    def note(self, text: str) -> None:
        self.reasons.append(text)


def _find(text: str, table, default):
    """First match wins; keys are matched on word boundaries, never as substrings."""
    for keys, value in table:
        for key in keys:
            if _match(text, key):
                return value, key
    return default, None


def _match(text: str, key: str) -> bool:
    """Word-boundary match that tolerates a plural: 'chino' finds 'chinos'."""
    return re.search(rf"(?<![a-z]){re.escape(key)}s?(?![a-z])", text) is not None


def _has(text: str, words) -> str | None:
    """Letter-boundary search: "women's" must not match the keyword "s"."""
    for w in words:
        if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text):
            return w
    return None


def parse_brief(brief: str, *, avatar: str | None = None) -> Drafted:
    """Turn a natural-language brief into selector fields plus a design block."""
    text = f" {brief.lower()} "
    out = Drafted()

    gender = "female" if _has(text, _FEMALE) else "male" if _has(text, _MALE) else None
    if gender is None:
        gender = "female"
        out.note("no gender cue: defaulted to female")

    # "short sleeve" is a sleeve, not a pair of shorts
    body_text = re.sub(r"short[- ]sleeved?", " ", text)
    category, garment_type, cat_key = "tee", "tee", None
    for keys, cat, gtype in _CATEGORY:
        hit = next((k for k in keys if _match(body_text, k)), None)
        if hit:
            category, garment_type, cat_key = cat, gtype, hit
            break
    out.category_key = cat_key or category
    if cat_key:
        out.note(f"category {category} from '{cat_key}'")

    silhouette = "top"
    if category in {"trousers", "jeans", "joggers", "shorts"}:
        silhouette = "trousers"
    elif category == "skirt":
        silhouette = "skirt"
    elif category == "dress":
        silhouette = "dress"

    neckline, nk = _find(text, _NECKLINE, "crew")
    if nk:
        out.note(f"neckline {neckline} from '{nk}'")

    default_sleeve = {
        "shirt": "long",
        "sweatshirt": "long",
        "kurta": "long",
        "dress": "cap",
        "polo": "short",
        "tee": "short",
    }.get(category, "none")
    if silhouette in {"skirt", "trousers"}:
        default_sleeve = "none"
    sleeve, sl = _find(text, _SLEEVE, default_sleeve)
    if silhouette in {"skirt", "trousers"}:
        sleeve = "none"
    elif sleeve == "none" and silhouette == "dress" and _has(text, ("sleeveless", "strap", "tank")):
        sleeve = "none"
    if sl:
        out.note(f"sleeve {sleeve} from '{sl}'")

    default_length = {
        "top": "hip",
        "dress": "knee",
        "skirt": "knee",
        "trousers": "ankle",
    }[silhouette]
    length, ln = _find(text, _LENGTH, default_length)
    if ln:
        out.note(f"length {length} from '{ln}'")
    if silhouette in {"skirt", "trousers"} and length in {"crop", "hip", "tunic"}:
        length = "knee" if silhouette == "skirt" else "ankle"

    gsm, stretch, fk = 180, 0.0, None
    for keys, grams, pct in _FABRIC:
        hit = next((k for k in keys if _match(text, k)), None)
        if hit:
            gsm, stretch, fk = grams, pct, hit
            break
    if fk:
        out.note(f"fabric {gsm} gsm / {stretch:.0f}% stretch from '{fk}'")

    ease, ek = _find(text, _EASE_WORDS, None)
    if ease is None:
        ease = {
            "tee": 6.0,
            "shirt": 8.0,
            "polo": 6.0,
            "kurta": 10.0,
            "sweatshirt": 14.0,
            "dress": 8.0,
            "skirt": 4.0,
            "trousers": 8.0,
            "jeans": 3.0,
            "joggers": 8.0,
            "shorts": 8.0,
        }[category]
        out.note(f"ease {ease:.1f} cm from the {category} default")
    else:
        out.note(f"ease {ease:.1f} cm from '{ek}'")
    if silhouette == "skirt" and ease > 8.0:
        ease = 8.0
    if category == "jeans" and ease > 6.0:
        ease = 6.0

    sa = 1.0
    if "denim" in text or category == "jeans":
        sa = 1.5
    elif "chiffon" in text or "silk" in text:
        sa = 0.8
    out.note(f"seam allowance {sa:.1f} cm")

    design: dict = {"silhouette": silhouette, "darts": False}
    flare, flk = _find(
        text,
        [
            (("pencil", "bodycon"), -30.0),
            (("skater", "circle", "full"), 180.0),
            (("flared", "flare"), 130.0),
            (("a line", "a-line", "aline"), 90.0),
            (("straight", "column"), 0.0),
        ],
        None,
    )
    if flare is None:
        flare = {"dress": 60.0, "skirt": 60.0}.get(silhouette, 0.0)
    else:
        out.note(f"flare {flare:.0f} mm from '{flk}'")
    design["flare_mm"] = flare
    if silhouette in {"dress", "skirt"} and length in {"maxi", "midi"}:
        design["hem_sag_mm"] = 20.0 if flare > 80 else 0.0

    if silhouette == "trousers":
        hem, hk = _find(
            text,
            [
                (("legging", "skinny"), 120.0),
                (("slim", "tapered", "cigarette", "jogger"), 160.0),
                (("palazzo", "culotte", "wide leg", "wide-leg"), 300.0),
                (("straight", "classic", "chino"), 200.0),
                (("short", "bermuda"), 260.0),
            ],
            200.0,
        )
        design["trouser_hem_mm"] = hem
        if hk:
            out.note(f"hem {hem:.0f} mm from '{hk}'")
        if "high waist" in text or "high-waisted" in text:
            design["waistband_mm"] = 55.0

    if category in {"tee", "shirt", "polo", "dress"} and ease <= 2.0 and silhouette != "dress":
        design["darts"] = True
        out.note("darts on: fitted block")

    size = "M"
    sized = re.search(
        r"(?:\bsize|\bsz\.?)\s*[:=-]?\s*(xxl|xl|xs|extra large|large|medium|small|s|m|l)\b", text
    )
    hit_word = sized.group(1) if sized else _has(text, tuple(_SIZES))
    if hit_word:
        size = _SIZES[hit_word].upper()
        out.note(f"size {size} from '{hit_word}'")

    spec_fields = {
        "gender": gender,
        "category": category,
        "garment_type": garment_type,
        "avatar": avatar or f"{gender}-{size.lower()}",
        "ease_cm": round(ease, 1),
        "fabric_gsm": int(gsm),
        "stretch_pct": float(stretch),
        "neckline": neckline,
        "sleeve": sleeve,
        "length": length,
        "seam_allowance_cm": sa,
        "design": design,
    }
    out.fields = spec_fields
    return out


#: generic garment nouns - a name is cut at the first of these
NOUNS = (
    "tee",
    "t-shirt",
    "shirt",
    "blouse",
    "polo",
    "sweatshirt",
    "hoodie",
    "kurta",
    "dress",
    "gown",
    "skirt",
    "trousers",
    "pant",
    "jeans",
    "joggers",
    "shorts",
    "top",
)

_LEAD = {"a", "an", "the", "for", "of", "in", "with", "my", "our", "this", "some"}
_TAIL = {"in", "with", "for", "of", "on", "at", "from", "to", "and", "that", "which"}


#: a name is cut at a generic noun or at any category word ("chinos", "palazzo")
STOPS: tuple[str, ...] = NOUNS + tuple(sorted({key for keys, _c, _g in _CATEGORY for key in keys}))


def _cut_at(words: list[str], pool: tuple[str, ...]) -> tuple[list[str], bool]:
    """Prefix of ``words`` up to the first word in ``pool``, and whether it hit."""
    out: list[str] = []
    for word in words:
        out.append(word)
        if any(_match(word, key) for key in pool):
            return out, True
    return out, False


def garment_name(brief: str) -> str:
    """Readable name from a brief: cut at the garment noun, drop articles.

    "a relaxed crew neck tee in soft cotton jersey" -> "Relaxed Crew Neck Tee"
    """
    text = re.sub(r"'s\b", "", brief.lower())
    text = re.sub(r"[^a-z0-9 -]+", " ", text)
    words = [w for w in text.split() if w]
    if not words:
        return "Garment"
    cut, hit = _cut_at(words, NOUNS)  # prefer the garment noun: "shirt"
    if not hit:
        cut, _hit = _cut_at(words, STOPS)  # else a category word: "chinos"
    while cut and cut[0] in _LEAD:
        cut.pop(0)
    while cut and cut[-1] in _TAIL:
        cut.pop()
    if not cut:
        cut = words[:4]
    name = " ".join(cut[:6])[:48].strip()
    return name.title() or "Garment"


def build_spec(brief: str, *, avatar: str | None = None, spec_id: str | None = None) -> GarmentSpec:
    """Parse a brief and return a *validated* spec (raises only if the brief is empty)."""
    if not brief or not brief.strip():
        raise ValueError("empty brief")
    drafted = parse_brief(brief, avatar=avatar)
    gold = drafted.fields
    ident = spec_id or "ai-" + hashlib.sha1(brief.strip().lower().encode()).hexdigest()[:8]
    name = garment_name(brief)
    payload = {"id": ident, "name": name, **gold}
    try:
        return GarmentSpec.model_validate(payload)
    except Exception:
        # The coherence rules rejected the *combination*; drop the optional styling
        # until it validates. The selector fields are what the user asked for.
        payload["design"] = {k: v for k, v in {**(payload.get("design") or {})}.items() if k == "silhouette"}
        return GarmentSpec.model_validate(payload)


__all__ = ["NOUNS", "STOPS", "Drafted", "build_spec", "garment_name", "parse_brief"]
