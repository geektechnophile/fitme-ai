"""The flat pattern of an outfit as a drawing, at its real size: one unit is one millimetre."""

from __future__ import annotations

from xml.sax.saxutils import escape

import numpy as np

from fitme.garment.mesh import Cloth
from fitme.garment.spec import Piece

GAP = 30.0  # between pieces, millimetres


def outline(corners: np.ndarray) -> list[np.ndarray]:
    """Closed edges of a piece, from its four-sided cells (F, 4, 2)."""
    points, ids = np.unique(np.round(corners.reshape(-1, 2), 5), axis=0, return_inverse=True)
    f = ids.reshape(-1, 4)
    a, b = f.ravel(), np.roll(f, -1, 1).ravel()
    real = a != b
    a, b = a[real], b[real]
    n = len(points)
    code = np.minimum(a, b) * n + np.maximum(a, b)
    _, back, count = np.unique(code, return_inverse=True, return_counts=True)
    edge = count[back] == 1
    after: dict[int, list[int]] = {}
    for i, j in zip(a[edge].tolist(), b[edge].tolist(), strict=True):
        after.setdefault(i, []).append(j)
    loops = []
    while after:
        first = next(iter(after))
        path, here = [first], first
        while here in after:
            nxt = after[here].pop()
            if not after[here]:
                del after[here]
            here = nxt
            path.append(here)
            if here == first:
                break
        loops.append(points[path])
    return loops


def draw(cloths: list[Cloth], pieces: list[Piece], title: str) -> str:
    """An SVG with every pattern piece of every cloth, one row per cloth."""
    body, top, right = [], 40.0, 0.0
    for c, p in zip(cloths, pieces, strict=True):
        sizes = ", ".join(f"{k.replace('_', ' ')} {x * 100:.1f} cm" for k, x in c.dims.items()
                          if isinstance(x, float) and x > 0.01)
        body.append(f'<text x="0" y="{top:.0f}" font-size="16" font-weight="bold">'
                    f"{escape(p.name)} ({p.fabric.value})</text>")
        body.append(f'<text x="0" y="{top + 18:.0f}" font-size="11">{escape(sizes)}</text>')
        top += 34.0
        x, tall = 0.0, 0.0
        for i, name in enumerate(c.panels):
            corners = c.flat[c.panel == i] * 1000
            if not len(corners):
                continue
            low, high = corners.reshape(-1, 2).min(0), corners.reshape(-1, 2).max(0)
            d = ""
            for loop in outline(corners):
                q = np.stack([loop[:, 0] - low[0] + x, high[1] - loop[:, 1] + top], 1)
                d += "M" + "L".join(f"{u:.1f} {v:.1f}" for u, v in q) + "Z"
            body.append(f'<path d="{d}"/>')
            wide, high_ = high - low
            body.append(f'<text x="{x + wide / 2:.0f}" y="{top + high_ / 2:.0f}" font-size="14" '
                        f'text-anchor="middle">{escape(name.replace("_", " "))}</text>')
            x, tall = x + wide + GAP, max(tall, high_)
        top, right = top + tall + 2 * GAP, max(right, x - GAP)
    w, h = right + 2 * GAP, top
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}mm" height="{h:.0f}mm" '
            f'viewBox="{-GAP:.0f} 0 {w:.0f} {h:.0f}"><title>{escape(title)}</title>'
            '<style>path{fill:#f4efe6;stroke:#222;stroke-width:1.2}text{font-family:sans-serif;fill:#222}'
            f"</style>{''.join(body)}</svg>\n")
