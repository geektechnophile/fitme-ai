"""Fitting the Anny body to video silhouettes (task 3.1), locked to the shopper's height.

The four masks carry the body's outline; the supplied height turns pixels into metres.
Widths at the standard measuring levels become breadths and depths, and an elliptical
cross-section turns those into tape-style girths. Those targets go through the same
`solve.from_measurements` solver as typed-in measurements — our own fitting on Anny
(open decision C) — and `fitme.avatar.build_avatar` checks, exports and files the result.

Accuracy (task 3.4): `accuracy()` compares fitted against expected centimetres. On the
synthetic turntable the expected numbers are the generating body's own; on real captures
they are the shopper's tape measurements — which is exactly the ±1–2 cm validation the
plan wants, and the reason real tapes are still needed.
"""

from __future__ import annotations

import numpy as np

# measuring levels as fractions of stature above the floor
LEVELS = {"shoulder_width": 0.818, "chest": 0.745, "waist": 0.62, "hip": 0.53}
# fractions of stature where the tape goes: the chest tape runs under the armpits
# (≈0.745), which is above the bare ribcage — measuring lower misses several cm


def width_m(mask: np.ndarray, z: float, stature_m: float) -> float:
    """How wide the silhouette is at height fraction `z`, in metres."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 8:
        raise ValueError("the silhouette is empty")
    top, bottom = int(ys.min()), int(ys.max())
    height_px = max(bottom - top, 1)
    row = int(np.clip(round(bottom - z * height_px), top, bottom))
    xs_row = np.flatnonzero(mask[row])
    if not len(xs_row):
        raise ValueError(f"the silhouette has no width at z={z}")
    # the run around the body's centre line — hands and forearms stand apart in the
    # scarecrow stance and must not widen the measurement
    runs = np.split(xs_row, np.flatnonzero(np.diff(xs_row) > 1) + 1)
    centre = (int(xs.min()) + int(xs.max())) // 2
    run = min(runs, key=lambda r: 0 if r.min() <= centre <= r.max() else min(abs(centre - r.min()), abs(centre - r.max())))
    span = int(run.max() - run.min() + 1)
    return span * stature_m / height_px


def ellipse_girth(width: float, depth: float) -> float:
    """Perimeter of the ellipse through the front breadth and the side depth."""
    a, b = width / 2, depth / 2
    return float(np.pi * (3 * (a + b) - np.sqrt((3 * a + b) * (a + 3 * b))))


ARM_CHAINS = ((11, 13, 15, 19, 21), (12, 14, 16, 20, 22))
# BlazePose shoulder→elbow→wrist→index→thumb: the hands count as arm


def strip_arms(mask: np.ndarray, landmarks: list[dict] | None) -> np.ndarray:
    """Erase the arms from a silhouette, using the pose skeleton.

    The capture contract asks for the scarecrow stance — arms slightly away from the
    body — and this erases the arm capsules (hands included) so the girth rows measure
    the torso alone. When the pose is missing the mask comes back untouched (a
    documented limitation: merged arms inflate the breadth by the arm thickness)."""
    if not landmarks or len(landmarks) < 23:
        return mask
    import cv2

    h, w = mask.shape
    top, bottom = np.nonzero(mask.any(1))[0][[0, -1]]
    height_px = max(int(bottom - top), 1)
    radius = max(2, int(round(0.042 * height_px)) + 2)  # arm half-width + landmark slack
    arms = np.zeros((h, w), np.uint8)
    pts = [(int(lm["x"] * w), int(lm["y"] * h)) for lm in landmarks]
    for chain in ARM_CHAINS:
        for a, b in zip(chain, chain[1:]):
            if landmarks[a]["visible"] and landmarks[b]["visible"]:
                cv2.line(arms, pts[a], pts[b], 255, 2 * radius)
    return mask & (arms == 0)


def silhouette_measurements(views: dict[int, dict], stature_m: float,
                            landmarks: dict[int, list[dict] | None] | None = None) -> dict[str, float]:
    """Front and side masks to tape-style targets in metres.

    Girth rows come from the arm-stripped masks when pose is around; the shoulder
    breadth keeps the deltoids (that is what a shoulder measurement *is*)."""
    landmarks = landmarks or {}
    front, side = views[0]["mask"], views[90]["mask"]
    # arms strip from the FRONT view only: seen from the side they overlap the torso,
    # so erasing the capsule would gut the depth we are trying to measure
    front_clean = strip_arms(front, landmarks.get(0))
    out = {"stature": stature_m}
    for name, z in LEVELS.items():
        if name == "shoulder_width":
            out[name] = width_m(front, z, stature_m)  # deltoids and all
        else:
            out[name] = ellipse_girth(width_m(front_clean, z, stature_m),
                                      width_m(side, z, stature_m))
    return out


def fit_avatar(measurements: dict[str, float], out, avatar_id: str, *,
               sex: str, age: float = 25, weight: float | None = None,
               skin: str | None = None):
    """Measurements in metres to a built, checked, exported avatar folder."""
    from fitme import avatar as av

    cm = lambda x: round(x * 100, 1)  # noqa: E731
    person = av.Person(sex=sex, age=age, height=cm(measurements["stature"]),
                       weight=weight,
                       chest=cm(measurements.get("chest", 0)) or None,
                       waist=cm(measurements.get("waist", 0)) or None,
                       hip=cm(measurements.get("hip", 0)) or None,
                       shoulder_width=cm(measurements.get("shoulder_width", 0)) or None)
    return av.build_avatar(person, out, avatar_id=avatar_id, skin=skin)


def accuracy(fitted_cm: dict, expected_cm: dict) -> dict:
    """Per-measurement |fitted − expected| in centimetres (task 3.4's tolerance check)."""
    shared = sorted(set(fitted_cm) & set(expected_cm))
    differences = {k: round(abs(float(fitted_cm[k]) - float(expected_cm[k])), 2) for k in shared}
    worst = max(differences.values()) if differences else None
    return {"measurements": differences, "worst_cm": worst,
            "within_1cm": all(d <= 1.0 for d in differences.values()),
            "within_2cm": all(d <= 2.0 for d in differences.values())}
