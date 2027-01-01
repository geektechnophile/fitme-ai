"""The flat pattern of an outfit as a drawing, at its real size: one unit is one millimetre."""

from __future__ import annotations

from collections import defaultdict
from math import isfinite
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


def audit_shared_edges(cloth: Cloth, tolerance_mm: float = 3.0) -> dict:
    """Compare flat lengths along shared-topology panel boundaries.

    This is a geometric diagnostic, not a sewing-pattern certification. It cannot
    infer intended easing, seam allowance, grainline or the correct seam pairing
    where separate vertices are sewn by a different mechanism.
    """
    if not isfinite(tolerance_mm) or tolerance_mm < 0:
        raise ValueError("tolerance must be finite and non-negative")
    per_panel = defaultdict(list)
    for face, flat, panel in zip(cloth.faces, cloth.flat, cloth.panel, strict=True):
        for i in range(4):
            a, b = int(face[i]), int(face[(i + 1) % 4])
            if a == b:
                continue
            key = (int(panel), min(a, b), max(a, b))
            per_panel[key].append(float(np.linalg.norm(flat[(i + 1) % 4] - flat[i])))
    boundaries = defaultdict(list)
    for (panel, a, b), lengths in per_panel.items():
        if len(lengths) == 1:
            boundaries[(a, b)].append((panel, lengths[0]))
    pairs = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    ambiguous = 0
    shared = defaultdict(list)
    for edge_key, entries in boundaries.items():
        if len(entries) > 2:
            ambiguous += 1
            continue
        if len(entries) != 2:
            continue
        (p1, l1), (p2, l2) = sorted(entries)
        if p1 == p2:
            continue
        shared[(p1, p2)].append((edge_key[0], edge_key[1], l1 * 1000, l2 * 1000))
        accum = pairs[(p1, p2)]
        accum[0] += 1
        accum[1] += l1 * 1000
        accum[2] += l2 * 1000
        accum[3] += abs(l1 - l2) * 1000
    seams = []
    for (p1, p2), (count, a, b, deviation) in sorted(pairs.items()):
        seams.append({"panels": [cloth.panels[p1], cloth.panels[p2]], "segments": count,
                      "lengths_mm": [round(a, 3), round(b, 3)],
                      "absolute_edge_difference_mm": round(deviation, 3),
                      "exceeds_tolerance": deviation > tolerance_mm})
    paths = []
    for (p1, p2), segments in sorted(shared.items()):
        paths.extend(_shared_paths(segments, [cloth.panels[p1], cloth.panels[p2]], tolerance_mm))
    return {"tolerance_mm": tolerance_mm, "seams": seams, "paths": paths, "ambiguous_edges": ambiguous,
            "note": "Shared topology only; intended easing and sewing construction are not verified."}


def _shared_paths(segments, names, tolerance_mm):
    """Split a panel-pair's shared topology into connected, unbranched paths.

    A path is a mesh observation, not necessarily a sewing seam. Branches are
    reported without inventing a traversal or claiming a sewing direction.
    """
    at = defaultdict(list)
    for i, (a, b, _, _) in enumerate(segments):
        at[a].append(i)
        at[b].append(i)
    unseen = set(range(len(segments)))
    paths = []
    while unseen:
        stack = [min(unseen)]
        component = set()
        while stack:
            i = stack.pop()
            if i in component:
                continue
            component.add(i)
            a, b, _, _ = segments[i]
            stack.extend(j for v in (a, b) for j in at[v] if j not in component)
        unseen.difference_update(component)
        degrees = defaultdict(int)
        first = second = absolute = 0.0
        for i in component:
            a, b, x, y = segments[i]
            degrees[a] += 1
            degrees[b] += 1
            first += x
            second += y
            absolute += abs(x - y)
        branched = any(d > 2 for d in degrees.values())
        closed = bool(degrees) and all(d == 2 for d in degrees.values())
        paths.append({"panels": names, "segments": len(component),
                      "kind": "branched" if branched else "closed" if closed else "open",
                      "lengths_mm": [round(first, 3), round(second, 3)],
                      "difference_mm": round(first - second, 3),
                      "absolute_edge_difference_mm": round(absolute, 3),
                      "exceeds_tolerance": abs(first - second) > tolerance_mm})
    return paths


