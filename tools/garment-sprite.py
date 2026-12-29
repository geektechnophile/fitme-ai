"""Trace the drawer's studies into ONE SVG sprite — 100 garments, no image files.

`tools/garment_studies.py` composes each garment; this tool turns the graphite result into
real vector geometry and writes a single file:

    src/assets/garment-sprite.svg

100 symbols: 25 innerwear + 25 outerwear, each drawn at the two body proportions the drawer
uses (adult, child). Nothing is embedded and nothing is base64: every glyph is a pair of
traced paths filled with the atelier's ink, so the sprite is crisp at any size and one
request serves the whole drawer.

How a photograph becomes two paths:

1. compose the study at the body's proportion, then let `tools/sketch.py` reduce it to the
   graphite alpha map the rest of the chooser speaks;
2. blur it by a hair and cut it at two alpha levels — the ink (dark) and the mid-tone;
3. walk the boundary of each cut mask, pixel edge by pixel edge, into closed loops;
4. drop specks, simplify each loop with Ramer–Douglas–Peucker, and keep the loops that
   survive as one `evenodd` path per level (holes come out as counter-wound loops).

    python3 tools/garment-sprite.py            # write the sprite + the QA contact sheet
    python3 tools/garment-sprite.py --only inner
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import garment_studies as studies  # noqa: E402
import sketch as sketch_tool  # noqa: E402

WORK = ROOT / ".garment-key"
OUT = ROOT / "src/assets/garment-sprite.svg"

INK = "#261e18"
LEVELS = [(96, 0.42), (188, 0.92)]  # (alpha cut, opacity) — mid-tone beneath, ink above
VIEW = 384
TOLERANCE = 1.35
MIN_AREA = 12.0


# ----------------------------------------------------------------- tracing

def _edges(mask):
    """Every boundary edge of a pixel mask, oriented so the inside stays on one hand."""
    h, w = mask.shape
    pad = np.zeros((h + 2, w + 2), dtype=bool)
    pad[1:-1, 1:-1] = mask
    starts, ends = [], []
    ys, xs = np.nonzero(pad)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if not pad[y - 1, x]:
            starts.append((x, y)); ends.append((x + 1, y))
        if not pad[y, x + 1]:
            starts.append((x + 1, y)); ends.append((x + 1, y + 1))
        if not pad[y + 1, x]:
            starts.append((x + 1, y + 1)); ends.append((x, y + 1))
        if not pad[y, x - 1]:
            starts.append((x, y + 1)); ends.append((x, y))
    return starts, ends


def _loops(mask):
    """Link boundary edges into closed loops (holes trace counter-clockwise)."""
    starts, ends = _edges(mask)
    out = {}
    for a, b in zip(starts, ends):
        out.setdefault(a, []).append(b)
    loops = []
    for seed in list(out.keys()):
        while out.get(seed):
            loop = [seed]
            cur = seed
            while True:
                nxt = out.get(cur)
                if not nxt:
                    break
                step = nxt.pop()
                loop.append(step)
                cur = step
                if cur == seed:
                    break
            if len(loop) > 3 and cur == seed:
                loops.append(loop[:-1])
    return loops


def _area(loop):
    a = 0.0
    for i, (x1, y1) in enumerate(loop):
        x2, y2 = loop[(i + 1) % len(loop)]
        a += x1 * y2 - x2 * y1
    return a / 2


def _rdp(points, tol):
    """Ramer–Douglas–Peucker on a closed loop, kept as a polyline."""
    if len(points) < 4:
        return points
    pts = np.asarray(points, dtype=float)
    keep = np.zeros(len(pts), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        seg = pts[b] - pts[a]
        norm = np.hypot(*seg)
        if norm < 1e-9:
            d = np.hypot(*(pts[a + 1:b] - pts[a]).T)
        else:
            d = np.abs(np.cross(seg, pts[a + 1:b] - pts[a])) / norm
        far = int(np.argmax(d))
        if d[far] > tol:
            i = a + 1 + far
            keep[i] = True
            stack.extend([(a, i), (i, b)])
    return [tuple(p) for p in pts[keep]]


def trace(alpha, cut):
    """One tone level as an SVG path (`evenodd`, so holes punch through)."""
    mask = alpha >= cut
    if not mask.any():
        return ""
    mask = ndimage.binary_opening(mask, np.ones((2, 2)))
    parts = []
    for loop in _loops(mask):
        if abs(_area(loop)) < MIN_AREA:
            continue
        simple = _rdp(loop + [loop[0]], TOLERANCE)
        if len(simple) < 4:
            continue
        # implicit lineto after the move: the shortest legal spelling of a closed polygon
        head = simple[0]
        rest = "".join(f" {int(x)} {int(y)}" for x, y in simple[1:-1])
        parts.append(f"M{int(head[0])} {int(head[1])}{rest}Z")
    return "".join(parts)


# ------------------------------------------------------------------ sprite

def glyph(layer, slug, body_class, recipe, size=VIEW):
    ref, top, bottom, wide, flip = recipe
    square = studies.compose(ref, top, bottom, wide, flip, body_class, 1024)
    WORK.mkdir(exist_ok=True)
    src = WORK / f"{layer}-{slug}-{body_class}.png"
    square.save(src)
    cut = WORK / f"{layer}-{slug}-{body_class}-sketch.png"
    sketch_tool.sketch(str(src), str(cut), size=size, tone=0.56)
    alpha = np.asarray(Image.open(cut))[:, :, 3].astype(np.float32)
    alpha = ndimage.gaussian_filter(alpha, 0.7)
    return [(opacity, trace(alpha, level)) for level, opacity in LEVELS]


def build(only=None):
    symbols = []
    paths = {}
    for layer, slug, body_class, ref, top, bottom, wide, flip in studies.studies():
        if only and layer != only:
            continue
        levels = glyph(layer, slug, body_class, (ref, top, bottom, wide, flip))
        ident = f"g-{layer}-{slug}-{body_class}"
        body = "".join(
            f'<path opacity="{opacity}" d="{d}"/>' for opacity, d in levels if d
        )
        symbols.append(f'<symbol id="{ident}" viewBox="0 0 {VIEW} {VIEW}"><g fill="{INK}" fill-rule="evenodd">{body}</g></symbol>')
        paths[ident] = levels

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" aria-hidden="true" focusable="false">\n'
        "<defs>\n" + "\n".join(symbols) + "\n</defs>\n</svg>\n"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(svg)
    kb = len(svg) / 1024
    print(f"{OUT.relative_to(ROOT)} · {len(symbols)} symbols · {kb:.0f} KB")
    return paths, symbols


# --------------------------------------------------------------- QA sheet

def contact_sheet(paths, tile=112):
    rows = [(layer, cls) for cls in ("adult", "child") for layer in ("inner", "outer")]
    cols = max(len(studies.RECIPES[layer]) for layer in ("inner", "outer"))
    gap, pad = 8, 96
    cell = tile + gap
    sheet = Image.new("RGB", (pad + cols * cell, 40 + len(rows) * (cell + 18)), (246, 242, 234))
    draw = ImageDraw.Draw(sheet)
    for r, (layer, cls) in enumerate(rows):
        y = 30 + r * (cell + 18)
        draw.text((10, y + cell // 2), f"{cls}\n{layer}", fill=(24, 24, 24))
        for c, slug in enumerate(studies.RECIPES[layer]):
            levels = paths.get(f"g-{layer}-{slug}-{cls}")
            if not levels:
                continue
            tile_img = Image.new("RGBA", (VIEW, VIEW), (0, 0, 0, 0))
            tdraw = ImageDraw.Draw(tile_img)
            for opacity, d in levels:  # mid-tone first, ink on top
                for loop in d.split("M")[1:]:
                    # "M x y x y …Z" — the move is followed by implicit linetos
                    nums = loop.rstrip("Z").split()
                    pts = [(float(nums[i]), float(nums[i + 1])) for i in range(0, len(nums) - 1, 2)]
                    if len(pts) > 2:
                        tdraw.polygon(pts, fill=(38, 30, 24, int(255 * opacity)))
            tile_img = tile_img.resize((tile, tile), Image.LANCZOS)
            sheet.paste(tile_img, (pad + c * cell, y), tile_img)
    out = ROOT / "docs" / "garment-drawer.png"
    sheet.save(out)
    print(f"{out.relative_to(ROOT)} · {sheet.size[0]}×{sheet.size[1]} · drawn from the traced paths")


def main(argv):
    parser = argparse.ArgumentParser(description="50 studies → one SVG sprite of 100 symbols")
    parser.add_argument("--only", default=None, help="inner | outer (writes a partial sprite)")
    parser.add_argument("--no-sheet", action="store_true")
    args = parser.parse_args(argv)
    paths, _ = build(args.only)
    if not args.no_sheet:
        contact_sheet(paths)


if __name__ == "__main__":
    main(sys.argv[1:])
