"""Does the draft match the request?

SwiftTailor's PatternMaker classifies a garment from a vocabulary of 77 panel
classes and is not always listening to the prompt: asked for a nursing bra it
returned two skirt panels, 64 × 58 cm, which the studio then sewed, rendered and
graded 100/100. The model is what it is; noticing is the studio's job.

So the class vocabulary is mapped back to garment families here, and a draft is
accepted only when the families it produced have something in common with the
families the request implies. Names that are not in the vocabulary — the mock's
`front`/`back`, a model naming its own panels — are never judged: silence is
safer than a guess, and a false refusal costs a garment.

The second rule is size. A bra is a small thing: a panel taller than 70 cm is not
a bra no matter what it is called, and an accessory-sized request with 4 700 cm²
of cloth is a different garment wearing the wrong title.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

# --------------------------------------------------------------- vocabulary
# ordered: a name is filed under the first family that matches, so the cuff of a
# skirt (`sl_left_cuff_skirt_f`) is a skirt part, not a sleeve part
FAMILY_RULES: list[tuple[str, str]] = [
    (r"skirt", "skirt"),
    (r"pant", "pant"),
    (r"torso", "torso"),
    (r"cuff|sleeve", "sleeve"),
    (r"^(wb_|waistband)", "waistband"),
    (r"collar", "collar"),
    (r"hood", "hood"),
]

FAMILY_WORD = {
    "skirt": "a skirt",
    "pant": "trousers",
    "torso": "a bodice",
    "sleeve": "a sleeve",
    "waistband": "a waistband",
    "collar": "a collar",
    "hood": "a hood",
}

# what a request can legitimately come back as.  Anything not listed here is not
# judged at all — the catalog has 2 293 names and none of them should be refused
# because this table had no row for it.
# (pattern, families it may be made of, the pieces it is sewn from)
#
# The third column is what goes into the prompt. A pattern model that is handed
# "a women nursing bra, innerwear garment" is being told who wears it; handed
# "made of two cups, an underband and two shoulder straps" it is being told what
# to draw. The garment is the subject here — there is no person in this pipeline.
GARMENT_RULES: list[tuple[str, frozenset[str], str]] = [
    # innerwear tops: cups, band, straps — a bodice or a sleeve, never a skirt
    (r"bra|bralette|bandeau|bustier|corset|corslet|binder|triangle|bralet|"
     r"torsolette|slip|chemise|teddy|babydoll|cami", frozenset({"torso", "sleeve"}),
     "two cups, an underband and two shoulder straps"),
    # bottoms
    (r"skirt|kilt|sarong|petticoat|tutu", frozenset({"skirt"}),
     "a front panel, a back panel and a waistband"),
    (r"brief|thong|panties|panty|knicker|hipster|boyshort",
     frozenset({"torso", "skirt", "pant"}),
     "a front panel, a back gusset and an elastic waistband"),
    (r"trouser|jeans|pant|short|legging|jogger|capri|culotte|chino|dungaree|"
     r"overall|jumpsuit|romper|playsuit", frozenset({"pant"}),
     "a front leg, a back leg and a waistband"),
    # whole-body garments can be any of the parcels
    (r"dress|gown|robe|kimono|hanbok|sari|saree|caftan|kaftan|abaya|djellaba|"
     r"thobe|tunic|dashiki", frozenset({"torso", "skirt", "sleeve"}),
     "a bodice and a skirt, joined at the waist"),
    # tops and outer layers
    (r"hoodie|sweatshirt|sweater|jumper|cardigan", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a hood"),
    (r"shirt|t-?shirt|tee|polo|top|blouse", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a collar"),
    (r"jacket|coat|blazer|vest|waistcoat|poncho", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a collar"),
    (r"swim|bikini|maillot|bather|tankini|monokini", frozenset({"torso", "pant", "skirt"}),
     "a front, a back and straps"),
]

DEFAULT_PARTS = "a front panel and a back panel"

# small innerwear has a size as well as a shape
SMALL_RULES = (r"bra|bralette|bandeau|brief|pant|thong|bikini|underwear|"
               r"knicker|boxer|boyshort|hipster|string")
SMALL_MAX_SIDE_CM = 60.0
SMALL_MAX_AREA_CM2 = 3000.0


# PatternMaker's vocabulary comes from GarmentCodeData: a fixed list of 77 classes
# — torso, sleeve, collar, hood, skirt, waistband and trouser panels. There is no
# cup, no underband and no gusset, so a garment built from those cannot be drafted
# at all: the model rounds the request to the nearest class it does have. Four
# attempts at a bra produced skirt_front, skirt_back, wb_front and wb_back, with
# and without a hint. Saying so in one second is better than saying it in two
# minutes of GPU.
NO_CLASS_RULES: list[tuple[str, str]] = [
    (r"\bbra\b|brassi|bralette|bandeau|bustier|corset|bralet|torsolette|binder",
     "cups, an underband or straps"),
    (r"\bbriefs?\b|thong|panties|panty|knicker|hipster|boyshort|gusset|jockstrap",
     "a gusset or a leg opening"),
]

VOCABULARY = ("torso, sleeve, collar, hood, skirt, waistband and trouser panels")


def no_class_for(garment: str) -> str | None:
    """What the vocabulary is missing for this garment, or None if it has it."""
    name = str(garment or "").lower()
    for pattern, missing in NO_CLASS_RULES:
        if re.search(pattern, name):
            return missing
    return None


def family_of(panel_name: str) -> str | None:
    """The garment family a panel class belongs to, or None if unrecognised."""
    name = str(panel_name).strip().lower()
    for pattern, family in FAMILY_RULES:
        if re.search(pattern, name):
            return family
    return None


def _row(garment: str) -> tuple[frozenset[str], str] | None:
    name = str(garment or "").strip().lower()
    for pattern, families, parts in GARMENT_RULES:
        if re.search(pattern, name):
            return families, parts
    return None


def expected_families(garment: str) -> frozenset[str] | None:
    """The families a draft of `garment` may be made of. None = do not judge."""
    row = _row(garment)
    return row[0] if row else None


def parts(garment: str) -> str:
    """The pieces a `garment` is sewn from — the subject of the prompt.

    PatternMaker reads a description of a garment and predicts panels; naming
    the panels it is supposed to draw is the closest thing to an instruction this
    model accepts. Unknown garments get the plain two-panel answer rather than a
    guess.
    """
    row = _row(garment)
    return row[1] if row else DEFAULT_PARTS


def is_small(garment: str) -> bool:
    return bool(re.search(SMALL_RULES, str(garment or "").lower()))


# ------------------------------------------------------------------- spans
def spans(spec: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Every panel's bounding box in cm: {name: (width, height)}."""
    pattern = (spec or {}).get("pattern") if isinstance(spec, dict) else None
    pattern = pattern if isinstance(pattern, dict) else {}
    panels = pattern.get("panels") or {}
    out: dict[str, tuple[float, float]] = {}
    if not isinstance(panels, dict):
        return out
    for name, panel in panels.items():
        if not isinstance(panel, dict):
            continue
        xs: list[float] = []
        ys: list[float] = []
        for vertex in panel.get("vertices") or []:
            try:
                xs.append(float(vertex[0]))
                ys.append(float(vertex[1]))
            except (TypeError, ValueError, IndexError):
                continue
        if len(xs) < 3:
            continue
        out[str(name)] = (max(xs) - min(xs), max(ys) - min(ys))
    return out


