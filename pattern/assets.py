"""Write the static asset files the requirement document asks for.

The catalog is code, not data: 100 real parameterisations of the block engine.
This module materialises it as the plain JSON the rest of the system expects,
plus one thumbnail per garment **rendered from the actual drafted sheet** — so a
thumbnail can never drift from the pattern it advertises.

    fitme assets --out assets

    assets/avatars.json   6 profiles x 9 measurements (mm)
    assets/garments.json  100 garments: id, name, gender, category, thumbnail,
                          default_spec (the 8 selector fields), fabric_defaults
    assets/thumbs/<id>.png  the real drafted panels, cut line red / stitch blue
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image

from .cad import layout, write_png
from .catalog import build_catalog
from .drafter.blocks import draft
from .drafter.measure import all_avatars, body

SCHEMA = "1.0"
THUMB_WIDTH = 460

#: Fixed palette: the sheet's own ink colours, so a thin red cut line can never be
#: quantised away when 100 thumbnails are squeezed into a repo.
PALETTE = [
    "#ffffff",
    "#fcf6f6",
    "#c02020",
    "#1f5fbf",
    "#000000",
    "#1a7f37",
    "#7b3fa0",
    "#111111",
    "#444444",
    "#ededed",
    "#9aa4b2",
    "#d6dbe2",
    "#f2dede",
    "#c8d6ef",
    "#dfe8f5",
    "#5c5c5c",
]

#: The nine measurements the requirement asks for per avatar: EN 13402 names,
#: with the field the engine actually stores next to each one.
AVATAR_MEASURES: list[tuple[str, str, str]] = [
    ("height", "height", "Body height"),
    ("bust_chest", "bust", "Bust / chest girth"),
    ("waist", "waist", "Natural waist girth"),
    ("hip", "hip", "Hip girth"),
    ("neck", "neck", "Neck girth"),
    ("shoulder", "shoulder", "Shoulder width"),
    ("sleeve_len", "sleeve_len", "Sleeve length, shoulder to wrist"),
    ("inseam", "inseam", "Inside leg"),
    ("nape_waist", "nape_waist", "Nape to waist, back"),
]

SELECTOR_FIELDS = (
    "garment_type",
    "ease_cm",
    "fabric_gsm",
    "stretch_pct",
    "neckline",
    "sleeve",
    "length",
    "seam_allowance_cm",
)


def avatars_payload() -> dict[str, Any]:
    """Six body profiles with the nine required measurements, in millimetres."""
    rows = []
    for b in all_avatars():
        rows.append(
            {
                "key": b.key,
                "label": b.label,
                "gender": b.gender,
                "size": b.size,
                "measurements": {
                    name: {"value_mm": round(float(getattr(b, attr)), 1), "label": label}
                    for name, attr, label in AVATAR_MEASURES
                },
                "derived_mm": {
                    "across_back": round(b.across_back, 1),
                    "across_chest": round(b.across_chest, 1),
                    "armhole_depth": round(b.armhole_depth, 1),
                    "rise": round(b.rise, 1),
                    "waist_hip": round(b.waist_hip, 1),
                },
            }
        )
    return {
        "schema_version": SCHEMA,
        "units": "mm",
        "count": len(rows),
        "measure_names": [name for name, _, _ in AVATAR_MEASURES],
        "avatars": rows,
    }


def _palette() -> Image.Image:
    """A 16-entry palette made from the sheet's own ink colours."""
    pal = Image.new("P", (len(PALETTE), 1))
    pal.putpalette([int(colour[i : i + 2], 16) for colour in PALETTE for i in (1, 3, 5)])
    return pal


def render_thumbnail(spec, out: Path, width: int = THUMB_WIDTH) -> Path:
    """Draft the garment and rasterise its real sheet as a small PNG.

    The sheet is rendered *at the thumbnail's own scale* instead of being shrunk
    afterwards: the pen and the label font are fixed pixel sizes, so a downscale
    fades the cut line and shrinks the text. Rendering at ``width / sheet_width``
    keeps the red cut line exact and the labels legible.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    d = draft(spec, body(spec.avatar))
    place = layout(d)
    px_per_mm = max(0.08, min(1.0, width / max(place.width, 1.0)))
    with tempfile.TemporaryDirectory() as tmp:
        sheet = write_png(
            d,
            Path(tmp) / f"{spec.id}.png",
            px_per_mm=px_per_mm,
            line_width=2,
            font_px=max(7, round(13 * px_per_mm / 0.7)) if px_per_mm < 0.7 else 13,
        )
        img = Image.open(sheet).convert("RGB")
        img.quantize(palette=_palette(), dither=Image.NONE).save(out, optimize=True)
    return out


def garment_entry(spec, thumb: str | None) -> dict[str, Any]:
    selector = {field: getattr(spec, field) for field in SELECTOR_FIELDS}
    return {
        "id": spec.id,
        "name": spec.name,
        "gender": spec.gender,
        "category": spec.category,
        "silhouette": spec.design.silhouette,
        "avatar": spec.avatar,
        "thumbnail": thumb,
        "default_spec": selector,
        "fabric_defaults": {
            "fabric_gsm": spec.fabric_gsm,
            "stretch_pct": spec.stretch_pct,
            "weight_class": _weight_class(spec.fabric_gsm),
            "sa_mm": spec.sa_mm,
            "ease_cm": spec.ease_cm,
        },
        "design": spec.design.model_dump(),
    }


def _weight_class(gsm: int) -> str:
    if gsm < 150:
        return "light"
    if gsm < 260:
        return "medium"
    if gsm < 360:
        return "heavy"
    return "very heavy"


def write_assets(out_dir: Path, thumbs: bool = True) -> dict[str, Path]:
    """Write avatars.json, garments.json and (optionally) the thumbnail set."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    avatars_path = out_dir / "avatars.json"
    avatars_path.write_text(json.dumps(avatars_payload(), indent=2), encoding="utf-8")
    written["avatars"] = avatars_path

    items = []
    for spec in build_catalog():
        thumb = None
        if thumbs:
            name = f"{spec.id}.png"
            render_thumbnail(spec, out_dir / "thumbs" / name)
            thumb = f"thumbs/{name}"
        items.append(garment_entry(spec, thumb))

    garments_path = out_dir / "garments.json"
    garments_path.write_text(
        json.dumps(
            {
                "schema_version": SCHEMA,
                "units": "mm",
                "count": len(items),
                "by_gender": {
                    "male": sum(1 for i in items if i["gender"] == "male"),
                    "female": sum(1 for i in items if i["gender"] == "female"),
                },
                "selector_fields": list(SELECTOR_FIELDS),
                "items": items,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    written["garments"] = garments_path
    return written


__all__ = ["AVATAR_MEASURES", "SELECTOR_FIELDS", "avatars_payload", "write_assets"]
