"""Finds the body shape that best explains observations.

The same bounded least-squares solver serves three jobs: matching tape measurements, matching
silhouettes from a video, and building size-chart mannequins.
"""

from __future__ import annotations

import functools
from collections.abc import Callable

import numpy as np
from scipy.optimize import least_squares

from fitme.body import model
from fitme.body.growth import grown_up, typical
from fitme.body.measure import Measurer
from fitme.body.model import Body, Shape

PHENOTYPE = ("weight", "muscle", "height", "proportions")
LOCAL = (
    "measure-bust-circ-incr",
    "measure-underbust-circ-incr",
    "measure-waist-circ-incr",
    "measure-hips-circ-incr",
    "measure-neck-circ-incr",
    "measure-thigh-circ-incr",
    "measure-calf-circ-incr",
    "measure-upperarm-circ-incr",
    "measure-shoulder-dist-incr",
    "upperlegs-height-incr",
    "lowerlegs-height-incr",
    "torso-scale-depth-incr",
    "hip-scale-depth-incr",
    "stomach-pregnant-incr",
    "buttocks-volume-incr",
)
# How strongly each control is pulled to its average. Small values are free to move.
PRIOR = {
    "weight": 0.10, "muscle": 0.35, "height": 0.10, "proportions": 0.5,
    "measure-bust-circ-incr": 0.15, "measure-underbust-circ-incr": 0.3,
    "measure-waist-circ-incr": 0.15, "measure-hips-circ-incr": 0.15,
    "measure-neck-circ-incr": 0.3, "measure-thigh-circ-incr": 0.3,
    "measure-calf-circ-incr": 0.3, "measure-upperarm-circ-incr": 0.3,
    "measure-shoulder-dist-incr": 0.35, "upperlegs-height-incr": 0.35,
    "lowerlegs-height-incr": 0.35, "torso-scale-depth-incr": 0.35,
    "hip-scale-depth-incr": 0.35, "stomach-pregnant-incr": 0.35, "buttocks-volume-incr": 0.35,
}
NAMES = PHENOTYPE + LOCAL
# Average (woman, man), where Anny's own average is off: forearms and legs are short, men's calves
# thick, women's heads small. From the ANSUR II survey, see docs/guides/measurements.md. Adults only.
AVERAGE = {
    "measure-neck-circ-incr": (0.14, 0.30),
    "measure-thigh-circ-incr": (0.60, 0.22),
    "measure-calf-circ-incr": (-0.01, -0.50),
    "measure-ankle-circ-incr": (0.28, -0.33),
    "measure-wrist-circ-incr": (-0.24, 0.18),
    "measure-shoulder-dist-incr": (0.24, -0.13),
    "measure-upperarm-length-incr": (0.17, 0.06),
    "measure-lowerarm-length-incr": (0.61, 0.34),
    "upperlegs-height-incr": (0.42, 0.41),
    "lowerlegs-height-incr": (0.19, -0.59),
    "hip-scale-vert-incr": (-0.17, -0.16),
    "head-scale-horiz-incr": (0.48, 0.00),
    "head-scale-depth-incr": (0.48, 0.00),
}
HEAD = ("head-scale-horiz-incr", "head-scale-depth-incr", "head-scale-vert-incr")
# Controls that move one measurement and nothing else. They stay at average unless it is known.
EXTRA = {
    "sleeve": ("measure-upperarm-length-incr", "measure-lowerarm-length-incr"),
    "wrist": ("measure-wrist-circ-incr",),
    "back_length": ("measure-napetowaist-dist-incr",),
}


@functools.lru_cache(maxsize=1)
def measurer() -> Measurer:
    t = model.topology()
    return Measurer(t["faces"], t["bones"], t["weight_idx"], t["weight_val"])


def average(sex: str, age: float) -> dict[str, float]:
    """Local controls of an average adult. Children are fitted to `growth.typical` instead."""
    grown = grown_up(age)
    return {k: grown * pair[sex == "male"] for k, pair in AVERAGE.items()}


def shape_of(x: np.ndarray, names: tuple[str, ...], sex: str, age: float) -> Shape:
    p = {k: float(v) for k, v in zip(names, x, strict=True)}
    if "head" in p:
        p |= dict.fromkeys(HEAD, p.pop("head"))
    return Shape(sex=sex, age=age, **{k: p.pop(k) for k in PHENOTYPE}, local=average(sex, age) | p)


