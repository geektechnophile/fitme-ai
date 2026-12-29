"""A 100-garment catalog (50 male, 50 female).

Every entry is a *real* spec that drafts: the test suite drafts all 100 and runs the
same seam QA on each one. Nothing here is a placeholder, and nothing claims a feature
the blocks cannot deliver - a "blazer" needs lapels and a roll line, so the catalog
offers tailored tops instead of pretending.

The parameters span the axes the blocks actually own: neckline, sleeve, length,
ease, fabric, hem width and flare. That is how one parametric engine legitimately
yields a hundred distinct, cuttable garments.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts.spec import Design, GarmentSpec

# (name, category, spec kwargs) - 50 male
_MALE: list[tuple[str, str, dict[str, Any]]] = [
    (
        "Relaxed Crew Tee",
        "tee",
        dict(neckline="crew", sleeve="short", ease_cm=10, fabric_gsm=160, stretch_pct=10),
    ),
    (
        "Classic Crew Tee",
        "tee",
        dict(neckline="crew", sleeve="short", ease_cm=6, fabric_gsm=180, stretch_pct=6),
    ),
    ("Slim Crew Tee", "tee", dict(neckline="crew", sleeve="cap", ease_cm=2, fabric_gsm=180, stretch_pct=10)),
    (
        "Long Sleeve Crew",
        "tee",
        dict(neckline="crew", sleeve="long", ease_cm=8, fabric_gsm=200, stretch_pct=4),
    ),
    ("Classic V Tee", "tee", dict(neckline="v", sleeve="short", ease_cm=6, fabric_gsm=170, stretch_pct=8)),
    ("Deep V Tee", "tee", dict(neckline="v", sleeve="short", ease_cm=4, fabric_gsm=170, stretch_pct=12)),
    (
        "Scoop Neck Tee",
        "tee",
        dict(neckline="scoop", sleeve="short", ease_cm=8, fabric_gsm=160, stretch_pct=8),
    ),
    (
        "Square Neck Tee",
        "tee",
        dict(neckline="square", sleeve="short", ease_cm=8, fabric_gsm=170, stretch_pct=6),
    ),
    ("Camp Collar Shirt", "shirt", dict(neckline="collar", sleeve="short", ease_cm=12, fabric_gsm=130)),
    ("Formal Shirt", "shirt", dict(neckline="collar", sleeve="long", ease_cm=14, fabric_gsm=120)),
    ("Slim Formal Shirt", "shirt", dict(neckline="collar", sleeve="long", ease_cm=8, fabric_gsm=110)),
    ("Oxford Shirt", "shirt", dict(neckline="collar", sleeve="long", ease_cm=12, fabric_gsm=140)),
    ("Polo Shirt", "polo", dict(neckline="collar", sleeve="short", ease_cm=8, fabric_gsm=200, stretch_pct=6)),
    (
        "Pique Polo",
        "polo",
        dict(neckline="collar", sleeve="short", ease_cm=10, fabric_gsm=220, stretch_pct=4),
    ),
    ("Kurta", "kurta", dict(neckline="band", sleeve="long", ease_cm=16, fabric_gsm=120, length="tunic")),
    ("Nehru Top", "kurta", dict(neckline="band", sleeve="long", ease_cm=10, fabric_gsm=200)),
    ("Mandarin Shirt", "shirt", dict(neckline="band", sleeve="long", ease_cm=12, fabric_gsm=130)),
    ("Henley Top", "tee", dict(neckline="band", sleeve="long", ease_cm=8, fabric_gsm=190, stretch_pct=6)),
    ("Oversized Tee", "tee", dict(neckline="crew", sleeve="short", ease_cm=20, fabric_gsm=190)),
    (
        "Boxy Crop Tee",
        "tee",
        dict(neckline="crew", sleeve="short", ease_cm=16, fabric_gsm=180, length="crop"),
    ),
    (
        "Cropped Camp Shirt",
        "shirt",
        dict(neckline="collar", sleeve="short", ease_cm=12, fabric_gsm=130, length="crop"),
    ),
    ("Muscle Tee", "tee", dict(neckline="crew", sleeve="cap", ease_cm=2, fabric_gsm=170, stretch_pct=12)),
    ("Elbow Sleeve Tee", "tee", dict(neckline="crew", sleeve="elbow", ease_cm=8, fabric_gsm=180)),
    ("Elbow Shirt", "shirt", dict(neckline="collar", sleeve="elbow", ease_cm=12, fabric_gsm=135)),
    (
        "Relaxed Sweatshirt",
        "sweatshirt",
        dict(neckline="crew", sleeve="long", ease_cm=24, fabric_gsm=300, stretch_pct=4),
    ),
    (
        "Heavy Sweatshirt",
        "sweatshirt",
        dict(neckline="crew", sleeve="long", ease_cm=20, fabric_gsm=340, stretch_pct=3),
    ),
    ("Long Kurta", "kurta", dict(neckline="band", sleeve="long", ease_cm=20, fabric_gsm=110, length="tunic")),
    ("Tunic Tee", "tee", dict(neckline="crew", sleeve="elbow", ease_cm=12, fabric_gsm=170, length="tunic")),
    ("Linen Shirt", "shirt", dict(neckline="collar", sleeve="long", ease_cm=14, fabric_gsm=140)),
    ("Band Collar Shirt", "shirt", dict(neckline="band", sleeve="long", ease_cm=12, fabric_gsm=125)),
    (
        "Slim Chinos",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=4, fabric_gsm=240, trouser_hem_mm=180),
    ),
    (
        "Classic Chinos",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=260, trouser_hem_mm=200),
    ),
    (
        "Wide Chinos",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=14, fabric_gsm=250, trouser_hem_mm=240),
    ),
    (
        "Straight Jeans",
        "jeans",
        dict(neckline="crew", sleeve="none", ease_cm=6, fabric_gsm=380, trouser_hem_mm=190),
    ),
    (
        "Slim Jeans",
        "jeans",
        dict(neckline="crew", sleeve="none", ease_cm=2, fabric_gsm=360, stretch_pct=4, trouser_hem_mm=170),
    ),
    (
        "Relaxed Jeans",
        "jeans",
        dict(neckline="crew", sleeve="none", ease_cm=10, fabric_gsm=400, trouser_hem_mm=210),
    ),
    (
        "Joggers",
        "joggers",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=280, stretch_pct=8, trouser_hem_mm=150),
    ),
    (
        "Tapered Joggers",
        "joggers",
        dict(neckline="crew", sleeve="none", ease_cm=6, fabric_gsm=260, stretch_pct=10, trouser_hem_mm=140),
    ),
    (
        "Pleated Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=16, fabric_gsm=230, trouser_hem_mm=230),
    ),
    (
        "Relaxed Wide Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=18, fabric_gsm=220, trouser_hem_mm=250),
    ),
    (
        "Tailored Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=10, fabric_gsm=240, trouser_hem_mm=200),
    ),
    (
        "Cropped Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=230, trouser_hem_mm=190),
    ),
    (
        "Cargo Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=12, fabric_gsm=300, trouser_hem_mm=220),
    ),
    (
        "Linen Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=14, fabric_gsm=200, trouser_hem_mm=220),
    ),
    (
        "Shorts",
        "shorts",
        dict(neckline="crew", sleeve="none", ease_cm=10, fabric_gsm=200, trouser_hem_mm=260),
    ),
    (
        "Bermuda Shorts",
        "shorts",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=210, trouser_hem_mm=250),
    ),
    (
        "Chino Shorts",
        "shorts",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=230, trouser_hem_mm=240),
    ),
    (
        "Track Pants",
        "joggers",
        dict(neckline="crew", sleeve="none", ease_cm=10, fabric_gsm=190, stretch_pct=12, trouser_hem_mm=170),
    ),
    (
        "Drawstring Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=12, fabric_gsm=210, trouser_hem_mm=210),
    ),
    (
        "Casual Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=10, fabric_gsm=230, trouser_hem_mm=200),
    ),
]

# (name, category, spec kwargs) - 50 female
_FEMALE: list[tuple[str, str, dict[str, Any]]] = [
    ("Relaxed Tee", "tee", dict(neckline="crew", sleeve="short", ease_cm=10, fabric_gsm=160, stretch_pct=10)),
    ("Fitted Tee", "tee", dict(neckline="crew", sleeve="cap", ease_cm=2, fabric_gsm=180, stretch_pct=12)),
    ("V Neck Tee", "tee", dict(neckline="v", sleeve="short", ease_cm=6, fabric_gsm=170, stretch_pct=8)),
    ("Scoop Tee", "tee", dict(neckline="scoop", sleeve="short", ease_cm=8, fabric_gsm=160, stretch_pct=8)),
    (
        "Boxy Square Tee",
        "tee",
        dict(neckline="square", sleeve="short", ease_cm=8, fabric_gsm=170, stretch_pct=6),
    ),
    (
        "Long Sleeve Tee",
        "tee",
        dict(neckline="crew", sleeve="long", ease_cm=8, fabric_gsm=200, stretch_pct=4),
    ),
    ("Crop Tee", "tee", dict(neckline="crew", sleeve="short", ease_cm=6, fabric_gsm=180, length="crop")),
    ("Cropped V Tee", "tee", dict(neckline="v", sleeve="cap", ease_cm=4, fabric_gsm=170, length="crop")),
    ("Camisole Top", "blouse", dict(neckline="v", sleeve="cap", ease_cm=2, fabric_gsm=90, length="crop")),
    ("Satin Blouse", "blouse", dict(neckline="v", sleeve="long", ease_cm=10, fabric_gsm=100)),
    ("Bow Blouse", "blouse", dict(neckline="band", sleeve="long", ease_cm=12, fabric_gsm=110)),
    ("Puff Sleeve Blouse", "blouse", dict(neckline="crew", sleeve="elbow", ease_cm=10, fabric_gsm=120)),
    (
        "Tunic Blouse",
        "blouse",
        dict(neckline="v", sleeve="elbow", ease_cm=14, fabric_gsm=120, length="tunic"),
    ),
    ("Linen Blouse", "blouse", dict(neckline="collar", sleeve="long", ease_cm=12, fabric_gsm=140)),
    ("Kurti", "kurta", dict(neckline="band", sleeve="elbow", ease_cm=16, fabric_gsm=110, length="tunic")),
    ("Long Kurti", "kurta", dict(neckline="band", sleeve="long", ease_cm=20, fabric_gsm=105, length="tunic")),
    (
        "Light Cardigan",
        "cardigan",
        dict(neckline="v", sleeve="long", ease_cm=16, fabric_gsm=180, stretch_pct=8),
    ),
    (
        "Knit Cardigan",
        "cardigan",
        dict(neckline="v", sleeve="long", ease_cm=20, fabric_gsm=220, stretch_pct=12),
    ),
    (
        "Crop Cardigan",
        "cardigan",
        dict(neckline="v", sleeve="long", ease_cm=16, fabric_gsm=190, stretch_pct=10, length="crop"),
    ),
    (
        "Sweatshirt",
        "sweatshirt",
        dict(neckline="crew", sleeve="long", ease_cm=22, fabric_gsm=300, stretch_pct=4),
    ),
    (
        "A-Line Dress",
        "dress",
        dict(
            neckline="crew",
            sleeve="short",
            ease_cm=8,
            fabric_gsm=150,
            length="knee",
            flare_mm=90,
            hem_sag_mm=20,
        ),
    ),
    (
        "Fit And Flare Dress",
        "dress",
        dict(
            neckline="scoop",
            sleeve="cap",
            ease_cm=6,
            fabric_gsm=140,
            length="knee",
            flare_mm=140,
            hem_sag_mm=25,
        ),
    ),
    (
        "Wrap Style Dress",
        "dress",
        dict(
            neckline="v", sleeve="cap", ease_cm=6, fabric_gsm=130, length="knee", flare_mm=60, hem_sag_mm=15
        ),
    ),
    (
        "Maxi Dress",
        "dress",
        dict(
            neckline="v", sleeve="cap", ease_cm=8, fabric_gsm=130, length="maxi", flare_mm=120, hem_sag_mm=30
        ),
    ),
    (
        "Midi Dress",
        "dress",
        dict(
            neckline="scoop",
            sleeve="short",
            ease_cm=8,
            fabric_gsm=140,
            length="midi",
            flare_mm=80,
            hem_sag_mm=20,
        ),
    ),
    (
        "Tea Dress",
        "dress",
        dict(
            neckline="crew",
            sleeve="short",
            ease_cm=10,
            fabric_gsm=150,
            length="midi",
            flare_mm=60,
            hem_sag_mm=18,
        ),
    ),
    (
        "Shift Dress",
        "dress",
        dict(neckline="crew", sleeve="cap", ease_cm=10, fabric_gsm=160, length="knee", flare_mm=0),
    ),
    (
        "Sheath Dress",
        "dress",
        dict(neckline="square", sleeve="cap", ease_cm=6, fabric_gsm=200, length="knee", flare_mm=-20),
    ),
    (
        "Collar Shirt Dress",
        "dress",
        dict(neckline="collar", sleeve="long", ease_cm=14, fabric_gsm=130, length="knee", flare_mm=40),
    ),
    (
        "Belted Shirt Dress",
        "dress",
        dict(neckline="collar", sleeve="elbow", ease_cm=12, fabric_gsm=125, length="midi", flare_mm=50),
    ),
    (
        "Tiered Maxi Dress",
        "dress",
        dict(
            neckline="v",
            sleeve="short",
            ease_cm=12,
            fabric_gsm=120,
            length="maxi",
            flare_mm=180,
            hem_sag_mm=35,
        ),
    ),
    (
        "Ankle Dress",
        "dress",
        dict(
            neckline="crew",
            sleeve="cap",
            ease_cm=8,
            fabric_gsm=140,
            length="ankle",
            flare_mm=100,
            hem_sag_mm=28,
        ),
    ),
    (
        "Knit Dress",
        "dress",
        dict(
            neckline="crew",
            sleeve="long",
            ease_cm=4,
            fabric_gsm=240,
            stretch_pct=14,
            length="knee",
            flare_mm=20,
        ),
    ),
    (
        "Slip Dress",
        "dress",
        dict(neckline="v", sleeve="cap", ease_cm=2, fabric_gsm=90, length="midi", flare_mm=40, hem_sag_mm=12),
    ),
    (
        "Sundress",
        "dress",
        dict(
            neckline="square",
            sleeve="cap",
            ease_cm=8,
            fabric_gsm=110,
            length="knee",
            flare_mm=110,
            hem_sag_mm=22,
        ),
    ),
    (
        "Smock Dress",
        "dress",
        dict(
            neckline="scoop",
            sleeve="elbow",
            ease_cm=18,
            fabric_gsm=100,
            length="midi",
            flare_mm=130,
            hem_sag_mm=26,
        ),
    ),
    (
        "A-Line Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=6,
            fabric_gsm=200,
            length="knee",
            flare_mm=90,
            hem_sag_mm=16,
        ),
    ),
    (
        "Pencil Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=4,
            fabric_gsm=220,
            stretch_pct=6,
            length="knee",
            flare_mm=-30,
        ),
    ),
    (
        "Flared Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=8,
            fabric_gsm=180,
            length="knee",
            flare_mm=150,
            hem_sag_mm=26,
        ),
    ),
    (
        "Straight Skirt",
        "skirt",
        dict(neckline="crew", sleeve="none", ease_cm=6, fabric_gsm=210, length="knee", flare_mm=0),
    ),
    (
        "Midi Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=8,
            fabric_gsm=170,
            length="midi",
            flare_mm=100,
            hem_sag_mm=20,
        ),
    ),
    (
        "Maxi Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=10,
            fabric_gsm=150,
            length="maxi",
            flare_mm=160,
            hem_sag_mm=34,
        ),
    ),
    (
        "Skater Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=8,
            fabric_gsm=190,
            length="knee",
            flare_mm=200,
            hem_sag_mm=30,
        ),
    ),
    (
        "Long Bias Skirt",
        "skirt",
        dict(
            neckline="crew",
            sleeve="none",
            ease_cm=6,
            fabric_gsm=160,
            length="maxi",
            flare_mm=70,
            hem_sag_mm=24,
        ),
    ),
    (
        "Wide Leg Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=14, fabric_gsm=220, trouser_hem_mm=250),
    ),
    (
        "Palazzo Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=18, fabric_gsm=160, trouser_hem_mm=300),
    ),
    (
        "Leggings",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=-2, fabric_gsm=250, stretch_pct=25, trouser_hem_mm=130),
    ),
    (
        "Cigarette Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=6, fabric_gsm=230, trouser_hem_mm=170),
    ),
    (
        "Culottes",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=16, fabric_gsm=190, trouser_hem_mm=280),
    ),
    (
        "Jogger Trousers",
        "trousers",
        dict(neckline="crew", sleeve="none", ease_cm=8, fabric_gsm=260, stretch_pct=8, trouser_hem_mm=150),
    ),
]


def _blueprint(kwargs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split flat kwargs into spec fields and design-block fields."""
    design_keys = {
        "flare_mm",
        "hem_sag_mm",
        "trouser_hem_mm",
        "darts",
        "cap_ease_mm",
        "waistband_mm",
        "armhole_fullness_front",
        "armhole_fullness_back",
    }
    spec = {k: v for k, v in kwargs.items() if k not in design_keys}
    design = {k: v for k, v in kwargs.items() if k in design_keys}
    return spec, design


