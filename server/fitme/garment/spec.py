"""The garment specification: the only thing an outfit photo, a catalogue entry or a person edits.

It is a closed vocabulary with limits on every number, so a language model can fill it in but can
never produce something the pattern engine cannot build.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Fabric(StrEnum):
    cotton = "cotton"
    denim = "denim"
    wool = "wool"
    silk = "silk"
    linen = "linen"
    jersey = "jersey"
    fleece = "fleece"
    polyester = "polyester"
    leather = "leather"
    # Extended fan-deck fabrics (CLO-scale material library); every member
    # needs a cloth preset in garment/fabrics.py and a chart row in
    # garment/colourways.py.
    satin = "satin"
    velvet = "velvet"
    chiffon = "chiffon"
    crepe = "crepe"
    tweed = "tweed"
    corduroy = "corduroy"
    canvas = "canvas"
    organza = "organza"


class Fit(StrEnum):
    skin = "skin"  # stretch fabric, smaller than the body
    slim = "slim"
    regular = "regular"
    relaxed = "relaxed"
    oversized = "oversized"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Look(Strict):
    """Colour and surface pattern."""

    colour: Colour = "#8a93a3"
    pattern: Literal["solid", "stripe", "check", "dots", "floral", "zari", "heather", "print"] = "solid"
    pattern_colour: Colour = "#f2f2f2"
    border_colour: Colour | None = None  # woven border at hems, for sarees, pavadais and dhotis
    border_width: float = Field(0.0, ge=0, le=0.25)  # metres on an adult, scaled for children


class Piece(Strict):
    name: str = Field(min_length=1, max_length=60)
    layer: int = Field(1, ge=1, le=4)
    fabric: Fabric = Fabric.cotton
    look: Look = Look()


Hem = Literal["crop", "waist", "high_hip", "hip", "thigh", "knee", "midi", "calf", "ankle", "floor"]


class Top(Piece):
    """Anything worn on the torso: shirts, dresses, coats, vests, blouses."""

    kind: Literal["top"] = "top"
    fit: Fit = Fit.regular
    hem: Hem = "hip"
    flare: float = Field(0.0, ge=0, le=3.0)  # extra hem girth as a share of hip girth
    waist_seam: bool = False  # fitted bodice with a skirt gathered or flared from the waist
    waist_shape: float = Field(0.3, ge=0, le=1)  # 0 hangs straight, 1 follows the waist
    neckline: Literal["crew", "scoop", "v", "square", "boat", "high", "straps"] = "crew"
    neck_depth: float = Field(0.02, ge=0, le=0.28)  # below the collarbone, metres on an adult
    neck_width: float = Field(1.25, ge=1.0, le=2.2)  # multiple of the neck
    sleeve: Literal["none", "cap", "short", "elbow", "three_quarter", "long"] = "short"
    sleeve_shape: Literal["fitted", "straight", "loose", "bell", "puff"] = "straight"
    cuff: Literal["plain", "rib", "button"] = "plain"
    rib_hem: bool = False
    collar: Literal["none", "shirt", "polo", "mandarin", "rib", "turtle", "notch", "peak", "shawl",
                    "hood"] = "none"
    opening: Literal["none", "placket", "buttons", "zip", "double", "open", "wrap"] = "none"
    open_from: float = Field(0.0, ge=0, le=1)  # share of the front left open below the neck
    pockets: list[Literal["chest", "patch", "flap", "welt", "kangaroo"]] = []
    side_slit: float = Field(0.0, ge=0, le=0.6)  # share of the length
    belt: bool = False
    quilted: bool = False
    tucked: bool = False  # worn inside the trousers or skirt
    front_only: bool = False  # bibs and aprons: no back, held at the shoulders


class Skirt(Piece):
    kind: Literal["skirt"] = "skirt"
    waist: Literal["natural", "mid", "low"] = "natural"
    hem: Hem = "knee"
    fit: Fit = Fit.regular
    flare: float = Field(0.25, ge=0, le=4.0)
    pleats: int = Field(0, ge=0, le=48)
    wrap: bool = False


class Trousers(Piece):
    kind: Literal["trousers"] = "trousers"
    rise: Literal["high", "mid", "low"] = "mid"
    hem: Literal["brief", "thigh", "knee", "calf", "ankle", "floor"] = "ankle"
    fit: Fit = Fit.regular
    leg: Literal["fitted", "tapered", "straight", "wide", "flared", "churidar", "salwar"] = "straight"
    waistband: Literal["plain", "elastic", "joined"] = "plain"  # joined: sewn to the top, as in a romper
    cuff: Literal["plain", "rib"] = "plain"
    crease: bool = False
    pockets: list[Literal["side", "back", "cargo"]] = []
    footed: bool = False  # sleepsuits: the feet are covered in the same cloth


class Drape(Piece):
    """Unstitched cloth wrapped on the body."""

    kind: Literal["drape"] = "drape"
    style: Literal["saree", "half_saree", "dupatta", "shawl", "veshti", "swaddle"]
    width: float = Field(1.1, ge=0.3, le=1.4)
    pleats: int = Field(6, ge=0, le=12)


AnyPiece = Annotated[Top | Skirt | Trousers | Drape, Field(discriminator="kind")]


class GarmentSpec(Strict):
    """An outfit: pieces worn together, listed from the skin outwards."""

    name: str = Field(min_length=1, max_length=120)
    pieces: list[AnyPiece] = Field(min_length=1, max_length=5)

    def ordered(self) -> list[Top | Skirt | Trousers | Drape]:
        """Pieces from the skin outwards.

        On the same layer a tucked top goes inside the trousers or skirt, any other top goes over
        them, and drapes go last.
        """
        def rank(p: Piece) -> tuple[int, int]:
            if p.kind == "top":
                return p.layer, 0 if p.tucked else 2
            return p.layer, 3 if p.kind == "drape" else 1

        return sorted(self.pieces, key=rank)

    def underneath(self) -> dict[str, bool]:
        """Which halves of the plain suit stay on: every part of the trunk this outfit leaves bare."""
        return {"vest": not any(p.kind == "top" and not p.front_only and p.opening != "open"
                                for p in self.pieces),
                "shorts": not any(p.kind == "trousers" and p.hem in ("brief", "thigh")
                                  for p in self.pieces)}

    def with_(self, other: GarmentSpec) -> GarmentSpec:
        """Two outfits worn together, for example a shirt with jeans or a shawl over a dress."""
        return GarmentSpec(name=f"{self.name} + {other.name}"[:120], pieces=self.pieces + other.pieces)


# Chest, waist and hip ease in metres for an adult with a 95 cm chest; scaled with body size.
EASE: dict[Fit, dict[str, float]] = {
    Fit.skin: {"chest": -0.04, "waist": -0.03, "hip": -0.04, "thigh": -0.03, "arm": -0.015,
               "calf": -0.015},
    Fit.slim: {"chest": 0.06, "waist": 0.06, "hip": 0.05, "thigh": 0.04, "arm": 0.05, "calf": 0.05},
    Fit.regular: {"chest": 0.10, "waist": 0.11, "hip": 0.08, "thigh": 0.08, "arm": 0.08,
                  "calf": 0.10},
    Fit.relaxed: {"chest": 0.16, "waist": 0.18, "hip": 0.13, "thigh": 0.13, "arm": 0.12,
                  "calf": 0.15},
    Fit.oversized: {"chest": 0.26, "waist": 0.28, "hip": 0.22, "thigh": 0.18, "arm": 0.17,
                    "calf": 0.20},
}
