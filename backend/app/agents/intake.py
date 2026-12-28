"""Intake agent — turns a tapped-together request into a brief.

The console only collects a few things (who, what, size, fabric, colourway,
notes). PatternMaker wants a sentence plus a body chart, so this agent does the
translation: it validates the garment against the catalog, fills in defaults the
user left alone, and writes the prompt the model actually sees. That prompt is
part of the deliverable — it comes back in the report, so a pattern sheet can be
reproduced later.
"""

from __future__ import annotations

from .. import catalog, measure
from ..schemas import Brief, JobRequest
from .base import Agent, AgentFailed

# the catalog's fabric list starts with denim, which is right for a jacket and
# absurd for a bra; the model reads this word, so it gets picked per category
FABRIC_PREFERENCE = {
    "innerwear": ("jersey", "mesh", "cotton", "satin", "silk", "linen"),
}

TEMPLATE = (
    "a {audience} {garment}, {category} garment, size {size}, {fabric} fabric, "
    "flat pattern pieces, {colourway}, {detail}"
)

NEGATIVE = (
    "person, mannequin, hanger, logo, text, watermark, several garments, "
    "photograph, blurry, cropped"
)


def _default_fabric(category: str, fabrics: list[str]) -> str:
    """The first fabric the catalog offers that suits the category."""
    if not fabrics:
        return ""
    for want in FABRIC_PREFERENCE.get(category, ()):
        for fabric in fabrics:
            if want in fabric.lower():
                return fabric
    return fabrics[0]


class IntakeAgent(Agent):
    stage = "intake"
    label = "intake"

    def run(self, *, max_panels: int) -> Brief:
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

        options = list(menu["sizes"].get(request.audience) or [])
        size = request.size if request.size in options else catalog.default_size(request.audience)
        fabric = request.fabric if request.fabric in menu["fabrics"] else _default_fabric(
            request.category, list(menu["fabrics"]))
        colourway = (request.colorway or "natural").strip().lower()

        chart = measure.chart(request.audience, size)
        detail = (request.notes or "").strip() or f"standard {request.garment.lower()} drafting"
        prompt = TEMPLATE.format(
            audience=request.audience, garment=request.garment.lower(),
            category=request.category, size=size, fabric=fabric,
            colourway=colourway, detail=detail,
        )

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
