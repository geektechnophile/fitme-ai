"""A pattern specification for every garment in the retailer's catalogue.

Catalogue entries that name several styles ("Slim / Baggy Jeans") get one variant per style; the
first variant is the default. Colours and trims are neutral starting points that a catalogue
manager can edit, and an outfit photo replaces them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from fitme.garment.spec import Drape, GarmentSpec, Look, Skirt, Top, Trousers

FILE = Path(__file__).parent.parent / "data" / "garment_catalog.json"

WHITE, IVORY, SKY, NAVY, INK = "#f4f4f1", "#efe6d2", "#a9c4e0", "#24304a", "#17181c"
INDIGO, STONE, KHAKI, GREY, CHARCOAL = "#34496b", "#b9a98a", "#8c7d5c", "#8d9299", "#3b3f47"
WINE, ROSE, MARIGOLD, LEAF, TEAL = "#6d1f33", "#d8798f", "#dfa02f", "#4d7a4c", "#1f6f78"
GOLD, RUST, LILAC, MINT, CAMEL = "#c79a3b", "#a8512f", "#b7a5cf", "#a9d3bf", "#b08a5b"


@dataclass(frozen=True)
class Entry:
    id: str
    group: str
    min_age: int
    max_age: int
    gender: str  # male | female | unisex
    name: str
    category: str
    wave: int
    fabric: str
    variants: tuple[tuple[str, GarmentSpec], ...]

    @property
    def spec(self) -> GarmentSpec:
        return self.variants[0][1]

    def genders(self) -> list[str]:
        return ["male", "female"] if self.gender == "unisex" else [self.gender]


@dataclass(frozen=True)
class Ctx:
    group: str
    gender: str
    fabric: str
    name: str

    @property
    def girl(self) -> bool:
        return self.gender == "female"

    @property
    def small(self) -> bool:
        return self.group in ("infant_toddler", "kids")

    @property
    def easy(self) -> str:
        """Older shoppers' versions are cut with more room."""
        return "relaxed" if self.group == "seniors" else "regular"


# ---------------------------------------------------------------- building blocks


def lk(colour, pattern="solid", second="#f2f2f2", border=None, width=0.0) -> Look:
    return Look(colour=colour, pattern=pattern, pattern_colour=second, border_colour=border,
                border_width=width)


def top(name, colour, fabric="cotton", look=None, **k) -> Top:
    return Top(name=name, fabric=fabric, look=look or lk(colour), **k)


def legs(name, colour, fabric="cotton", look=None, **k) -> Trousers:
    return Trousers(name=name, fabric=fabric, look=look or lk(colour), **k)


def skirt(name, colour, fabric="cotton", look=None, **k) -> Skirt:
    return Skirt(name=name, fabric=fabric, look=look or lk(colour), **k)


def drape(name, style, colour, fabric="silk", look=None, **k) -> Drape:
    return Drape(name=name, style=style, fabric=fabric, look=look or lk(colour), **k)


def tee(colour=WHITE, fabric="cotton", **k):
    return top("T-shirt", colour, fabric, **{"collar": "rib", "neck_depth": 0.015} | k)


def shirt(colour=WHITE, fabric="cotton", **k):
    base = {"sleeve": "long", "cuff": "button", "collar": "shirt", "opening": "buttons",
            "open_from": 0.06, "waist_shape": 0.3, "neck_depth": 0.012, "pockets": ["chest"]}
    return top("Shirt", colour, fabric, **base | k)


def polo(colour=TEAL, **k):
    return top("Polo", colour, **{"collar": "polo", "opening": "placket", "open_from": 0.2,
                                  "neck_depth": 0.015} | k)


def trousers(colour=CHARCOAL, fabric="cotton", **k):
    return legs("Trousers", colour, fabric, **{"pockets": ["side", "back"]} | k)


def jeans(colour=INDIGO, **k):
    return legs("Jeans", colour, "denim", **{"fit": "slim", "leg": "straight",
                                             "pockets": ["side", "back"]} | k)


def joggers(colour=GREY, fabric="cotton", **k):
    return legs("Joggers", colour, fabric, **{"fit": "relaxed", "leg": "tapered", "cuff": "rib",
                                              "waistband": "elastic", "pockets": ["side"]} | k)


def leggings(colour=INK, fabric="jersey", **k):
    return legs("Leggings", colour, fabric, **{"fit": "skin", "leg": "fitted", "rise": "high",
                                               "waistband": "elastic"} | k)


def pyjama(colour=IVORY, fabric="cotton", **k):
    return legs("Pyjama", colour, fabric, **{"fit": "relaxed", "waistband": "elastic"} | k)


def kurta(colour=IVORY, fabric="cotton", **k):
    base = {"layer": 2, "sleeve": "long", "hem": "knee", "side_slit": 0.4, "collar": "mandarin",
            "opening": "placket", "open_from": 0.3, "waist_shape": 0.15, "neck_depth": 0.01}
    return top("Kurta", colour, fabric, **base | k)


def kurti(colour=ROSE, fabric="cotton", **k):
    base = {"layer": 2, "sleeve": "three_quarter", "hem": "knee", "side_slit": 0.45,
            "neckline": "scoop", "neck_depth": 0.045, "waist_shape": 0.55, "fit": "regular"}
    return top("Kurti", colour, fabric, **base | k)


