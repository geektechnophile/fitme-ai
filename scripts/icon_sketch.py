#!/usr/bin/env python3
"""Deterministic ink sketches for the viewer pictograms.

This is the icon agent's offline backend: one 256 × 256 line drawing per
icon key, drawn from primitives instead of sampled from a model. It exists
so the cache can always be filled — on a machine with no model weights, in
CI, in a test — and so a key that gains a family later has *something*
before anyone draws it by hand.

The grammar is deliberately small: a canvas of 256 units, ink strokes only,
no fills, no text. Every key is a list of path/line/circle elements composed
by the builders below (`bust`, `top`, `bottoms`, `dress`, …), which keeps the
whole set visually consistent: same line weight, same margin, same eye.

    python3 scripts/icon_sketch.py --sheet /tmp/sketch.png   # eyeball them
    python3 scripts/icon_sketch.py --key apron               # one svg to stdout
"""

from __future__ import annotations

import argparse
import sys

W = H = 256
MARGIN = 26
INK = "#141110"
STROKE = 2.4


# --------------------------------------------------------------------------
# primitives
# --------------------------------------------------------------------------
def path(d: str) -> str:
    return f'<path d="{d}"/>'


def line(x1: float, y1: float, x2: float, y2: float) -> str:
    return f'<path d="M{x1:g} {y1:g}L{x2:g} {y2:g}"/>'


def circle(cx: float, cy: float, r: float) -> str:
    return f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}"/>'


def dots(points, r: float = 2.0) -> list[str]:
    return [circle(x, y, r) for x, y in points]


def hatch(x0: float, x1: float, y0: float, y1: float, n: int,
          length: float = 9, lean: float = 4, step: float | None = None) -> list[str]:
    """Short parallel strokes inside a band — the only shading this grammar has."""
    out = []
    span = (x1 - x0 - length) or 1
    step = step or (span / max(n - 1, 1))
    for i in range(n):
        x = x0 + i * step
        y = y0 + (y1 - y0) * (i / max(n - 1, 1))
        out.append(line(round(x, 2), round(y, 2), round(x + lean, 2), round(y + length, 2)))
    return out


def mirror(elements: list[str]) -> list[str]:
    """Reflect a list of path 'd' strings about the vertical centre line."""
    out = []
    for el in elements:
        if not el.startswith('<path d="'):
            continue
        d = el[len('<path d="'):-2]
        out.append(path(f'<g transform="translate(256 0) scale(-1 1)">{d}</g>'))
    return out


# --------------------------------------------------------------------------
# builders
# --------------------------------------------------------------------------
def bust(hair: str, collar: str, shoulders: float = 50.0) -> list[str]:
    """Head-and-shoulders plate used for the four audiences."""
    cx, cy = 128, 84
    els = [
        circle(cx, cy, 36),
        path(f"M104 116 C104 124 100 128 96 130"),
        path(f"M152 116 C152 124 156 128 160 130"),
        # torso and shoulder line
        path(f"M{128 - shoulders} 196 C{128 - shoulders} 158 {128 - 34} 148 128 148 "
             f"C{128 + 34} 148 {128 + shoulders} 158 {128 + shoulders} 196"),
        line(128 - shoulders, 196, 128 + shoulders, 196),
        # ears
        path("M92 80 C84 78 84 92 92 94"),
        path("M164 80 C172 78 172 92 164 94"),
        # brow, eyes, nose, mouth
        line(112, 78, 124, 78), line(132, 78, 144, 78),
        path("M114 88 C117 91 121 91 124 88"),
        path("M132 88 C135 91 139 91 142 88"),
        line(128, 92, 126, 100), path("M122 104 C126 106 130 106 134 104"),
        collar,
    ]
    if hair:
        els.append(path(hair))
    return els


def top(hem: float = 208, sleeve_x: float = 58, sleeve_y: float = 196,
        neck: str | None = None, body_top: float = 132) -> list[str]:
    """A t-shirt shaped torso: shoulders, sleeves, hem. Detail is added per key."""
    els = [
        path(f"M78 {body_top} C78 {body_top - 14} 100 {body_top - 20} 112 {body_top - 22}"),
        path(f"M178 {body_top} C178 {body_top - 14} 156 {body_top - 20} 144 {body_top - 22}"),
        line(78, body_top, 78, hem),
        line(178, body_top, 178, hem),
        line(78, hem, 178, hem),
        path(f"M78 {body_top} L{sleeve_x} {sleeve_y} L{sleeve_x + 16} {sleeve_y + 8} L92 {body_top + 34}"),
        path(f"M178 {body_top} L{256 - sleeve_x} {sleeve_y} L{256 - sleeve_x - 16} {sleeve_y + 8} L164 {body_top + 34}"),
    ]
    if neck:
        els.append(path(neck))
    return els


