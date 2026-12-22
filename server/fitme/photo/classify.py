"""Pattern synthesis from the photo (task 6.2) — open decision A: our own pattern code.

What the photo says, the closed vocabulary of `GarmentSpec` can express: the rule-based
reader below turns the garment silhouette and colours into a spec the pattern engine can
always build (that is what the vocabulary is for). Front-only photos get the engine's
default back; a back photo refines the back panels and their texture (task 6.3).

`read()` is the plug point: a trained garment-attribute model can replace the rules and
return the same `(spec, analysis)` pair. The rules are honest about their limits — they
read the common cases (solid and simply-patterned tops, skirts, trousers shot on plain
backgrounds) and say so in the analysis.
"""

from __future__ import annotations

import numpy as np

from fitme.garment.spec import (Fabric, Fit, GarmentSpec, Look, Skirt, Top, Trousers)

COLOUR_WORDS = [
    ("black", (18, 18, 18)), ("white", (238, 238, 238)), ("grey", (128, 128, 128)),
    ("navy", (28, 40, 74)), ("blue", (52, 96, 168)), ("light blue", (150, 190, 226)),
    ("red", (170, 42, 42)), ("burgundy", (108, 30, 48)), ("pink", (224, 150, 170)),
    ("green", (52, 118, 70)), ("olive", (96, 102, 62)), ("yellow", (222, 194, 74)),
    ("orange", (210, 120, 48)), ("brown", (108, 74, 52)), ("beige", (206, 188, 160)),
    ("purple", (110, 70, 150)), ("teal", (44, 122, 122)), ("charcoal", (58, 62, 68)),
]


def _rows(mask: np.ndarray) -> np.ndarray:
    """Silhouette width per row, in pixels."""
    out = np.zeros(mask.shape[0])
    for y in range(mask.shape[0]):
        xs = np.flatnonzero(mask[y])
        out[y] = (xs.max() - xs.min() + 1) if len(xs) else 0
    return out


def dominant(array: np.ndarray, mask: np.ndarray, k: int = 3) -> list[tuple[str, float]]:
    """The garment's own colours, most covering first, as (hex, share)."""
    px = array[mask].astype(np.float32) / 255
    if len(px) < 64:
        return [("#8a93a3", 1.0)]
    q = (px * 8).astype(np.int32)
    keys, counts = np.unique(q.reshape(-1, 3), axis=0, return_counts=True)
    order = np.argsort(-counts)
    total = float(counts.sum())
    out = []
    for i in order:
        rgb = (keys[i] + 0.5) / 8
        hex_ = "#" + "".join(f"{int(round(c * 255)):02x}" for c in rgb)
        out.append((hex_, round(float(counts[i]) / total, 3)))
    out = [(h, s) for h, s in out if s >= 0.06][:k]
    return out or [("#8a93a3", 1.0)]


def nearest_word(hex_: str) -> str:
    r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
    return min(COLOUR_WORDS, key=lambda w: (w[1][0] - r) ** 2 + (w[1][1] - g) ** 2
               + (w[1][2] - b) ** 2)[0]


