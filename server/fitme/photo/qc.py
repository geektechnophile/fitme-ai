"""Stage 1 for outfit photos (task 6.1): is this photo good enough to build from?

Garment clarity, low occlusion, resolution — plus the basics any photo needs (sharp
enough, exposed enough). The numbers all live in the report so a rejected photo comes
back with what to fix, exactly like video intake.
"""

from __future__ import annotations

import numpy as np

from fitme.photo import MIN_SIDE
from fitme.video import qc as vqc
from fitme.video import segment

GUIDANCE = {
    "UNREADABLE": (
        "The photo could not be opened.",
        "Please upload the photo again as a JPG or PNG."),
    "LOW_RESOLUTION": (
        "The photo is too small to see the garment clearly.",
        "Use the phone camera at full resolution — at least 512 pixels on the short side."),
    "BLURRY": (
        "The photo is blurry.",
        "Hold the phone steady, tap the garment to focus, and take the photo again."),
    "UNDEREXPOSED": (
        "The photo is too dark.",
        "Move into brighter light or face a window — the garment should be easy to see."),
    "OVEREXPOSED": (
        "The photo is washed out.",
        "Avoid pointing at bright lights; retake in softer light."),
    "NO_GARMENT": (
        "No garment could be found in the photo.",
        "Lay the garment flat or hang it against a plain wall, filling most of the frame."),
    "GARMENT_UNCLEAR": (
        "The garment does not stand out from the background.",
        "Photograph it on a plain, contrasting background — a dark garment on a light wall or the reverse."),
    "OCCLUDED": (
        "Something is covering the garment, or it is cut off at the edge.",
        "Spread the whole garment out inside the frame, with nothing on top of it."),
}


def recapture(faults: list[str]) -> list[dict]:
    """Fault codes to what-to-do messages, in order."""
    return [{"code": f, "problem": GUIDANCE[f][0], "instruction": GUIDANCE[f][1]}
            for f in faults if f in GUIDANCE]


def garment_mask(array: np.ndarray) -> np.ndarray:
    """The garment blob: margin-background segmentation, largest blob."""
    masks = segment.classical_masks(array[None])
    return masks[0]


def _filled(mask: np.ndarray) -> np.ndarray:
    import cv2

    out = mask.astype(np.uint8).copy()
    h, w = out.shape
    flood = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(out, flood, (0, 0), 1)
    return mask | (out == 0)


def clarity(mask: np.ndarray, array: np.ndarray) -> dict:
    """Does the garment stand out, and is it whole?"""
    from fitme.video.qc import exposure_stats  # noqa: F401  (kept together)

    grey = array.astype(np.float64).mean(2)
    ys, xs = np.nonzero(mask)
    if len(ys) < 64:
        return {"area_fraction": 0.0, "contrast": 0.0, "hole_fraction": 1.0,
                "clipped": True, "bbox": None}
    on, off = grey[mask], grey[~mask]
    bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    hole_area = float(_filled(mask)[bbox[1]:bbox[3] + 1, bbox[0]:bbox[2] + 1].sum()
                      - mask[bbox[1]:bbox[3] + 1, bbox[0]:bbox[2] + 1].sum())
    box_area = float((bbox[3] - bbox[1] + 1) * (bbox[2] - bbox[0] + 1))
    h, w = mask.shape
    clipped = bbox[0] <= 1 or bbox[1] <= 1 or bbox[2] >= w - 2 or bbox[3] >= h - 2
    return {"area_fraction": round(float(mask.mean()), 3),
            "contrast": round(abs(float(on.mean()) - float(off.mean())), 1),
            "hole_fraction": round(hole_area / max(box_area, 1.0), 3),
            "clipped": bool(clipped), "bbox": bbox}


def check(array: np.ndarray, mask: np.ndarray | None = None) -> dict:
    """All photo checks. `mask` lets the caller reuse the segmentation it already has."""
    h, w = array.shape[:2]
    checks, faults = [], []
    resolution = min(h, w)
    ok = resolution >= MIN_SIDE
    checks.append({"code": "LOW_RESOLUTION", "method": "short-side", "score": resolution,
                   "threshold": MIN_SIDE, "passed": ok})
    if not ok:
        faults.append("LOW_RESOLUTION")

    grey = array.mean(2)
    rel = vqc.blur_score(grey)
    strength = vqc.edge_strength(grey)
    ok = rel >= 0.08 and strength >= 2.5
    checks.append({"code": "BLURRY", "method": "edge-width+strength",
                   "score": round(rel, 3), "edge_strength": round(strength, 1),
                   "threshold": {"relative": 0.08, "strength": 2.5}, "passed": ok})
    if not ok:
        faults.append("BLURRY")

    exposure = vqc.exposure_stats(grey)
    ok = exposure["mean"] >= 0.12
    checks.append({"code": "UNDEREXPOSED", "method": "histogram", "score": exposure["mean"],
                   "threshold": 0.12, "passed": ok})
    if not ok:
        faults.append("UNDEREXPOSED")
    ok = exposure["mean"] <= 0.88
    checks.append({"code": "OVEREXPOSED", "method": "histogram", "score": exposure["mean"],
                   "threshold": 0.88, "passed": ok})
    if not ok:
        faults.append("OVEREXPOSED")

    info = clarity(mask if mask is not None else garment_mask(array), array)
    found = info["area_fraction"] >= 0.08
    checks.append({"code": "NO_GARMENT", "method": "foreground-area",
                   "score": info["area_fraction"], "threshold": 0.08, "passed": found})
    if not found:
        faults.append("NO_GARMENT")
    else:
        ok = info["contrast"] >= 25 and 0.1 <= info["area_fraction"] <= 0.92
        checks.append({"code": "GARMENT_UNCLEAR", "method": "contrast+area",
                       "score": info["contrast"],
                       "threshold": {"contrast": 25, "area": [0.1, 0.92]}, "passed": ok})
        if not ok:
            faults.append("GARMENT_UNCLEAR")
        ok = info["hole_fraction"] <= 0.12 and not info["clipped"]
        checks.append({"code": "OCCLUDED", "method": "holes+edges", "score": info["hole_fraction"],
                       "threshold": {"holes": 0.12, "clipped": False}, "passed": ok})
        if not ok:
            faults.append("OCCLUDED")

    return {"passed": not faults, "faults": faults, "checks": checks, "garment": info}
