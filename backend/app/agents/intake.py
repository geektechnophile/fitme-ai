"""Intake agent — turns a tapped-together request into a brief.

The console only collects a few things (who, what, size, fabric, colourway,
notes). PatternMaker wants a sentence plus a body chart, so this agent does the
translation: it validates the garment against the catalog, fills in defaults the
user left alone, and writes the prompt the model actually sees. That prompt is
part of the deliverable — it comes back in the report, so a pattern sheet can be
reproduced later.

The sentence describes the garment, not someone wearing it: the garment noun
comes first (it is the class the model predicts), then the pieces it is cut from,
then the cloth. Asking for "a women nursing bra" told the model about a customer
and it drafted a skirt; describing "a nursing bra … made of two cups, an
underband and two shoulder straps" tells it what to draw.
"""

from __future__ import annotations

import re

from .. import catalog, garments, measure
from ..schemas import Brief, JobRequest
from .base import Agent, AgentFailed

# The catalog's fabric list starts with denim, and the prompt now names the cloth
# it is cut from — so the default has to suit the garment. A bra is jersey, a
# polo shirt is cotton, jeans are denim; the category is only the fallback.
FABRIC_BY_GARMENT: list[tuple[str, tuple[str, ...]]] = [
    (r"bra|bralette|bustier|corset|brief|thong|panty|panties|knicker|lingerie|"
     r"slip|chemise|teddy|bodysuit", ("jersey", "mesh", "cotton", "satin", "silk")),
    (r"coat|parka|trench|anorak|puffer|bomber|jacket|blazer|gilet|vest|poncho",
     ("wool", "technical", "denim", "flannel", "satin")),
    (r"skirt|trouser|jeans|pant|short|legging|jogger|chino|dungaree|overall",
     ("denim", "cotton", "wool", "linen", "flannel")),
    (r"shirt|t-?shirt|tee|polo|top|blouse|hoodie|sweat|sweater|jumper|cardigan|"
     r"dress|gown|robe|jumpsuit|romper|tunic|kaftan|caftan",
     ("cotton", "jersey", "linen", "satin", "flannel")),
]

FABRIC_PREFERENCE = {
    "innerwear": ("jersey", "mesh", "cotton", "satin", "silk", "linen"),
}

# The subject of this prompt is a garment, not a person wearing one. PatternMaker
# reads the text and predicts panels, and "a women nursing bra" describes a
# customer — it drafted a skirt. So the garment comes first, the pieces it is sewn
# from come next, and nothing in the sentence is about a body, a photograph or a
# mannequin. There is no human in this pipeline to morph.
# ASCII only, and no possessives: the sentence goes through hydra as one quoted
# `input_text=` value, so an apostrophe would be an escape to get wrong and a
# dash would be flattened to a space by the time the model read it.
TEMPLATE = (
    "{garment}, {category} garment for {audience}, size {size}, "
    "made of {parts}. Cut from {fabric}, {colourway} colour. "
    "Flat 2D pattern pieces for sewing.{detail}"
)

# PatternMaker ignores this field — it is a pattern model, not an image model —
# but the engine contract has one, so it says what the *pattern* must not be
# rather than what a photograph must not contain.
NEGATIVE = "a body, a mannequin, a photograph, a 3D render — flat panels only"


def _default_fabric(garment: str, category: str, fabrics: list[str]) -> str:
    """The first fabric the catalog offers that suits the garment."""
    if not fabrics:
        return ""
    wants: tuple[str, ...] = ()
    for pattern, options in FABRIC_BY_GARMENT:
        if re.search(pattern, str(garment).lower()):
            wants = options
            break
    if not wants:
        wants = FABRIC_PREFERENCE.get(category, ())
    for want in wants:
        for fabric in fabrics:
            if want in fabric.lower():
                return fabric
    return fabrics[0]


# The prompt is handed to hydra as one quoted `input_text=` value and flattened
# to ASCII on the way out, so the symbols in a catalog fabric name are spelled
# before they get there: "180 g/m²" arrived at the model as "180 g/m" plus a
# stray space.
_TRANSLITERATE = str.maketrans({"²": "2", "³": "3", "·": "-", "–": "-",
                                "—": "-", "×": "x", "’": "'", "“": '"', "”": '"'})


def _ascii(text: str) -> str:
    return str(text).translate(_TRANSLITERATE).encode("ascii", "ignore").decode("ascii")


def _mid_sentence(text: str) -> str:
    """`Jersey 180 g/m²` → `jersey 180 g/m²`: the cloth is not a heading."""
    text = str(text)
    if text[:1].isupper() and text[1:2].islower():
        return text[0].lower() + text[1:]
    return text