def bottoms(hem: float, legs: str, waist: float = 120) -> list[str]:
    return [
        line(waist, 96, 256 - waist, 96),
        line(waist, 108, 256 - waist, 108),
        legs.format(hem=hem, waist=waist),
    ]


def dress(hem: float = 224, bodice: float = 110, flare: float = 40) -> list[str]:
    return [
        path(f"M112 {bodice - 24} L112 {bodice}"),
        path(f"M144 {bodice - 24} L144 {bodice}"),
        path(f"M92 {bodice} C92 {bodice + 8} 164 {bodice + 8} 164 {bodice}"),
        line(92, bodice, 128 - flare, hem),
        line(164, bodice, 128 + flare, hem),
        path(f"M{128 - flare} {hem} C112 {hem + 6} 144 {hem + 6} {128 + flare} {hem}"),
        line(92, bodice + 26, 164, bodice + 26),
    ]


# --------------------------------------------------------------------------
# the plates
# --------------------------------------------------------------------------
SKETCHES: dict[str, list[str]] = {}


def _register(key: str, els: list[str]) -> None:
    SKETCHES[key] = els


# people -------------------------------------------------------------------
_register("man", bust(
    hair="M92 66 C96 44 160 44 164 66 C160 58 150 54 128 54 C106 54 96 58 92 66",
    collar="M112 126 L128 140 L144 126",
))
_register("woman", bust(
    hair="M92 62 C94 40 162 40 164 62 C168 96 176 132 168 140 "
         "C164 120 162 100 158 90 C150 78 106 78 98 90 "
         "C94 100 92 120 88 140 C80 132 88 96 92 62",
    collar="M110 128 C118 140 138 140 146 128",
    shoulders=46,
))
_register("boy", bust(
    hair="M96 62 C100 46 156 46 160 62 C154 54 144 52 128 52 C112 52 102 54 96 62",
    collar="M112 128 C120 136 136 136 144 128",
    shoulders=44,
))
_register("girl", bust(
    hair="M92 62 C94 40 162 40 164 62 C170 90 176 116 170 124 "
         "C166 108 162 96 158 88 C150 78 106 78 98 88 "
         "C94 96 90 108 86 124 C80 116 86 90 92 62",
    collar="M104 130 C114 126 142 126 152 130",
    shoulders=42,
))

# tops ---------------------------------------------------------------------
_register("tee", top(hem=206, sleeve_x=56, sleeve_y=186,
                     neck="M112 118 C120 132 136 132 144 118"))
_register("shirt", [
    *top(hem=212, sleeve_x=52, sleeve_y=214,
         neck="M110 116 L128 136 L146 116 L146 108 L110 108 Z"),
    path("M124 136 L124 212"), path("M132 136 L132 212"),
    *dots([(128, 148), (128, 164), (128, 180), (128, 196)], 2.2),
    path("M146 160 L164 160 L164 178 L146 178 Z"),
    line(52, 200, 68, 200), line(188, 200, 204, 200),
])
_register("hoodie", [
    path("M96 130 C96 92 160 92 160 130 C160 140 150 146 128 146 C106 146 96 140 96 130"),
    *top(hem=206, sleeve_x=54, sleeve_y=196),
    path("M112 118 C118 130 138 130 144 118"),
    path("M100 168 L156 168 L156 190 L100 190 Z"),
    *hatch(104, 150, 198, 198, 9, length=6, lean=3),
    path("M112 146 L112 160"), path("M144 146 L144 160"),
])
_register("blazer", [
    *top(hem=214, sleeve_x=52, sleeve_y=200),
    path("M112 116 L128 152 L144 116"),
    path("M112 116 L100 132 L112 150 L128 152"),
    path("M144 116 L156 132 L144 150"),
    *dots([(128, 168), (128, 186)], 2.2),
    line(92, 176, 116, 176), line(140, 176, 164, 176),
])
_register("coat", [
    *top(hem=224, sleeve_x=48, sleeve_y=210),
    path("M112 116 L128 148 L144 116"),
    path("M112 116 L96 126 L112 146"),
    path("M144 116 L160 126 L144 146"),
    *dots([(114, 160), (114, 180), (114, 200), (142, 160), (142, 180), (142, 200)], 2.2),
    line(96, 206, 160, 206), line(96, 212, 160, 212),
])

