"""The colour palette and the fabric chart (owner, 24 Dec 2026).

Every garment the studio fits can be given a colourway (one colour from the standard
palette) and a fabric (one row of the fabric chart). The owner picks them in the Fit
tab or on the outfit gallery page, so each generated garment can be a different
colour-and-fabric combination.

The fabric chart uses planning ranges from common garment-industry practice (fibre
content, weight, drape, stretch, care, typical use). They are for choosing, not a
laboratory result. The 3D drape follows the simulation preset of the same fabric
name (garment/fabrics.py).
"""

from __future__ import annotations

import re

from fitme.garment.spec import Fabric, GarmentSpec

PALETTE: tuple[dict, ...] = (
    {"id": "ink-navy", "name": "Ink navy", "hex": "#1f2a44", "family": "blue"},
    {"id": "sky", "name": "Sky blue", "hex": "#8fb8de", "family": "blue"},
    {"id": "charcoal", "name": "Charcoal", "hex": "#36454f", "family": "neutral"},
    {"id": "slate-grey", "name": "Slate grey", "hex": "#6b7685", "family": "neutral"},
    {"id": "jet-black", "name": "Jet black", "hex": "#15151a", "family": "neutral"},
    {"id": "ivory", "name": "Ivory", "hex": "#f5f1e6", "family": "neutral"},
    {"id": "stone", "name": "Stone", "hex": "#c9bfae", "family": "neutral"},
    {"id": "camel", "name": "Camel", "hex": "#c19a6b", "family": "warm"},
    {"id": "mustard", "name": "Mustard", "hex": "#d9a521", "family": "warm"},
    {"id": "terracotta", "name": "Terracotta", "hex": "#b5573b", "family": "warm"},
    {"id": "blush", "name": "Blush", "hex": "#e8b4b8", "family": "warm"},
    {"id": "burgundy", "name": "Burgundy", "hex": "#6d1f2f", "family": "red"},
    {"id": "forest", "name": "Forest green", "hex": "#2e4a3a", "family": "green"},
    {"id": "sage", "name": "Sage", "hex": "#9caf88", "family": "green"},
)

# one row per catalogue fabric: what it is made of, how heavy, how it hangs, how to care
FABRIC_CHART: tuple[dict, ...] = (
    {"fabric": "cotton", "name": "Cotton", "fibre": "100% cotton",
     "weight_gsm": "120–200", "drape": "crisp to soft", "stretch": "none",
     "care": "machine wash 40 °C", "use": "shirts, tees, casual trousers"},
    {"fabric": "denim", "name": "Denim", "fibre": "cotton twill, 98–100% cotton",
     "weight_gsm": "310–420", "drape": "stiff, softens with wear", "stretch": "low",
     "care": "wash cold, inside out", "use": "jeans, jackets"},
    {"fabric": "wool", "name": "Wool", "fibre": "wool or wool blend",
     "weight_gsm": "180–320", "drape": "soft, structured", "stretch": "low",
     "care": "dry clean or hand wash", "use": "suits, coats, knitwear"},
    {"fabric": "silk", "name": "Silk", "fibre": "100% silk or silk blend",
     "weight_gsm": "45–110", "drape": "fluid, light", "stretch": "none",
     "care": "dry clean", "use": "dresses, blouses, scarves"},
    {"fabric": "linen", "name": "Linen", "fibre": "100% linen",
     "weight_gsm": "150–250", "drape": "crisp, relaxed", "stretch": "none",
     "care": "wash 30–40 °C, expect creasing", "use": "summer shirts, trousers"},
    {"fabric": "jersey", "name": "Jersey", "fibre": "cotton or viscose knit with elastane",
     "weight_gsm": "150–220", "drape": "soft, close to the body", "stretch": "medium",
     "care": "machine wash cold", "use": "tees, leggings, dresses"},
    {"fabric": "fleece", "name": "Fleece", "fibre": "polyester fleece",
     "weight_gsm": "200–400", "drape": "soft, full", "stretch": "medium",
     "care": "machine wash cold, no fabric softener", "use": "sweatshirts, jackets"},
    {"fabric": "polyester", "name": "Polyester", "fibre": "100% polyester",
     "weight_gsm": "70–150", "drape": "smooth, light", "stretch": "none",
     "care": "machine wash", "use": "linings, sportswear, light jackets"},
    {"fabric": "leather", "name": "Leather", "fibre": "full-grain or nappa leather",
     "weight_gsm": "0.9–1.4 mm thick", "drape": "structured", "stretch": "none",
     "care": "professional clean only", "use": "jackets, skirts, belts"},
    {"fabric": "satin", "name": "Satin", "fibre": "polyester satin weave",
     "weight_gsm": "110–180", "drape": "fluid, glossy", "stretch": "none",
     "care": "gentle wash, cool iron", "use": "evening dresses, blouses, linings"},
    {"fabric": "velvet", "name": "Velvet", "fibre": "cotton or polyester pile",
     "weight_gsm": "280–380", "drape": "soft, heavy pile", "stretch": "low",
     "care": "dry clean, brush pile", "use": "evening wear, upholstery-look jackets"},
    {"fabric": "chiffon", "name": "Chiffon", "fibre": "polyester sheer plain weave",
     "weight_gsm": "30–60", "drape": "very fluid, sheer", "stretch": "none",
     "care": "hand wash cold", "use": "scarves, overlays, summer blouses"},
    {"fabric": "crepe", "name": "Crepe", "fibre": "wool or polyester crepe",
     "weight_gsm": "140–220", "drape": "textured, fluid", "stretch": "low",
     "care": "dry clean or gentle wash", "use": "dresses, suits, scarves"},
    {"fabric": "tweed", "name": "Tweed", "fibre": "wool blend bouclé weave",
     "weight_gsm": "300–450", "drape": "structured, textured", "stretch": "none",
     "care": "dry clean only", "use": "jackets, skirts, coats"},
    {"fabric": "corduroy", "name": "Corduroy", "fibre": "cotton wale pile",
     "weight_gsm": "250–350", "drape": "soft, ridged pile", "stretch": "low",
     "care": "machine wash cold, inside out", "use": "trousers, shirts, jackets"},
    {"fabric": "canvas", "name": "Canvas", "fibre": "cotton plain weave, heavy",
     "weight_gsm": "280–420", "drape": "stiff, holds shape", "stretch": "none",
     "care": "machine wash cold", "use": "workwear, bags, structured jackets"},
    {"fabric": "organza", "name": "Organza", "fibre": "silk or polyester sheer weave",
     "weight_gsm": "30–70", "drape": "crisp, sheer", "stretch": "none",
     "care": "hand wash cold", "use": "evening overlays, bridal, trims"},
)