def fit(sex: str, age: float, stature: float,
        residual: Callable[[np.ndarray, np.ndarray], np.ndarray],
        start: np.ndarray | None = None, max_iter: int = 12, prior_weight: float = 1.0,
        extra: tuple[str, ...] = ()) -> Shape:
    """Minimise `residual(vertices, heads)`; every body is scaled to the exact stature.

    Residuals should be in units of their expected error, so 1.0 means one standard deviation.
    `extra` frees controls that otherwise stay at average, see EXTRA.
    """
    grown = grown_up(age)
    child = typical(sex, age)
    # A body far from its natural height is penalised, but for a child other signs are better guides.
    loose = 0.02 + 0.48 * (1 - grown)

    def unlike_a_child(v: np.ndarray, heads: np.ndarray) -> np.ndarray:
        if grown == 1:
            return np.empty(0)
        m = measurer()
        got = m.measure(v, heads)
        return (1 - grown) * np.array(
            [(m.head(v, heads) - child.head) / 0.012, (got["mass"] / stature**2 / child.bmi - 1) / 0.25,
             *((got[k] / stature - getattr(child, k)) / 0.025 for k in ("chest", "waist", "hip"))])

    names = NAMES + extra + (("head",) if grown < 1 else ())
    lo = np.array([0.0] * len(PHENOTYPE) + [-1.0] * (len(names) - len(PHENOTYPE)))
    hi = np.ones(len(names))
    usual = dict.fromkeys(PHENOTYPE, 0.5) | average(sex, age)
    mean = np.array([usual.get(n, 0.0) for n in names])
    pull = np.array([PRIOR.get(n, 0.3) for n in names]) * prior_weight * 2.0
    x0 = np.clip(mean if start is None else start, lo + 1e-3, hi - 1e-3)

    def evaluate(xs: np.ndarray) -> np.ndarray:
        shapes = [shape_of(x, names, sex, age) for x in xs]
        rows = []
        for i in range(0, len(shapes), 8):
            v, heads = model.batch(shapes[i:i + 8])
            for j in range(len(v)):
                k = stature / np.ptp(v[j][:, 2])
                r = [residual(v[j] * k, heads[j] * k), unlike_a_child(v[j] * k, heads[j] * k),
                     [np.log(k) / loose], (xs[i + j] - mean) * pull]
                rows.append(np.concatenate(r))
        return np.array(rows)

    cache: dict[bytes, np.ndarray] = {}

    def fun(x):
        r = evaluate(x[None])[0]
        cache.clear()
        cache[x.tobytes()] = r
        return r

    def jac(x):
        base = cache.get(x.tobytes())
        step = np.where(x + 0.04 <= hi, 0.04, -0.04)
        rows = evaluate(x + np.diag(step)) if base is not None else None
        if rows is None:
            base = evaluate(x[None])[0]
            rows = evaluate(x + np.diag(step))
        return ((rows - base) / step[:, None]).T

    sol = least_squares(fun, x0, jac=jac, bounds=(lo, hi), max_nfev=max_iter, xtol=1e-4, ftol=1e-4)
    shape = shape_of(sol.x, names, sex, age)
    v, _ = model.batch([shape])
    shape.scale = float(stature / np.ptp(v[0][:, 2]))
    return shape


# Expected tape error per measurement, metres (kg for mass).
TAPE_SIGMA = {"mass": 1.5, "chest": 0.006, "underbust": 0.01, "waist": 0.006, "hip": 0.006,
              "thigh": 0.01, "calf": 0.01, "upper_arm": 0.01, "neck": 0.008, "wrist": 0.008,
              "shoulder_width": 0.01, "sleeve": 0.01, "inseam": 0.01, "back_length": 0.01}


def from_measurements(sex: str, age: float, targets: dict[str, float], **kw) -> Body:
    """Body with the given tape measurements (metres, kilograms). `stature` is required."""
    m = measurer()
    keys = [k for k in targets if k in TAPE_SIGMA]
    small = min(1.0, targets["stature"] / 1.6)  # children need proportionally tighter tolerances

    def residual(v, heads):
        got = m.measure(v, heads)
        return np.array([(got[k] - targets[k]) / (TAPE_SIGMA[k] * (small if k != "mass" else small**3))
                         for k in keys])

    extra = tuple(c for k, controls in EXTRA.items() if k in targets for c in controls)
    return model.build(fit(sex, age, targets["stature"], residual, extra=extra, **kw))
