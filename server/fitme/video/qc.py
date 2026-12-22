"""Stage 1 video QC (task 2.2): five checks between the upload and the fitting.

Blur, exposure, framing, single person, full-turn coverage. Pose comes from MediaPipe
Pose (models bundled in the wheel) or a local YOLO11n-pose weights file; without either,
the framing and counting checks fall back to the silhouette and say so in `method`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from fitme.video import messages


# ---- pose adapter

_POSE = None


def _pose_model():
    """MediaPipe Pose if it imports; the model files ship inside the wheel."""
    global _POSE
    if _POSE is None:
        try:
            import mediapipe as mp

            _POSE = mp.solutions.pose.Pose(static_image_mode=True, model_complexity=1)
        except Exception:
            _POSE = False
    return _POSE or None


def landmarks(frame: np.ndarray) -> list[dict] | None:
    """COCO-style keypoints of the first person, or None when no pose model is around."""
    pose = _pose_model()
    if pose is None:
        return None
    result = pose.process(frame)
    if not result.pose_landmarks:
        return []
    h, w = frame.shape[:2]
    return [{"x": lm.x, "y": lm.y, "visible": lm.visibility > 0.5}
            for lm in result.pose_landmarks.landmark] or None


def yolo_weights(path: Path | str | None = None):
    """A local YOLO11n-pose weights file, when the machine has one (task 2.2's first
    choice). Sandbox note: the weights live on a release CDN that must be reachable."""
    candidates = [path, "yolo11n-pose.pt", Path(__file__).resolve().parent.parent.parent / "yolo11n-pose.pt"]
    for c in candidates:
        if c and Path(c).is_file():
            try:
                from ultralytics import YOLO

                return YOLO(str(c))
            except Exception:
                return None
    return None


# ---- measurements on a frame

def blur_score(gray: np.ndarray) -> float:
    """How steep the frame's sharpest edges are, relative to its contrast.

    Blur is edge *width*: a sharp boundary moves most of the contrast in a pixel or
    two, a blurred one dribbles it over many. So: 99.9th percentile of |∇I| divided
    by the image's grey-level range. ~1.0 is razor sharp, near 0 is mush."""
    g = gray.astype(np.float64)
    gx = np.abs(np.diff(g, axis=1))
    gy = np.abs(np.diff(g, axis=0))
    gradient = np.concatenate([gx.ravel(), gy.ravel()])
    contrast = float(np.percentile(g, 99) - np.percentile(g, 1))
    return float(np.percentile(gradient, 99.9) / max(contrast, 1.0))


def edge_strength(gray: np.ndarray) -> float:
    """Absolute steepness of the sharpest edges (grey levels per pixel)."""
    g = gray.astype(np.float64)
    gradient = np.concatenate([np.abs(np.diff(g, axis=1)).ravel(),
                               np.abs(np.diff(g, axis=0)).ravel()])
    return float(np.percentile(gradient, 99.9))


def exposure_stats(gray: np.ndarray) -> dict:
    g = gray.astype(np.float64) / 255
    return {"mean": float(g.mean()),
            "dark_fraction": float((g < 0.04).mean()),
            "bright_fraction": float((g > 0.96).mean())}


def silhouette_bbox(frame: np.ndarray) -> tuple[int, int, int, int] | None:
    """The subject's box from the foreground, for framing without pose."""
    from fitme.video.segment import classical_masks

    mask = classical_masks(frame[None])[0]
    if mask is None:
        return None
    ys, xs = np.nonzero(mask)
    if len(ys) < 16:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def people_count(frame: np.ndarray, model=None) -> int:
    """How many people stand in this frame: YOLO when it is around, else one silhouette."""
    if model is not None:
        try:
            result = model.predict(frame[..., ::-1].copy(), verbose=False, conf=0.4)
            boxes = result[0].boxes
            return int(len(boxes)) if boxes is not None else 0
        except Exception:
            pass
    bbox = silhouette_bbox(frame)
    return 1 if bbox else 0


# ---- the check

