"""Prompt + JSON contract handed to the local model.

The model is asked for the eight selector fields and a small design block - nothing
else. Geometry never crosses this boundary: a wrong number here is a design choice,
a wrong number in the panel builder is a wasted bolt of fabric.
"""

from __future__ import annotations

import json
from typing import Any

from ..contracts.spec import GarmentSpec

#: One line per value the model may emit. Keeping this short is what makes a 3B
#: model usable: the vocabulary is closed, so the JSON schema and the prompt agree.
VOCABULARY: dict[str, tuple[str, ...]] = {
    "category": (
        "tee",
        "shirt",
        "polo",
        "kurta",
        "sweatshirt",
        "dress",
        "skirt",
        "trousers",
        "jeans",
        "joggers",
        "shorts",
    ),
    "neckline": ("crew", "v", "scoop", "square", "collar", "band"),
    "sleeve": ("none", "cap", "short", "elbow", "long"),
    "length": ("crop", "hip", "tunic", "knee", "midi", "maxi", "ankle"),
    "gender": ("male", "female"),
}

SYSTEM_PROMPT = """You are a garment pattern CAD operator. You read a customer brief
(text and optionally a photo) and fill a fixed JSON object. You never write prose,
never invent new keys, and never guess at geometry.

Rules
1. Reply with ONE json object and nothing else.
2. Use only these values:
   category  : {category}
   neckline  : {neckline}
   sleeve    : {sleeve}
   length    : {length}
   gender    : {gender}
3. skirt and trousers must use "sleeve": "none".
4. A dress uses "darts": false (dresses are shaped by the side seam, not by darts).
5. ease_cm: bodycon 0, fitted 2, regular 6, relaxed 10, oversized 16 (+-2 for fabric).
6. fabric_gsm: chiffon/voile 90, silk 120, linen 150, jersey 165, cotton 180, oxford 200,
   wool 260, fleece 320, denim 380. stretch_pct: knits 8-14, denim 3, woven 0.
7. seam_allowance_cm: 1.0 normally, 1.5 for denim, 0.8 for chiffon/silk.
8. design.flare_mm: pencil -30, straight 0, a-line 90, flared 130, circle 180.
9. design.trouser_hem_mm: leggings 120, slim/jogger 160, straight 200, wide 260, palazzo 300.
10. If the brief is ambiguous, choose the ordinary retail default and say nothing.

Return exactly:
{{"name": string, "category": string, "garment_type": string, "gender": string,
  "avatar": "gender-size", "ease_cm": number, "fabric_gsm": integer,
  "stretch_pct": number, "neckline": string, "sleeve": string, "length": string,
  "seam_allowance_cm": number,
  "design": {{"silhouette": "top|dress|skirt|trousers", "darts": boolean,
             "flare_mm": number, "hem_sag_mm": number, "trouser_hem_mm": number}}}}
""".format(**{k: ", ".join(f'"{v}"' for v in vals) for k, vals in VOCABULARY.items()})


#: Two shots are enough: one garment that has sleeves, one that does not.
FEW_SHOT: list[tuple[str, dict[str, Any]]] = [
    (
        "a relaxed crew neck tee in soft cotton jersey, short sleeves, hip length, regular fit",
        {
            "name": "Relaxed Crew Tee",
            "category": "tee",
            "garment_type": "tee",
            "gender": "male",
            "avatar": "male-m",
            "ease_cm": 10.0,
            "fabric_gsm": 165,
            "stretch_pct": 12.0,
            "neckline": "crew",
            "sleeve": "short",
            "length": "hip",
            "seam_allowance_cm": 1.0,
            "design": {
                "silhouette": "top",
                "darts": False,
                "flare_mm": 0,
                "hem_sag_mm": 0,
                "trouser_hem_mm": 190,
            },
        },
    ),
    (
        "women's a line midi skirt in linen, high waist, no sleeves",
        {
            "name": "A-Line Midi Skirt",
            "category": "skirt",
            "garment_type": "skirt",
            "gender": "female",
            "avatar": "female-m",
            "ease_cm": 4.0,
            "fabric_gsm": 150,
            "stretch_pct": 0.0,
            "neckline": "crew",
            "sleeve": "none",
            "length": "midi",
            "seam_allowance_cm": 1.0,
            "design": {
                "silhouette": "skirt",
                "darts": False,
                "flare_mm": 90,
                "hem_sag_mm": 20,
                "trouser_hem_mm": 190,
            },
        },
    ),
]


def json_schema() -> dict[str, Any]:
    """The schema handed to llama.cpp/Ollama for constrained decoding.

    It is derived from the pydantic model, so the *decoder* cannot emit a value the
    validator would reject later - the grammar and the contract cannot drift apart.
    """
    schema = GarmentSpec.model_json_schema()
    drop = {"id", "schema_version"}
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k not in drop}
    schema["required"] = [r for r in schema.get("required", []) if r not in drop]
    schema["title"] = "GarmentSpec"
    return schema


def user_message(brief: str, *, has_image: bool, avatar: str | None) -> str:
    parts = [f"BRIEF: {brief.strip()}"]
    if has_image:
        parts.append(
            "A photo is attached. Read silhouette, neckline, sleeve length, garment length, "
            "fabric weight and fit from it, and let the photo win where it disagrees with the text."
        )
    if avatar:
        parts.append(f"The customer is size avatar {avatar}; use it.")
    parts.append("Reply with the JSON object only.")
    return "\n".join(parts)


def repair_message(errors: list[str], previous: str) -> str:
    listed = "\n".join(f"- {e}" for e in errors[:8])
    return (
        "Your previous answer was rejected by the spec validator:\n"
        f"{listed}\n\n"
        f"Previous answer:\n{previous[:1500]}\n\n"
        "Fix exactly those problems and reply with the corrected JSON object only."
    )


def describe_schema_for_humans() -> str:
    return json.dumps(json_schema(), indent=2)


__all__ = [
    "FEW_SHOT",
    "SYSTEM_PROMPT",
    "VOCABULARY",
    "describe_schema_for_humans",
    "json_schema",
    "repair_message",
    "user_message",
]