# bottoms ------------------------------------------------------------------
_register("trousers", [
    line(104, 96, 152, 96), line(104, 108, 152, 108),
    path("M104 108 L100 158 L94 226 L124 226 L128 150 L132 226 L162 226 L156 158 L152 108"),
    line(112, 118, 104, 218), line(144, 118, 152, 218),
    path("M104 116 L96 140"), path("M152 116 L160 140"),
    *hatch(108, 148, 168, 216, 6, length=8, lean=3),
])
_register("jeans", [
    line(104, 96, 152, 96), line(104, 108, 152, 108),
    path("M104 108 L100 158 L94 226 L124 226 L128 150 L132 226 L162 226 L156 158 L152 108"),
    path("M104 112 C114 130 142 130 152 112"),
    path("M106 130 L98 154 L112 156"),
    *dots([(100, 114), (156, 114), (128, 136)], 2.2),
    line(112, 120, 104, 220), line(144, 120, 152, 220),
    *hatch(108, 148, 168, 216, 5, length=8, lean=3),
])
_register("shorts", [
    line(104, 96, 152, 96), line(104, 108, 152, 108),
    path("M104 108 L86 178 L124 178 L128 148 L132 178 L170 178 L152 108"),
    line(86, 166, 124, 166), line(132, 166, 170, 166),
    path("M104 114 L98 132"), path("M152 114 L158 132"),
])
_register("skirt", [
    line(104, 96, 152, 96), line(104, 112, 152, 112),
    path("M104 112 L66 210 C96 220 160 220 190 210 L152 112"),
    *[line(104 + i * 8, 112, 70 + i * 20, 212) for i in range(7)],
])

# full garments ------------------------------------------------------------
_register("dress", [
    line(114, 102, 116, 124), line(142, 102, 140, 124),
    path("M114 102 C120 112 136 112 142 102"),
    path("M116 124 C116 138 140 138 140 124"),
    path("M116 124 C112 132 110 140 108 148"),
    path("M140 124 C144 132 146 140 148 148"),
    line(108, 148, 148, 148),
    path("M108 148 L78 226 C102 234 154 234 178 226 L148 148"),
    *hatch(112, 144, 160, 222, 6, length=9, lean=5),
])
_register("robe", [
    path("M112 102 L128 132 L144 102"),
    path("M112 102 L86 112 L76 196 L98 204 L110 140"),
    path("M144 102 L170 112 L180 196 L158 204 L146 140"),
    path("M110 140 L96 224 L160 224 L146 140"),
    line(98, 176, 158, 176), line(98, 184, 158, 184),
    circle(128, 180, 5),
    line(128, 132, 122, 224),
    *hatch(102, 150, 190, 216, 6, length=8, lean=4),
])
_register("slip", [
    line(118, 102, 116, 126), line(138, 102, 140, 126),
    path("M116 126 C124 132 132 132 140 126"),
    path("M116 126 L104 210 L152 210 L140 126"),
    path("M104 210 L110 218 L116 210 L122 218 L128 210 L134 218 L140 210 L146 218 L152 210"),
    *hatch(110, 146, 136, 200, 6, length=9, lean=4),
])
_register("jumpsuit", [
    path("M110 102 L128 124 L146 102"),
    path("M110 102 L94 110 L94 156"),
    path("M146 102 L162 110 L162 156"),
    line(94, 154, 162, 154), line(94, 162, 162, 162),
    path("M98 162 L92 226 L122 226 L128 182 L134 226 L164 226 L158 162"),
    path("M100 114 L114 114 L114 132 L100 132 Z"),
    path("M142 114 L156 114 L156 132 L142 132 Z"),
    line(128, 124, 128, 154),
])
_register("poncho", [
    path("M116 96 L112 118"), path("M140 96 L144 118"),
    path("M112 118 C88 132 66 176 58 208 L198 208 C190 176 168 132 144 118"),
    path("M112 118 C120 128 136 128 144 118"),
    *[line(58 + i * 14, 208, 58 + i * 14 + 2, 218) for i in range(11)],
    *hatch(84, 172, 140, 196, 8, length=8, lean=4),
])

