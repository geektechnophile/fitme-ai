"""Stage 2 segmentation (task 2.4): the four silhouette views out of the turn.

The capture contract fixes the motion: one slow constant-speed turn, front-facing at the
start. Then the view at time t is yaw ≈ 360·t/T and the four masks (front, 45°, side,
rear) come from four moments of the clip. The classical default estimates the background
per row from the frame's side margins — the shopper stands centred, so the margins are
always room. That beats a median background here: a person turning in place covers the
same pixels all clip long, so their median *is* the person. The ML paths (SAM 2 Tiny,
Robust Video Matting) plug in behind `segmenter()` for busy backgrounds.
"""

from __future__ import annotations

import numpy as np

from fitme.video import VIEWS


def classical_masks(frames: np.ndarray, threshold: float = 28.0) -> np.ndarray:
    """(N, H, W, 3) uint8 -> (N, H, W) bool: subject against a contrasting background.

    Per row, the background is the median colour of the outer margins; a pixel belongs
    to the subject when it drifts far enough from that row's background. Small holes
    close, the biggest blob wins. Wants a plain-ish wall behind the shopper — that is
    what the re-capture guidance asks for.
    """
    import cv2

    if len(frames) < 1:
        raise ValueError("segmentation needs at least one frame")
    out = np.zeros(frames.shape[:3], bool)
    kernel = np.ones((3, 3), np.uint8)
    margin = max(2, frames.shape[2] // 20)
    for i, frame in enumerate(frames):
        f = frame.astype(np.float32)
        edge = np.concatenate([f[:, :margin], f[:, -margin:]], axis=1)
        background = np.median(edge, axis=1)[:, None, :]
        distance = np.abs(f - background).max(2)
        # sit on the middle of the person-to-wall contrast, so the codec's soft edge
        # outside the true silhouette stays out; `threshold` is the floor
        contrast = float(np.percentile(distance, 99))
        u8 = (distance > max(threshold, min(0.5 * contrast, 60.0))).astype(np.uint8) * 255
        u8 = cv2.morphologyEx(u8, cv2.MORPH_OPEN, kernel, iterations=1)
        u8 = cv2.morphologyEx(u8, cv2.MORPH_CLOSE, kernel, iterations=1)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(u8, 8)
        if count <= 1:
            continue
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        out[i] = labels == biggest
    return out


def max_row_span(mask: np.ndarray) -> int:
    """The widest horizontal run of the silhouette, in pixels."""
    rows = mask.any(1)
    if not rows.any():
        return 0
    best = 0
    for row in mask[rows]:
        xs = np.flatnonzero(row)
        if len(xs):
            best = max(best, int(xs.max() - xs.min() + 1))
    return best


def view_masks(masks: np.ndarray) -> dict[int, dict]:
    """One mask per view: `VIEWS` degrees of yaw at constant turn speed, starting front."""
    n = len(masks)
    if n < 4:
        raise ValueError("the clip is too short to sample four views")
    out = {}
    for angle in VIEWS:
        index = int(np.clip(round((angle / 360.0) * (n - 1)), 0, n - 1))
        m = masks[index]
        ys, xs = np.nonzero(m)
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())) if len(ys) else None
        out[angle] = {"index": index, "mask": m, "bbox": bbox,
                      "width_px": max_row_span(m)}
    return out


# ---- the ML plugs (task 2.4 names SAM 2 Tiny and Robust Video Matting)

class Segmenter:
    """What any segmentation backend must answer."""

    name = "abstract"

    def segment(self, frame: np.ndarray) -> np.ndarray:
        raise NotImplementedError


class ClassicalSegmenter(Segmenter):
    name = "margin-background"

    def segment(self, frame: np.ndarray) -> np.ndarray:
        return classical_masks(frame[None])[0]


def segmenter(preferred: str = "auto") -> Segmenter:
    """`auto` tries the ML backends and falls back to the classical one, which is honest
    about its limits: it wants a contrasting, fairly plain background, exactly what the
    capture contract asks the shopper for."""
    if preferred in ("auto", "sam2"):
        try:
            from ultralytics import SAM

            SAM("sam2_t.pt")  # weights land next to the code on a connected machine
            return _SamSegmenter()
        except Exception:
            if preferred == "sam2":
                raise
    if preferred == "rvm":
        raise NotImplementedError(
            "Robust Video Matting weights are not bundled; place rvm_mobilenetv3.pth "
            "next to the code on the target machine")
    return ClassicalSegmenter()


class _SamSegmenter(Segmenter):
    name = "sam2-tiny"

    def __init__(self):
        from ultralytics import SAM

        self.model = SAM("sam2_t.pt")

    def segment(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        result = self.model.predict(frame, points=[[w // 2, h // 2]], verbose=False)
        masks = result[0].masks
        return np.asarray(masks.data[0], bool) if masks is not None else np.zeros((h, w), bool)
