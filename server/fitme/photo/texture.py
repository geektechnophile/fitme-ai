"""Texture projection (task 6.3): the shopper's photo, printed on the panels.

The pattern engine paints each panel into one atlas picture. This replaces the painted
ground of the front and back panels with the garment's own pixels from the photo, and
keeps the painted detail — seams, stitching, edges — as shading on top of it. Front
panels take the front photo, back panels the back photo when there is one.

It is deliberately a projection, not UV unwrapping: a single photo has no 3D information,
so the garment crop is scaled into each panel rectangle the way cloth is really printed.
"""

from __future__ import annotations

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter


def _crop(array: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The garment's pixels and its shape, cropped to the bounding box. Where the crop
    shows the background instead of cloth, the garment's own mean colour fills in."""
    ys, xs = np.nonzero(mask)
    rgb = array[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    m = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    if m.any() and not m.all():
        fill = np.median(rgb[m], axis=0)
        rgb = np.where(m[..., None], rgb, fill)
    return rgb, m


def project(picture: Image.Image, layout, front: tuple[np.ndarray, np.ndarray],
            back: tuple[np.ndarray, np.ndarray] | None = None) -> Image.Image:
    """`picture` is the painted atlas; returns it with the photo printed on the panels.

    `front` and `back` are (rgb array, mask). Panels whose name starts with `back` take
    the back photo (falling back to the front one); other panels take the front photo;
    trim and plain areas keep the painted cloth.
    """
    sheet = np.asarray(picture.convert("RGB"), np.float32)
    painted = sheet.mean(2)
    # the painted detail (seams, stitching, weave shading) as a relative multiplier
    smooth = gaussian_filter(painted, sigma=max(2.0, 0.004 * max(painted.shape)))
    detail = np.clip(painted / np.maximum(smooth, 1.0), 0.55, 1.35)
    out = sheet.copy()
    for name, place in layout.place.items():
        if not (name.startswith("front") or name.startswith("back")):
            continue
        left, top, _, _, w, h = (int(round(x)) for x in place[:6])
        if w <= 0 or h <= 0:
            continue
        src, src_mask = back if (name.startswith("back") and back) else front
        crop, _ = _crop(src, src_mask)
        patch = np.asarray(Image.fromarray(crop.astype(np.uint8)).resize((w, h), Image.BILINEAR),
                           np.float32)
        region = slice(top, top + h), slice(left, left + w)
        out[region] = np.clip(patch * detail[region][..., None], 0, 255)
    return Image.fromarray(out.astype(np.uint8))