def pattern_of(array: np.ndarray, mask: np.ndarray) -> str:
    """solid / stripe / check from how the garment's colour travels across the weave."""
    px = array.astype(np.float32)
    ys, xs = np.nonzero(mask)
    if len(ys) < 256:
        return "solid"
    crop = px[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    m = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    rows = np.array([crop[y][m[y]].mean(0) if m[y].any() else np.zeros(3) for y in range(crop.shape[0])])
    cols = np.array([crop[:, x][m[:, x]].mean(0) if m[:, x].any() else np.zeros(3) for x in range(crop.shape[1])])
    across = float(rows.std(0).mean())  # colour changes down the cloth = stripes
    along = float(cols.std(0).mean())   # colour changes across = vertical stripes / checks
    if across > 12 and along > 12:
        return "check"
    if max(across, along) > 12:
        return "stripe"
    return "solid"


def read(front: np.ndarray, mask: np.ndarray, back: np.ndarray | None = None,
         back_mask: np.ndarray | None = None, kind: str | None = None,
         fabric: str | None = None, name: str | None = None) -> tuple[GarmentSpec, dict]:
    """Photo (and optional back photo) to a buildable spec, plus what was read."""
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    top, bottom = int(ys.min()), int(ys.max())
    height = bottom - top + 1
    widths = _rows(mask)
    span = widths.max()

    # ---- what kind of garment: two legs with a gap between them make trousers, a
    # flaring column a skirt, anything else is worn on the torso
    lower = widths[bottom - int(0.45 * height):bottom + 1]
    two_leg = 0
    checked = 0
    for y in range(bottom - int(0.25 * height), bottom + 1):
        xs = np.flatnonzero(mask[y])
        checked += 1
        if len(xs):
            runs = np.split(xs, np.flatnonzero(np.diff(xs) > 12) + 1)
            if len(runs) == 2 and runs[1][0] - runs[0][-1] > 12:
                two_leg += 1
    flare = float(widths[bottom] / max(widths[int(top + 0.55 * height)], 1))
    if kind is None:
        if checked and two_leg >= 0.5 * checked:
            kind = "trousers"
        elif flare > 1.25 and lower.mean() > 0.8 * span:
            kind = "skirt"
        else:
            kind = "top"
    analysis_kind = kind

    # ---- colour and pattern
    colours = dominant(front, mask)
    look = Look(colour=colours[0][0], pattern=pattern_of(front, mask))
    if len(colours) > 1 and look.pattern != "solid":
        look.pattern_colour = colours[1][0]
    word = nearest_word(look.colour)

    if kind == "top":
        # sleeves: how far the silhouette sticks out sideways above the middle
        upper = widths[top + int(0.08 * height):top + int(0.45 * height)]
        stub = float((upper.max() - widths[int(top + 0.62 * height)]) / max(span, 1))
        sleeve = ("none" if stub < 0.04 else "cap" if stub < 0.12 else
                  "short" if stub < 0.22 else "three_quarter" if stub < 0.34 else "long")
        # neckline: how deep the empty notch at the top-centre reaches
        centre = w // 2
        dip = 0
        for y in range(top, min(top + int(0.3 * height), bottom)):
            if not mask[y, centre - 2:centre + 3].any():
                dip = y - top
            else:
                break
        neck_depth = round(min(0.28, (dip / height) * 0.45), 3)
        length_ratio = height / max(span, 1)
        hem = ("crop" if length_ratio < 0.95 else "waist" if length_ratio < 1.15 else "hip")
        piece = Top(name=name or "Top", fit=Fit.regular, hem=hem, sleeve=sleeve,
                    neck_depth=neck_depth, look=look)
    elif kind == "skirt":
        piece = Skirt(name=name or "Skirt", fit=Fit.regular, hem="knee", look=look)
    else:
        piece = Trousers(name=name or "Trousers", fit=Fit.regular, leg="straight",
                         hem="ankle", look=look)
    if fabric:
        piece.fabric = Fabric(fabric)

    view = "front_back" if back is not None else "front_only"
    back_read = None
    if back is not None and back_mask is not None:
        back_colours = dominant(back, back_mask)
        back_read = {"colours": back_colours, "pattern": pattern_of(back, back_mask),
                     "matches_front": back_colours[0][0] == look.colour}

    title = f"{word.title()} {piece.fabric.value} {piece.name.lower()}"
    spec = GarmentSpec(name=name or title, pieces=[piece])
    analysis = {"kind": analysis_kind, "read": "rules",
                "colours": colours, "pattern": look.pattern,
                "sleeve": getattr(piece, "sleeve", None),
                "neck_depth_m": getattr(piece, "neck_depth", None),
                "view_coverage": view, "back": back_read,
                "scale": None,  # a photo has no true scale; the buyer's height sets that
                "note": "rule-based reader; a trained attribute model can replace read()"}
    return spec, analysis