def check(frames: np.ndarray, fps: float, duration_s: float | None = None,
          model=None) -> dict:
    """Run every Stage 1 check on sampled frames. Returns the QC report."""
    n = len(frames)
    pick = np.unique(np.linspace(0, n - 1, min(n, 12)).astype(int))
    grays = [frames[i].mean(2) for i in pick]
    lm_method = "yolo11n-pose" if model is not None else ("mediapipe-pose" if _pose_model() else "silhouette")
    checks = []

    blur = float(np.mean([blur_score(g) for g in grays]))
    strength = float(np.mean([edge_strength(g) for g in grays]))
    # two floors: steep relative to the picture's own contrast, and simply there
    checks.append({"code": "BLURRY", "method": "edge-width+strength",
                   "score": round(blur, 3), "edge_strength": round(strength, 1),
                   "threshold": {"relative": 0.08, "strength": 2.5},
                   "passed": blur >= 0.08 and strength >= 2.5})

    dark = float(np.mean([exposure_stats(g)["dark_fraction"] for g in grays]))
    bright = float(np.mean([exposure_stats(g)["bright_fraction"] for g in grays]))
    mean = float(np.mean([exposure_stats(g)["mean"] for g in grays]))
    checks.append({"code": "UNDEREXPOSED", "method": "histogram", "score": round(mean, 3),
                   "threshold": 0.12, "passed": not (mean < 0.12 or dark > 0.85)})
    checks.append({"code": "OVEREXPOSED", "method": "histogram", "score": round(mean, 3),
                   "threshold": 0.88, "passed": not (mean > 0.88 or bright > 0.85)})

    if duration_s is not None and duration_s < 3.0:
        checks.append({"code": "TOO_SHORT", "method": "container", "score": round(duration_s, 1),
                       "threshold": 3.0, "passed": False})
    else:
        checks.append({"code": "TOO_SHORT", "method": "container",
                       "score": round(duration_s or n / fps, 1), "threshold": 3.0, "passed": True})

    # framing: pose when it speaks, silhouette otherwise
    tops, bottoms, heights, found = [], [], [], 0
    for i in pick:
        pts = landmarks(frames[i])
        if pts:
            found += 1
            ys = [p["y"] for p in pts if p["visible"]]
            if ys:
                tops.append(min(ys))
                bottoms.append(max(ys))
                heights.append(max(ys) - min(ys))
        else:
            bbox = silhouette_bbox(frames[i])
            if bbox:
                found += 1
                h = frames.shape[1]
                tops.append(bbox[1] / h)
                bottoms.append(bbox[3] / h)
                heights.append((bbox[3] - bbox[1]) / h)
    no_person = found == 0
    checks.append({"code": "NO_PERSON", "method": lm_method, "score": found,
                   "threshold": 1, "passed": not no_person})
    if not no_person:
        top, bottom, height = float(np.median(tops)), float(np.median(bottoms)), float(np.median(heights))
        head_cut = top < 0.01
        feet_cut = bottom > 0.99
        small = height < 0.45
        checks.append({"code": "FRAMING_HEAD_CUT", "method": lm_method, "score": round(top, 3),
                       "threshold": 0.01, "passed": not head_cut})
        checks.append({"code": "FRAMING_FEET_CUT", "method": lm_method, "score": round(bottom, 3),
                       "threshold": 0.99, "passed": not feet_cut})
        checks.append({"code": "FRAMING_TOO_SMALL", "method": lm_method, "score": round(height, 3),
                       "threshold": 0.45, "passed": not small})

    counts = [people_count(frames[i], model) for i in pick]
    many = max(counts) > 1
    checks.append({"code": "MULTIPLE_PEOPLE", "method": "yolo11n-pose" if model else "silhouette",
                   "score": max(counts), "threshold": 1, "passed": not many})

    coverage = coverage_check(frames)
    checks.append(coverage)

    faults = [c["code"] for c in checks if not c["passed"]]
    return {"passed": not faults, "faults": faults, "checks": checks,
            "guidance": messages.recapture(faults), "pose_method": lm_method}


def coverage_check(frames: np.ndarray) -> dict:
    """Full-turn coverage from the silhouette width profile.

    One slow turn at constant speed makes the width oscillate with the view angle — two
    wide faces (front and back) and two narrow ones (the sides). A clean oscillation
    means the whole turn is in the clip (method `silhouette-width`).
    """
    from fitme.video.segment import classical_masks, max_row_span

    widths = []
    for frame in frames:
        mask = classical_masks(frame[None])[0]
        widths.append(float(max_row_span(mask)))
    w = np.array(widths, dtype=float)
    if len(w) < 8 or w.max() <= 0:
        return {"code": "COVERAGE_INCOMPLETE", "method": "silhouette-width", "score": 0.0,
                "threshold": 0.10, "passed": False}
    t = np.linspace(0, 1, len(w))
    design = np.stack([np.ones_like(t), np.cos(4 * np.pi * t), np.sin(4 * np.pi * t),
                       np.cos(8 * np.pi * t), np.sin(8 * np.pi * t)], 1)
    coef, *_ = np.linalg.lstsq(design, w, rcond=None)
    fit = design @ coef
    amplitude = float(np.hypot(coef[1], coef[2]))
    ratio = amplitude / max(float(w.mean()), 1.0)
    residual = float(np.sqrt(((w - fit) ** 2).mean()) / max(float(w.std()), 1.0))
    passed = ratio >= 0.10 and residual <= 1.2
    return {"code": "COVERAGE_INCOMPLETE", "method": "silhouette-width",
            "score": round(ratio, 3), "threshold": 0.10, "passed": passed}
