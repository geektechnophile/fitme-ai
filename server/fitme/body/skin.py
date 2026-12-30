"""Colours of the avatar: skin, a modest neutral suit, and eyes."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image

REGIONS = Path(__file__).parent.parent / "data" / "body_regions.png"
SKIN, SUIT = "#c08f73", "#4a505a"
EYE_WHITE, IRIS, PUPIL = "#eeebe6", "#4b3425", "#0c0b0b"
ROUGHNESS = {"skin": 0.58, "suit": 0.90, "eye": 0.18}


def rgb(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


@cache
def regions() -> np.ndarray:
    """(H, W, 5) shares from 0 to 1: vest, shorts, eyeball, iris, pupil."""
    strips = np.asarray(Image.open(REGIONS), np.float32) / 255
    n = strips.shape[1]
    return strips.reshape(-1, n, n).transpose(1, 2, 0)


def textures(skin: str = SKIN, suit: str = SUIT, vest: bool = True, shorts: bool = True,
             eyes: tuple[str, str, str] = (EYE_WHITE, IRIS, PUPIL)) -> tuple[Image.Image, Image.Image]:
    """Base colour, and glTF surface map (green is roughness, blue is metalness).

    `vest` and `shorts` are the two halves of the suit. Leave one out only where a garment covers
    that half of the body, so that nobody is ever shown undressed.
    """
    r = regions()
    worn = vest * r[..., 0] + shorts * r[..., 1]
    # Stable, low-contrast variation on exposed skin only. This is a procedural
    # texture, not a photographic scan or a medical skin-type classification.
    yy, xx = np.indices(r.shape[:2], dtype=np.float32)
    grain = np.sin(xx * 1.73 + np.sin(yy * 0.83)) * np.sin(yy * 1.39 + xx * 0.21)
    broad = np.sin(xx * 0.035) * np.sin(yy * 0.027)
    colour = np.broadcast_to(rgb(skin), (*r.shape[:2], 3)).copy()
    colour *= (1.0 + 0.012 * grain + 0.009 * broad)[..., None]
    for share, c in ((worn, suit), *zip((r[..., 2], r[..., 3], r[..., 4]), eyes, strict=True)):
        colour = colour + (rgb(c) - colour) * share[..., None]
    rough = np.clip(ROUGHNESS["skin"] + 0.018 * grain, 0.0, 1.0)
    rough = rough + (ROUGHNESS["suit"] - rough) * worn
    rough = rough + (ROUGHNESS["eye"] - rough) * r[..., 2]
    surface = np.zeros((*rough.shape, 3), np.uint8)
    surface[..., 1] = (rough * 255).round()
    return Image.fromarray(np.clip(colour, 0, 255).round().astype(np.uint8)), Image.fromarray(surface)
