"""Sewing pattern → SVG sheet.

The spec the agent gets back (from PatternMaker, or from the mock) is a set of
2D panels in centimetres plus the stitches that join their edges. This renders
it the way a pattern room would pin it up: the panels packed onto a marker, seam
allowance offset, grainline, notches at every seam, a scale rule and a title
block. Ink on paper, no colour — it has to read next to the console.

The layout is chosen, not guessed: every candidate scale is shelf-packed and the
largest one that still fits the sheet wins, so a toddler's tee and a floor-length
coat both come out as readable landscape sheets.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

PAPER = "#f7f1e1"
INK = "#1b1712"
SOFT = "#6a6053"
RULE = "#b9ab8c"
SEAM = 1.0            # cm of seam allowance drawn outside each edge
GUTTER = 58.0         # px between rows: the name block hangs in here
MARGIN = 44.0
TITLE_H = 122.0
MAX_W = 1120.0
MAX_H = 1500.0


def _offset(points: list[tuple[float, float]], amount: float) -> list[tuple[float, float]]:
    """Cheap outward offset: push every vertex away from the polygon centroid."""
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


def _text_width(text: str, size: float, spacing: float = 0.0) -> float:
    """Rough advance width of monospace text at this size — good enough to lay out."""
    return len(str(text)) * (size * 0.62 + spacing)


def _ellipsis(text: str, room: float, size: float, spacing: float = 0.0) -> str:
    """Cut `text` so it fits `room` px, or drop it when it cannot say anything."""
    if room <= 0:
        return ""
    if _text_width(text, size, spacing) <= room:
        return text
    keep = int(room / (size * 0.62 + spacing)) - 1
    if keep < 12:                       # not even "SEW 8 · a–b": say nothing
        return ""
    return text[:keep].rstrip(" ·") + "…"


def _seam_list(stitches: list[Any], limit: int = 4) -> str:
    """`skirt_front–skirt_back, left_ftorso–right_ftorso (+6)` — each pair once."""
    seen: list[str] = []
    for pair in stitches if isinstance(stitches, list) else []:
        if not isinstance(pair, list) or len(pair) != 2:
            continue
        sides = []
        for side in pair:
            name = str(side.get("panel", "?")) if isinstance(side, dict) else "?"
            sides.append(name)
        label = "–".join(sides)
        if label not in seen:
            seen.append(label)
    if not seen:
        return ""
    head = ", ".join(seen[:limit])
    return head + (f" (+{len(seen) - limit})" if len(seen) > limit else "")


def _normalise(panels: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Shift every panel to its own origin — specs keep the 3D placement."""
    out: dict[str, dict[str, Any]] = {}
    for name, panel in panels.items():
        pts = [tuple(float(v) for v in point[:2]) for point in panel.get("vertices") or []]
        if len(pts) < 3:
            continue
        min_x = min(p[0] for p in pts)
        min_y = min(p[1] for p in pts)
        width = max(p[0] for p in pts) - min_x
        height = max(p[1] for p in pts) - min_y
        out[name] = {
            "points": [(x - min_x, y - min_y) for x, y in pts],
            "w": max(width, 0.5),
            "h": max(height, 0.5),
        }
    return out


def _shelf_pack(items: list[tuple[str, float, float]], scale: float,
                limit: float) -> tuple[dict[str, tuple[float, float]], float, float]:
    """Left→right, top→bottom packing at `scale` px/cm inside `limit` px."""
    placed: dict[str, tuple[float, float]] = {}
    x = y = 0.0
    row_h = 0.0
    used_w = 0.0
    for name, w, h in items:
        pw, ph = w * scale, h * scale
        if x > 0 and x + pw > limit:
            x = 0.0
            y += row_h + GUTTER
            row_h = 0.0
        placed[name] = (x, y)
        x += pw + GUTTER
        used_w = max(used_w, x - GUTTER)
        row_h = max(row_h, ph)
    used_h = y + row_h
    return placed, used_w, used_h