# ------------------------------------------------------------------- audit
def mismatch(garment: str, panels: dict[str, tuple[float, float]]) -> str | None:
    """The garment the model drafted is not the garment that was asked for."""
    families: dict[str, list[str]] = {}
    for name in panels:
        family = family_of(name)
        if family:
            families.setdefault(family, []).append(str(name))
    expected = expected_families(garment)
    if not (expected and families) or (set(families) & expected):
        return None
    made = " and ".join(FAMILY_WORD[f] for f in sorted(families))
    names = describe(sorted(n for group in families.values() for n in group))
    return (f"the draft is {made} ({names}), not a {garment} — "
            f"draft the {garment} itself")


def size_problems(garment: str, panels: dict[str, tuple[float, float]]) -> list[str]:
    """A small garment that came back the size of a coat."""
    if not panels or not is_small(garment):
        return []
    widest = max((max(w, h) for w, h in panels.values()), default=0.0)
    area = sum(w * h for w, h in panels.values())
    if widest > SMALL_MAX_SIDE_CM:
        return [f"a {garment} is not {widest:.0f} cm across — "
                f"the biggest panel is larger than the garment"]
    if area > SMALL_MAX_AREA_CM2:
        return [f"a {garment} does not use {area:.0f} cm² of cloth"]
    return []


def audit(garment: str, panels: dict[str, tuple[float, float]]) -> list[str]:
    """Problems the request and the draft disagree about. Empty = no objection."""
    if not panels:
        return []
    found = []
    wrong = mismatch(garment, panels)
    if wrong:
        found.append(wrong)
    found.extend(size_problems(garment, panels))
    return found


def describe(panels: Iterable[str]) -> str:
    """`skirt_front, skirt_back (+3 more)` — for a log line, never for a prompt."""
    names = [str(n) for n in panels]
    if not names:
        return "none"
    if len(names) <= 3:
        return ", ".join(names)
    return ", ".join(names[:3]) + f" (+{len(names) - 3} more)"