# innerwear, swim, small goods --------------------------------------------
_register("bra", [
    path("M84 130 C84 106 118 102 128 122 C138 102 172 106 172 130"),
    path("M84 130 C84 158 116 166 128 146 C140 166 172 158 172 130"),
    path("M84 142 C110 158 146 158 172 142"),
    line(84, 130, 84, 142), line(172, 130, 172, 142),
    path("M90 118 L74 92"), path("M166 118 L182 92"),
    *hatch(96, 124, 118, 140, 4, length=6, lean=3),
])
_register("brief", [
    line(84, 108, 172, 108), line(84, 116, 172, 116),
    path("M84 116 C84 142 100 170 128 174 C156 170 172 142 172 116"),
    path("M104 174 C112 158 144 158 152 174"),
    *hatch(92, 116, 122, 146, 4, length=6, lean=2),
])
_register("sash", [
    # a long band crossing the frame, knotted at the centre, two tails
    path("M30 112 C88 104 168 104 226 112 L226 132 C168 138 88 138 30 132 Z"),
    path("M30 112 C88 120 168 120 226 112"),
    path("M114 106 C108 114 108 132 114 140 L142 140 C148 132 148 114 142 106 Z"),
    line(128, 106, 128, 140),
    path("M116 142 C110 166 106 190 104 208 L122 200 L128 148"),
    path("M140 142 C146 166 150 190 152 208 L134 200 L128 148"),
    *hatch(40, 100, 114, 130, 5, length=6, lean=2),
    *hatch(160, 216, 118, 132, 4, length=6, lean=2),
])
_register("sock", [
    path("M100 92 L100 168 C100 190 112 200 132 198 L160 194 L156 176 "
         "L136 180 C126 182 120 176 120 166 L120 92 Z"),
    line(100, 92, 120, 92), line(100, 100, 120, 100),
    *[line(102, y, 118, y) for y in (106, 112, 118)],
    path("M100 158 C110 154 118 158 120 166"),
    path("M156 176 C162 184 162 192 156 196"),
])
_register("swim", [
    line(106, 92, 114, 118), line(150, 92, 142, 118),
    path("M112 118 C120 128 136 128 144 118"),
    path("M114 118 C108 148 100 162 96 176 "
         "C96 194 112 206 128 206 C144 206 160 194 160 176 "
         "C156 162 148 148 142 118"),
    path("M96 176 C114 186 142 186 160 176"),
    *hatch(118, 138, 134, 168, 5, length=8, lean=3),
])
_register("apron", [
    path("M96 92 L160 92 L160 138 L96 138 Z"),
    path("M100 92 C108 80 118 72 128 70"), path("M156 92 C148 80 138 72 128 70"),
    path("M96 138 C88 154 82 186 80 222 L176 222 C174 186 168 154 160 138"),
    line(80, 154, 176, 154), line(80, 162, 176, 162),
    path("M100 174 L132 174 L132 200 L100 200 Z"),
    line(82, 156, 62, 166), line(174, 156, 194, 166),
    *hatch(104, 148, 164, 216, 5, length=8, lean=4),
])
_register("hat", [
    path("M56 162 C56 148 200 148 200 162 C200 178 56 178 56 162"),
    path("M88 158 C88 118 96 98 128 98 C160 98 168 118 168 158"),
    line(90, 144, 166, 144), line(90, 152, 166, 152),
    *hatch(100, 156, 112, 136, 5, length=7, lean=4),
])

FALLBACK = bust(hair="M96 62 C102 44 154 44 160 62", collar="M114 128 L128 138 L142 128")


# --------------------------------------------------------------------------
def svg_for(key: str, stroke: float = STROKE) -> str:
    els = SKETCHES.get(key, FALLBACK)
    body = "\n  ".join(els)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'width="{W}" height="{H}" fill="none" stroke="{INK}" '
        f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">\n'
        f"  {body}\n</svg>\n"
    )


def keys() -> list[str]:
    return sorted(SKETCHES)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="deterministic ink sketches")
    ap.add_argument("--key", help="print one plate as SVG")
    ap.add_argument("--sheet", help="write a PNG contact sheet of every plate")
    args = ap.parse_args(argv)

    if args.key:
        sys.stdout.write(svg_for(args.key))
        return 0

    if args.sheet:
        from PIL import Image, ImageDraw
        import io as _io
        import subprocess
        import tempfile
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        tile, gap, cols = 128, 10, 6
        names = keys()
        rows = (len(names) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (tile + gap) + gap,
                                  rows * (tile + gap + 14) + gap), (251, 245, 230))
        draw = ImageDraw.Draw(sheet)
        for i, key in enumerate(names):
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / "a.svg"
                dst = Path(td) / "a.png"
                src.write_text(svg_for(key))
                subprocess.run(["node", str(root / "scripts" / "icon_raster.js"),
                                str(src), str(dst), str(tile), "white"], check=True,
                               capture_output=True)
                art = Image.open(dst).convert("L").convert("RGB")
            x = gap + (i % cols) * (tile + gap)
            y = gap + (i // cols) * (tile + gap + 14)
            sheet.paste(art, (x, y))
            draw.rectangle([x - 1, y - 1, x + tile, y + tile], outline=(27, 23, 18))
            draw.text((x + 2, y + tile + 2), key.upper(), fill=(27, 23, 18))
        sheet.save(args.sheet)
        print(f"wrote {args.sheet} · {len(names)} plates")
        return 0

    print(" · ".join(keys()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