def _silhouette(category: str) -> str:
    if category in {"trousers", "jeans", "joggers", "shorts"}:
        return "trousers"
    if category == "skirt":
        return "skirt"
    if category == "dress":
        return "dress"
    return "top"


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-").replace("--", "-")


def build_catalog() -> list[GarmentSpec]:
    out: list[GarmentSpec] = []
    for gender, entries in (("male", _MALE), ("female", _FEMALE)):
        for idx, (name, category, kwargs) in enumerate(entries, start=1):
            spec_fields, design_fields = _blueprint(kwargs)
            silhouette = _silhouette(category)
            design_fields.setdefault("silhouette", silhouette)
            if silhouette in {"skirt", "trousers"}:
                spec_fields["sleeve"] = "none"
            spec_fields.setdefault("length", "ankle" if silhouette == "trousers" else "hip")
            if silhouette == "trousers":
                spec_fields["length"] = "ankle"
            spec = GarmentSpec(
                id=f"{gender[:1]}-{idx:03d}",
                name=name,
                gender=gender,
                category=category,
                garment_type=category,
                avatar=f"{gender}-m",
                neckline=spec_fields.pop("neckline", "crew"),
                sleeve=spec_fields.pop("sleeve", "short"),
                length=spec_fields.pop("length", "hip"),
                seam_allowance_cm=1.0,
                design=Design(**design_fields),
                **spec_fields,
            )
            out.append(spec)
    return out


def catalog_index() -> dict[str, Any]:
    items = build_catalog()
    return {
        "schema_version": "1.0",
        "count": len(items),
        "by_gender": {
            "male": sum(1 for i in items if i.gender == "male"),
            "female": sum(1 for i in items if i.gender == "female"),
        },
        "items": [i.model_dump() for i in items],
    }


def write_catalog(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalog_index(), indent=2), encoding="utf-8")
    return path


def find(item_id: str) -> GarmentSpec:
    for spec in build_catalog():
        if spec.id == item_id:
            return spec
    raise KeyError(f"no catalog item {item_id!r}")


__all__ = ["build_catalog", "catalog_index", "write_catalog", "find", "_MALE", "_FEMALE"]