# what the vocabulary can actually cut, best first — used to answer "then what?"
DRAFTABLE_HINT = re.compile(
    r"camisole|undershirt|vest|tee|t-shirt|shirt|blouse|top|slip|dress|skirt|"
    r"trouser|pant|short|jumpsuit|jacket|coat|hoodie|sweater|cardigan|robe")


def _draftable_examples(audience: str, category: str, limit: int = 4) -> str:
    """Four garments in this audience and category the model can actually draft."""
    menu = catalog.menu()
    row = next((a for a in menu["audiences"] if a["id"] == audience), None)
    pool: list[str] = []
    if row:
        for group in [row] + list(menu["audiences"]):
            for cat in group.get("categories", []):
                if group is row and cat["id"] != category:
                    continue
                pool.extend(cat.get("garments", []))
            if pool:
                break
    # a bra is refused, but suggesting "Shaping Shorts" to someone who asked for
    # one is its own small insult: keep the shapewear out of the list
    blocked = re.compile(r"cinch|shap|control|liner|insert|pad|gusset")
    usable = [g for g in pool if not garments.no_class_for(g) and not blocked.search(g.lower())]
    best = [g for g in usable if DRAFTABLE_HINT.search(g.lower())]
    picks: list[str] = []
    for name in best + usable:
        if name not in picks:
            picks.append(name)
        if len(picks) == limit:
            break
    if not picks:
        return "a top, a dress, a skirt or a pair of trousers"
    return ", ".join(picks)


class IntakeAgent(Agent):
    stage = "intake"
    label = "intake"

    def run(self, *, max_panels: int, allow_unsupported: bool = False) -> Brief:
        request: JobRequest = self.report.request
        self.start("reading the request")

        menu = catalog.menu()
        rows = {row["id"]: row for row in menu["audiences"]}
        audience = rows.get(request.audience)
        if audience is None:
            message = (f"audience {request.audience!r} is not in the catalog "
                       f"(have {', '.join(rows)})")
            self.fail(message)
            raise AgentFailed(message)

        problems = catalog.validate(request.audience, request.category,
                                    request.garment, request.size)
        hard = [p for p in problems if "size" not in p]
        if hard:
            self.fail("; ".join(hard))
            raise AgentFailed("; ".join(hard))

        # Ask the model for something its vocabulary has no class for and it will
        # round the request to the nearest class it does have — a bra became a
        # skirt and a waistband in every attempt. So say it now, in a second,
        # instead of twice in two minutes of GPU.
        missing = garments.no_class_for(request.garment)
        if missing and not allow_unsupported:
            message = (
                f"PatternMaker has no panel class for {missing}, and a "
                f"{request.garment} is built from them. Its vocabulary is "
                f"{garments.VOCABULARY}, so the model rounds the request to the "
                f"nearest class it has — a bra comes back as a skirt. Nothing was "
                f"run. Draftable instead: {_draftable_examples(request.audience, request.category)}."
            )
            self.fail(message)
            raise AgentFailed(message)

        options = list(menu["sizes"].get(request.audience) or [])
        size = request.size if request.size in options else catalog.default_size(request.audience)
        fabric = request.fabric if request.fabric in menu["fabrics"] else _default_fabric(
            request.garment, request.category, list(menu["fabrics"]))
        colourway = (request.colorway or "natural").strip().lower()

        chart = measure.chart(request.audience, size)
        # the notes are the only free text: they are the user's own words about
        # the garment, so they are appended, not blended in
        detail = (request.notes or "").strip()
        prompt = TEMPLATE.format(
            audience=request.audience, garment=request.garment.lower(),
            category=request.category, size=size, fabric=_mid_sentence(fabric),
            colourway=colourway, parts=garments.parts(request.garment),
            detail=(" " + detail.rstrip(".") + ".") if detail else "",
        )
        prompt = _ascii(prompt)

        brief = Brief(
            prompt=prompt, negative=NEGATIVE,
            garment=request.garment, category=request.category,
            audience=request.audience, size=size, fabric=fabric,
            colourway=colourway, detail=detail,
            measurements=dict(chart),
            max_panels=max_panels,
        )
        self.report.brief = brief

        normalised = []
        if request.size != size:
            normalised.append(f"size {request.size}→{size}")
        if request.fabric and request.fabric != fabric:
            normalised.append(f"fabric {request.fabric}→{fabric}")
        for entry in normalised:
            self.note(f"normalised {entry}")

        self.ok(f"{request.garment} · {request.audience} · size {size} · {fabric}",
                garment=request.garment, category=request.category, size=size,
                chest_cm=chart["chest"], waist_cm=chart["waist"], hip_cm=chart["hip"],
                panels_budget=max_panels)
        self.info(f"prompt · {prompt}")
        return brief