def draw(cloths: list[Cloth], pieces: list[Piece], title: str) -> str:
    """An SVG with every pattern piece of every cloth, one row per cloth."""
    # Calibration rectangle is exactly 100 mm square in the original SVG.  A
    # resized browser preview is not true scale; verify the printed rectangle.
    body = ['<rect x="0" y="12" width="100" height="100" fill="none" stroke="#222" stroke-width="0.35"/>',
            '<text x="50" y="65" font-size="7" text-anchor="middle">100 mm</text>',
            '<text x="0" y="125" font-size="5">Print at 100%; verify the square measures 100 x 100 mm.</text>',
            '<text x="0" y="133" font-size="5">2D PATTERN — flattened garment panels (1:1); validate allowances and grain before cutting.</text>']
    top, right = 150.0, 200.0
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
                d += "M" + "L".join(f"{u:.2f} {v:.2f}" for u, v in q) + "Z"
            body.append(f'<path d="{d}"/>')
            wide, high_ = high - low
            body.append(f'<text x="{x + wide / 2:.0f}" y="{top + high_ / 2:.0f}" font-size="14" '
                        f'text-anchor="middle">{escape(name.replace("_", " "))}</text>')
            x, tall = x + wide + GAP, max(tall, high_)
        audit = audit_shared_edges(c)
        flagged = sum(seam["exceeds_tolerance"] for seam in audit["seams"])
        top += tall + GAP
        body.append(f'<text x="0" y="{top:.2f}" font-size="5">Shared-panel edge check: '
                    f'{len(audit["seams"])} pairs; {flagged} over '
                    f'{audit["tolerance_mm"]:.1f} mm total difference.</text>')
        body.append(f'<text x="0" y="{top + 8:.2f}" font-size="5">'
                    f'{audit["ambiguous_edges"]} ambiguous edges. Review before cutting.</text>')
        top += 16
        for seam in audit["seams"]:
            if seam["exceeds_tolerance"]:
                names = escape(" / ".join(seam["panels"]))
                body.append(f'<text x="0" y="{top:.2f}" font-size="4.5">'
                            f'{names}: {seam["lengths_mm"][0]:.1f} / {seam["lengths_mm"][1]:.1f} mm; '
                            f'edge differences sum {seam["absolute_edge_difference_mm"]:.1f} mm '
                            '(may include intended ease).</text>')
                top += 7
        body.append(f'<text x="0" y="{top:.2f}" font-size="5">Connected shared-boundary observations (not confirmed seams):</text>')
        top += 7
        for boundary in audit["paths"]:
            names = escape(" / ".join(boundary["panels"]))
            body.append(f'<text x="0" y="{top:.2f}" font-size="4.5">'
                        f'{names} ({boundary["kind"]}, {boundary["segments"]} edges): '
                        f'{boundary["lengths_mm"][0]:.1f} / {boundary["lengths_mm"][1]:.1f} mm; '
                        f'net {boundary["difference_mm"]:+.1f} mm, '
                        f'edge differences {boundary["absolute_edge_difference_mm"]:.1f} mm.</text>')
            top += 7
        top, right = top + GAP, max(right, x - GAP)
    w, h = right + 2 * GAP, top
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" '
            f'viewBox="{-GAP:.2f} 0 {w:.2f} {h:.2f}"><title>{escape(title)}</title>'
            '<style>path{fill:#f4efe6;fill-rule:evenodd;stroke:#222;stroke-width:0.35}text{font-family:sans-serif;fill:#222}'
            f"</style>{''.join(body)}</svg>\n")