def _layout(panels: dict[str, dict[str, Any]]) -> tuple[dict[str, tuple[float, float]],
                                                        float, float, float]:
    items = sorted(((name, meta["w"], meta["h"]) for name, meta in panels.items()),
                   key=lambda row: row[2], reverse=True)
    limit = MAX_W - 2 * MARGIN
    best: tuple[float, dict[str, tuple[float, float]], float, float] | None = None
    scale = 1.0
    while scale <= 14.0:
        placed, width, height = _shelf_pack(items, scale, limit)
        if height + 2 * MARGIN + TITLE_H > MAX_H:
            break
        best = (scale, placed, width, height)
        scale += 0.25
    if best is None:                     # even 1 px/cm does not fit: use minimum
        placed, width, height = _shelf_pack(items, 1.0, limit)
        return placed, width, height, 1.0
    scale, placed, width, height = best
    return placed, width, height, scale


def sheet_svg(spec: dict[str, Any], *, title: str, subtitle: str, engine: str,
              metrics: dict[str, Any] | None = None) -> str:
    metrics = metrics or {}
    panels = _normalise(spec.get("pattern", {}).get("panels", {}) or {})
    stitches = spec.get("pattern", {}).get("stitches", []) or []
    placed, content_w, content_h, scale = _layout(panels)

    # The title block is text, and text has a width: the sheet grows to fit it
    # instead of the text running off the paper. (A two-panel draft made a 760 px
    # sheet, and the facts line printed 40 px past the border.)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    facts = [f"ENGINE {engine.upper()}",
             f"PANELS {len(panels)}",
             f"SEAMS {len(stitches)}",
             "GRID 10 CM",
             f"AREA {metrics.get('area_cm2', 0):.0f} CM²" if metrics.get("area_cm2") else "",
             stamp]
    facts_line = "  ·  ".join(f for f in facts if f)
    seam_line = f"SEW {len(stitches)} · {_seam_list(stitches)}" if stitches else ""
    widest = max(_text_width(title.upper(), 21, 3), _text_width(subtitle, 11),
                 _text_width(facts_line, 10, 1.2), _text_width(seam_line, 10))

    sheet_w = max(520.0, content_w + 2 * MARGIN, min(MAX_W + 80, widest + 2 * MARGIN + 6))
    sheet_h = content_h + 2 * MARGIN + TITLE_H

    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.0f}" height="{sheet_h:.0f}" '
        f'viewBox="0 0 {sheet_w:.0f} {sheet_h:.0f}">',
        f'<rect width="100%" height="100%" fill="{PAPER}"/>',
        f'<rect x="12" y="12" width="{sheet_w - 24:.0f}" height="{sheet_h - 24:.0f}" '
        f'fill="none" stroke="{INK}" stroke-width="2"/>',
    ]

    # 10 cm grid, faint — a real marker has a table under it
    step = 10.0 * scale
    y = MARGIN
    while step >= 18 and y < sheet_h - TITLE_H - MARGIN:
        out.append(f'<line x1="{MARGIN - 12}" y1="{y:.1f}" x2="{sheet_w - MARGIN + 12:.1f}" '
                   f'y2="{y:.1f}" stroke="{RULE}" stroke-width="0.5" opacity="0.45"/>')
        y += step
    x = MARGIN
    while step >= 18 and x < sheet_w - MARGIN:
        out.append(f'<line x1="{x:.1f}" y1="{MARGIN - 12}" x2="{x:.1f}" '
                   f'y2="{sheet_h - TITLE_H - MARGIN + 12:.1f}" stroke="{RULE}" '
                   f'stroke-width="0.5" opacity="0.45"/>')
        x += step

    for name, meta in panels.items():
        if name not in placed:
            continue
        ox, oy = placed[name]
        pts = meta["points"]
        # pattern space is bottom-up, SVG is top-down
        cut = [(MARGIN + ox + px * scale, MARGIN + oy + (meta["h"] - py) * scale)
               for px, py in pts]
        seam = [(MARGIN + ox + px * scale, MARGIN + oy + (meta["h"] - py) * scale)
                for px, py in _offset(pts, SEAM)]
        path = "M" + " L".join(f"{px:.2f} {py:.2f}" for px, py in seam) + " Z"
        out.append(f'<path d="{path}" fill="none" stroke="{SOFT}" stroke-width="1" '
                   f'stroke-dasharray="5 4"/>')
        path = "M" + " L".join(f"{px:.2f} {py:.2f}" for px, py in cut) + " Z"
        out.append(f'<path d="{path}" fill="{PAPER}" fill-opacity="0.55" stroke="{INK}" '
                   f'stroke-width="2" stroke-linejoin="round"/>')

        xs = [p[0] for p in cut]
        ys = [p[1] for p in cut]
        midx = (min(xs) + max(xs)) / 2

        # grainline: a double-headed arrow down the middle of the panel
        out.append(f'<line x1="{midx:.1f}" y1="{min(ys) + 14:.1f}" x2="{midx:.1f}" '
                   f'y2="{max(ys) - 14:.1f}" stroke="{INK}" stroke-width="1"/>')
        out.append(f'<path d="M{midx - 5:.1f} {min(ys) + 20:.1f}L{midx:.1f} {min(ys) + 11:.1f}'
                   f'L{midx + 5:.1f} {min(ys) + 20:.1f}" fill="none" stroke="{INK}" stroke-width="1"/>')
        out.append(f'<path d="M{midx - 5:.1f} {max(ys) - 20:.1f}L{midx:.1f} {max(ys) - 11:.1f}'
                   f'L{midx + 5:.1f} {max(ys) - 20:.1f}" fill="none" stroke="{INK}" stroke-width="1"/>')

        # notches on the long edges — where the seams get matched
        for frac in (0.3, 0.7):
            edge_y = min(ys) + (max(ys) - min(ys)) * frac
            for edge_x in (min(xs), max(xs)):
                direction = -1 if edge_x == min(xs) else 1
                out.append(f'<line x1="{edge_x:.1f}" y1="{edge_y:.1f}" '
                           f'x2="{edge_x + direction * 7:.1f}" y2="{edge_y:.1f}" '
                           f'stroke="{INK}" stroke-width="1.2"/>')

        # label block, clamped inside the sheet
        label_y = max(ys) + 24
        label_y = min(label_y, sheet_h - TITLE_H - MARGIN + 12)
        label_x = max(xs) - 0.0
        label_x = min(max(min(xs), MARGIN + 2), sheet_w - MARGIN - 150)
        out.append(f'<rect x="{label_x - 4:.1f}" y="{label_y - 11:.1f}" width="118" height="30" '
                   f'fill="{PAPER}" opacity="0.88"/>')
        out.append(f'<text x="{label_x:.1f}" y="{label_y:.1f}" font-family="ui-monospace,'
                   f'Menlo,monospace" font-size="11" letter-spacing="1.6" fill="{INK}">'
                   f'{name.replace("_", " ").upper()}</text>')
        out.append(f'<text x="{label_x:.1f}" y="{label_y + 14:.1f}" font-family="ui-monospace,'
                   f'Menlo,monospace" font-size="9" fill="{SOFT}">'
                   f'{meta["w"]:.0f} × {meta["h"]:.0f} cm</text>')

    # ---------------------------------------------------------------- title
    # One row per idea, left to right, and nothing shares a row unless it has
    # been measured: the seam list used to sit on the title's own baseline and a
    # long draft printed straight through the garment's name.
    top = sheet_h - TITLE_H + 6
    out.append(f'<line x1="12" y1="{top:.1f}" x2="{sheet_w - 12:.1f}" y2="{top:.1f}" '
               f'stroke="{INK}" stroke-width="2"/>')

    room = sheet_w - 2 * MARGIN
    rows = [
        (title.upper(), top + 34, 21, 3.0, INK),
        (subtitle, top + 54, 11, 0.0, SOFT),
        (facts_line, top + 74, 10, 1.2, SOFT),
        (seam_line, top + 90, 10, 0.0, SOFT),
    ]
    for text, y, size, spacing, colour in rows:
        text = _ellipsis(text, room, size, spacing)
        if not text:
            continue
        out.append(f'<text x="{MARGIN}" y="{y:.1f}" font-family="ui-monospace,Menlo,monospace" '
                   f'font-size="{size}" letter-spacing="{spacing}" fill="{colour}">{text}</text>')

    # corner ruler, 10 cm — its own row, under the text
    bar = 10 * scale
    if bar < room:
        out.append(f'<line x1="{sheet_w - MARGIN - bar:.1f}" y1="{top + 108:.1f}" '
                   f'x2="{sheet_w - MARGIN:.1f}" y2="{top + 108:.1f}" stroke="{INK}" '
                   f'stroke-width="2"/>')
        out.append(f'<text x="{sheet_w - MARGIN - bar:.1f}" y="{top + 102:.1f}" '
                   f'font-family="ui-monospace,Menlo,monospace" font-size="9" fill="{SOFT}">'
                   f'10 cm</text>')
    out.append("</svg>")
    return "\n".join(out)