PALETTE_BY_ID = {c["id"]: c for c in PALETTE}
CHART_BY_FABRIC = {r["fabric"]: r for r in FABRIC_CHART}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def catalogue() -> dict:
    """What the client draws the palette and the fabric chart from."""
    return {"palette": [dict(c) for c in PALETTE], "fabrics": [dict(r) for r in FABRIC_CHART]}


def clean_look(look: dict | None) -> dict:
    """A validated look: a palette id, a colour value, or a canonical
    colour spec (fitme.contracts.color), plus a catalogue fabric.

    Anything missing is left out, so a look never overwrites the garment's own values
    unless the owner chose them. Raises ValueError for an unknown colour or fabric.

    Whenever a colour is resolved, the canonical ``color_spec`` rides
    along: srgb_hex + cie_lab (D65) + the nearest Pantone TCX / Coloro
    physical match (Delta E00-gated), so manifests and tech packs never
    rely on the screen hex alone.
    """
    if not look:
        return {}
    out: dict = {}
    colour = look.get("colour")
    spec_in = look.get("color_spec") or look.get("colour_spec")
    if spec_in and (colour or look.get("palette_id")):
        raise ValueError("choose a colour spec, a palette colour, or a colour value — not two")
    if colour and look.get("palette_id"):
        raise ValueError("choose a colour from the palette or a colour value, not both")
    if look.get("palette_id"):
        if look["palette_id"] not in PALETTE_BY_ID:
            raise ValueError(f"no palette colour {look['palette_id']!r}")
        colour = PALETTE_BY_ID[look["palette_id"]]["hex"]
    if spec_in:
        from fitme.contracts.color import normalize_color_spec

        canonical = normalize_color_spec(spec_in)
        colour = canonical["srgb_hex"]
        out["color_spec"] = canonical
    if colour:
        if not HEX.match(str(colour)):
            raise ValueError(f"the colour {colour!r} is not a #rrggbb value")
        out["colour"] = str(colour).lower()
        if "color_spec" not in out:
            from fitme.contracts.color import normalize_color_spec

            out["color_spec"] = normalize_color_spec({"srgb_hex": out["colour"]})
    if look.get("fabric"):
        if str(look["fabric"]) not in CHART_BY_FABRIC:
            raise ValueError(f"no fabric {look['fabric']!r} in the fabric chart")
        out["fabric"] = str(look["fabric"])
    return out


def apply_look(spec, look: dict | None):
    """The garment spec with the chosen colour and fabric on every piece.

    `spec` is a GarmentSpec or its JSON dict. Returns a GarmentSpec (a copy)."""
    spec = spec if isinstance(spec, GarmentSpec) else GarmentSpec.model_validate(spec)
    chosen = clean_look(look)
    if not chosen:
        return spec
    out = spec.model_copy(deep=True)
    for piece in out.pieces:
        if "colour" in chosen:
            piece.look = piece.look.model_copy(update={"colour": chosen["colour"]})
        if "fabric" in chosen:
            piece.fabric = Fabric(chosen["fabric"])
    return out
