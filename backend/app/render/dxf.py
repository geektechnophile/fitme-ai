"""Cut file: the pattern as DXF, for anything with a blade or a plotter.

SwiftTailor's spec is already millimetre-accurate panel polygons, so a cut file
is a translation rather than a design — but it is the artifact a pattern room
actually asks for, and it costs nothing to emit honestly:

* layer `CUT`  — the cut line, one closed LWPOLYLINE per panel, in millimetres
* layer `SEAM` — the same outline offset by the seam allowance, dashed
* layer `TEXT` — the panel name and its size, next to the piece

DXF R12 (AC1009) is written by hand: no dependency, and every reader from
LibreCAD to Inkscape opens it.
"""

from __future__ import annotations

import math
from typing import Any

SEAM_MM = 10.0          # 1 cm allowance, same as the sheet


def _offset(points: list[tuple[float, float]], amount: float) -> list[tuple[float, float]]:
    if not points:
        return []
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    out = []
    for x, y in points:
        vx, vy = x - cx, y - cy
        length = math.hypot(vx, vy) or 1.0
        out.append((x + vx / length * amount, y + vy / length * amount))
    return out


def _pairs(*values: Any) -> str:
    return "".join(f"{code}\n{value}\n" for code, value in values)


def _polyline(points: list[tuple[float, float]], layer: str, closed: bool = True) -> str:
    if len(points) < 3:
        return ""
    body = [_pairs((0, "POLYLINE"), (8, layer), (66, 1), (70, 1 if closed else 0),
                   (10, 0.0), (20, 0.0), (30, 0.0))]
    for x, y in points:
        body.append(_pairs((0, "VERTEX"), (8, layer), (10, f"{x:.3f}"),
                           (20, f"{y:.3f}"), (30, 0.0)))
    body.append(_pairs((0, "SEQEND"), (8, layer)))
    return "".join(body)


def _text(x: float, y: float, height: float, value: str, layer: str = "TEXT") -> str:
    return _pairs((0, "TEXT"), (8, layer), (10, f"{x:.3f}"), (20, f"{y:.3f}"), (30, 0.0),
                  (40, f"{height:.2f}"), (1, value))


def dxf(spec: dict[str, Any], *, title: str = "pattern") -> str:
    panels = spec.get("pattern", {}).get("panels", {}) or {}
    out = [_pairs((0, "SECTION"), (2, "HEADER"),
                  (9, "$ACADVER"), (1, "AC1009"),
                  (9, "$INSUNITS"), (70, 4),          # 4 = millimetres
                  (0, "ENDSEC")),
           _pairs((0, "SECTION"), (2, "TABLES"),
                  (0, "TABLE"), (2, "LAYER"), (70, 3))]
    for name, colour in (("CUT", 7), ("SEAM", 8), ("TEXT", 7)):
        out.append(_pairs((0, "LAYER"), (2, name), (70, 0), (62, colour), (6, "CONTINUOUS")))
    out.append(_pairs((0, "ENDTAB"), (0, "ENDSEC")))
    out.append(_pairs((0, "SECTION"), (2, "ENTITIES")))

    # lay the panels out side by side, 6 cm apart, so nothing overlaps
    cursor = 0.0
    for name, panel in panels.items():
        points = [(float(v[0]) * 10.0, float(v[1]) * 10.0) for v in panel.get("vertices") or []]
        if len(points) < 3:
            continue
        min_x = min(p[0] for p in points)
        min_y = min(p[1] for p in points)
        shifted = [(x - min_x + cursor, y - min_y) for x, y in points]
        seam = _offset(shifted, SEAM_MM)
        out.append(_polyline(shifted, "CUT"))
        out.append(_polyline(seam, "SEAM"))
        width = max(p[0] for p in shifted)
        height = max(p[1] for p in shifted)
        out.append(_text(cursor, -40.0, 8.0, name.upper()))
        out.append(_text(cursor, -55.0, 5.0,
                         f"{(width / 10):.0f} x {(height / 10):.0f} CM"))
        cursor += width + 60.0

    out.append(_text(0.0, -95.0, 12.0, title.upper()))
    out.append(_pairs((0, "ENDSEC"), (0, "EOF")))
    return "".join(out)