def blouse(colour=WINE, fabric="silk", **k):
    """Saree blouse or choli."""
    base = {"hem": "crop", "fit": "slim", "waist_shape": 1.0, "neckline": "scoop",
            "neck_depth": 0.05, "neck_width": 1.5}
    return top("Blouse", colour, fabric, **base | k)


def hoodie(colour=GREY, fabric="fleece", **k):
    return top("Hoodie", colour, fabric, **{"layer": 2, "fit": "relaxed", "sleeve": "long",
                                            "cuff": "rib", "rib_hem": True, "collar": "hood",
                                            "pockets": ["kangaroo"], "neck_depth": 0.02} | k)


def sweatshirt(colour=MINT, fabric="fleece", **k):
    return top("Sweatshirt", colour, fabric, **{"fit": "relaxed", "sleeve": "long", "cuff": "rib",
                                                "rib_hem": True, "collar": "rib"} | k)


def sweater(colour=RUST, **k):
    return top("Sweater", colour, "wool", look=lk(colour, "heather", IVORY),
               **{"sleeve": "long", "cuff": "rib", "rib_hem": True, "collar": "rib"} | k)


def cardigan(colour=CAMEL, **k):
    return top("Cardigan", colour, "wool", **{"layer": 2, "sleeve": "long", "cuff": "rib",
                                              "rib_hem": True, "neckline": "v", "neck_depth": 0.14,
                                              "opening": "buttons", "open_from": 0.35,
                                              "pockets": ["patch"]} | k)


def blazer(colour=NAVY, fabric="wool", **k):
    return top("Jacket", colour, fabric, **{"layer": 3, "fit": "slim", "sleeve": "long",
                                            "hem": "hip", "neckline": "v", "neck_depth": 0.17,
                                            "collar": "notch", "opening": "buttons",
                                            "open_from": 0.5, "waist_shape": 0.6,
                                            "pockets": ["chest", "flap"]} | k)


def jacket(name, colour, fabric, **k):
    return top(name, colour, fabric, **{"layer": 2, "fit": "relaxed", "sleeve": "long",
                                        "cuff": "rib", "rib_hem": True, "collar": "rib",
                                        "opening": "zip", "open_from": 0.15,
                                        "pockets": ["welt"]} | k)


def coat(name, colour, fabric, **k):
    return top(name, colour, fabric, **{"layer": 3, "fit": "relaxed", "sleeve": "long",
                                        "hem": "knee", "neckline": "v", "neck_depth": 0.12,
                                        "collar": "notch", "opening": "double", "open_from": 0.35,
                                        "waist_shape": 0.4, "flare": 0.08, "pockets": ["flap"]} | k)


def dress(colour, fabric="cotton", look=None, **k):
    return top("Dress", colour, fabric, look=look,
               **{"hem": "knee", "waist_seam": True, "waist_shape": 0.9, "flare": 0.7,
                  "neckline": "scoop", "neck_depth": 0.03} | k)


def robe(colour, fabric="cotton", **k):
    return top("Robe", colour, fabric, **{"layer": 2, "fit": "relaxed", "sleeve": "long",
                                          "sleeve_shape": "loose", "hem": "midi", "neckline": "v",
                                          "neck_depth": 0.16, "collar": "shawl", "opening": "wrap",
                                          "belt": True, "waist_shape": 0.5,
                                          "pockets": ["patch"]} | k)


def bodice(colour, fabric, **k):
    """Strappy top of dungarees and pinafores, joined to what is below it at the waist."""
    return top("Bib", colour, fabric, **{"layer": 2, "neckline": "straps", "sleeve": "none",
                                         "fit": "regular", "tucked": True, "waist_shape": 0.6} | k)


def saree(colour, fabric="silk", look=None, blouse_colour=WINE, **k):
    look = look or lk(colour, "zari", GOLD, GOLD, 0.09)
    return [blouse(blouse_colour, "cotton" if fabric == "cotton" else "silk"),
            drape("Saree", "saree", colour, fabric, look=look, layer=2, **k)]


def veshti(border=GOLD, **k):
    return drape("Veshti", "veshti", WHITE, "cotton", look=lk(WHITE, border=border, width=0.05),
                 layer=2, **k)


def dupatta(colour, fabric="silk", look=None, **k):
    return drape("Dupatta", "dupatta", colour, fabric, look=look or lk(colour, border=GOLD, width=0.03),
                 **{"layer": 3} | k)


def pavadai(colour, border=GOLD):
    return [blouse(WINE, "silk", sleeve="elbow", hem="waist", neck_depth=0.03, neck_width=1.35),
            skirt("Pavadai", colour, "silk", look=lk(colour, "zari", GOLD, border, 0.12), layer=2,
                  hem="ankle", flare=1.1, pleats=0)]


def lehenga(colour, second, dup):
    return [blouse(second, "silk"),
            skirt("Lehenga", colour, "silk", look=lk(colour, "zari", GOLD, GOLD, 0.10), layer=2,
                  hem="floor", flare=1.8),
            dupatta(dup)]


