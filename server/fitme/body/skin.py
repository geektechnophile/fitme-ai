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
    """(H, W, 4) shares from 0 to 1: suit, eyeball, iris, pupil."""
    strips = np.asarray(Image.open(REGIONS), np.float32) / 255
    n = strips.shape[1]
    return strips.reshape(4, n, n).transpose(1, 2, 0)


def textures(skin: str = SKIN, suit: str = SUIT) -> tuple[Image.Image, Image.Image]:
    """Base colour, and glTF surface map (green is roughness, blue is metalness)."""
    r = regions()
    colour = np.broadcast_to(rgb(skin), (*r.shape[:2], 3))
    rough = np.full(r.shape[:2], ROUGHNESS["skin"], np.float32)
    for k, c in enumerate((suit, EYE_WHITE, IRIS, PUPIL)):
        colour = colour + (rgb(c) - colour) * r[..., k:k + 1]
    rough = rough + (ROUGHNESS["suit"] - rough) * r[..., 0]
    rough = rough + (ROUGHNESS["eye"] - rough) * r[..., 1]
    surface = np.zeros((*rough.shape, 3), np.uint8)
    surface[..., 1] = (rough * 255).round()
    return Image.fromarray(colour.round().astype(np.uint8)), Image.fromarray(surface)