def salwar(colour, second, leg, dup=None, **k):
    fit = {"salwar": "relaxed", "churidar": "slim", "straight": "regular"}[leg]
    out = [legs("Salwar" if leg != "churidar" else "Churidar", second, leg=leg, fit=fit,
                waistband="elastic", hem="ankle"),
           kurti(colour, sleeve="long" if leg == "churidar" else "three_quarter", **k)]
    return out + ([dupatta(dup, "cotton")] if dup else [])


def suit(colour, tie=False, vest=False, look=None, **k):
    out = [shirt(WHITE, tucked=True, fit="slim", pockets=[]),
           trousers(colour, "wool", look=look, layer=2, crease=True)]
    if vest:
        out.append(top("Waistcoat", colour, "wool", look=look, layer=2, sleeve="none", fit="slim",
                       hem="high_hip", neckline="v", neck_depth=0.15, opening="buttons",
                       open_from=0.05, waist_shape=0.8, pockets=["welt"]))
    out.append(blazer(colour, look=look, **k))
    return out


# ---------------------------------------------------------------- the catalogue


def sets(c: Ctx) -> dict[str, dict[str, list]]:
    """Every garment name with its variants, for a given age group and gender."""
    f, easy, grown = c.fabric, c.easy, not c.small
    women = c.girl
    return {
        # infants and toddlers
        "Romper": {"": [tee(MINT, tucked=True, opening="buttons", open_from=0.05),
                        legs("Shorts", MINT, hem="thigh", fit="relaxed", layer=2,
                             waistband="joined")]},
        "Dungaree": {"": [tee(look=lk(WHITE, "stripe", NAVY), colour=WHITE),
                          bodice(INDIGO, "denim", pockets=["chest"]),
                          jeans(fit="relaxed", layer=3)]},
        "Miniature Kurta-Pajama": {"": [pyjama(WHITE), kurta(MARIGOLD, hem="thigh")]},
        "Bib Set": {"": [tee(SKY), top("Bib", IVORY, look=lk(IVORY, "dots", ROSE), layer=2,
                                      sleeve="none", hem="crop", front_only=True, fit="slim"),
                         legs("Pants", SKY, fit="relaxed", waistband="elastic", leg="tapered")]},
        "Polo and Shorts": {"": [polo(), legs("Shorts", KHAKI, hem="knee", pockets=["side"],
                                              waistband="elastic")]},
        "Frock": {"": [dress(ROSE, look=lk(ROSE, "dots", WHITE), sleeve="short", sleeve_shape="puff",
                             flare=1.0)]},
        "Bloomer Set": {"": [top("Top", LILAC, hem="high_hip", flare=0.35, sleeve="cap"),
                             legs("Bloomers", LILAC, hem="thigh", fit="oversized",
                                  waistband="elastic", cuff="rib")]},
        "Onesie Dress": {"": [dress(MINT, "jersey", sleeve="long", flare=0.6, collar="rib",
                                    neckline="crew")]},
        "Infant Pattu Pavadai / Lehenga": {"Pattu pavadai": pavadai(TEAL),
                                           "Lehenga": pavadai(ROSE, MARIGOLD)},
        "Pinafore": {"": [tee(WHITE, sleeve="long"),
                          top("Pinafore", INDIGO, f, layer=2, neckline="square", sleeve="none",
                              neck_depth=0.06, neck_width=1.45, hem="knee", waist_seam=True,
                              waist_shape=0.8, flare=0.5, pockets=["chest"])]},
        "Bodysuit": {"": [tee(IVORY, tucked=True, fit="slim", sleeve="short"),
                          legs("Brief", IVORY, hem="brief", fit="slim", layer=2,
                               waistband="joined")]},
        "Sleepsuit / Footie": {"Footie": [
            tee(SKY, sleeve="long", tucked=True, opening="buttons", open_from=0.05, cuff="rib",
                look=lk(SKY, "dots", WHITE)),
            legs("Legs", SKY, look=lk(SKY, "dots", WHITE), layer=2, waistband="joined",
                 leg="tapered", footed=True)],
            "Sleepsuit": [
            tee(LILAC, sleeve="long", tucked=True, opening="zip", open_from=0.05, cuff="rib"),
            legs("Legs", LILAC, layer=2, waistband="joined", leg="tapered", cuff="rib")]},
        "Cardigan": {"": [tee(WHITE) if c.small else (top("Top", IVORY, fit="slim") if women else
                                                     shirt(SKY, pockets=[])), cardigan(
            ROSE if c.small else CAMEL, fit="relaxed" if c.group == "seniors" else "regular")]},
        "Hoodie Set": {"": [hoodie(MARIGOLD), joggers(MARIGOLD, "fleece")]},
        "Soft Knit Pants": {"": [legs("Knit pants", STONE, "jersey", fit="relaxed", leg="tapered",
                                      waistband="elastic", cuff="rib",
                                      look=lk(STONE, "heather", WHITE))]},
        "Swaddle / Wrapper": {"": [drape("Swaddle", "swaddle", IVORY, "cotton",
                                         look=lk(IVORY, "dots", SKY))]},
        # children
        "Graphic Tee": {"": [tee(MARIGOLD, look=lk(MARIGOLD, "print", NAVY))]},
        "School Shirt and Shorts": {"": [shirt(WHITE, sleeve="short", cuff="plain", tucked=True),
                                         legs("Shorts", NAVY, hem="knee", layer=2, crease=True,
                                              pockets=["side"])]},
        "School Shirt and Trousers": {"": [shirt(WHITE, tucked=True),
                                           trousers(NAVY, layer=2, crease=True)]},
        "Polo Shirt": {"": [polo(NAVY if c.group == "middle_aged" else TEAL, fit=easy)]},
        "Denim Jeans": {"": [jeans(fit="regular" if c.small else "slim")]},
        "Cargo Pants": {"": [trousers(KHAKI, fit="relaxed", pockets=["side", "cargo"])]},
        "Kurta-Pajama": {"": [pyjama(WHITE), kurta({"kids": SKY, "teens": TEAL, "young_adults": IVORY,
                                                   "middle_aged": SKY}.get(c.group, IVORY),
                                                  fit=easy)]},
        "Nehru Jacket Set": {"": [pyjama(WHITE), kurta(IVORY), top(
            "Nehru jacket", WINE, "silk", layer=3, sleeve="none", hem="hip", collar="mandarin",
            opening="buttons", open_from=0.0, fit="slim", pockets=["chest", "welt"])]},
        "Nehru Jacket": {"": [pyjama(WHITE), kurta(WHITE), top(
            "Nehru jacket", NAVY, "silk", layer=3, sleeve="none", hem="hip", collar="mandarin",
            opening="buttons", open_from=0.0, fit="regular", pockets=["chest", "welt"])]},
        "Kids Blazer": {"": [shirt(WHITE, tucked=True, pockets=[]), trousers(GREY, "wool", layer=2),
                             blazer(NAVY)]},
        "A-Line / Party Frock": {"A-line": [dress(SKY, look=lk(SKY, "floral", WHITE), waist_seam=False,
                                                  waist_shape=0.2, flare=0.6)],
                                 "Party": [dress(ROSE, "silk", sleeve="short", sleeve_shape="puff",
                                                 flare=1.6, belt=True)]},
        "Skirt and Top": {"": [tee(WHITE, tucked=True),
                               skirt("Skirt", ROSE, hem="knee", flare=0.9, layer=2)]},
        "Leggings and Tunic": {"": [leggings(CHARCOAL), top("Tunic", LILAC, layer=2, hem="thigh",
                                                            flare=0.3, sleeve="three_quarter")]},
        "Salwar / Churidar Set": {"Salwar": salwar(MARIGOLD, WHITE, "salwar"),
                                  "Churidar": salwar(TEAL, IVORY, "churidar")},
        "Pattu Pavadai": {"": pavadai(LEAF, GOLD)},
        "Denim Jacket and Dress": {"": [dress(WHITE, look=lk(WHITE, "floral", ROSE)),
                                        jacket("Denim jacket", INDIGO, "denim", hem="waist",
                                               collar="shirt", opening="buttons", cuff="button",
                                               rib_hem=False, open_from=0.4, pockets=["chest"],
                                               fit="regular")]},
        "School Pinafore": {"": [shirt(WHITE, sleeve="short", cuff="plain", fit="slim", pockets=[]),
                                 top("Pinafore", NAVY, f, layer=2, neckline="v", neck_depth=0.12,
                                     sleeve="none", hem="knee", waist_seam=True, waist_shape=0.7,
                                     flare=0.55, belt=True)]},
        "Tracksuit": {"": [tee(WHITE, tucked=True, fit="slim"),
                           joggers(NAVY, f, layer=2, cuff="plain", leg="straight"),
                           jacket("Track jacket", NAVY, f, layer=3, collar="rib",
                                  fit="regular", open_from=0.2)]},
        "Joggers": {"": [joggers(GREY if c.small else CHARCOAL)]},
        "Sweatshirt": {"": [sweatshirt(MINT if c.small else GREY)]},
        "Hoodie": {"": [hoodie(TEAL if c.small else CHARCOAL)]},
        "Raincoat": {"": [top("Raincoat", MARIGOLD, f, layer=2, fit="relaxed", sleeve="long",
                              hem="thigh", collar="hood", opening="buttons", open_from=0.0,
                              pockets=["flap"], flare=0.15)]},
        "Sweater": {"": [sweater(RUST)]},
        "Pyjama Set": {"": [pyjama(SKY, look=lk(SKY, "stripe", WHITE)),
                            shirt(SKY, look=lk(SKY, "stripe", WHITE), collar="notch",
                                  neckline="v", neck_depth=0.07, cuff="plain", fit="relaxed",
                                  layer=2)]},
        "Swimwear": {"Trunks": [legs("Trunks", TEAL, f, hem="thigh", fit="regular",
                                     waistband="elastic")],
                     "One-piece": [top("Swimsuit", NAVY, f, fit="skin", neckline="straps",
                                       sleeve="none", tucked=True, waist_shape=1.0),
                                   legs("Swim brief", NAVY, f, fit="skin", hem="brief", leg="fitted",
                                        rise="high", waistband="joined", layer=2)]},
        # teens
        "Oversized Tee": {"": [tee(INK, fit="oversized", sleeve="elbow", hem="thigh",
                                   look=lk(INK, "print", WHITE))]},
        "Shirt and Chinos": {"": [shirt(SKY, tucked=True), trousers(STONE, layer=2, fit="slim")]},
        "Slim / Baggy Jeans": {"Slim": [jeans(leg="tapered")],
                               "Baggy": [jeans("#5c7396", fit="oversized", leg="wide")]},
        "Bomber / Varsity Jacket": {"Bomber": [tee(WHITE), jacket("Bomber jacket", LEAF, f)],
                                    "Varsity": [tee(GREY), jacket("Varsity jacket", WINE, "wool",
                                                                  opening="buttons")]},
        "Shorts": {"": [legs("Shorts", KHAKI, hem="knee", pockets=["side", "back"])]},
        "Sherwani / Bandhgala": {
            "Sherwani": [legs("Churidar", IVORY, leg="churidar", fit="slim", waistband="elastic"),
                         kurta(WINE, "silk", hem="knee", opening="buttons", open_from=0.0,
                               side_slit=0.3, fit="slim", look=lk(WINE, "zari", GOLD))],
            "Bandhgala": [trousers(INK, "wool"),
                          top("Bandhgala", INK, "silk", layer=2, sleeve="long", hem="hip",
                              collar="mandarin", opening="buttons", open_from=0.0, fit="slim",
                              waist_shape=0.6, pockets=["chest", "flap"])]},
        "Crop Top": {"": [tee(ROSE, "jersey", hem="crop", fit="slim", waist_shape=0.8)]},
        "Camisole": {"": [top("Camisole", IVORY, f, neckline="straps", sleeve="none",
                              waist_shape=0.4, hem="high_hip")]},
        "Blouse": {"": [top("Blouse", LILAC if grown else WHITE, f, neckline="v", neck_depth=0.05,
                            sleeve="long", sleeve_shape="straight", cuff="button", opening="buttons",
                            open_from=0.08, waist_shape=0.5)]},
        "High-Waist Jeans": {"": [jeans(rise="high", leg="straight")]},
        "Skater / Mini / Midi Skirt": {
            "Skater": [skirt("Skater skirt", INK, hem="thigh", flare=1.4)],
            "Mini": [skirt("Mini skirt", WINE, hem="thigh", flare=0.1, fit="slim")],
            "Midi": [skirt("Midi skirt", LEAF, hem="midi", flare=0.6)]},
        "Jumpsuit": {"": [top("Bodice", LEAF if f == "linen" else INK, f, neckline="v",
                              neck_depth=0.08, sleeve="short", tucked=True, waist_shape=0.8,
                              opening="buttons" if f == "linen" else "none", open_from=0.05),
                          legs("Legs", LEAF if f == "linen" else INK, f, layer=2, rise="high",
                               leg="wide", fit="regular", pockets=["side"], waistband="joined")]},
        "Sundress": {"": [dress(MARIGOLD, look=lk(MARIGOLD, "floral", WHITE), neckline="straps",
                                sleeve="none", flare=0.9)]},
        "Kurti and Leggings / Palazzo": {
            "Leggings": [leggings(WINE), kurti(MARIGOLD, look=lk(MARIGOLD, "floral", WINE))],
            "Palazzo": [legs("Palazzo", IVORY, leg="wide", fit="relaxed", waistband="elastic",
                             rise="high"), kurti(TEAL)]},
        "Lehenga-Choli": {"": lehenga(WINE, MARIGOLD, MARIGOLD) if c.group == "teens" else
                          lehenga(TEAL, ROSE, ROSE)},
        "Half-Saree": {"": [blouse(MARIGOLD), skirt("Pavadai", LEAF, "silk", layer=2, hem="floor",
                                                    flare=1.2, look=lk(LEAF, "zari", GOLD, GOLD, 0.1)),
                            drape("Davani", "half_saree", WINE, "silk", layer=3,
                                  look=lk(WINE, border=GOLD, width=0.04))]},
        "Denim Jacket": {"": [tee(WHITE), jacket("Denim jacket", INDIGO, "denim", collar="shirt",
                                                 opening="buttons", cuff="button", rib_hem=False,
                                                 open_from=0.35, pockets=["chest"], hem="high_hip",
                                                 fit="regular")]},
        "Puffer Jacket": {"": [tee(WHITE), jacket("Puffer jacket", INK, f, quilted=True,
                                                  fit="oversized", hem="hip", open_from=0.1)]},
        "Co-ord Set": {"": [shirt(MINT, sleeve="short", cuff="plain", fit="relaxed", layer=2,
                                  look=lk(MINT, "stripe", WHITE)),
                            legs("Shorts", MINT, look=lk(MINT, "stripe", WHITE), hem="knee",
                                 fit="relaxed", waistband="elastic")]},
        "Windbreaker": {"": [tee(WHITE), jacket("Windbreaker", TEAL, f, collar="hood",
                                                look=lk(TEAL))]},
        "Athleisure Set": {"": [top("Sports top", INK, f, fit="skin", sleeve="short"),
                                leggings(INK, layer=2) if women or c.gender == "unisex" else
                                joggers(INK, layer=2)]},
        "Bathrobe": {"": [robe(WHITE if c.group == "teens" else SKY)]},
        # adults
        "Dress Shirt": {"": [shirt(WHITE, fit="slim", waist_shape=0.5)]},
        "Casual Button-Down": {"": [shirt(SKY, f, look=lk(SKY, "check", WHITE))]},
        "T-Shirt": {"": [tee(CHARCOAL)]},
        "Chinos": {"": [trousers(STONE if c.group == "young_adults" else KHAKI, fit="slim"
                                 if c.group == "young_adults" else "regular")]},
        "Formal Trousers": {"": [trousers(CHARCOAL, f, crease=True)]},
        "2-Piece / 3-Piece Suit": {"2-piece": suit(NAVY), "3-piece": suit(CHARCOAL, vest=True)},
        "Blazer": {"": [shirt(WHITE, fit="slim", tucked=False, pockets=[]), blazer(NAVY, f)]},
        "Tuxedo": {"": suit(INK, collar="peak")},
        "Trench / Overcoat": {"Trench": [shirt(SKY, pockets=[]), trousers(CHARCOAL),
                                         coat("Trench coat", CAMEL, "cotton", belt=True)],
                              "Overcoat": [shirt(WHITE, pockets=[]), trousers(CHARCOAL),
                                           coat("Overcoat", CHARCOAL, "wool", opening="buttons")]},
        "Sherwani": {"": [legs("Churidar", WHITE, leg="churidar", fit="slim", waistband="elastic"),
                          kurta(IVORY, "silk", opening="buttons", open_from=0.0, side_slit=0.3,
                                fit="slim", look=lk(IVORY, "zari", GOLD))]},
        "Dhoti / Veshti and Shirt": {"": [shirt(WHITE, layer=1, tucked=True), veshti()]},
        "Tunic": {"": [top("Tunic", LEAF if f == "linen" else ROSE, f, hem="thigh",
                           sleeve="three_quarter", neckline="v", neck_depth=0.05, side_slit=0.2)]},
        "Formal Shirt": {"": [shirt(WHITE, fit="slim", waist_shape=0.7, pockets=[])]},
        "Wrap / Shift / Bodycon / Maxi Dress": {
            "Wrap": [dress(WINE, f, neckline="v", neck_depth=0.13, flare=0.5, belt=True,
                           sleeve="three_quarter", opening="wrap")],
            "Shift": [dress(NAVY, f, waist_seam=False, waist_shape=0.15, flare=0.05, sleeve="cap",
                            neckline="boat")],
            "Bodycon": [dress(INK, f, waist_seam=False, waist_shape=1.0, flare=0.0, fit="skin",
                              sleeve="none")],
            "Maxi": [dress(TEAL, f, hem="ankle", flare=0.9, neckline="v", neck_depth=0.08)]},
        "Pencil / Pleated / Wrap Skirt": {
            "Pencil": [skirt("Pencil skirt", INK, f, hem="knee", flare=0.0, fit="slim")],
            "Pleated": [skirt("Pleated skirt", STONE, f, hem="midi", flare=0.8, pleats=28)],
            "Wrap": [skirt("Wrap skirt", RUST, f, hem="midi", flare=0.35, wrap=True)]},
        "Trousers": {"": [trousers(CHARCOAL, f, rise="high", crease=True)]},
        "Palazzo Pants": {"": [legs("Palazzo", IVORY, f, leg="wide", fit="relaxed", rise="high",
                                    waistband="elastic")]},
        "Blazer / Pantsuit": {"Pantsuit": [
            top("Shell top", IVORY, "silk", tucked=True, fit="slim", sleeve="none"),
            trousers(WINE, "wool", layer=2, rise="high"), blazer(WINE)],
            "Blazer": [top("Shell top", IVORY, "silk", fit="slim", sleeve="none"), blazer(CAMEL)]},
        "Saree": {"": saree(WINE, blouse_colour=GOLD)},
        "Salwar Kameez": {"": salwar(TEAL, IVORY, "salwar"),
                          "With dupatta": salwar(TEAL, IVORY, "salwar", MARIGOLD)},
        "Anarkali": {"": [leggings(IVORY, leg="churidar", fit="slim"), kurti(
            WINE, "silk", hem="calf", waist_seam=True, waist_shape=1.0, flare=1.6, side_slit=0.0,
            sleeve="long", look=lk(WINE, "zari", GOLD, GOLD, 0.07))]},
        "Kurti": {"": [kurti(ROSE, look=lk(ROSE, "floral", WHITE))]},
        "Sharara": {"": [legs("Sharara", MARIGOLD, "silk", leg="flared", fit="regular", rise="high",
                              waistband="elastic", hem="floor",
                              look=lk(MARIGOLD, border=GOLD, width=0.08)),
                         kurti(WINE, "silk", hem="thigh", side_slit=0.3)]},
        "Denim / Leather Jacket": {
            "Denim": [tee(WHITE), jacket("Denim jacket", INDIGO, "denim", collar="shirt",
                                         opening="buttons", cuff="button", rib_hem=False,
                                         open_from=0.35, pockets=["chest"], hem="high_hip",
                                         fit="regular")],
            "Leather": [tee(WHITE), jacket("Leather jacket", INK, "leather", collar="shirt",
                                           cuff="plain", rib_hem=False, open_from=0.4,
                                           hem="high_hip", fit="slim")]},
        "Activewear / Gym Set": {"": [tee(TEAL, f, fit="slim", hem="hip"),
                                      legs("Shorts", INK, f, hem="thigh", fit="relaxed",
                                           waistband="elastic")]},
        "Yoga / Track Pants": {"Yoga": [leggings(CHARCOAL, f)],
                               "Track": [joggers(NAVY, f, cuff="plain", leg="straight")]},
        "Trench Coat": {"": [shirt(WHITE, pockets=[]), trousers(NAVY),
                             coat("Trench coat", CAMEL, f, belt=True)]},
        "Knit Sweater": {"": [sweater(CAMEL)]},
        "Lounge / Nightwear": {"": [tee(LILAC, fit="relaxed"), pyjama(LILAC)]},
        # middle-aged
        "Formal / Linen Shirt": {"Formal": [shirt(WHITE)], "Linen": [shirt(STONE, "linen",
                                                                         fit="relaxed")]},
        "Tailored Trousers": {"": [trousers(CHARCOAL, f, crease=True)]},
        "Pleated Pants": {"": [trousers(CAMEL, f, fit="relaxed", crease=True, leg="tapered",
                                        rise="high")]},
        "Business Suit": {"": suit(CHARCOAL, look=lk(CHARCOAL, "stripe", GREY), fit="regular")},
        "Safari Suit": {"": [trousers(KHAKI), shirt(KHAKI, sleeve="short", cuff="plain", layer=2,
                                                    fit="regular", pockets=["chest", "patch"],
                                                    belt=True, hem="hip")]},
        "Dhoti / Veshti": {"": [veshti(GOLD if c.group == "middle_aged" else LEAF)]},
        "Wool Overcoat": {"": [shirt(WHITE, pockets=[]), trousers(CHARCOAL, "wool"),
                               coat("Overcoat", CAMEL, "wool", opening="buttons")]},
        "Structured Blouse": {"": [top("Blouse", TEAL, f, collar="shirt", sleeve="elbow",
                                       opening="buttons", open_from=0.06, waist_shape=0.7)]},
        "Maxi / A-Line / Wrap Dress": {
            "Maxi": [dress(NAVY, look=lk(NAVY, "floral", ROSE), hem="ankle", flare=0.8,
                           sleeve="elbow")],
            "A-line": [dress(TEAL, waist_seam=False, waist_shape=0.4, flare=0.5, sleeve="elbow")],
            "Wrap": [dress(WINE, neckline="v", neck_depth=0.12, flare=0.45, belt=True, hem="midi",
                           sleeve="elbow", opening="wrap")]},
        "Formal Pantsuit": {"": [top("Shell top", IVORY, "silk", tucked=True, fit="slim",
                                     sleeve="none"), trousers(NAVY, "wool", layer=2, rise="high"),
                                 blazer(NAVY, fit="regular")]},
        "Silk / Cotton Saree": {"Silk": saree(LEAF, blouse_colour=WINE),
                                "Cotton": saree(SKY, "cotton", lk(SKY, "check", WHITE, NAVY, 0.07),
                                                NAVY)},
        "Salwar / Churidar Suit": {"Salwar": salwar(WINE, IVORY, "salwar"),
                                   "Churidar": salwar(LEAF, IVORY, "churidar")},
        "Straight Kurti and Palazzo": {"": [legs("Palazzo", WHITE, leg="wide", fit="relaxed",
                                                 waistband="elastic", rise="high"),
                                            kurti(TEAL, waist_shape=0.2)]},
        "Kaftan": {"": [top("Kaftan", TEAL if c.group == "middle_aged" else LILAC, f, fit="oversized",
                            hem="calf", sleeve="elbow", sleeve_shape="bell", neckline="v",
                            neck_depth=0.07, waist_shape=0.0, flare=0.25,
                            look=lk(TEAL if c.group == "middle_aged" else LILAC, "floral", GOLD))]},
        "Shawl / Stole": {"Shawl": [tee(IVORY, sleeve="long", collar="none"), trousers(CHARCOAL),
                                    drape("Shawl", "shawl", WINE, "wool", layer=3,
                                          look=lk(WINE, border=GOLD, width=0.05))],
                          "Stole": [tee(IVORY, sleeve="long", collar="none"), trousers(CHARCOAL),
                                    drape("Stole", "dupatta", WINE, "wool", layer=3, width=0.7,
                                          look=lk(WINE, "check", GOLD))]},
        "Rain Jacket": {"": [tee(WHITE), jacket("Rain jacket", LEAF, f, collar="hood",
                                                cuff="plain", rib_hem=False, open_from=0.0)]},
        "Knit Pullover": {"": [sweater(TEAL, neckline="v", neck_depth=0.08, collar="none")]},
        "Fleece Vest": {"": [tee(WHITE, sleeve="long"), jacket("Fleece vest", CHARCOAL, f,
                                                               sleeve="none", cuff="plain",
                                                               fit="regular", rib_hem=False,
                                                               open_from=0.1)]},
        "Relaxed-Fit Jeans": {"": [jeans(fit="relaxed")]},
        "Loungewear": {"": [tee(STONE, sleeve="long", fit="relaxed"), pyjama(STONE)]},
        "Thermal Innerwear": {"": [top("Thermal top", GREY, fit="skin", sleeve="long", collar="rib"),
                                   leggings(GREY, "cotton", layer=2)]},
        # seniors
        "Loose Cotton / Linen Shirt": {"Linen": [shirt(STONE, "linen", fit="relaxed")],
                                       "Cotton": [shirt(SKY, fit="relaxed", sleeve="short",
                                                        cuff="plain")]},
        "Collarless Shirt": {"": [shirt(WHITE, collar="mandarin", fit="relaxed")]},
        "Elasticated Trousers": {"": [trousers(CHARCOAL, fit="relaxed", waistband="elastic")]},
        "Relaxed Chinos": {"": [trousers(KHAKI, fit="relaxed")]},
        "Light Blazer": {"": [shirt(WHITE, pockets=[]), blazer(STONE, f, fit="regular")]},
        "Sweater-Vest": {"": [shirt(WHITE), top("Sweater vest", WINE, f, layer=2, sleeve="none",
                                               neckline="v", neck_depth=0.12, rib_hem=True)]},
        "Nightshirt": {"": [shirt(SKY, look=lk(SKY, "stripe", WHITE), hem="knee", fit="relaxed",
                                  collar="mandarin", opening="placket", open_from=0.3,
                                  cuff="plain", side_slit=0.2)]},
        "Loose Cotton Blouse": {"": [top("Blouse", ROSE, fit="relaxed", sleeve="elbow",
                                         neckline="v", neck_depth=0.04)]},
        "Button-Front Tunic": {"": [top("Tunic", LILAC, fit="relaxed", hem="thigh",
                                        sleeve="three_quarter", opening="buttons", open_from=0.05,
                                        collar="shirt")]},
        "Draped Cotton / Soft Silk Saree": {
            "Cotton": saree(IVORY, "cotton", lk(IVORY, border=WINE, width=0.09), WINE),
            "Soft silk": saree(LILAC, blouse_colour=WINE)},
        "Relaxed Salwar Kameez": {"": salwar(SKY, WHITE, "salwar", fit="relaxed")},
        "Straight Kurti": {"": [kurti(LEAF, waist_shape=0.2, fit="relaxed")]},
        "A-Line Nighty / Maxi Gown": {
            "Nighty": [dress(ROSE, look=lk(ROSE, "floral", WHITE), waist_seam=False, waist_shape=0.0,
                             flare=0.5, hem="calf", fit="relaxed", sleeve="elbow")],
            "Maxi gown": [dress(TEAL, waist_seam=False, waist_shape=0.1, flare=0.6, hem="ankle",
                                fit="relaxed", sleeve="elbow")]},
        "Wool Shawl": {"": [top("Kurti", IVORY, hem="thigh", sleeve="long"), trousers(CHARCOAL),
                            drape("Shawl", "shawl", CAMEL, "wool", layer=3,
                                  look=lk(CAMEL, border=WINE, width=0.05))]},
        "Soft Elastic-Waist Joggers": {"": [joggers(CHARCOAL)]},
        "Fleece Jacket": {"": [tee(WHITE), jacket("Fleece jacket", LEAF, f, open_from=0.1)]},
        "Zip-Up Cardigan": {"": [tee(WHITE), cardigan(GREY, opening="zip", neckline="crew",
                                                      neck_depth=0.02, open_from=0.1, collar="rib")]},
        "Shawl / Wrap": {"": [tee(WHITE, sleeve="long", collar="none"), trousers(KHAKI),
                              drape("Shawl", "shawl", CHARCOAL, "wool", layer=3)]},
        "Thermal Wear": {"": [top("Thermal top", IVORY, fit="skin", sleeve="long", collar="rib"),
                              leggings(IVORY, "cotton", layer=2)]},
        "Dressing Gown": {"": [robe(WINE)]},
        "Comfortable Loungewear": {"": [tee(MINT, fit="relaxed", sleeve="long"), pyjama(CHARCOAL)]},
    }


def slug(*parts: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", " ".join(parts).lower()).strip("-")


@cache
def entries() -> tuple[Entry, ...]:
    data = json.loads(FILE.read_text())
    out = []
    for g in data["age_groups"]:
        for gender in ("male", "female", "unisex"):
            for item in g[gender]:
                name = item["name"]
                c = Ctx(g["id"], gender, item["default_fabric"], name)
                variants = tuple(
                    (style, GarmentSpec(name=f"{name} ({style})" if style else name, pieces=pieces))
                    for style, pieces in sets(c)[name].items())
                out.append(Entry(slug(g["id"], gender, name), g["id"], g["min_age"], g["max_age"],
                                 gender, name, item["category"], item["simulation_wave"],
                                 item["default_fabric"], variants))
    return tuple(out)


def find(entry_id: str) -> Entry:
    for e in entries():
        if e.id == entry_id:
            return e
    raise KeyError(entry_id)
